"""Estilos visuales de la aplicación de escritorio."""

APP_STYLES = """
QWidget {
    background-color: #0f172a;
    color: #e2e8f0;
    font-family: "Segoe UI";
    font-size: 13px;
}

QLabel#title {
    color: #f8fafc;
    font-size: 23px;
    font-weight: bold;
}

QLabel#subtitle {
    color: #94a3b8;
    font-size: 12px;
}

QLabel#eyebrow {
    color: #60a5fa;
    font-size: 11px;
    font-weight: bold;
}

QLabel#metricValue {
    color: #f8fafc;
    font-size: 20px;
    font-weight: bold;
}

QLabel#metricLabel {
    color: #94a3b8;
    font-size: 12px;
}

QLabel#panelTitle {
    color: #f8fafc;
    font-size: 13px;
    font-weight: bold;
}

QLabel#status {
    color: #60a5fa;
    font-weight: bold;
    padding: 3px;
}

QFrame#card, QFrame#panel {
    background-color: #1e293b;
    border: 1px solid #334155;
    border-radius: 8px;
}

QFrame#card QLabel, QFrame#panel QLabel {
    background-color: transparent;
}

QScrollArea {
    border: none;
    background-color: #0f172a;
}

QScrollBar:vertical {
    background: #0f172a;
    width: 10px;
    margin: 0px;
}

QScrollBar::handle:vertical {
    background: #475569;
    border-radius: 5px;
    min-height: 28px;
}

QScrollBar::handle:vertical:hover {
    background: #64748b;
}

QScrollBar::add-line:vertical,
QScrollBar::sub-line:vertical {
    height: 0px;
}

QScrollBar::add-page:vertical,
QScrollBar::sub-page:vertical {
    background: transparent;
}

QScrollBar:horizontal {
    background: #0f172a;
    height: 10px;
    margin: 0px;
}

QScrollBar::handle:horizontal {
    background: #475569;
    border-radius: 5px;
    min-width: 28px;
}

QScrollBar::add-line:horizontal,
QScrollBar::sub-line:horizontal {
    width: 0px;
}

QScrollBar::add-page:horizontal,
QScrollBar::sub-page:horizontal {
    background: transparent;
}

QComboBox, QSpinBox {
    background-color: #111827;
    border: 1px solid #475569;
    border-radius: 6px;
    padding: 5px 8px;
    color: #f8fafc;
}

QComboBox:hover, QSpinBox:hover {
    border-color: #60a5fa;
}

QComboBox:focus, QSpinBox:focus {
    border-color: #93c5fd;
}

QComboBox QAbstractItemView {
    background-color: #1e293b;
    color: #e2e8f0;
    selection-background-color: #2563eb;
    border: 1px solid #475569;
}

QPushButton {
    background-color: #2563eb;
    border: 1px solid #2563eb;
    border-radius: 6px;
    padding: 7px 13px;
    color: #ffffff;
    font-weight: bold;
}

QPushButton:hover {
    background-color: #1d4ed8;
}

QPushButton:pressed {
    background-color: #1e40af;
}

QPushButton#secondary {
    background-color: #1e293b;
    border-color: #475569;
}

QPushButton#secondary:hover {
    background-color: #334155;
}

QPushButton#secondary:checked {
    background-color: #172554;
    border-color: #60a5fa;
    color: #93c5fd;
}

QPushButton:disabled,
QPushButton#secondary:disabled,
QComboBox:disabled,
QSpinBox:disabled {
    background-color: #1e293b;
    border-color: #334155;
    color: #64748b;
}

QTableWidget {
    background-color: #111827;
    alternate-background-color: #172132;
    color: #e2e8f0;
    gridline-color: #334155;
    border: 1px solid #334155;
    border-radius: 6px;
    selection-background-color: #253c66;
    selection-color: #ffffff;
}

QTableWidget::item {
    padding: 3px 6px;
}

QHeaderView::section {
    background-color: #263448;
    color: #cbd5e1;
    border: none;
    border-bottom: 1px solid #475569;
    padding: 6px;
    font-weight: bold;
}

QToolTip {
    background-color: #1e293b;
    color: #f8fafc;
    border: 1px solid #475569;
    padding: 5px;
}
"""
