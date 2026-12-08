import traceback
from PySide6.QtCore import QThread, Signal
from src.parser.core import UniversalParser

class ParserWorker(QThread):
    progress = Signal(dict)
    finished = Signal(list)
    error = Signal(str)

    def __init__(self, url):
        super().__init__()
        self.url = url

    def run(self):
        try:
            parser = UniversalParser()
            def progress_cb(data):
                self.progress.emit(data)
                
            data = parser.run(self.url, progress_callback=progress_cb)
            self.finished.emit(data)
        except Exception as e:
            traceback.print_exc()
            self.error.emit(str(e))
