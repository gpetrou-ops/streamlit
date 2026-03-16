import threading
import queue
from typing import TYPE_CHECKING
from hioki import Device, Config
from ui.streamlit_events import StreamlitEvents
import logging
if TYPE_CHECKING:
    from hioki import MeasurementController


import traceback

class StreamlitWorker:
    
    def __init__(self, config: Config, input_provider, event_queue: queue.Queue, device: Device | None = None):
        self._config = config
        self._input_provider = input_provider
        self._event_queue = event_queue
        self._device = device
        self._controller: "MeasurementController | None" = None
        self._thread: threading.Thread | None = None
        self._events = StreamlitEvents(event_queue)
    
    def start(self):
        if self._thread is not None and self._thread.is_alive():
            return
        
        self._thread = threading.Thread(target=self._run, daemon=True)
        self._thread.start()
    
    def pause(self):
        if self._controller:
            try:
                self._controller.pause()
            except Exception:
                pass
    
    def resume(self):
        if self._controller:
            try:
                self._controller.resume()
            except Exception:
                pass
    
    def undo(self):
        if self._controller:
            try:
                self._controller.undo()
            except Exception:
                pass
    
    def stop(self):
        if self._controller:
            try:
                self._controller.cancel()
            except Exception:
                pass
        
        if self._thread and self._thread.is_alive():
            try:
                self._thread.join(timeout=5.0)
            except Exception:
                pass
        
        if self._controller:
            try:
                self._controller.close()
            except Exception as e:
                logging.error(f"Failed to close controller in stop(): {e}")
    
    def is_alive(self) -> bool:
        return self._thread is not None and self._thread.is_alive()
    
    def _run(self):
        try:
            from hioki import MeasurementController
            
            controller = MeasurementController(
                self._config,
                self._events,
                self._input_provider,
                live_callback=self._live_callback,
                device=self._device
            )
            self._controller = controller
            
            try:
                for _ in controller:
                    pass
            finally:
                try:
                    controller.close()
                except Exception as e:
                    logging.error(f"Failed to close controller in worker thread: {e}")
        except Exception as e:
            tb = traceback.format_exc()
            self._event_queue.put(('device_error', str(e)))
            self._event_queue.put(('complete', []))
    
    def _live_callback(self, ocv: float, acir: float):
        try:
            self._event_queue.put(('live_feed', ocv, acir))
        except Exception:
            pass
