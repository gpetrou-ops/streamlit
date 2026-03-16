import time
import threading
import logging
from enum import Enum, auto
from typing import Callable
from .core import Config, SessionResult, CellResult
from .device import Device, HiokiDevice
from .processor import MeasurementProcessor
from .excel_io import read_template_metadata, write_results_file, save_checkpoint, remove_checkpoint



class ControllerState(Enum):
    IDLE = auto()
    RUNNING = auto()
    PAUSED = auto()
    CANCELING = auto()
    FINISHED = auto()


class MeasurementController:
    """Stateful generator controller for stepwise measurement with pause/undo.

    Yields a CellResult after each cell is completed. Provides pause(), resume(), undo().
    """

    def __init__(self, config: Config, events, input_provider, live_callback: Callable[[float, float], None] | None = None, device: Device | None = None):
        self.config = config
        self.events = events
        self.input_provider = input_provider
        self.live_callback = live_callback
        self._provided_device = device

        self._state = ControllerState.IDLE

        self._session: SessionResult | None = None
        self._processor: MeasurementProcessor | None = None
        self._device: Device | None = None

        self._cell_ids: list[str] = []
        self._template_type: str = ""
        self._brick_name: str = ""
        self._rows: list[int] = []
        self._current_index = 0
        self._last_row: int | None = None
        self._undo_lock = threading.Lock()
        self.request_undo = 0

    def pause(self):
        if self._state == ControllerState.RUNNING:
            self._state = ControllerState.PAUSED

    def resume(self):
        if self._state == ControllerState.PAUSED:
            self._state = ControllerState.RUNNING

    def undo(self):
        with self._undo_lock:
            self.request_undo += 1

    def cancel(self):
        if self._state not in (ControllerState.FINISHED, ControllerState.IDLE):
            self._state = ControllerState.CANCELING

    def _get_cell_id(self, row: int) -> str | None:
        idx = row - self.config.row_start
        if 0 <= idx < len(self._cell_ids):
            return self._cell_ids[idx]
        return None

    def _perform_undo(self):
        if not self._session:
            return
        if not self._session.results:
            return
        self._session.results.pop()
        self._current_index = max(0, self._current_index - 1)
        self._last_row = None
        try:
            if 0 <= self._current_index < len(self._rows):
                next_row = self._rows[self._current_index]
                next_cell = self._get_cell_id(next_row)
                if next_cell:
                    self.events.on_probing(next_cell)
        except Exception:
            pass

    def _finalize(self, session: SessionResult):
        logging.info("Finalizing measurement session...")
        error_occurred = False
        try:
            logging.info("Writing final Excel file...")
            outlier_cell_ids = write_results_file(
                self.config.template_files[self._template_type],
                session.results_file,
                session,
                self.config,
                self._template_type,
                self._brick_name,
                self._cell_ids,
            )
        except Exception as e:
            self.events.on_device_error(f"Failed to write results file: {e}")
            outlier_cell_ids = []
            error_occurred = True
        try:
            remove_checkpoint(session)
        except Exception:
            pass
        session.outliers = outlier_cell_ids if outlier_cell_ids else []
        if not error_occurred:
            self.events.on_complete(session.outliers)
        self._state = ControllerState.FINISHED
        try:
            self.close()
        except Exception as e:
            logging.error(f"Failed to close device during finalize: {e}")
        logging.info("Measurement session complete.")

    def __iter__(self):
        return self

    def __next__(self):
        if self._state == ControllerState.FINISHED:
            raise StopIteration
        if self._state == ControllerState.IDLE:
            self._initialize_run()
            self._state = ControllerState.RUNNING
            assert self._session is not None
            assert self._processor is not None
            assert self._device is not None

        from typing import cast
        session = cast(SessionResult, self._session)
        processor = cast(MeasurementProcessor, self._processor)
        device = cast(Device, self._device)

        if self._current_index >= len(self._rows):
            self._finalize(session)
            raise StopIteration

        while self._state == ControllerState.PAUSED:
            time.sleep(0.05)

        with self._undo_lock:
            if self.request_undo > 0:
                self._perform_undo()
                self.request_undo -= 1
                return None

        row = self._rows[self._current_index]
        cell_id = self._get_cell_id(row)
        if cell_id is None:
            self._current_index += 1
            return None

        logging.info(f"START cell {cell_id}")
        # Drain stale readings — wait for open circuit (probe lifted) before accepting new data
        while device.fetch_measurement() is not None:
            if self._state == ControllerState.CANCELING:
                raise StopIteration
            with self._undo_lock:
                if self.request_undo > 0:
                    self._perform_undo()
                    self.request_undo -= 1
                    return None
            time.sleep(0.1)

        logging.info(f"PROBING {cell_id}")
        self.events.on_probing(cell_id)

        ocv_all = []
        acir_all = []
        result = None

        start_time = time.time()
        undo_requested = False
        while True:
            if self._state == ControllerState.CANCELING:
                raise StopIteration
            if self._state == ControllerState.PAUSED:
                while self._state == ControllerState.PAUSED:
                    if self._state == ControllerState.CANCELING:
                        raise StopIteration
                    time.sleep(0.05)
            with self._undo_lock:
                if self.request_undo > 0:
                    undo_requested = True
                    break
            measurement = device.fetch_measurement()
            if measurement:
                acir, ocv = measurement
                ocv_all.append(ocv)
                acir_all.append(acir)
                if self.live_callback:
                    try:
                        self.live_callback(ocv, acir)
                    except Exception:
                        pass
                result = processor.validate_and_compute(ocv_all, acir_all)
                if result:
                    break
            if time.time() - start_time > self.config.timeout_seconds:
                break
            time.sleep(self.config.poll_interval)

        if undo_requested:
            with self._undo_lock:
                self._perform_undo()
                self.request_undo -= 1
            return None

        if result:
            final_ocv, final_acir = result
            logging.info(f"CAPTURED {cell_id} OCV={final_ocv:.4f} ACIR={final_acir:.2f}")
            self.events.on_captured(cell_id, abs(final_ocv), abs(final_acir))
            session.results.append(CellResult(cell_id, round(abs(final_ocv), 4), round(abs(final_acir), 2), 'ok', row=row))
        else:
            logging.warning(f"TIMEOUT {cell_id}")
            self.events.on_timeout(cell_id)
            session.results.append(CellResult(cell_id, 'ERROR', 'ERROR', 'timeout', row=row))

        self._last_row = row
        logging.info(f"END cell {cell_id}")
        try:
            save_checkpoint(session)
        except Exception as e:
            logging.warning(f"Failed to save checkpoint: {e}")

        self._current_index += 1
        return session.results[-1]

    def _initialize_run(self):
        self._session = SessionResult(sn="", brick="", results=[], outliers=[], results_file="")

        device = self._provided_device
        if device is None:
            try:
                device = HiokiDevice(self.config.com_port, self.config.baud_rate)
            except Exception as e:
                self.events.on_device_error(f"Failed to connect to Hioki device at {self.config.com_port}. Error: {e}")
                raise
        self._device = device

        sn = self.input_provider.get_module_sn()
        template_type = self.input_provider.get_template_type()
        results_file = f"{sn} OCV ACIR.xlsx"
        self._session.sn = sn
        self._session.results_file = results_file
        self._template_type = template_type

        template_data = read_template_metadata(
            self.config.template_files[template_type],
            f"{template_type} Cell IDs",
        )

        brick_name = self.input_provider.get_brick_selection(template_data.brick_names)
        self._session.brick = brick_name
        self._brick_name = brick_name
        self._cell_ids = template_data.cell_ids_by_brick[brick_name]
        self.events.on_brick_selected(brick_name, len(self._cell_ids))

        self._processor = MeasurementProcessor(self.config.cluster_threshold, self.config.voltage_tolerance, self.config.resistance_tolerance)

        self._device.initialize(self.config.sampling_rate)

        self._rows = list(range(self.config.row_start, self.config.row_start + len(self._cell_ids)))
        self._current_index = 0

    def close(self):
        if self._device is not None:
            try:
                self._device.close()
            except Exception as e:
                logging.error(f"Failed to close device: {e}")
            finally:
                self._device = None
