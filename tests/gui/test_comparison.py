"""Pruebas de comparación gráfica y navegación."""

import os

import pytest

pytest.importorskip("PySide6.QtWidgets")

from PySide6.QtWidgets import QApplication

from os_process_engine.gui.comparison import (
    ComparisonPage,
    compare_algorithms,
)
from os_process_engine.gui.main import DesktopWindow


@pytest.fixture(scope="module")
def qt_app() -> QApplication:
    """Crea una aplicación Qt para las pruebas."""
    os.environ.setdefault(
        "QT_QPA_PLATFORM",
        "offscreen",
    )

    existing = QApplication.instance()

    if isinstance(existing, QApplication):
        return existing

    return QApplication([])


def test_compare_all_algorithms() -> None:
    """Comprueba los resultados del escenario convoy."""
    results = compare_algorithms("convoy")

    assert len(results) == 6

    for result in results.values():
        assert result.elapsed_ticks == 14
        assert result.system.completed_processes == 3
        assert result.system.cpu_utilization == 100.0

    assert results["FCFS"].collector.average_waiting_time == pytest.approx(22 / 3)

    assert results["SJF"].collector.average_waiting_time == pytest.approx(2.0)

    assert results["SRTF"].collector.average_waiting_time == pytest.approx(2.0)


def test_comparison_page(
    qt_app: QApplication,
) -> None:
    """Comprueba la tabla y la gráfica comparativa."""
    page = ComparisonPage()

    try:
        assert page.table.rowCount() == 0

        page.compare_button.click()

        assert len(page.results) == 6
        assert page.table.rowCount() == 6
        assert page.table.columnCount() == 9

        item = page.table.item(0, 2)

        assert item is not None
        assert item.text() == "7.33"

        assert not page.chart.pixmap().isNull()

        assert "Comparación finalizada correctamente" in page.status.text()

        page.context_cost.setValue(2)

        assert page.table.rowCount() == 0
        assert page.results == {}

        page.compare_button.click()

        assert page.results["FCFS"].elapsed_ticks == 18

        assert page.results["FCFS"].system.context_switch_ticks == 4

    finally:
        page.close()


def test_desktop_preserves_simulation(
    qt_app: QApplication,
) -> None:
    """Comprueba la navegación sin perder la simulación."""
    window = DesktopWindow()

    try:
        assert window.tabs.count() == 3

        assert window.tabs.tabText(0) == "Simulación"
        assert window.tabs.tabText(1) == "Comparación"
        assert window.tabs.tabText(2) == "IPC"

        window.simulation_page.step_button.click()

        assert window.simulation_page.tick_card.value.text() == "1"

        window.tabs.setCurrentIndex(1)

        window.comparison_page.compare_button.click()

        assert window.comparison_page.table.rowCount() == 6

        window.tabs.setCurrentIndex(2)

        assert window.tabs.currentWidget() is window.ipc_page

        window.tabs.setCurrentIndex(0)

        assert window.simulation_page.tick_card.value.text() == "1"

        window.tabs.setCurrentIndex(1)

        assert window.comparison_page.table.rowCount() == 6

    finally:
        window.close()


def test_custom_navigation_buttons(
    qt_app: QApplication,
) -> None:
    """Comprueba los tres botones de navegación."""
    window = DesktopWindow()

    try:
        window.show()
        qt_app.processEvents()

        simulation = window.navigation.button(0)
        comparison = window.navigation.button(1)
        ipc = window.navigation.button(2)

        assert simulation is not None
        assert comparison is not None
        assert ipc is not None

        assert window.tabs.tabBar().isHidden()
        assert simulation.isChecked()

        comparison.click()

        assert window.tabs.currentIndex() == 1
        assert comparison.isChecked()
        assert not simulation.isChecked()

        ipc.click()

        assert window.tabs.currentIndex() == 2
        assert ipc.isChecked()
        assert not comparison.isChecked()

        simulation.click()

        assert window.tabs.currentIndex() == 0
        assert simulation.isChecked()
        assert not ipc.isChecked()

        window.tabs.setCurrentIndex(1)

        assert comparison.isChecked()

    finally:
        window.close()


def test_comparison_chart_fits_on_resize(
    qt_app: QApplication,
) -> None:
    """Comprueba que la gráfica completa se ajuste al espacio."""
    page = ComparisonPage()

    try:
        page.resize(1200, 680)
        page.show()

        qt_app.processEvents()

        page.compare_button.click()

        for width, height in (
            (1200, 680),
            (800, 480),
            (1366, 705),
        ):
            page.resize(width, height)

            qt_app.processEvents()

            pixmap = page.chart.pixmap()
            available = page.chart.contentsRect()

            assert not pixmap.isNull()

            assert pixmap.width() <= available.width()
            assert pixmap.height() <= available.height()

            assert pixmap.width() / pixmap.height() == pytest.approx(
                13 / 7,
                rel=0.02,
            )

        assert page.chart.height() >= 500

        page.context_cost.setValue(2)

        assert page.results == {}
        assert page.chart.pixmap().isNull()
        assert page.chart.height() == 120

    finally:
        page.close()
