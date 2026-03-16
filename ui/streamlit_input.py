from typing import Literal, TYPE_CHECKING

if TYPE_CHECKING:
    from ui.app_state import AppState


def _parse_sn(raw: str) -> str:
    """Extract SN from barcode string, SN follows ':S'; 
    if the pattern is absent the raw value is returned as-is."""
    if ":S" in raw:
        return raw.split(":S", 1)[1]
    return raw


class StreamlitInputProvider:
    
    def __init__(self, state: 'AppState'):
        # Snapshot values to avoid touching Streamlit runtime from background threads
        self._sn = _parse_sn(state.sn.strip()) or "Module_SN"
        self._brick = state.brick
        self._template: Literal['E1', 'E3', 'mock'] = state.template
    
    def get_module_sn(self) -> str:
        return self._sn
    
    def get_brick_selection(self, available: list[str]) -> str:
        return self._brick if self._brick in available else (available[0] if available else "")
    
    def get_template_type(self) -> Literal['E1', 'E3', 'mock']:
        return self._template
