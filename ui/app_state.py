import queue
from typing import Literal, Any
from hioki import Config


# Single source of truth for session state keys and defaults
DEFAULTS: dict[str, Any] = {
    'worker': None,
    'event_queue': None,
    'is_running': False,
    'is_paused': False,
    'is_probing': False,
    'mock_device': None,
    'bricks_loading': False,
    'history_data': [],
    'current_cell': '',
    'status': 'Idle',
    'live_ocv': None,
    'live_acir': None,
    'sn': '',
    'template': 'E3',
    'brick': '',
    'use_mock': False,
    'available_bricks': [],
    'config': None,
}


class AppState:
    """Typed facade over st.session_state.
    
    Thread safety: Main thread only. Worker communicates via event_queue.
    All mutations happen on main thread during Streamlit script execution.
    Worker thread only writes to event_queue, never touches session_state directly.
    """
    
    def __init__(self, session_state):
        self._state = session_state
    
    @classmethod
    def ensure_initialized(cls, session_state) -> 'AppState':
        """Initialize session state with defaults if not present. Returns AppState instance."""
        for key, default in DEFAULTS.items():
            if key not in session_state:
                if key == 'event_queue':
                    session_state[key] = queue.Queue()
                elif key == 'config':
                    session_state[key] = Config()
                elif key == 'history_data':
                    session_state[key] = []
                elif key == 'available_bricks':
                    session_state[key] = []
                else:
                    session_state[key] = default
        return cls(session_state)
    
    # Simple scalar properties
    @property
    def sn(self) -> str:
        return self._state['sn']
    
    @sn.setter
    def sn(self, value: str):
        self._state['sn'] = value
    
    @property
    def template(self) -> Literal['E1', 'E3', 'mock']:
        return self._state['template']
    
    @template.setter
    def template(self, value: Literal['E1', 'E3', 'mock']):
        self._state['template'] = value
    
    @property
    def brick(self) -> str:
        return self._state['brick']
    
    @brick.setter
    def brick(self, value: str):
        self._state['brick'] = value
    
    @property
    def bricks_loading(self) -> bool:
        return self._state['bricks_loading']

    @bricks_loading.setter
    def bricks_loading(self, value: bool):
        self._state['bricks_loading'] = value

    @property
    def use_mock(self) -> bool:
        return self._state['use_mock']

    @use_mock.setter
    def use_mock(self, value: bool):
        self._state['use_mock'] = value

    @property
    def is_probing(self) -> bool:
        return self._state['is_probing']

    @is_probing.setter
    def is_probing(self, value: bool):
        self._state['is_probing'] = value

    @property
    def mock_device(self):
        return self._state['mock_device']

    @mock_device.setter
    def mock_device(self, value):
        self._state['mock_device'] = value
    
    @property
    def status(self) -> str:
        return self._state['status']
    
    @status.setter
    def status(self, value: str):
        self._state['status'] = value
    
    @property
    def current_cell(self) -> str:
        return self._state['current_cell']
    
    @current_cell.setter
    def current_cell(self, value: str):
        self._state['current_cell'] = value
    
    @property
    def live_ocv(self) -> float | None:
        return self._state['live_ocv']
    
    @live_ocv.setter
    def live_ocv(self, value: float | None):
        self._state['live_ocv'] = value
    
    @property
    def live_acir(self) -> float | None:
        return self._state['live_acir']
    
    @live_acir.setter
    def live_acir(self, value: float | None):
        self._state['live_acir'] = value
    
    @property
    def is_running(self) -> bool:
        return self._state['is_running']
    
    @is_running.setter
    def is_running(self, value: bool):
        self._state['is_running'] = value
    
    @property
    def is_paused(self) -> bool:
        return self._state['is_paused']
    
    @is_paused.setter
    def is_paused(self, value: bool):
        self._state['is_paused'] = value
    
    # Complex object properties
    @property
    def worker(self):
        return self._state['worker']
    
    @worker.setter
    def worker(self, value):
        self._state['worker'] = value
    
    @property
    def event_queue(self) -> queue.Queue:
        return self._state['event_queue']
    
    @property
    def config(self):
        return self._state['config']
    
    @property
    def available_bricks(self) -> list[str]:
        return self._state['available_bricks']
    
    @available_bricks.setter
    def available_bricks(self, value: list[str]):
        self._state['available_bricks'] = value
    
    @property
    def history_data(self) -> list[dict[str, str]]:
        return self._state['history_data']
    
    @history_data.setter
    def history_data(self, value: list[dict[str, str]]):
        self._state['history_data'] = value
    
    # Complex operations
    def capture_cell(self, cell_id: str, ocv: float, acir: float):
        """Atomic capture: find-or-insert + format + update."""
        existing = next((i for i, h in enumerate(self.history_data) 
                        if h['Cell'] == cell_id), None)
        data = {
            'Cell': cell_id,
            'OCV': f"{ocv:.4f}",
            'ACIR': f"{acir:.2f}"
        }
        if existing is not None:
            self._state['history_data'][existing] = data
        else:
            self._state['history_data'].append(data)
    
    def mark_timeout(self, cell_id: str):
        """Mark cell as timed out with ERROR sentinel."""
        existing = next((i for i, h in enumerate(self.history_data) 
                        if h['Cell'] == cell_id), None)
        data = {'Cell': cell_id, 'OCV': 'ERROR', 'ACIR': 'ERROR'}
        if existing is not None:
            self._state['history_data'][existing] = data
        else:
            self._state['history_data'].append(data)
    
    def start_probing(self, cell_id: str):
        """Set state for probing a cell."""
        self.current_cell = cell_id
        self.status = f"Probing: {cell_id}"
        self.live_ocv = None
        self.live_acir = None
    
    def update_live_feed(self, ocv: float, acir: float):
        """Update live measurements."""
        self.live_ocv = ocv
        self.live_acir = acir
    
    def complete_measurement(self, outliers: list[str]):
        """Finalize measurement session."""
        self.status = "Complete"
        self.is_running = False
        self.is_paused = False
    
    def set_error(self):
        """Set error state."""
        self.status = "Error"
        self.is_running = False
    
    def start_measurement(self):
        """Initialize measurement state."""
        self.status = "Starting..."
        self.is_running = True
    
    def stop_measurement(self):
        """Stop measurement."""
        self.is_running = False
        self.is_paused = False
        self.is_probing = False
        self.mock_device = None
        self.status = "Stopped"
    
    def pause_measurement(self):
        """Pause measurement."""
        self.is_paused = True
    
    def resume_measurement(self):
        """Resume measurement."""
        self.is_paused = False
    
    def undo_last_cell(self):
        """Clear last non-empty cell in history."""
        if self.history_data:
            for i in range(len(self.history_data) - 1, -1, -1):
                if self.history_data[i]['OCV'] != '':
                    self._state['history_data'][i]['OCV'] = ''
                    self._state['history_data'][i]['ACIR'] = ''
                    break
