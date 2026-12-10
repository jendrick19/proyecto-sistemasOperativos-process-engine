"""Punto de entrada de la interfaz gráfica de escritorio."""

from __future__ import annotations

import sys
from collections.abc import Callable
from functools import partial
from pathlib import Path
from typing import override

from PySide6.QtCore import Qt
from PySide6.QtGui import QCloseEvent
from PySide6.QtWidgets import (
    QApplication,
    QButtonGroup,
    QFileDialog,
    QFrame,
    QHBoxLayout,
    QLabel,
    QMessageBox,
    QPushButton,
    QTabWidget,
    QVBoxLayout,
    QWidget,
)

from os_process_engine.engine import SimulationResult
from os_process_engine.gui.comparison import ComparisonPage
from os_process_engine.gui.exports import (
    export_comparison,
    export_ipc,
    export_simulation,
)
from os_process_engine.gui.ipc_page import IPCPage
from os_process_engine.gui.styles import ThemeName, get_app_styles
from os_process_engine.gui.window import MainWindow

DARK_NAVIGATION_STYLES = """
QFrame#appHeader {
    background-color: #0f172a;
    border: none;
}

QLabel#brandIcon {
    background-color: #2563eb;
    color: #ffffff;
    border-radius: 9px;
    font-size: 16px;
    font-weight: bold;
}

QLabel#appName {
    background-color: transparent;
    color: #f8fafc;
    font-size: 20px;
    font-weight: bold;
}

QLabel#appSubtitle {
    background-color: transparent;
    color: #94a3b8;
    font-size: 12px;
}

QFrame#navigationDivider {
    background-color: #334155;
    border: none;
    max-height: 1px;
}

QPushButton#navButton {
    background-color: #1e293b;
    color: #94a3b8;
    border: 1px solid #334155;
    border-radius: 7px;
    padding: 9px 22px;
    min-width: 110px;
    font-weight: bold;
}

QPushButton#navButton:hover {
    background-color: #334155;
    color: #f8fafc;
}

QPushButton#navButton:checked {
    background-color: #2563eb;
    border-color: #2563eb;
    color: #ffffff;
}

QPushButton#navButton:checked:hover {
    background-color: #1d4ed8;
}

QPushButton#exportButton {
    background-color: #1e293b;
    color: #e2e8f0;
    border: 1px solid #475569;
    border-radius: 7px;
    padding: 9px 16px;
    font-weight: bold;
}

QPushButton#exportButton:hover {
    background-color: #334155;
    border-color: #60a5fa;
}

QPushButton#exportButton:pressed {
    background-color: #172554;
}

QTabWidget {
    border: none;
    background-color: #0f172a;
}

QTabWidget::pane {
    border: none;
    background-color: #0f172a;
    margin: 0px;
    padding: 0px;
}

QLabel#comparisonTitle {
    background-color: transparent;
    color: #f8fafc;
    font-size: 23px;
    font-weight: bold;
}
"""

LIGHT_NAVIGATION_STYLES = """
QFrame#appHeader {
    background-color: #f1f5f9;
    border: none;
}

QLabel#brandIcon {
    background-color: #2563eb;
    color: #ffffff;
    border-radius: 9px;
    font-size: 16px;
    font-weight: bold;
}

QLabel#appName {
    background-color: transparent;
    color: #0f172a;
    font-size: 20px;
    font-weight: bold;
}

QLabel#appSubtitle {
    background-color: transparent;
    color: #475569;
    font-size: 12px;
}

QFrame#navigationDivider {
    background-color: #cbd5e1;
    border: none;
    max-height: 1px;
}

QPushButton#navButton {
    background-color: #ffffff;
    color: #475569;
    border: 1px solid #cbd5e1;
    border-radius: 7px;
    padding: 9px 22px;
    min-width: 110px;
    font-weight: bold;
}

QPushButton#navButton:hover {
    background-color: #e2e8f0;
    color: #0f172a;
}

QPushButton#navButton:checked {
    background-color: #2563eb;
    border-color: #2563eb;
    color: #ffffff;
}

QPushButton#navButton:checked:hover {
    background-color: #1d4ed8;
}

QPushButton#exportButton {
    background-color: #ffffff;
    color: #0f172a;
    border: 1px solid #94a3b8;
    border-radius: 7px;
    padding: 9px 16px;
    font-weight: bold;
}

QPushButton#exportButton:hover {
    background-color: #e2e8f0;
    border-color: #2563eb;
}

QPushButton#exportButton:pressed {
    background-color: #dbeafe;
}

QTabWidget {
    border: none;
    background-color: #f1f5f9;
}

QTabWidget::pane {
    border: none;
    background-color: #f1f5f9;
    margin: 0px;
    padding: 0px;
}

QLabel#comparisonTitle {
    background-color: transparent;
    color: #0f172a;
    font-size: 23px;
    font-weight: bold;
}
"""


def get_navigation_styles(theme: ThemeName) -> str:
    """Devuelve los estilos de cabecera y navegación según el tema."""
    return LIGHT_NAVIGATION_STYLES if theme == "light" else DARK_NAVIGATION_STYLES


class ExportableSimulationPage(MainWindow):
    """Página de simulación con acceso a su resultado final."""

    def final_result(self) -> SimulationResult | None:
        """Devuelve el resultado cuando la simulación ha terminado."""
        if not self._engine.finished:
            return None

        return self._engine.result()


class DesktopWindow(QWidget):
    """Ventana principal y navegación entre módulos."""

    def __init__(self) -> None:
        super().__init__()

        self.setWindowTitle("OS-ProcessEngine")
        self.resize(1280, 720)
        self.setMinimumSize(800, 480)

        self.theme: ThemeName = "dark"
        self.setStyleSheet(get_app_styles(self.theme) + get_navigation_styles(self.theme))

        self.tabs = QTabWidget()
        self.tabs.setDocumentMode(False)

        self.simulation_page = ExportableSimulationPage()
        self.comparison_page = ComparisonPage()
        self.ipc_page = IPCPage()

        self.tabs.addTab(
            self.simulation_page,
            "Simulación",
        )

        self.tabs.addTab(
            self.comparison_page,
            "Comparación",
        )

        self.tabs.addTab(
            self.ipc_page,
            "IPC",
        )

        self.tabs.tabBar().hide()

        self.navigation = QButtonGroup(self)
        self.navigation.setExclusive(True)

        self.theme_button = QPushButton("Modo claro")
        self.theme_button.setObjectName("secondary")
        self.theme_button.setMinimumHeight(38)
        self.theme_button.setToolTip("Alterna entre modo oscuro y modo claro.")

        self.export_button = QPushButton("Exportar resultados")

        self.export_button.setObjectName("exportButton")

        self.export_button.setMinimumHeight(38)

        self.export_button.setToolTip(
            "Guarda los resultados de la sección activa cuando la ejecución haya finalizado."
        )

        self._build_layout()

        self.navigation.idClicked.connect(self.tabs.setCurrentIndex)

        self.tabs.currentChanged.connect(self._sync_navigation)

        self.theme_button.clicked.connect(self.toggle_theme)
        self.export_button.clicked.connect(self._export_current)

        self._sync_navigation(0)

    def _build_header(self) -> QFrame:
        """Construye el encabezado permanente."""
        header = QFrame()
        header.setObjectName("appHeader")

        layout = QHBoxLayout(header)
        layout.setContentsMargins(8, 4, 8, 4)
        layout.setSpacing(12)

        brand = QLabel("OS")
        brand.setObjectName("brandIcon")
        brand.setFixedSize(40, 40)

        brand.setAlignment(Qt.AlignmentFlag.AlignCenter)

        name = QLabel("OS-ProcessEngine")
        name.setObjectName("appName")

        subtitle = QLabel("Simulador de sistemas operativos")

        subtitle.setObjectName("appSubtitle")

        titles = QVBoxLayout()
        titles.setSpacing(2)

        titles.addWidget(name)
        titles.addWidget(subtitle)

        version = QLabel("Sistemas Operativos · Unidad I")

        version.setObjectName("appSubtitle")

        layout.addWidget(brand)
        layout.addLayout(titles)
        layout.addStretch()
        layout.addWidget(version)

        return header

    def _build_navigation(self) -> QHBoxLayout:
        """Construye los botones de navegación y exportación."""
        layout = QHBoxLayout()

        layout.setContentsMargins(8, 0, 8, 0)
        layout.setSpacing(8)

        for index in range(self.tabs.count()):
            button = QPushButton(self.tabs.tabText(index))

            button.setObjectName("navButton")
            button.setCheckable(True)
            button.setMinimumHeight(38)

            self.navigation.addButton(
                button,
                index,
            )

            layout.addWidget(button)

        layout.addStretch()
        layout.addWidget(self.theme_button)
        layout.addWidget(self.export_button)

        return layout

    def set_theme(self, theme: ThemeName) -> None:
        """Aplica el tema claro u oscuro a toda la aplicación."""
        self.theme = theme
        self.setStyleSheet(get_app_styles(theme) + get_navigation_styles(theme))
        self.theme_button.setText("Modo oscuro" if theme == "light" else "Modo claro")
        self.simulation_page.set_theme(theme)
        self.comparison_page.set_theme(theme)

    def toggle_theme(self) -> None:
        """Alterna entre tema oscuro y tema claro."""
        self.set_theme("light" if self.theme == "dark" else "dark")

    def _build_layout(self) -> None:
        """Organiza la estructura de la aplicación."""
        layout = QVBoxLayout(self)

        layout.setContentsMargins(12, 10, 12, 10)
        layout.setSpacing(10)

        divider = QFrame()

        divider.setObjectName("navigationDivider")

        divider.setFixedHeight(1)

        layout.addWidget(self._build_header())

        layout.addLayout(self._build_navigation())

        layout.addWidget(divider)
        layout.addWidget(self.tabs, 1)

    def _sync_navigation(self, index: int) -> None:
        """Sincroniza la navegación con la página activa."""
        button = self.navigation.button(index)

        if button is not None:
            button.setChecked(True)

    def _export_action(
        self,
    ) -> Callable[[Path], Path] | None:
        """Selecciona la exportación según la página activa."""
        current = self.tabs.currentWidget()

        if current is self.simulation_page:
            result = self.simulation_page.final_result()

            if result is None:
                return None

            return partial(
                export_simulation,
                result,
            )

        if current is self.comparison_page:
            comparison = self.comparison_page.results

            if not comparison:
                return None

            return partial(
                export_comparison,
                dict(comparison),
            )

        ipc_result = self.ipc_page.result

        if ipc_result is None or self.ipc_page.is_busy:
            return None

        return partial(
            export_ipc,
            ipc_result,
        )

    def _export_current(self) -> None:
        """Exporta los resultados de la sección seleccionada."""
        action = self._export_action()

        if action is None:
            QMessageBox.warning(
                self,
                "Resultados no disponibles",
                "Primero debe finalizar la ejecución de la sección activa.",
            )

            return

        directory = QFileDialog.getExistingDirectory(
            self,
            "Seleccione la carpeta para guardar los resultados",
            str(Path.home()),
        )

        if not directory:
            return

        try:
            destination = action(Path(directory))

        except (OSError, ValueError, RuntimeError) as exc:
            QMessageBox.critical(
                self,
                "Error de exportación",
                "No se completó la exportación.\n\n"
                f"{exc}\n\n"
                "Podrían existir archivos parciales "
                "en la carpeta de destino.",
            )

            return

        QMessageBox.information(
            self,
            "Exportación completada",
            f"Los resultados se guardaron correctamente en:\n\n{destination}",
        )

    @override
    def closeEvent(
        self,
        event: QCloseEvent,
    ) -> None:
        """Evita cerrar la aplicación durante una operación IPC."""
        if self.ipc_page.is_busy:
            self.tabs.setCurrentWidget(self.ipc_page)

            self.ipc_page.status.setText(
                "La demostración IPC sigue en ejecución. "
                "El cierre estará disponible cuando termine."
            )

            event.ignore()

            return

        self.simulation_page.timer.stop()

        super().closeEvent(event)


def main() -> int:
    """Inicia la aplicación de escritorio."""
    app = QApplication(sys.argv)

    app.setApplicationName("OS-ProcessEngine")
    app.setStyle("Fusion")

    window = DesktopWindow()
    window.showMaximized()

    return app.exec()


if __name__ == "__main__":
    raise SystemExit(main())
