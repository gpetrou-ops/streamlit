import threading
import queue

from hioki import Config
from hioki.excel_io import read_template_metadata
from ui.streamlit_events import StreamlitEvents


class BricksLoader:

    def __init__(self, config: Config, template_type: str, event_queue: queue.Queue):
        self._config = config
        self._template_type = template_type
        self._events = StreamlitEvents(event_queue)
        self._thread: threading.Thread | None = None

    def start(self):
        self._thread = threading.Thread(target=self._run, daemon=True)
        self._thread.start()

    def _run(self):
        try:
            template_file = self._config.template_files[self._template_type]
            data = read_template_metadata(template_file, f"{self._template_type} Cell IDs")
            self._events.on_bricks_loaded(data)
        except Exception as e:
            self._events.on_bricks_error(str(e))
