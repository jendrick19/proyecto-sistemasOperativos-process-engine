"""Pruebas de interacción de la ventana gráfica."""

import os

import pytest

pytest.importorskip("PySide6.QtWidgets")

from PySide6.QtWidgets import QApplication

from os_process_engine.gui.main import DesktopWindow
from os_process_engine.gui.styles import get_app_styles
from os_process_engine.gui.window import MainWindow


@pytest.fixture(scope="module")
def qt_app() -> QApplication:
    """Crea una aplicación Qt sin requerir pantalla física."""
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

    existing = QApplication.instance()

    if isinstance(existing, QApplication):
        return existing

    return QApplication([])


def test_window_initial_state(qt_app: QApplication) -> None:
    """Comprueba el estado inicial."""
    window = MainWindow()

    try:
        assert window.tick_card.value.text() == "0"
        assert window.cpu_card.value.text() == "IDLE"
        assert window.mode_card.value.text() == "USER"
        assert not window.quantum.isEnabled()
        assert window.step_button.isEnabled()
    finally:
        window.close()


def test_window_step_and_reset(qt_app: QApplication) -> None:
    """Comprueba el avance manual y reinicio."""
    window = MainWindow()

    try:
        window.step_button.click()

        assert window.tick_card.value.text() == "1"
        assert window.cpu_card.value.text() == "P1"
        assert window.ready_card.value.text() == "2"

        window.reset_button.click()

        assert window.tick_card.value.text() == "0"
        assert window.cpu_card.value.text() == "IDLE"
    finally:
        window.close()


def test_window_round_robin(qt_app: QApplication) -> None:
    """Comprueba la configuración y ejecución de RR."""
    window = MainWindow()

    try:
        window.algorithm.setCurrentText("Round Robin")
        window.scenario.setCurrentText("rr_quantum")
        window.quantum.setValue(4)

        assert window.quantum.isEnabled()

        for _ in range(31):
            window.step_button.click()

        assert window.tick_card.value.text() == "31"
        assert window.switch_card.value.text() == "12"
        assert window.status.text() == "Simulación finalizada"
        assert not window.step_button.isEnabled()
    finally:
        window.close()


def test_window_layout_resizes_without_overlap(
    qt_app: QApplication,
) -> None:
    """Comprueba la distribución en ventanas grandes y pequeñas."""
    window = MainWindow()

    try:
        window.show()

        for width, height in ((1366, 705), (800, 450)):
            window.resize(width, height)
            qt_app.processEvents()

            assert window.algorithm.geometry().right() < window.scenario.geometry().left()

            assert window.scenario.geometry().right() < window.quantum.geometry().left()

            cards = (
                window.tick_card,
                window.cpu_card,
                window.mode_card,
                window.switch_card,
                window.ready_card,
                window.blocked_card,
            )

            for index, card in enumerate(cards):
                for other in cards[index + 1 :]:
                    assert not card.geometry().intersects(other.geometry())

        scrollbar = window.scroll_area.verticalScrollBar()

        assert scrollbar.maximum() > 0

        window.scroll_area.ensureWidgetVisible(window.queue_status)
        qt_app.processEvents()

        assert scrollbar.value() > 0

    finally:
        window.close()


def test_window_automatic_playback(qt_app: QApplication) -> None:
    """Comprueba la reproducción, pausa y continuación."""
    window = MainWindow()

    try:
        window.speed.setValue(200)

        assert window.timer.interval() == 200

        window.run_button.click()

        assert window.timer.isActive()
        assert not window.step_button.isEnabled()
        assert window.pause_button.isEnabled()
        assert not window.algorithm.isEnabled()

        window.timer.timeout.emit()

        assert window.tick_card.value.text() == "1"

        window.pause_button.click()

        assert not window.timer.isActive()
        assert window.step_button.isEnabled()
        assert window.algorithm.isEnabled()
        assert window.status.text() == "Simulación pausada"

        window.step_button.click()

        assert window.tick_card.value.text() == "2"

        window.run_button.click()

        for _ in range(12):
            window.timer.timeout.emit()

        assert window.tick_card.value.text() == "14"
        assert not window.timer.isActive()
        assert not window.run_button.isEnabled()
        assert window.status.text() == "Simulación finalizada"

    finally:
        window.close()


def test_window_process_table(qt_app: QApplication) -> None:
    """Comprueba los estados y la espera visible en la tabla."""
    window = MainWindow()

    def cell(row: int, column: int) -> str:
        item = window.process_table.item(row, column)
        assert item is not None
        return item.text()

    try:
        assert window.process_table.rowCount() == 3
        assert cell(0, 1) == "NEW"

        for _ in range(5):
            window.step_button.click()

        assert cell(0, 1) == "RUNNING"
        assert cell(0, 3) == "5"
        assert cell(1, 1) == "READY"
        assert cell(1, 5) == "5"
        assert cell(2, 5) == "5"

        for _ in range(9):
            window.step_button.click()

        assert cell(0, 1) == "TERMINATED"
        assert cell(1, 1) == "TERMINATED"
        assert cell(2, 1) == "TERMINATED"

        assert cell(0, 7) == "10"
        assert cell(1, 7) == "12"
        assert cell(2, 7) == "14"

        window.reset_button.click()

        assert cell(0, 1) == "NEW"
        assert cell(1, 5) == "0"

        window.scenario.setCurrentText("starvation")

        assert window.process_table.rowCount() == 6

    finally:
        window.close()


def test_window_reset_stops_timer(qt_app: QApplication) -> None:
    """Comprueba que reiniciar detiene la ejecución automática."""
    window = MainWindow()

    try:
        window.run_button.click()
        window.timer.timeout.emit()

        assert window.tick_card.value.text() == "1"

        window.reset_button.click()

        assert not window.timer.isActive()
        assert window.tick_card.value.text() == "0"
        assert window.run_button.isEnabled()
        assert window.step_button.isEnabled()
        assert not window.pause_button.isEnabled()

    finally:
        window.close()


def test_window_live_performance(qt_app: QApplication) -> None:
    """Comprueba el Gantt y los indicadores de rendimiento."""
    window = MainWindow()

    try:
        assert window.gantt.timeline == ()
        assert window.utilization_card.value.text() == "0.00 %"
        assert window.completed_card.value.text() == "0 / 3"

        window.algorithm.setCurrentText("Round Robin")
        window.scenario.setCurrentText("rr_quantum")
        window.quantum.setValue(4)

        window.step_button.click()

        assert len(window.gantt.timeline) == 1
        assert window.gantt.timeline[0].pid == 1
        assert window.gantt.timeline[0].end_tick == 1

        assert window.utilization_card.value.text() == "100.00 %"

        for _ in range(30):
            window.step_button.click()

        assert window.tick_card.value.text() == "31"

        assert window.utilization_card.value.text() == "77.42 %"
        assert window.overhead_card.value.text() == "22.58 %"
        assert window.throughput_card.value.text() == "0.0968"
        assert window.completed_card.value.text() == "3 / 3"

        assert window.gantt.timeline[-1].end_tick == 31
        assert len(window.gantt.timeline) == 15

        assert "CPU útil: 24 ticks" in window.performance_summary.text()
        assert "Contexto: 7 ticks" in window.performance_summary.text()

        assert not window.gantt.grab().isNull()

        window.reset_button.click()

        assert window.gantt.timeline == ()
        assert window.utilization_card.value.text() == "0.00 %"
        assert window.completed_card.value.text() == "0 / 3"

    finally:
        window.close()


def test_window_advanced_context_cost(qt_app: QApplication) -> None:
    """Comprueba el costo de contexto desde los controles gráficos."""
    window = MainWindow()

    try:
        window.advanced.context_cost.setValue(2)

        for _ in range(18):
            window.step_button.click()

        assert window.tick_card.value.text() == "18"
        assert window.utilization_card.value.text() == "77.78 %"
        assert window.overhead_card.value.text() == "22.22 %"

        window.advanced.context_cost.setValue(-1)

        assert window.tick_card.value.text() == "0"

        window.run_button.click()

        assert not window.advanced.isEnabled()

        window.pause_button.click()

        assert window.advanced.isEnabled()

    finally:
        window.close()


def test_window_advanced_watchdog(qt_app: QApplication) -> None:
    """Comprueba la selección de PID y las alertas visibles."""
    window = MainWindow()

    try:
        window.algorithm.setCurrentText("Round Robin")
        window.scenario.setCurrentText("rr_quantum")

        window.advanced.d_pid.setCurrentText("2")
        window.advanced.d_alert.setValue(3)

        assert window.advanced.d_alert.isEnabled()

        for _ in range(31):
            window.step_button.click()

        assert window.tick_card.value.text() == "31"
        assert "Alertas watchdog: P2" in window.queue_status.text()

        window.advanced.d_pid.setCurrentText("Ninguno")

        assert not window.advanced.d_alert.isEnabled()
        assert window.tick_card.value.text() == "0"

    finally:
        window.close()


def test_desktop_window_toggles_light_and_dark_theme(qt_app: QApplication) -> None:
    """Comprueba el cambio entre tema oscuro y tema claro."""
    window = DesktopWindow()

    try:
        assert window.theme == "dark"
        assert window.theme_button.text() == "Modo claro"

        window.theme_button.click()
        assert window.theme == "light"
        assert window.theme_button.text() == "Modo oscuro"
        assert window.simulation_page.styleSheet() == get_app_styles("light")
        assert window.simulation_page.gantt._theme == "light"
        assert window.comparison_page._theme == "light"

        window.theme_button.click()
        assert window.theme == "dark"
        assert window.theme_button.text() == "Modo claro"
    finally:
        window.close()
