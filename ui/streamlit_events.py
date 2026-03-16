import queue
from typing import List, TYPE_CHECKING

if TYPE_CHECKING:
    from hioki.excel_io import TemplateData


class StreamlitEvents:
    
    def __init__(self, event_queue: queue.Queue):
        self.queue = event_queue
    
    def on_device_error(self, msg: str) -> None:
        self.queue.put(('device_error', msg))
    
    def on_brick_selected(self, brick: str, cell_count: int) -> None:
        self.queue.put(('brick_selected', brick, cell_count))
    
    def on_probing(self, cell_id: str) -> None:
        self.queue.put(('probing', cell_id))
    
    def on_captured(self, cell_id: str, ocv: float, acir: float) -> None:
        self.queue.put(('captured', cell_id, ocv, acir))
    
    def on_timeout(self, cell_id: str) -> None:
        self.queue.put(('timeout', cell_id))
    
    def on_complete(self, outliers: List[str]) -> None:
        self.queue.put(('complete', outliers))

    def on_bricks_loaded(self, data: 'TemplateData') -> None:
        self.queue.put(('bricks_loaded', data))

    def on_bricks_error(self, msg: str) -> None:
        self.queue.put(('bricks_error', msg))
