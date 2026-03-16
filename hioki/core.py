import serial
import time
import datetime
from dataclasses import dataclass, field
from typing import Protocol, Literal, Callable
import logging
from .device import Device, HiokiDevice
from .processor import MeasurementProcessor


@dataclass
class CellResult:
    cell_id: str
    ocv: float | str  # str for 'ERROR'
    acir: float | str
    status: Literal['ok', 'error', 'timeout']
    row: int | None = None


@dataclass
class SessionResult:
    sn: str
    brick: str
    results: list[CellResult] = field(default_factory=list)
    outliers: list[str] = field(default_factory=list)
    results_file: str = ""


class MeasurementEvents(Protocol):
    """Protocol for measurement event callbacks. Implement to receive updates."""
    def on_device_error(self, msg: str) -> None: ...
    def on_brick_selected(self, brick: str, cell_count: int) -> None: ...
    def on_probing(self, cell_id: str) -> None: ...
    def on_captured(self, cell_id: str, ocv: float, acir: float) -> None: ...
    def on_timeout(self, cell_id: str) -> None: ...
    def on_complete(self, outliers: list[str]) -> None: ...


class InputProvider(Protocol):
    """Protocol for user input. Implement to provide custom input handling."""
    def get_module_sn(self) -> str: ...
    def get_brick_selection(self, available: list[str]) -> str: ...
    def get_template_type(self) -> Literal['E1', 'E3']: ...


@dataclass
class Config:
    """Config constants for measurement system."""
    SAMPLING_RATES = {
        'SLOW': 0.259,
        'MED': 0.084,
        'FAST': 0.024,
        'EXF': 0.008
    }
    com_port: str = 'COM7'              # If connection fails check Device Manager which port it is
    baud_rate: int = 9600
    template_files = {'E1': 'data/E1_template.xlsx', 'E3': 'data/E3_template.xlsx', 'mock': 'data/mock.xlsx'}
    col_cell_id: str = 'E'
    col_ocv: str = 'C'
    col_acir: str = 'D'
    row_start: int = 5
    timeout_seconds: float = 30
    cluster_threshold: int = 8
    voltage_tolerance: float = 0.005     # V
    resistance_tolerance: float = 0.05   # mΩ
    sampling_rate: str = 'FAST'           # EXF, FAST, MED, SLOW
    ocv_outlier_threshold: float = 0.03  # Voltage below median - threshold marked as outlier
    acir_outlier_multiplier: float = 1.3 # ACIR outlier multiplier (ACIR > multiplier * mean of middle 90%)
    
    @property
    def poll_interval(self) -> float:
        return self.SAMPLING_RATES[self.sampling_rate]


def run_measurement(
    config: Config,
    events: MeasurementEvents,
    input_provider: InputProvider,
    live_callback: Callable[[float, float], None] | None = None,
    cancel_check: Callable[[], bool] | None = None,
    device: Device | None = None
) -> SessionResult | None:
    """Main orchestration function. If `device` is provided it will be used instead of opening a serial HiokiDevice."""
    from .excel_io import read_template_metadata, write_results_file, save_checkpoint, remove_checkpoint

    session = SessionResult(sn="", brick="", results=[], outliers=[], results_file="")

    if device is None:
        try:
            device = HiokiDevice(config.com_port, config.baud_rate)
        except (serial.SerialException, OSError) as e:
            events.on_device_error(f"Failed to connect to Hioki device at {config.com_port}. Error: {e}")
            return None

    try:
        sn = input_provider.get_module_sn()
        template_type = input_provider.get_template_type()
        results_file = f"{sn} OCV ACIR.xlsx"
        session.sn = sn
        session.results_file = results_file

        template_data = read_template_metadata(
            config.template_files[template_type],
            f"{template_type} Cell IDs",
        )

        brick_name = input_provider.get_brick_selection(template_data.brick_names)
        session.brick = brick_name
        cell_ids = template_data.cell_ids_by_brick[brick_name]
        events.on_brick_selected(brick_name, len(cell_ids))

        processor = MeasurementProcessor(config.cluster_threshold, config.voltage_tolerance, config.resistance_tolerance)

        device.initialize(config.sampling_rate)

        cell_count = 0
        for i, cell_id in enumerate(cell_ids):
            row = config.row_start + i

            while device.fetch_measurement() is not None:
                time.sleep(0.1)

            events.on_probing(cell_id)

            ocv_all = []
            acir_all = []
            result = None
            canceled = False

            while True:
                if cancel_check and cancel_check():
                    canceled = True
                    break
                measurement = device.fetch_measurement()
                if measurement:
                    acir, ocv = measurement
                    ocv_all.append(ocv)
                    acir_all.append(acir)
                    if live_callback:
                        live_callback(ocv, acir)
                    result = processor.validate_and_compute(ocv_all, acir_all)
                    if result:
                        break
                time.sleep(config.poll_interval)

            if canceled:
                events.on_timeout(cell_id)
                session.results.append(CellResult(cell_id, 'ERROR', 'ERROR', 'timeout', row=row))
            elif result:
                final_ocv, final_acir = result
                events.on_captured(cell_id, abs(final_ocv), abs(final_acir))
                session.results.append(CellResult(cell_id, round(abs(final_ocv), 4), round(abs(final_acir), 2), 'ok', row=row))
            else:
                events.on_timeout(cell_id)
                session.results.append(CellResult(cell_id, 'ERROR', 'ERROR', 'timeout', row=row))

            cell_count += 1
            try:
                save_checkpoint(session)
            except Exception as e:
                logging.warning(f"Failed to save checkpoint: {e}")

        outlier_cell_ids = write_results_file(
            config.template_files[template_type],
            results_file,
            session,
            config,
            template_type,
            brick_name,
            cell_ids,
        )
        try:
            remove_checkpoint(session)
        except Exception:
            pass
        session.outliers = outlier_cell_ids if outlier_cell_ids else []

        events.on_complete(session.outliers)
    finally:
        device.close()

    return session