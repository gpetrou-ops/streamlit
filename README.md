# Hioki Automation

Streamlit UI + serial driver for automated OCV/ACIR cell measurement using Hioki BT3564 battery tester.

## Structure

```
hioki-streamlit/
├── hioki/                          # Core domain package
│   ├── __init__.py                 # Public API re-exports
│   ├── core.py                     # Config, protocols, dataclasses, run_measurement orchestrator
│   ├── device.py                   # Device protocol + HiokiDevice serial wrapper
│   ├── processor.py                # Cluster detection + validation logic
│   ├── excel_io.py                 # Read-once template metadata; write-once results file; checkpoint I/O
│   ├── measurement_controller.py   # Stateful iterator controller with pause/undo/cancel
│   └── utils.py                    # setup_logging()
├── ui/                             # Streamlit UI package
│   ├── app.py                      # Entry point, layout, controls, event loop
│   ├── app_state.py                # Typed facade over st.session_state
│   ├── streamlit_events.py         # Queue-based MeasurementEvents adapter
│   ├── streamlit_input.py          # Snapshot-based InputProvider for background threads
│   └── streamlit_worker.py         # Background thread wrapper for MeasurementController
├── data/                           # Excel templates
│   ├── E1_template.xlsx
│   └── E3_template.xlsx
├── mock_device.py                  # Deterministic mock device for dev/testing
├── tests/
│   ├── test_imports.py             # Package structure validation
│   └── test_integration.py         # Cross-package wiring, template path resolution
├── logging.yaml                    # Logging config (console handler)
└── requirements.txt
```

## API

### hioki.core

| Symbol | Description |
|--------|-------------|
| `CellResult(cell_id, ocv, acir, status, row=None)` | Dataclass — single cell measurement result (OCV in volts (V); ACIR in milli-ohms (mΩ)) |
| `SessionResult(sn, brick, results, outliers, results_file)` | Dataclass — full session output |
| `MeasurementEvents` | Protocol — `on_device_error`, `on_brick_selected`, `on_probing`, `on_captured`, `on_timeout`, `on_complete` |
| `InputProvider` | Protocol — `get_module_sn`, `get_brick_selection`, `get_template_type` |
| `Config` | Dataclass — serial port, sampling rates, Excel layout, thresholds, tolerances |
| `run_measurement(config, events, input_provider, live_callback=None, cancel_check=None, device=None) → SessionResult \| None` | Headless orchestrator, blocking |

### hioki.device

| Symbol | Description |
|--------|-------------|
| `Device` | Protocol — `initialize(sampling_rate)`, `fetch_measurement() → (acir, ocv) \| None`, `close()` |
| `HiokiDevice(port, baud_rate)` | Serial implementation of Device protocol |

### hioki.processor

| Symbol | Description |
|--------|-------------|
| `MeasurementProcessor(threshold, voltage_tolerance, resistance_tolerance)` | Cluster detection engine |
| `.find_largest_cluster(values, tolerance) → (size, cluster)` | Sliding window cluster finder |
| `.validate_and_compute(ocv_all, acir_all) → (ocv, acir) \| None` | Returns medians if both clusters meet threshold |

### hioki.excel_io

| Symbol | Description |
|--------|-------------|
| `TemplateData(brick_names, cell_ids_by_brick)` | Dataclass — parsed template metadata |
| `read_template_metadata(template_file, lookup_sheet) → TemplateData` | Read template once upfront; returns brick names and cell IDs per brick |
| `write_results_file(template_file, results_file, session, config, template_type, brick_name, cell_ids) → list[str]` | Write-once at session end; applies outlier styling; returns outlier cell IDs |
| `save_checkpoint(session)` | Atomic JSON checkpoint written after each cell |
| `remove_checkpoint(session)` | Deletes checkpoint on clean session finish |

### hioki.measurement_controller

| Symbol | Description |
|--------|-------------|
| `ControllerState` | Enum: `IDLE`, `RUNNING`, `PAUSED`, `CANCELING`, `FINISHED` |
| `MeasurementController(config, events, input_provider, live_callback=None, device=None)` | Stateful iterator — yields `CellResult` per cell |
| `.pause()` / `.resume()` / `.undo()` / `.cancel()` | Thread-safe control methods |
| `.close()` | Close/reset device |

### mock_device

| Symbol | Description |
|--------|-------------|
| `MockHiokiDevice(n_cells, ..., random_seed=None)` | State machine mock: idle → burst → inter, cycles indefinitely |
| `create_mock_device_for_gui(n_cells=10, random_seed=1) → MockHiokiDevice` | Factory with GUI-tuned defaults |

### ui.app_state

| Symbol | Description |
|--------|-------------|
| `AppState(session_state)` | Typed facade over `st.session_state` — main thread only |
| `.capture_cell(cell_id, ocv, acir)` | Find-or-insert cell result in history |
| `.mark_timeout(cell_id)` | Mark cell as ERROR |
| `.undo_last_cell()` | Clear last non-empty cell in history |
| `.start_measurement()` / `.stop_measurement()` / `.pause_measurement()` / `.resume_measurement()` | State transitions |

### ui.streamlit_worker

| Symbol | Description |
|--------|-------------|
| `StreamlitWorker(config, input_provider, event_queue, device=None)` | Daemon thread wrapper around MeasurementController |
| `.start()` / `.pause()` / `.resume()` / `.undo()` / `.stop()` | Thread-safe control delegation |

## Dependencies

```
streamlit>=1.30.0
pyserial>=3.5
openpyxl>=3.1.0
numpy>=1.24.0
pandas>=1.5.0
PyYAML>=6.0
pytest>=7.0
```

### Stdlib

`time`, `datetime`, `dataclasses`, `typing`, `statistics`, `shutil`, `os`, `json`, `logging`, `threading`, `enum`, `queue`, `random`, `traceback`

### Config Files

| File | Purpose |
|------|---------|
| `logging.yaml` | dictConfig for console logging (`HH:MM:SS.ms LEVEL msg`) |
| `data/E1_template.xlsx` | E1 measurement template — lookup sheet: `E1 Cell IDs` |
| `data/E3_template.xlsx` | E3 measurement template — lookup sheet: `E3 Cell IDs` |
