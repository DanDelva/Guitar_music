"""Tema oscuro inspirado en DAWs (aplicaciones de producción musical)."""
from PySide6.QtGui import QColor

BG = "#0d0f15"
PANEL = "#141824"
CARD = "#1a1f2e"
CARD_HI = "#222840"
BORDER = "#2a3050"
TEXT = "#e8ebf5"
MUTED = "#8a93b2"
ACCENT = "#ff4d6d"
ACCENT2 = "#ff9f1c"
OK = "#2ecc71"
WARN = "#f1c40f"

FRET_COLORS = [QColor("#2ecc71"), QColor("#e74c3c"), QColor("#f1c40f"), QColor("#3498db"), QColor("#ff8c1a")]

QSS = f"""
* {{ font-family: "Segoe UI", "Inter", "Helvetica Neue", Arial; font-size: 10pt; color: {TEXT}; }}
QMainWindow, QWidget#root {{ background: {BG}; }}
QWidget#sidebar {{ background: {PANEL}; border-right: 1px solid {BORDER}; }}
QLabel#brand {{ font-size: 13pt; font-weight: 700; padding: 6px 4px; }}
QLabel#brandSub {{ color: {MUTED}; font-size: 8.5pt; padding: 0 4px 10px 4px; }}
QPushButton#nav {{ text-align: left; padding: 10px 14px; border: none; border-radius: 10px;
                   background: transparent; color: {MUTED}; font-weight: 600; }}
QPushButton#nav:hover {{ background: {CARD}; color: {TEXT}; }}
QPushButton#nav:checked {{ background: {CARD_HI}; color: {TEXT}; border-left: 3px solid {ACCENT}; }}
QFrame#card {{ background: {CARD}; border: 1px solid {BORDER}; border-radius: 14px; }}
QLabel#cardTitle {{ font-size: 11pt; font-weight: 700; }}
QLabel#muted {{ color: {MUTED}; }}
QLabel#big {{ font-size: 20pt; font-weight: 800; }}
QLabel#pageTitle {{ font-size: 17pt; font-weight: 800; }}
QPushButton {{ background: {CARD_HI}; border: 1px solid {BORDER}; border-radius: 9px; padding: 7px 14px; }}
QPushButton:hover {{ background: #2b3352; border-color: #3a4470; }}
QPushButton:pressed {{ background: #1b2033; }}
QPushButton:disabled {{ color: #59607a; background: #171b28; border-color: #23283d; }}
QPushButton:checked {{ background: #3a2030; border-color: {ACCENT}; }}
QPushButton#primary {{ background: qlineargradient(x1:0, y1:0, x2:1, y2:0, stop:0 {ACCENT}, stop:1 {ACCENT2});
                       border: none; color: white; font-weight: 700; padding: 10px 18px; }}
QPushButton#primary:hover {{ background: qlineargradient(x1:0, y1:0, x2:1, y2:0, stop:0 #ff6b85, stop:1 #ffb347); }}
QPushButton#primary:disabled {{ background: #2a2f44; color: #6b7290; }}
QComboBox, QSpinBox, QDoubleSpinBox, QLineEdit {{ background: {PANEL}; border: 1px solid {BORDER};
    border-radius: 8px; padding: 5px 8px; min-height: 20px; }}
QComboBox QAbstractItemView {{ background: {PANEL}; selection-background-color: {CARD_HI}; }}
QCheckBox::indicator {{ width: 16px; height: 16px; border-radius: 4px; border: 1px solid {BORDER}; background: {PANEL}; }}
QCheckBox::indicator:checked {{ background: {ACCENT}; border-color: {ACCENT}; }}
QProgressBar {{ background: {PANEL}; border: 1px solid {BORDER}; border-radius: 7px; height: 14px; text-align: center; }}
QProgressBar::chunk {{ border-radius: 6px; background: qlineargradient(x1:0, y1:0, x2:1, y2:0, stop:0 {ACCENT}, stop:1 {ACCENT2}); }}
QListWidget, QTextEdit, QPlainTextEdit, QTableWidget {{ background: {PANEL}; border: 1px solid {BORDER}; border-radius: 10px; }}
QListWidget::item {{ padding: 6px; }}
QListWidget::item:selected {{ background: {CARD_HI}; }}
QScrollBar:horizontal {{ background: {PANEL}; height: 12px; border-radius: 6px; }}
QScrollBar::handle:horizontal {{ background: #3a4266; border-radius: 6px; min-width: 30px; }}
QScrollBar:vertical {{ background: {PANEL}; width: 12px; border-radius: 6px; }}
QScrollBar::handle:vertical {{ background: #3a4266; border-radius: 6px; min-height: 30px; }}
QScrollBar::add-line, QScrollBar::sub-line {{ width: 0; height: 0; }}
QStatusBar {{ background: {PANEL}; border-top: 1px solid {BORDER}; }}
QToolTip {{ background: {CARD_HI}; color: {TEXT}; border: 1px solid {BORDER}; padding: 4px; }}
QSplitter::handle {{ background: {BORDER}; }}
"""
