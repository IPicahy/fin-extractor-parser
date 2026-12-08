from PySide6.QtWidgets import QFrame, QVBoxLayout, QLabel, QTextEdit
from PySide6.QtCore import Qt

def make_hint(text, styles=None):
    lbl = QLabel(text)
    lbl.setWordWrap(True)
    if styles:
        lbl.setStyleSheet(styles.get("hint", ""))
    return lbl

class EditableListFrame(QFrame):
    def __init__(self, title, placeholder="", styles=None, parent=None):
        super().__init__(parent)
        self.layout = QVBoxLayout(self)
        self.layout.setContentsMargins(16, 12, 16, 12)
        
        self.lbl = QLabel(title)
        if styles:
            self.lbl.setStyleSheet(styles.get("frame_title", ""))
        self.layout.addWidget(self.lbl)
        
        self.text_edit = QTextEdit()
        self.text_edit.setPlaceholderText(placeholder)
        self.layout.addWidget(self.text_edit)
        
    def get_items(self):
        text = self.text_edit.toPlainText().strip()
        return [line.strip() for line in text.split('\n') if line.strip()]

    def set_items(self, items):
        self.text_edit.setPlainText('\n'.join(items))
