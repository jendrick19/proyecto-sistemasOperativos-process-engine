"""Pruebas de escritura manual de parámetros avanzados."""

import os

import pytest

pytest.importorskip("PySide6.QtWidgets")

from PySide6.QtCore import Qt
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QSpinBox

from os_process_engine.gui.window import MainWindow


@pytest.fixture(scope="module")
def qt_app() -> QApplication:
    """Crea una aplicación Qt sin pantalla física."""
    os.environ.setdefault(
        "QT_QPA_PLATFORM",
        "offscreen",
    )

    existing = QApplication.instance()

    if isinstance(existing, QApplication):
        return existing

    return QApplication([])


def _type_number(
    control: QSpinBox,
    value: str,
) -> None:
    """Introduce un valor mediante eventos de teclado."""
    assert control.isEnabled()
    assert not control.isReadOnly()

    editor = control.lineEdit()

    assert editor is not None

    editor.setFocus()
    editor.selectAll()

    QTest.keyClicks(editor, value)
    QTest.keyClick(editor, Qt.Key.Key_Return)

    assert control.value() == int(value)


def test_context_cost_keyboard_input(
    qt_app: QApplication,
) -> None:
    """Comprueba la escritura del costo de contexto."""
    window = MainWindow()

    try:
        window.show()
        window.advanced.show()
        qt_app.processEvents()

        control = window.advanced.context_cost

        assert control.value() == -1

        _type_number(control, "2")

        assert window.advanced.options().context_switch_ticks == 2

        for _ in range(18):
            window.step_button.click()

        assert window.tick_card.value.text() == "18"

        assert window.utilization_card.value.text() == "77.78 %"

        assert window.overhead_card.value.text() == "22.22 %"

    finally:
        window.close()


def test_ready_limit_keyboard_input(
    qt_app: QApplication,
) -> None:
    """Comprueba la escritura del límite READY."""
    window = MainWindow()

    try:
        window.show()
        window.advanced.show()
        qt_app.processEvents()

        control = window.advanced.max_ready

        assert control.value() == 0

        _type_number(control, "1")

        assert window.advanced.options().max_ready == 1

        window.step_button.click()

        assert window.tick_card.value.text() == "1"

        assert "Suspendidos: P3" in window.queue_status.text()

        _type_number(control, "0")

        assert window.advanced.options().max_ready is None

        assert window.tick_card.value.text() == "0"

    finally:
        window.close()
