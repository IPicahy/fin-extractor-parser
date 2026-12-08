import json
import os
import sys
import time
import threading
import queue
import glob
import pandas as pd
from datetime import datetime
from urllib.parse import urlparse

from PySide6.QtWidgets import (
    QApplication, QMainWindow, QWidget, QVBoxLayout, QHBoxLayout, QGridLayout,
    QLabel, QLineEdit, QPushButton, QTabWidget, QTableView, QTableWidget, QListWidget, QStackedWidget,
    QProgressBar, QTextEdit, QComboBox, QHeaderView, QTableWidgetItem, QAbstractItemView,
    QMessageBox, QFrame, QSplitter, QScroller, QScrollerProperties, QFileDialog, QCheckBox
)
from PySide6.QtCore import Qt, QTimer, QEasingCurve
from PySide6.QtGui import QFont, QColor, QPainter
from PySide6.QtCharts import (
    QChart, QChartView, QLineSeries, QBarSeries, QBarSet, QBarCategoryAxis, 
    QValueAxis, QPieSeries, QPieSlice
)

from src.parser.core import UniversalParser
from src.ui.components import make_hint, EditableListFrame
from src.ui.worker import ParserWorker
from src.ui.models import PandasModel
from src.utils.config import load_config, save_config
from src.utils.mailer import send_results_email

# ════════════════════════════════════════════════════════════════
#  Стили (Dark & Light Theme QSS)
# ════════════════════════════════════════════════════════════════




# ════════════════════════════════════════════════════════════════
#  Стили компонентов для тем
# ════════════════════════════════════════════════════════════════
DARK_STYLES = {
    "card": "background-color: #171D24; border-radius: 12px; border: none;",
    "card_inner": "background: transparent; border: none;",
    "title": "font-size: 24px; font-weight: bold; color: #FFFFFF; background: transparent;",
    "hint": "color: #9EAEB3; font-size: 13px; padding: 10px; background: transparent;",
    "frame_title": "font-weight: bold; font-size: 15px; color: #FFFFFF; border: none; background: transparent;",
    "progress_lbl": "color: #9EAEB3; margin-top: 10px;",
    "preview_lbl": "color: #D4CFC2; font-weight: bold; font-size: 14px; background: transparent;",
    "json_textbox": "font-family: Consolas, monospace; background-color: #101419; color: #D4CFC2; padding: 12px; border-radius: 8px; border: none;",
    "stat_card": "background-color: #171D24; border-radius: 12px; padding: 16px; border: none;",
    "stat_value": "font-size: 28px; font-weight: bold; color: #56653D; background: transparent;",
    "stat_label": "font-size: 13px; color: #9EAEB3; background: transparent;",
    "theme_btn": "background-color: #59665D; border-radius: 6px; padding: 8px 16px; font-size: 14px; color: #FFFFFF; font-weight: bold;",
}

LIGHT_STYLES = {
    "card": "background-color: #E4DFD9; border-radius: 12px; border: none;",
    "card_inner": "background: transparent; border: none;",
    "title": "font-size: 24px; font-weight: bold; color: #111111; background: transparent;",
    "hint": "color: #505F63; font-size: 13px; padding: 10px; background: transparent;",
    "frame_title": "font-weight: bold; font-size: 15px; color: #111111; border: none; background: transparent;",
    "progress_lbl": "color: #7D8D91; margin-top: 10px;",
    "preview_lbl": "color: #3A484C; font-weight: bold; font-size: 14px; background: transparent;",
    "json_textbox": "font-family: Consolas, monospace; background-color: #F2F0EB; color: #3A484C; padding: 12px; border-radius: 8px; border: none;",
    "stat_card": "background-color: #E4DFD9; border-radius: 12px; padding: 16px; border: none;",
    "stat_value": "font-size: 28px; font-weight: bold; color: #7D8D91; background: transparent;",
    "stat_label": "font-size: 13px; color: #505F63; background: transparent;",
    "theme_btn": "background-color: #7D8D91; border-radius: 6px; padding: 8px 16px; font-size: 14px; color: #FFFFFF; font-weight: bold;",
}


def make_hint(text, styles=None):
    lbl = QLabel(text)
    lbl.setWordWrap(True)
    s = styles or DARK_STYLES
    lbl.setStyleSheet(s["hint"])
    return lbl


class EditableListFrame(QFrame):
    def __init__(self, title, hint_text="", styles=None):
        super().__init__()
        self.title_text = title
        s = styles or DARK_STYLES
        layout = QVBoxLayout(self)
        layout.setContentsMargins(24, 24, 24, 24)
        layout.setSpacing(12)
        
        self.lbl = QLabel(title)
        layout.addWidget(self.lbl)
        
        self.textbox = QTextEdit()
        self.textbox.setPlaceholderText(hint_text)
        layout.addWidget(self.textbox)
        
        self.update_theme(s)
        
    def update_theme(self, s):
        self.setStyleSheet(f"QFrame {{ {s['card']} }}")
        border_color = "#2D3844" if "171D24" in s["card"] else "#C4BFAF"
        text_color = "#9EAEB3" if "171D24" in s["card"] else "#505F63"
        
        self.lbl.setStyleSheet(s["frame_title"] + f" font-size: 17px; padding-bottom: 8px; border-bottom: 1px solid {border_color};")
        self.textbox.setStyleSheet(f"""
            QTextEdit {{
                background: transparent;
                border: none;
                color: {text_color};
                font-size: 14px;
            }}
        """)
        
    def get_items(self):
        text = self.textbox.toPlainText().strip()
        if not text:
            return []
        return [line.strip() for line in text.split('\n') if line.strip()]

    def set_items(self, items):
        self.textbox.setPlainText('\n'.join(items))


from PySide6.QtGui import QPainter, QColor, QPen, QBrush
from PySide6.QtCore import Signal

class RangeSlider(QWidget):
    rangeChanged = Signal(float, float)

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setFixedHeight(30)
        self.min_val = 0.0
        self.max_val = 1.0
        self._is_moving_min = False
        self._is_moving_max = False
        self._handle_width = 12
        self.setMouseTracking(True)
        self.setCursor(Qt.PointingHandCursor)

    def paintEvent(self, event):
        painter = QPainter(self)
        painter.setRenderHint(QPainter.Antialiasing)
        
        rect = self.rect()
        h = rect.height()
        w = rect.width()
        
        track_y = h / 2 - 4
        track_h = 8
        
        # Background track
        painter.setPen(Qt.NoPen)
        painter.setBrush(QColor("#242D35"))
        painter.drawRoundedRect(0, track_y, w, track_h, 4, 4)
        
        # Active track
        min_x = int(self.min_val * w)
        max_x = int(self.max_val * w)
        
        painter.setBrush(QColor("#5BC0BE"))
        painter.drawRoundedRect(min_x, track_y, max_x - min_x, track_h, 4, 4)
        
        # Handles
        painter.setBrush(QColor("#56653D"))
        painter.drawRoundedRect(max(0, min_x - self._handle_width//2), int(h/2 - 8), self._handle_width, 16, 3, 3)
        painter.drawRoundedRect(min(w - self._handle_width, max_x - self._handle_width//2), int(h/2 - 8), self._handle_width, 16, 3, 3)

    def _get_val_at_x(self, x):
        return max(0.0, min(1.0, x / self.width()))

    def mousePressEvent(self, event):
        x = event.pos().x()
        w = self.width()
        min_x = self.min_val * w
        max_x = self.max_val * w
        
        if abs(x - min_x) <= abs(x - max_x) and abs(x - min_x) < 20:
            self._is_moving_min = True
        elif abs(x - max_x) < 20:
            self._is_moving_max = True
        else:
            val = self._get_val_at_x(x)
            if abs(val - self.min_val) < abs(val - self.max_val):
                self.min_val = min(val, self.max_val - 0.01)
                self._is_moving_min = True
            else:
                self.max_val = max(val, self.min_val + 0.01)
                self._is_moving_max = True
            self.update()
            
    def mouseMoveEvent(self, event):
        if self._is_moving_min:
            val = self._get_val_at_x(event.pos().x())
            self.min_val = min(val, self.max_val - 0.01)
            self.update()
            self.rangeChanged.emit(self.min_val, self.max_val)
        elif self._is_moving_max:
            val = self._get_val_at_x(event.pos().x())
            self.max_val = max(val, self.min_val + 0.01)
            self.update()
            self.rangeChanged.emit(self.min_val, self.max_val)

    def mouseReleaseEvent(self, event):
        self._is_moving_min = False
        self._is_moving_max = False
        self.rangeChanged.emit(self.min_val, self.max_val)

    def set_range(self, min_val, max_val):
        self.min_val = max(0.0, min(1.0, min_val))
        self.max_val = max(0.0, min(1.0, max_val))
        self.update()


class ParserGUI(QMainWindow):
    CONFIG_PATH = os.path.join("config", "parser_config.json")
    EMAIL_CONFIG_PATH = os.path.join("config", "email_config.json")

    def __init__(self):
        super().__init__()
        self.setWindowTitle("FinExtractor")
        
        # Apply Windows 11 immersive dark mode for title bar
        if sys.platform == "win32":
            try:
                import ctypes
                hwnd = self.winId().__int__()
                # 20 is DWMWA_USE_IMMERSIVE_DARK_MODE
                ctypes.windll.dwmapi.DwmSetWindowAttribute(
                    hwnd, 20, ctypes.byref(ctypes.c_int(1)), 4)
            except Exception:
                pass
                
        self.resize(1100, 750)
        self.setMinimumSize(900, 600)

        self.site_config = {}
        self.parsed_data = []
        self.loaded_excel_sheets = None
        self.analytics_data = pd.DataFrame()
        self.is_parsing = False
        
        self.fake_progress = 0.0
        self.real_progress = 0.0
        self.start_time = 0.0
        self.smoothed_remaining = None
        
        # Прогресс: Найдено / Проанализировано
        self.found_total = 0
        self.analyzed_current = 0
        self.current_period_label = ""

        self.progress_queue = queue.Queue()
        
        # Тема
        self.current_theme = "dark"

        self._load_config()
        
        with open('static/qss/dark_theme.qss', 'r', encoding='utf-8') as f:
            self.dark_qss = f.read()
        with open('static/qss/light_theme.qss', 'r', encoding='utf-8') as f:
            self.light_qss = f.read()
        
        # Определяем стили для текущей темы
        self.styles = DARK_STYLES if self.current_theme == "dark" else LIGHT_STYLES
        
        self._build_ui()
        self._populate_ui()
        self._apply_theme()
        
        # Таймер для поллинга прогресса
        self.poll_timer = QTimer(self)
        self.poll_timer.timeout.connect(self._poll_progress)
        self.poll_timer.start(100)
        

    # ── Config I/O ─────────────────────────────────────────────
    def _load_config(self):
        try:
            cfg = load_config(self.CONFIG_PATH)
            sites = cfg.get("sites", [])
            self.site_config = sites[0] if sites else {}
            self.current_theme = cfg.get("theme", "dark")
        except Exception:
            self.site_config = {}
            
        email_path = self.EMAIL_CONFIG_PATH if os.path.exists(self.EMAIL_CONFIG_PATH) else "email_config.json"
        try:
            with open(email_path, 'r', encoding='utf-8') as f:
                self.email_config = json.load(f)
        except Exception:
            self.email_config = {"enabled": False, "recipients": []}

    def _save_config(self):
        self._collect_ui()
        cfg = {"sites": [self.site_config], "theme": self.current_theme}
        save_config(cfg, self.CONFIG_PATH)
        try:
            os.makedirs(os.path.dirname(self.EMAIL_CONFIG_PATH), exist_ok=True)
            with open(self.EMAIL_CONFIG_PATH, 'w', encoding='utf-8') as f:
                json.dump(self.email_config, f, indent=4, ensure_ascii=False)
        except Exception as e:
            print(f"Error saving email config: {e}")

    def _collect_ui(self):
        sc = self.site_config

        url = self.url_var.toPlainText().strip()
        sc["url"] = url
        # If it's multiple URLs, just take the first one for domain extraction
        first_url = url.split('\n')[0].strip() if url else ""
        sc["domain"] = urlparse(first_url).netloc.replace("www.", "") if first_url else ""
        if "pagination" not in sc:
            sc["pagination"] = {"param": "page"}

        if "list_page" not in sc:
            sc["list_page"] = {}
        sc["list_page"]["exclude_words"] = self.exclude_list.get_items()

        if "excel_output" not in sc:
            sc["excel_output"] = {}
        
        sc["excel_output"]["base_columns"] = self.base_cols_list.get_items()
        sc["excel_output"]["sheets"] = self.sheets_list.get_items()

        formulas = []
        for row in range(self.formula_sheet.rowCount()):
            sheet_item = self.formula_sheet.item(row, 0)
            cell_item = self.formula_sheet.item(row, 1)
            val_item = self.formula_sheet.item(row, 2)
            
            if not sheet_item or not cell_item or not val_item:
                continue
                
            s = sheet_item.text().strip()
            c = cell_item.text().strip()
            v = val_item.text().strip()
            
            if not s or not c:
                continue
                
            entry = {"sheet": s, "cell": c}
            if v.startswith("="):
                entry["formula"] = v
            else:
                entry["value"] = v
            formulas.append(entry)
            
        sc["excel_output"]["formulas"] = formulas
        
        self.email_config["enabled"] = self.email_enabled_chk.isChecked()
        recipients_text = self.email_recipients_txt.toPlainText().strip()
        self.email_config["recipients"] = [r.strip() for r in recipients_text.split('\n') if r.strip()]

    # ══════════════════════════════════════════════════════════
    #  THEME
    # ══════════════════════════════════════════════════════════
    def _apply_theme(self):
        app = QApplication.instance()
        if self.current_theme == "dark":
            app.setStyleSheet(self.dark_qss)
            self.styles = DARK_STYLES
        else:
            app.setStyleSheet(self.light_qss)
            self.styles = LIGHT_STYLES
        
        self._apply_component_styles()
    
    def _apply_component_styles(self):
        s = self.styles
        
        # Header styling is handled by CustomTitleBar
        # Main tab cards
        self.url_frame.setStyleSheet(f"QFrame {{ {s['card']} }}")
        if hasattr(self, 'url_var'):
            self.url_var.setStyleSheet(s["json_textbox"])
        
        # Labels inside cards
        for lbl in self._inner_labels:
            lbl.setStyleSheet(s["card_inner"])
        
        # Progress
        self.progress_lbl.setStyleSheet(s["progress_lbl"])
        
        # Stat cards
        for card_frame, val_lbl, name_lbl in self._stat_cards:
            card_frame.setStyleSheet(f"QFrame {{ {s['stat_card']} }}")
            val_lbl.setStyleSheet(s["stat_value"])
            name_lbl.setStyleSheet(s["stat_label"])
        
        # Preview
        self.preview_hdr.setStyleSheet(f"QFrame {{ {s['card']} }}")
        self.preview_lbl.setStyleSheet(s["preview_lbl"])
        for lbl in self._preview_inner_labels:
            lbl.setStyleSheet(s["card_inner"])
        
        # Analytics
        if hasattr(self, 'analytics_ctrl_frame'):
            self.analytics_ctrl_frame.setStyleSheet(f"QFrame {{ {s['card']} }}")
        
        # Exclude / Excel tabs
        if hasattr(self, 'exclude_list'): self.exclude_list.update_theme(s)
        if hasattr(self, 'base_cols_list'): self.base_cols_list.update_theme(s)
        if hasattr(self, 'sheets_list'): self.sheets_list.update_theme(s)
        
        # JSON
        self.json_textbox.setStyleSheet(s["json_textbox"])
        
        # Hints
        for hint in self._hints:
            hint.setStyleSheet(s["hint"])
    
    def _toggle_theme(self):
        self.current_theme = "light" if self.current_theme == "dark" else "dark"
        self._apply_theme()
        # Save preference
        self._save_config()


    # ══════════════════════════════════════════════════════════
    #  UI CONSTRUCTION
    # ══════════════════════════════════════════════════════════
    def _build_ui(self):
        self._inner_labels = []
        self._preview_inner_labels = []
        self._hints = []
        self._stat_cards = []
        
        central = QWidget()
        self.setCentralWidget(central)
        main_layout = QVBoxLayout(central)
        main_layout.setContentsMargins(0, 0, 0, 0)
        main_layout.setSpacing(0)

        # Header (Top Bar with Save Button)
        self.header_frame = QFrame()
        self.header_frame.setStyleSheet("background-color: #111111; padding: 4px;")
        hdr_layout = QHBoxLayout(self.header_frame)
        hdr_layout.setContentsMargins(16, 5, 16, 5)
        
        hdr_layout.addStretch()
        
        self.btn_save = QPushButton("Сохранить")
        self.btn_save.setStyleSheet("QPushButton { background-color: #16a34a; color: white; padding: 4px 12px; border-radius: 4px; border: none; font-size: 13px; font-weight: bold; }"
                                    "QPushButton:hover { background-color: #15803d; }")
        self.btn_save.setCursor(Qt.PointingHandCursor)
        self.btn_save.clicked.connect(self._on_save)
        hdr_layout.addWidget(self.btn_save)
        
        main_layout.addWidget(self.header_frame)

        # Content Widget
        self.content_widget = QWidget()
        content_layout = QVBoxLayout(self.content_widget)
        content_layout.setContentsMargins(0, 0, 0, 0)
        content_layout.setSpacing(0)
        
        # Sidebar + StackedWidget for horizontal left tabs
        tab_layout = QHBoxLayout()
        tab_layout.setSpacing(0)
        tab_layout.setContentsMargins(0, 0, 0, 0)
        self.sidebar = QListWidget()
        self.sidebar.setFixedWidth(200)
        self.sidebar.setCursor(Qt.PointingHandCursor)
        self.sidebar.currentRowChanged.connect(self._on_sidebar_changed)
        
        self.stacked = QStackedWidget()
        
        tab_layout.addWidget(self.sidebar)
        tab_layout.addWidget(self.stacked)
        content_layout.addLayout(tab_layout)
        
        main_layout.addWidget(self.content_widget)

        self._build_main_tab()
        self._build_export_settings_tab()
        self._build_formulas_tab()
        self._build_preview_tab()
        self._build_analytics_tab()
        self._build_advanced_tab()
        self._build_settings_tab()
        
        self.sidebar.setCurrentRow(0)

    # TAB 1: ЗАПУСК
    def _build_main_tab(self):
        tab = QWidget()
        layout = QVBoxLayout(tab)
        layout.setSpacing(16)

        # URL Frame
        self.url_frame = QFrame()
        l1 = QVBoxLayout(self.url_frame)
        l1.setContentsMargins(16, 12, 16, 12)
        lbl_url = QLabel("<b>URL источника данных (каждый с новой строки):</b>")
        self._inner_labels.append(lbl_url)
        l1.addWidget(lbl_url)
        self.url_var = QTextEdit()
        self.url_var.setPlaceholderText("https://...\nhttps://...")
        self.url_var.setMinimumHeight(100)
        l1.addWidget(self.url_var)
        layout.addWidget(self.url_frame)

        # Pages Frame


        # Stats area (Найдено / Проанализировано)
        stats_layout = QHBoxLayout()
        stats_layout.setSpacing(12)
        
        self.stat_found_val, self.stat_found_lbl, stat_found_frame = self._make_stat_card("—", "Найдено вкладов")
        self.stat_analyzed_val, self.stat_analyzed_lbl, stat_analyzed_frame = self._make_stat_card("—", "Проанализировано")
        self.stat_result_val, self.stat_result_lbl, stat_result_frame = self._make_stat_card("—", "В результате")
        
        stats_layout.addWidget(stat_found_frame)
        stats_layout.addWidget(stat_analyzed_frame)
        stats_layout.addWidget(stat_result_frame)
        layout.addLayout(stats_layout)

        # Run area
        run_f = QFrame()
        run_layout = QVBoxLayout(run_f)
        run_layout.setAlignment(Qt.AlignCenter)
        
        self.btn_run = QPushButton("Запустить сбор данных")
        self.btn_run.setFixedSize(320, 50)
        font = QFont()
        font.setPointSize(12)
        font.setBold(True)
        self.btn_run.setFont(font)
        self.btn_run.setCursor(Qt.PointingHandCursor)
        self.btn_run.clicked.connect(self._on_run)
        run_layout.addWidget(self.btn_run, alignment=Qt.AlignCenter)

        self.progress_lbl = QLabel("Ожидание запуска...")
        run_layout.addWidget(self.progress_lbl, alignment=Qt.AlignCenter)

        self.progress_bar = QProgressBar()
        self.progress_bar.setFixedWidth(500)
        self.progress_bar.setValue(0)
        run_layout.addWidget(self.progress_bar, alignment=Qt.AlignCenter)

        layout.addWidget(run_f)
        layout.addStretch()

        self.sidebar.addItem("  Запуск  ")
        self.stacked.addWidget(tab)

    def _make_stat_card(self, value_text, label_text):
        frame = QFrame()
        v_layout = QVBoxLayout(frame)
        v_layout.setContentsMargins(16, 12, 16, 12)
        v_layout.setSpacing(4)
        
        val_lbl = QLabel(value_text)
        val_lbl.setAlignment(Qt.AlignCenter)
        v_layout.addWidget(val_lbl)
        
        name_lbl = QLabel(label_text)
        name_lbl.setAlignment(Qt.AlignCenter)
        v_layout.addWidget(name_lbl)
        
        self._stat_cards.append((frame, val_lbl, name_lbl))
        return val_lbl, name_lbl, frame

    # TAB 2: НАСТРОЙКИ ВЫГРУЗКИ (Excel & Исключения)
    def _build_export_settings_tab(self):
        tab = QWidget()
        layout = QVBoxLayout(tab)
        layout.setContentsMargins(30, 30, 30, 30)
        layout.setSpacing(20)
        
        title_lbl = QLabel("Настройки выгрузки и Фильтры")
        title_lbl.setStyleSheet(self.styles["title"])
        layout.addWidget(title_lbl)
        
        hint = make_hint("Настройте структуру финального файла Excel и список слов-исключений. Каждое значение указывайте с новой строки.", self.styles)
        self._hints.append(hint)
        layout.addWidget(hint)
        
        cols_layout = QHBoxLayout()
        cols_layout.setSpacing(24)
        
        self.base_cols_list = EditableListFrame("📊 Базовые колонки", "Например:\nБанк\nВклад\nТеги\nСтавка, % годовых\nСрок", self.styles)
        self.sheets_list = EditableListFrame("📑 Листы (вкладки)", "Например:\n3 месяца\n6 месяцев\n12 месяцев\n24 месяца", self.styles)
        self.exclude_list = EditableListFrame("🚫 Исключения", "Например:\nфинуслуги\nнакопительный счет\nсоциальный", self.styles)
        
        cols_layout.addWidget(self.base_cols_list)
        cols_layout.addWidget(self.sheets_list)
        cols_layout.addWidget(self.exclude_list)
        
        layout.addLayout(cols_layout)
        layout.addStretch()

        self.sidebar.addItem("Выгрузка и Фильтры")
        self.stacked.addWidget(tab)

    # TAB 4: ФОРМУЛЫ
    def _build_formulas_tab(self):
        tab = QWidget()
        layout = QVBoxLayout(tab)
        
        hint = make_hint("Настройка статических значений или формул Excel для конкретных ячеек.", self.styles)
        self._hints.append(hint)
        layout.addWidget(hint)
        
        btn_layout = QHBoxLayout()
        btn_add = QPushButton("Добавить строку")
        btn_add.setStyleSheet("background-color: #16a34a;")
        btn_add.setCursor(Qt.PointingHandCursor)
        btn_add.clicked.connect(self._add_formula)
        
        btn_del = QPushButton("Удалить")
        btn_del.setStyleSheet("background-color: #dc2626;")
        btn_del.setCursor(Qt.PointingHandCursor)
        btn_del.clicked.connect(self._del_formula)
        
        btn_layout.addWidget(btn_add)
        btn_layout.addWidget(btn_del)
        btn_layout.addStretch()
        layout.addLayout(btn_layout)

        self.formula_sheet = QTableWidget(0, 3)
        self.formula_sheet.setHorizontalHeaderLabels(["Лист Excel", "Ячейка", "Текст или =Формула"])
        self.formula_sheet.horizontalHeader().setSectionResizeMode(QHeaderView.Stretch)
        layout.addWidget(self.formula_sheet)

        self.sidebar.addItem("Формулы")
        self.stacked.addWidget(tab)

    def _add_formula(self):
        row = self.formula_sheet.rowCount()
        self.formula_sheet.insertRow(row)

    def _del_formula(self):
        for item in self.formula_sheet.selectedItems():
            self.formula_sheet.removeRow(item.row())

    # TAB 5: ПРЕДПРОСМОТР
    def _build_preview_tab(self):
        tab = QWidget()
        layout = QVBoxLayout(tab)
        
        self.preview_hdr = QFrame()
        hdr_layout = QHBoxLayout(self.preview_hdr)
        hdr_layout.setContentsMargins(16, 10, 16, 10)
        
        lbl_p = QLabel("<b>Показывать данные:</b>")
        self._preview_inner_labels.append(lbl_p)
        hdr_layout.addWidget(lbl_p)
        
        self.sheet_selector = QComboBox()
        self.sheet_selector.addItem("Все данные")
        self.sheet_selector.currentTextChanged.connect(self._on_sheet_selected)
        self.sheet_selector.setMinimumWidth(200)
        self.sheet_selector.setCursor(Qt.PointingHandCursor)
        hdr_layout.addWidget(self.sheet_selector)
        
        self.btn_open_excel = QPushButton("Открыть старый Excel")
        self.btn_open_excel.setCursor(Qt.PointingHandCursor)
        self.btn_open_excel.clicked.connect(self._on_open_excel_clicked)
        hdr_layout.addWidget(self.btn_open_excel)
        
        hdr_layout.addStretch()
        
        self.preview_lbl = QLabel("Запустите сбор данных")
        hdr_layout.addWidget(self.preview_lbl)
        
        layout.addWidget(self.preview_hdr)

        self.preview_sheet = QTableView()
        self.preview_sheet.setEditTriggers(QAbstractItemView.NoEditTriggers)
        self.preview_sheet.setAlternatingRowColors(True)
        self.preview_sheet.setHorizontalScrollMode(QAbstractItemView.ScrollPerPixel)
        self.preview_sheet.setVerticalScrollMode(QAbstractItemView.ScrollPerPixel)
        
        QScroller.grabGesture(self.preview_sheet.viewport(), QScroller.LeftMouseButtonGesture)
        scroller = QScroller.scroller(self.preview_sheet.viewport())
        props = scroller.scrollerProperties()
        props.setScrollMetric(QScrollerProperties.DecelerationFactor, 3.0)
        props.setScrollMetric(QScrollerProperties.MaximumVelocity, 0.4)
        props.setScrollMetric(QScrollerProperties.OvershootDragResistanceFactor, 0.5)
        scroller.setScrollerProperties(props)
        
        self.preview_sheet.horizontalHeader().sectionResized.connect(self._on_section_resized)
        
        layout.addWidget(self.preview_sheet)

        self.sidebar.addItem("Предпросмотр")
        self.stacked.addWidget(tab)

    # TAB 6: АНАЛИТИКА
    def _build_analytics_tab(self):
        tab = QWidget()
        layout = QVBoxLayout(tab)
        
        ctrl_frame = QFrame()
        ctrl_layout = QHBoxLayout(ctrl_frame)
        ctrl_layout.setContentsMargins(16, 10, 16, 10)
        
        self.analytics_bank_cb = QComboBox()
        self.analytics_bank_cb.addItem("Все банки")
        self.analytics_bank_cb.setMinimumWidth(200)
        self.analytics_bank_cb.setCursor(Qt.PointingHandCursor)
        self.analytics_bank_cb.currentIndexChanged.connect(self._render_charts)
        lbl_bk = QLabel("  <b>Фильтр по банку:</b>")
        self._inner_labels.append(lbl_bk)
        ctrl_layout.addWidget(lbl_bk)
        ctrl_layout.addWidget(self.analytics_bank_cb)
        
        # Zoom controls
        lbl_zoom = QLabel("  <b>Zoom:</b>")
        self._inner_labels.append(lbl_zoom)
        ctrl_layout.addWidget(lbl_zoom)
        
        from PySide6.QtWidgets import QButtonGroup
        self.zoom_group = QButtonGroup(self)
        self.zoom_buttons = {}
        zoom_options = [("12ч", 0.5), ("24ч", 1), ("48ч", 2), ("1н", 7), ("1м", 30), ("3м", 90), ("6м", 180), ("1г", 365), ("Все", None)]
        
        for text, days in zoom_options:
            btn = QPushButton(text)
            btn.setCheckable(True)
            btn.setCursor(Qt.PointingHandCursor)
            btn.setMinimumWidth(36)
            btn.setFixedHeight(26)
            btn.setStyleSheet("""
                QPushButton {
                    background-color: transparent;
                    color: #9EAEB3;
                    border: 1px solid #4B5A6A;
                    border-radius: 4px;
                    font-weight: bold;
                    padding: 0 4px;
                }
                QPushButton:checked {
                    background-color: #384552;
                    color: #5BC0BE;
                    border: 1px solid #5BC0BE;
                }
                QPushButton:hover:!checked {
                    background-color: #2D3844;
                }
            """)
            self.zoom_group.addButton(btn)
            ctrl_layout.addWidget(btn)
            self.zoom_buttons[btn] = days
            
            if days is None:
                btn.setChecked(True)
                
        self.zoom_group.buttonClicked.connect(self._on_zoom_clicked)
        
        ctrl_layout.addStretch()
        
        btn_refresh = QPushButton("Обновить данные")
        btn_refresh.setCursor(Qt.PointingHandCursor)
        btn_refresh.clicked.connect(self._update_analytics)
        ctrl_layout.addWidget(btn_refresh)
        
        layout.addWidget(ctrl_frame)
        
        main_h_layout = QHBoxLayout()
        
        # 1. Master List
        self.master_bank_list = QListWidget()
        self.master_bank_list.setFixedWidth(280)
        self.master_bank_list.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.master_bank_list.setSelectionMode(QAbstractItemView.NoSelection)
        self.master_bank_list.setStyleSheet(f"QListWidget {{ {self.styles['card']} background-color: transparent; border: none; padding: 5px; font-size: 13px; outline: none; }}")
        self.master_bank_list.setMouseTracking(True)
        self.master_bank_list.itemEntered.connect(self._on_master_list_hover)
        self.master_bank_list.itemClicked.connect(self._on_master_list_clicked)
        self.pinned_bank = None
        
        def on_leave(e):
            if getattr(self, "pinned_bank", None):
                self._set_global_highlight(self.pinned_bank, True)
            else:
                self._on_master_list_hover(None)
            from PySide6.QtWidgets import QListWidget
            QListWidget.leaveEvent(self.master_bank_list, e)
        self.master_bank_list.leaveEvent = on_leave
        
        # 2. Summary Panel
        self.bank_summary_panel = QFrame()
        self.bank_summary_panel.setFixedWidth(250)
        self.bank_summary_panel.setStyleSheet(f"QFrame {{ {self.styles['card']} }}")
        summary_layout = QVBoxLayout(self.bank_summary_panel)
        self.lbl_summary_title = QLabel("Наведите на банк")
        self.lbl_summary_title.setStyleSheet("font-weight: bold; font-size: 16px;")
        self.lbl_summary_title.setWordWrap(True)
        self.lbl_summary_details = QLabel("")
        self.lbl_summary_details.setAlignment(Qt.AlignTop)
        self.lbl_summary_details.setWordWrap(True)
        
        btn_layout = QHBoxLayout()
        self.btn_summary_filter = QPushButton("Фильтр по банку")
        self.btn_summary_filter.setCursor(Qt.PointingHandCursor)
        self.btn_summary_filter.setStyleSheet("background-color: #56653D; color: white; padding: 8px; border-radius: 4px; font-weight: bold;")
        self.btn_summary_filter.hide()
        
        def _filter_by_current():
            if getattr(self, "_current_summary_bank", None):
                self.analytics_bank_cb.setCurrentText(self._current_summary_bank)
        self.btn_summary_filter.clicked.connect(_filter_by_current)
        
        self.btn_summary_reset = QPushButton("Сбросить")
        self.btn_summary_reset.setCursor(Qt.PointingHandCursor)
        self.btn_summary_reset.setStyleSheet("background-color: #A34A4A; color: white; padding: 8px; border-radius: 4px; font-weight: bold;")
        self.btn_summary_reset.hide()
        self.btn_summary_reset.clicked.connect(self._unpin_bank)
        
        btn_layout.addWidget(self.btn_summary_filter)
        btn_layout.addWidget(self.btn_summary_reset)
        
        summary_layout.addWidget(self.lbl_summary_title)
        summary_layout.addWidget(self.lbl_summary_details)
        summary_layout.addLayout(btn_layout)
        summary_layout.addStretch()
        
        # 3. Charts Grid
        grid = QGridLayout()
        self.analytics_panels = []
        for i in range(4):
            cv = QChartView()
            cv.setRenderHint(QPainter.Antialiasing)
            cv.setStyleSheet("background: transparent; border: none;")
            self.analytics_panels.append({"view": cv})
            grid.addWidget(cv, i // 2, i % 2)
            
        charts_container = QWidget()
        charts_container.setLayout(grid)
        
        self.range_slider = RangeSlider()
        self.range_slider.rangeChanged.connect(self._on_range_slider_changed)
        
        charts_main_layout = QVBoxLayout()
        charts_main_layout.addWidget(charts_container, stretch=1)
        charts_main_layout.addWidget(self.range_slider)
        
        main_h_layout.addWidget(self.master_bank_list)
        main_h_layout.addWidget(self.bank_summary_panel)
        main_h_layout.addLayout(charts_main_layout, stretch=1)
        
        layout.addLayout(main_h_layout)
        
        self.sidebar.addItem("Аналитика")
        self.stacked.addWidget(tab)
        
        self.analytics_ctrl_frame = ctrl_frame
        
        # Auto-update analytics after UI is loaded
        QTimer.singleShot(200, self._update_analytics)

    def _update_analytics(self):
        files = sorted(glob.glob("result/*.xlsx"))
        if not files:
            QMessageBox.information(self, "Пусто", "Нет сохраненных Excel файлов для анализа.")
            return
            
        all_data = []
        banks = set()
        for f in files:
            try:
                basename = os.path.basename(f)
                parts = basename.replace("parsed_deposits_", "").replace(".xlsx", "").split("_")
                if len(parts) >= 2:
                    date_str = parts[0] + " " + parts[1].replace("-", ":")
                    df = pd.read_excel(f)
                    if "Банк" in df.columns and "Ставка, % годовых" in df.columns:
                        df["Date"] = date_str
                        df["DateObj"] = pd.to_datetime(df["Date"], format="%Y-%m-%d %H:%M:%S", errors='coerce')
                        df["Date"] = df["DateObj"].dt.strftime("%d.%m %H:%M").fillna(df["Date"])
                        
                        def clean_rate(val):
                            if pd.isna(val): return 0.0
                            s = str(val).replace("%", "").replace(",", ".").strip()
                            try:
                                return float(s)
                            except:
                                return 0.0
                                
                        df["Rate"] = df["Ставка, % годовых"].apply(clean_rate)
                        all_data.append(df)
                        banks.update(df["Банк"].dropna().unique().tolist())
            except Exception as e:
                print(f"Error reading {f}: {e}")
                
        if not all_data:
            return
            
        self.analytics_data = pd.concat(all_data, ignore_index=True)
            
        self.analytics_bank_cb.blockSignals(True)
        self.analytics_bank_cb.clear()
        self.analytics_bank_cb.addItem("Все банки")
        
        sorted_banks = sorted(list(banks))
        self.analytics_bank_cb.addItems(sorted_banks)
        self.analytics_bank_cb.blockSignals(False)
        
        # Generate persistent colors for all found banks
        self.bank_colors = {}
        total = len(sorted_banks)
        
        self.master_bank_list.clear()
        from PySide6.QtGui import QIcon, QPixmap
        from PySide6.QtWidgets import QListWidgetItem
        
        for i, b in enumerate(sorted_banks):
            # Use HSV to distribute colors evenly. Saturation=180, Value=240 for a nice look
            color = QColor.fromHsv((i * 360 // max(1, total)) % 360, 180, 240)
            self.bank_colors[b] = color
            
            pixmap = QPixmap(12, 12)
            pixmap.fill(color)
            item = QListWidgetItem(QIcon(pixmap), b)
            self.master_bank_list.addItem(item)
            
        self._render_charts()

    def _create_base_chart(self, title):
        chart = QChart()
        
        if self.current_theme == "dark":
            chart.setTheme(QChart.ChartThemeDark)
            chart.setBackgroundBrush(QColor("#171D24"))
        else:
            chart.setTheme(QChart.ChartThemeLight)
            chart.setBackgroundBrush(QColor("#E4DFD9"))
            
        chart.setAnimationOptions(QChart.NoAnimation)
        chart.legend().setVisible(False)
        chart.setTitle(title)
        return chart

    def _on_zoom_clicked(self, btn):
        df = getattr(self, "analytics_data", None)
        if df is None or df.empty: return
        
        days = self.zoom_buttons.get(btn)
        if days is None:
            self.range_slider.set_range(0.0, 1.0)
            self.range_slider.rangeChanged.emit(0.0, 1.0)
            return
            
        min_date = df["DateObj"].min()
        max_date = df["DateObj"].max()
        if pd.isna(min_date) or pd.isna(max_date): return
        
        from datetime import timedelta
        threshold = max_date - timedelta(days=days)
        if threshold < min_date: threshold = min_date
        
        from PySide6.QtCore import QDateTime
        
        def dt_to_ms(dt):
            return QDateTime(dt.year, dt.month, dt.day, dt.hour, dt.minute, dt.second).toMSecsSinceEpoch()
            
        total_ms = (max_date - min_date).total_seconds() * 1000
        if total_ms > 0:
            start_ms = dt_to_ms(threshold)
            min_val = (start_ms - dt_to_ms(min_date)) / total_ms
            self.range_slider.set_range(min_val, 1.0)
            self.range_slider.rangeChanged.emit(min_val, 1.0)
            
    def _on_range_slider_changed(self, min_val, max_val):
        df = getattr(self, "analytics_data", None)
        if df is None or df.empty: return
        
        min_date = df["DateObj"].min()
        max_date = df["DateObj"].max()
        if pd.isna(min_date) or pd.isna(max_date): return
        
        from PySide6.QtCore import QDateTime
        
        def dt_to_ms(dt):
            return QDateTime(dt.year, dt.month, dt.day, dt.hour, dt.minute, dt.second).toMSecsSinceEpoch()
            
        total_ms = (max_date - min_date).total_seconds() * 1000
        if total_ms <= 0:
            total_ms = 86400000 # 1 day in ms
            start_ms = dt_to_ms(min_date) - total_ms / 2
            end_ms = dt_to_ms(min_date) + total_ms / 2
        else:
            start_ms = dt_to_ms(min_date) + total_ms * min_val
            end_ms = dt_to_ms(min_date) + total_ms * max_val
            
        if start_ms >= end_ms:
            start_ms = end_ms - 1000
        
        from PySide6.QtCore import QDateTime
        start_dt = QDateTime.fromMSecsSinceEpoch(int(start_ms))
        end_dt = QDateTime.fromMSecsSinceEpoch(int(end_ms))
        
        for panel in getattr(self, "analytics_panels", []):
            chart = panel["view"].chart()
            if not chart: continue
            axes = chart.axes(Qt.Horizontal)
            if axes:
                axes[0].setRange(start_dt, end_dt)

    def _render_charts(self):
        if self.analytics_data is None or self.analytics_data.empty:
            return
            
        bank_filter = self.analytics_bank_cb.currentText()
        df = self.analytics_data.copy()
        
        # 1. Chart: Average Rate
        chart1 = self._create_base_chart("Средняя ставка")
        self._populate_time_chart(chart1, df, bank_filter, metric="avg_rate")
        self.analytics_panels[0]["view"].setChart(chart1)
        
        # 2. Chart: Max Rate
        chart2 = self._create_base_chart("Максимальная ставка")
        self._populate_time_chart(chart2, df, bank_filter, metric="max_rate")
        self.analytics_panels[1]["view"].setChart(chart2)
        
        # 3. Chart: Offer Count
        chart3 = self._create_base_chart("Количество предложений")
        self._populate_time_chart(chart3, df, bank_filter, metric="count")
        self.analytics_panels[2]["view"].setChart(chart3)
        
        # 4. Chart: Market Share (Pie)
        chart4 = self._create_base_chart("Доля рынка (по банкам)")
        self._populate_pie_chart(chart4, df)
        self.analytics_panels[3]["view"].setChart(chart4)
        
        for chart in [chart1, chart2, chart3, chart4]:
            for marker in chart.legend().markers():
                marker.hovered.connect(lambda state, m=marker: self._on_legend_hovered(state, m))
                
        # Apply current slider range
        self._on_range_slider_changed(self.range_slider.min_val, self.range_slider.max_val)

    def _populate_time_chart(self, chart, df, bank_filter, metric):
        df = df.dropna(subset=["DateObj"])
        if df.empty:
            return
            
        from PySide6.QtCharts import QDateTimeAxis, QValueAxis, QLineSeries
        
        axisX = QDateTimeAxis()
        axisX.setFormat("dd.MM HH:mm")
        chart.addAxis(axisX, Qt.AlignBottom)
        
        axisY = QValueAxis()
        chart.addAxis(axisY, Qt.AlignLeft)
        
        if bank_filter != "Все банки":
            df = df[df["Банк"] == bank_filter]
            chart.setTitle(chart.title() + f" ({bank_filter})")
            banks = [bank_filter]
        else:
            banks = sorted([str(b) for b in df["Банк"].dropna().unique()])
            
        max_y = 0
        
        for b in banks:
            b_df = df[df["Банк"] == b]
            if b_df.empty: continue
            
            series = QLineSeries()
            series.setName(b)
            color = getattr(self, "bank_colors", {}).get(b, QColor("green"))
            series.setColor(color)
            
            pen = series.pen()
            pen.setWidth(3)
            series.setPen(pen)
            
            grouped = b_df.groupby("DateObj")
            for dt, group in grouped:
                from PySide6.QtCore import QDateTime
                qdt = QDateTime(dt.year, dt.month, dt.day, dt.hour, dt.minute, dt.second)
                timestamp_ms = qdt.toMSecsSinceEpoch()
                
                if metric == "avg_rate": val = group["Rate"].mean()
                elif metric == "max_rate": val = group["Rate"].max()
                elif metric == "count": val = len(group)
                else: val = 0
                
                if pd.isna(val): val = 0
                
                # If a bank has 0 rate due to parse error, don't drop line to 0
                if metric in ("avg_rate", "max_rate") and val <= 0:
                    continue
                    
                if val > max_y: max_y = val
                
                series.append(timestamp_ms, val)
                
            series.hovered.connect(lambda p, state, s=series: self._set_global_highlight(s.name(), state))
            chart.addSeries(series)
            series.attachAxis(axisX)
            series.attachAxis(axisY)
            
        axisY.setRange(0, max_y * 1.15 if max_y > 0 else 10)

    def _populate_pie_chart(self, chart, df):
        if df.empty:
            return
            
        latest_date = sorted(df["Date"].unique())[-1]
        chart.setTitle(f"Доля рынка (по банкам, послед. данные)")
        
        series = QPieSeries()
        series.setHoleSize(0.3) # Make it a donut chart for a modern look
        
        all_banks = sorted(df["Банк"].dropna().unique())
        bg_color = "#171D24" if self.current_theme == "dark" else "#E4DFD9"
        
        from PySide6.QtGui import QIcon, QPixmap
        
        for bank_name in all_banks:
            b_df = df[df["Банк"] == bank_name]
            if not b_df.empty:
                bank_latest = b_df["Date"].max()
                count = len(b_df[b_df["Date"] == bank_latest])
            else:
                count = 0
                
            slice = series.append(bank_name, count)
            slice.setLabelVisible(False)
            slice.setBorderColor(QColor(bg_color))
            slice.setBorderWidth(3)
            
            color = getattr(self, "bank_colors", {}).get(bank_name, QColor("green"))
            slice.setBrush(color)
            slice.hovered.connect(lambda state, sl=slice: self._set_global_highlight(sl.label(), state))
            
        chart.addSeries(series)

    # TAB 7: ДОПОЛНИТЕЛЬНО
    def _build_advanced_tab(self):
        tab = QWidget()
        layout = QVBoxLayout(tab)
        
        hint = make_hint("Расширенная конфигурация парсера (формат JSON). Требует базовых знаний HTML/CSS и JSON структуры.", self.styles)
        self._hints.append(hint)
        layout.addWidget(hint)
        
        self.json_textbox = QTextEdit()
        layout.addWidget(self.json_textbox)
        
        btn_apply = QPushButton("Применить JSON")
        btn_apply.setFixedWidth(200)
        btn_apply.setCursor(Qt.PointingHandCursor)
        btn_apply.clicked.connect(self._on_apply_json)
        layout.addWidget(btn_apply, alignment=Qt.AlignCenter)

        self.sidebar.addItem("Дополнительно")
        self.stacked.addWidget(tab)

    def _on_sidebar_changed(self, row):
        self.stacked.setCurrentIndex(row)

    # TAB 7: НАСТРОЙКИ
    def _build_settings_tab(self):
        tab = QWidget()
        layout = QVBoxLayout(tab)
        
        lbl = QLabel("<b>Тема оформления:</b>")
        layout.addWidget(lbl)
        
        self.theme_combo = QComboBox()
        self.theme_combo.addItems(["Тёмная тема", "Светлая тема"])
        self.theme_combo.setCurrentText("Тёмная тема" if self.current_theme == "dark" else "Светлая тема")
        self.theme_combo.currentTextChanged.connect(self._on_theme_changed)
        layout.addWidget(self.theme_combo)
        
        layout.addSpacing(20)
        
        lbl_email = QLabel("<b>Настройки рассылки (email):</b>")
        layout.addWidget(lbl_email)
        
        self.email_enabled_chk = QCheckBox("Делать рассылку?")
        layout.addWidget(self.email_enabled_chk)
        
        lbl_recipients = QLabel("Кому отправлять таблицу (каждый email с новой строки):")
        layout.addWidget(lbl_recipients)
        
        self.email_recipients_txt = QTextEdit()
        self.email_recipients_txt.setPlaceholderText("recipient1@example.com\nrecipient2@example.com")
        self.email_recipients_txt.setMaximumHeight(150)
        layout.addWidget(self.email_recipients_txt)
        
        layout.addStretch()
        self.sidebar.addItem("Настройки")
        self.stacked.addWidget(tab)
        
    def _on_theme_changed(self, text):
        new_theme = "dark" if text == "Тёмная тема" else "light"
        if new_theme != self.current_theme:
            self._toggle_theme()

    def _on_master_list_clicked(self, item):
        bank_name = item.text() if item else ""
        self.pinned_bank = bank_name
        self._set_global_highlight(bank_name, True)
        
    def _unpin_bank(self):
        self.pinned_bank = None
        self._set_global_highlight("", False)

    def _on_master_list_hover(self, item):
        bank_name = item.text() if item else ""
        self._set_global_highlight(bank_name, bool(item))

    def _set_global_highlight(self, bank_name, state):
        self._update_summary_panel(bank_name if state else "")
        
        # Highlight in all charts
        from PySide6.QtCharts import QLineSeries, QPieSeries, QBarSeries
        for panel in getattr(self, "analytics_panels", []):
            chart = panel["view"].chart()
            if not chart: continue
            
            for s in chart.series():
                if isinstance(s, QLineSeries):
                    is_target = (s.name() == bank_name)
                    pen = s.pen()
                    color = pen.color()
                    color.setAlpha(255 if not state or is_target else 50)
                    pen.setColor(color)
                    pen.setWidth(4 if state and is_target else 3)
                    s.setPen(pen)
                elif isinstance(s, QPieSeries):
                    for sl in s.slices():
                        is_target = (sl.label() == bank_name)
                        brush = sl.brush()
                        color = brush.color()
                        color.setAlpha(255 if not state or is_target else 50)
                        brush.setColor(color)
                        sl.setBrush(brush)
                        
                        pen = sl.pen()
                        p_color = pen.color()
                        p_color.setAlpha(255 if not state or is_target else 50)
                        pen.setColor(p_color)
                        sl.setPen(pen)
                        
                        sl.setExploded(state and is_target)
                        if state and is_target:
                            sl.setExplodeDistanceFactor(0.1)
                elif isinstance(s, QBarSeries):
                    for bar_set in s.barSets():
                        is_target = (bar_set.label() == bank_name)
                        color = bar_set.color()
                        color.setAlpha(255 if not state or is_target else 50)
                        bar_set.setColor(color)

    def _on_legend_hovered(self, state, marker):
        from PySide6.QtCharts import QXYLegendMarker, QPieLegendMarker
        bank_name = ""
        if isinstance(marker, QXYLegendMarker):
            bank_name = marker.series().name()
        elif isinstance(marker, QPieLegendMarker):
            bank_name = marker.slice().label()
        self._set_global_highlight(bank_name, state)
        
    def _update_summary_panel(self, bank_name):
        if not bank_name:
            self.lbl_summary_title.setText("Наведите на банк")
            self.lbl_summary_details.setText("")
            self.btn_summary_filter.hide()
            self.btn_summary_reset.hide()
            return
            
        df = getattr(self, "analytics_data", None)
        if df is None or df.empty:
            return
            
        b_df = df[df["Банк"] == bank_name]
        if b_df.empty:
            return
            
        self.lbl_summary_title.setText(bank_name)
        
        latest_date = b_df["Date"].max()
        latest_df = b_df[b_df["Date"] == latest_date]
        count = len(latest_df)
        avg_rate = latest_df["Rate"].mean() if not latest_df.empty else 0
        max_rate = latest_df["Rate"].max() if not latest_df.empty else 0
        
        details = (
            f"<br><b>Сводка на {latest_date}:</b><br><br>"
            f"Предложений: {count} шт.<br>"
            f"Средняя ставка: {avg_rate:.2f}%<br>"
            f"Макс. ставка: {max_rate:.2f}%<br>"
        )
        self.lbl_summary_details.setText(details)
        
        self._current_summary_bank = bank_name
        self.btn_summary_filter.show()
        
        if getattr(self, "pinned_bank", None) == bank_name:
            self.btn_summary_reset.show()
        else:
            self.btn_summary_reset.hide()


    # ══════════════════════════════════════════════════════════
    #  POPULATE UI
    # ══════════════════════════════════════════════════════════
    def _populate_ui(self):
        sc = self.site_config
        self.url_var.setText(sc.get("url", ""))
        
        lp = sc.get("list_page", {})
        self.exclude_list.set_items(lp.get("exclude_words", []))
        
        eo = sc.get("excel_output", {})
        self.base_cols_list.set_items(eo.get("base_columns", []))
        self.sheets_list.set_items(eo.get("sheets", []))

        formulas = eo.get("formulas", [])
        self.formula_sheet.setRowCount(0)
        for i, f in enumerate(formulas):
            self.formula_sheet.insertRow(i)
            self.formula_sheet.setItem(i, 0, QTableWidgetItem(f.get("sheet", "")))
            self.formula_sheet.setItem(i, 1, QTableWidgetItem(f.get("cell", "")))
            val = f.get("formula") if "formula" in f else f.get("value", "")
            self.formula_sheet.setItem(i, 2, QTableWidgetItem(val))

        try:
            js_text = json.dumps(sc, ensure_ascii=False, indent=2)
        except:
            js_text = "{}"
        self.json_textbox.setPlainText(js_text)
        
        # Populate email config UI
        self.email_enabled_chk.setChecked(self.email_config.get("enabled", False))
        self.email_recipients_txt.setPlainText('\n'.join(self.email_config.get("recipients", [])))

    # ══════════════════════════════════════════════════════════
    #  ACTIONS
    # ══════════════════════════════════════════════════════════
    def _on_save(self):
        self._save_config()
        self._populate_ui() # sync JSON view
        QMessageBox.information(self, "Сохранено", "Настройки сохранены!")

    def _on_apply_json(self):
        text = self.json_textbox.toPlainText().strip()
        try:
            data = json.loads(text)
            self.site_config = data
            self._save_config()
            self._populate_ui()
            QMessageBox.information(self, "Успех", "JSON применен и сохранен!")
        except Exception as e:
            QMessageBox.critical(self, "Ошибка", f"Некорректный JSON:\n{e}")

    def _on_run(self):
        url_text = self.url_var.toPlainText().strip()
        if not url_text:
            QMessageBox.warning(self, "Ошибка", "Не указан URL!")
            return
            
        urls = [u.strip() for u in url_text.split('\n') if u.strip()]

        self._save_config()

        self.is_parsing = True
        self.fake_progress = 0.0
        self.real_progress = 0.0
        self.start_time = time.time()
        self.smoothed_remaining = None
        self.found_total = 0
        self.analyzed_current = 0
        self.btn_run.setText("Сбор данных...")
        self.btn_run.setEnabled(False)
        self.progress_lbl.setText("Подключение к сайту...")
        self.progress_bar.setValue(0)
        self.parsed_data = {}
        
        # Сброс карточек статистики
        self.stat_found_val.setText("...")
        self.stat_analyzed_val.setText("...")
        self.stat_result_val.setText("...")

        t = threading.Thread(target=self._parse_worker, args=(urls,), daemon=True)
        t.start()

    def _parse_worker(self, urls):
        parser = UniversalParser()

        def on_progress(val):
            self.progress_queue.put(val)

        all_parsed_data = {}
        combined_data = []
        total_urls = len(urls)
        
        for idx, current_url in enumerate(urls):
            def local_progress(data, i=idx, t=total_urls):
                if data.get("type") == "progress":
                    local_pct = data.get("percent", 0)
                    global_pct = int(((i / t) * 100) + (local_pct / t))
                    data["percent"] = global_pct
                on_progress(data)
                
            sheet_data = parser.run(current_url, progress_callback=local_progress)
            
            # Save the individual url data
            all_parsed_data[idx + 1] = sheet_data
            
            # Combine into a massive dataset
            combined_data.extend(sheet_data)
            
        # 0 index holds everything combined
        all_parsed_data[0] = combined_data
        self.parsed_data = all_parsed_data

        if not combined_data:
            self.progress_queue.put({"type": "error", "msg": "Нет данных. Проверьте настройки или структуру сайта."})
        else:
            import os
            custom_formulas = self.site_config.get("excel_output", {}).get("formulas", [])
            output_filename = parser.save(self.parsed_data, custom_formulas=custom_formulas)
            
            total_rows = len(combined_data)
            if output_filename:
                success_msg = f"Успех! Сохранено {total_rows} строк в {os.path.basename(output_filename)}"
                
                # Попытка отправить на почту
                email_success, email_msg = send_results_email(output_filename)
                if email_success:
                    success_msg += f" | {email_msg}"
                elif "отключена" not in email_msg:
                    success_msg += f" | {email_msg}"
                
                self.progress_queue.put({"type": "done", "msg": success_msg})
            else:
                self.progress_queue.put({"type": "error", "msg": "Ошибка при сохранении в Excel."})

        self.progress_queue.put({"type": "finish"})

    # ══════════════════════════════════════════════════════════
    #  PROGRESS POLLING
    # ══════════════════════════════════════════════════════════
    def _poll_progress(self):
        while not self.progress_queue.empty():
            try:
                msg = self.progress_queue.get_nowait()
                if not isinstance(msg, dict):
                    continue
                    
                msg_type = msg.get("type", "")
                
                if msg_type == "found":
                    self.found_total = msg.get("found_total", 0)
                    self.stat_found_val.setText(str(self.found_total))
                    
                elif msg_type == "progress":
                    self.found_total = msg.get("found_total", self.found_total)
                    self.analyzed_current = msg.get("analyzed_current", 0)
                    self.real_progress = msg.get("percent", 0)
                    if msg.get("period_label"):
                        self.current_period_label = msg["period_label"]
                    self.stat_found_val.setText(str(self.found_total))
                    self.stat_analyzed_val.setText(str(self.analyzed_current))
                    
                elif msg_type == "done":
                    self.real_progress = 100.0
                    self.fake_progress = 100.0
                    self.progress_bar.setValue(100)
                    self.progress_lbl.setText(msg.get("msg", msg.get("message", "")))
                    if self.parsed_data:
                        self.stat_result_val.setText(str(len(self.parsed_data)))
                        
                elif msg_type == "error":
                    self.progress_lbl.setText(msg.get("msg", msg.get("message", "Произошла ошибка")))
                    
                elif msg_type == "finish":
                    self.is_parsing = False
                    self.btn_run.setText("Запустить сбор данных")
                    self.btn_run.setEnabled(True)
                    self._refresh_preview()
            except queue.Empty:
                break
                
        if self.is_parsing:
            elapsed = time.time() - self.start_time
            
            if self.real_progress < 100.0:
                if self.real_progress > 0.5:
                    total_est = elapsed / (self.real_progress / 100.0)
                    raw_remaining = max(0, total_est - elapsed)
                    
                    if self.smoothed_remaining is None:
                        self.smoothed_remaining = raw_remaining
                    else:
                        self.smoothed_remaining = 0.95 * self.smoothed_remaining + 0.05 * raw_remaining
                    
                    mins = int(self.smoothed_remaining // 60)
                    secs = int(self.smoothed_remaining % 60)
                    time_str = f"≈ {mins} мин {secs} сек"
                else:
                    if elapsed > 3:
                        time_str = "Оценка времени..."
                    else:
                        time_str = "Подключение..."
            else:
                time_str = "Завершение..."

            display_prog = self.real_progress
            if display_prog > 100.0:
                display_prog = 100.0
                
            self.progress_bar.setValue(int(display_prog))
            if self.real_progress < 100.0:
                status_parts = []
                if self.current_period_label:
                    status_parts.append(f"Период: {self.current_period_label}")
                if self.found_total > 0:
                    status_parts.append(f"Найдено вкладов: {self.found_total}")
                    status_parts.append(f"Проанализировано: {self.analyzed_current} из {self.found_total}")
                status_parts.append(time_str)
                self.progress_lbl.setText("  |  ".join(status_parts))

    # ══════════════════════════════════════════════════════════
    #  PREVIEW
    # ══════════════════════════════════════════════════════════
    def _on_sheet_selected(self, sheet_name):
        self._show_preview_data(sheet_name)

    def _show_preview_data(self, sheet_name):
        if not self.parsed_data and not self.loaded_excel_sheets:
            self.preview_lbl.setText("Нет данных для отображения")
            self.preview_sheet.setModel(None)
            return

        eo = self.site_config.get("excel_output", {})
        base_cols = eo.get("base_columns", [])
        
        if self.loaded_excel_sheets and sheet_name in self.loaded_excel_sheets:
            raw_data = self.loaded_excel_sheets[sheet_name]
        else:
            if isinstance(self.parsed_data, dict):
                sheets_info = eo.get("sheets", [])
                try:
                    idx = sheets_info.index(sheet_name)
                    raw_data = self.parsed_data.get(idx + 1, self.parsed_data.get(0, []))
                except ValueError:
                    raw_data = self.parsed_data.get(0, [])
            else:
                raw_data = self.parsed_data

        if sheet_name == "Все данные":
            if isinstance(self.parsed_data, dict):
                raw_data = self.parsed_data.get(0, [])
            display_cols = list(raw_data[0].keys()) if raw_data else []
            filtered_data = raw_data
        else:
            display_cols = []
            for col in base_cols:
                if raw_data and col in raw_data[0]:
                    display_cols.append(col)
                elif not raw_data:
                    display_cols.append(col)
            display_cols.append(sheet_name)
            
            filtered_data = []
            for row in raw_data:
                val = row.get(sheet_name)
                if pd.notna(val) and str(val).strip():
                    filtered_data.append(row)

        self.preview_lbl.setText(f"Записей: {len(filtered_data)}")
        
        if not display_cols:
            return

        # Set the model
        model = PandasModel(filtered_data, display_cols)
        self.preview_sheet.setModel(model)
        
        header = self.preview_sheet.horizontalHeader()
        header.setSectionResizeMode(QHeaderView.Interactive)
        self.preview_sheet.resizeColumnsToContents()

    def _on_section_resized(self, logicalIndex, oldSize, newSize):
        header = self.preview_sheet.horizontalHeader()
        selected_indexes = self.preview_sheet.selectionModel().selectedIndexes()
        if not selected_indexes:
            return
            
        selected_cols = set(idx.column() for idx in selected_indexes)
        
        if logicalIndex in selected_cols:
            header.blockSignals(True)
            for col in selected_cols:
                if col != logicalIndex:
                    header.resizeSection(col, newSize)
            header.blockSignals(False)

    def _refresh_preview(self):
        if not self.parsed_data:
            return

        eo = self.site_config.get("excel_output", {})
        sheets = eo.get("sheets", [])
        
        self.sheet_selector.blockSignals(True)
        self.sheet_selector.clear()
        self.sheet_selector.addItems(["Все данные"] + sheets)
        self.sheet_selector.blockSignals(False)
        
        self.sheet_selector.setCurrentText("Все данные")
        self._show_preview_data("Все данные")
        
        for i in range(self.sidebar.count()):
            if "Предпросмотр" in self.sidebar.item(i).text():
                self.sidebar.setCurrentRow(i)
                break

    def _on_open_excel_clicked(self):
        file_path, _ = QFileDialog.getOpenFileName(
            self, "Выберите Excel файл", "result", "Excel files (*.xlsx)"
        )
        if not file_path:
            return
            
        try:
            df_dict = pd.read_excel(file_path, sheet_name=None)
            self.loaded_excel_sheets = {}
            for s_name, df in df_dict.items():
                self.loaded_excel_sheets[s_name] = df.fillna("").to_dict("records")
            
            self.parsed_data = [] # Clear parsing data so it doesn't conflict
            
            self.sheet_selector.blockSignals(True)
            self.sheet_selector.clear()
            self.sheet_selector.addItems(list(self.loaded_excel_sheets.keys()))
            self.sheet_selector.blockSignals(False)
            
            first_sheet = list(self.loaded_excel_sheets.keys())[0]
            self.sheet_selector.setCurrentText(first_sheet)
            self._show_preview_data(first_sheet)
            
        except Exception as e:
            QMessageBox.critical(self, "Ошибка", f"Не удалось открыть файл:\n{e}")



# ════════════════════════════════════════════════════════════════
#  Entry point
# ════════════════════════════════════════════════════════════════
def run_gui():
    app = QApplication.instance()
    if not app:
        app = QApplication(sys.argv)
    
    window = ParserGUI()
    window.showMaximized()
    sys.exit(app.exec())
