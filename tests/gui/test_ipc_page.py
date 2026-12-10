"""Pruebas de la interfaz gráfica de IPC."""

import os
import time

import pytest

pytest.importorskip("PySide6.QtWidgets")

from PySide6.QtWidgets import QApplication

from os_process_engine.gui.ipc_page import IPCPage
from os_process_engine.gui.main import DesktopWindow
from os_process_engine.ipc import IPCDemoError, IPCDemoResult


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


def _await_completion(
    page: IPCPage,
    app: QApplication,
) -> None:
    """Procesa eventos Qt hasta finalizar la demostración."""
    deadline = time.monotonic() + 25.0

    while page.is_busy and time.monotonic() < deadline:
        app.processEvents()
        time.sleep(0.01)

    app.processEvents()

    assert not page.is_busy, "La demostración IPC no finalizó dentro del plazo."


def test_ipc_configuration(
    qt_app: QApplication,
) -> None:
    """Comprueba la configuración inicial de IPC."""
    page = IPCPage()

    try:
        assert page.producers.value() == 3
        assert page.consumers.value() == 2
        assert page.items.value() == 1000

        assert page.result is None
        assert page.run_button.isEnabled()
        assert not page.is_busy

        page.producers.setValue(2)
        page.consumers.setValue(1)
        page.items.setValue(50)

        assert "Mensajes esperados: 100" in page.expected.text()

        assert "Procesos trabajadores: 3" in page.expected.text()

    finally:
        page.close()


@pytest.mark.timeout(45)
def test_ipc_real_execution(
    qt_app: QApplication,
) -> None:
    """Ejecuta procesos IPC reales desde la ventana principal."""
    window = DesktopWindow()
    page = window.ipc_page

    try:
        window.show()
        qt_app.processEvents()

        navigation = window.navigation.button(2)

        assert navigation is not None

        navigation.click()

        assert window.tabs.currentWidget() is page

        page.producers.setValue(2)
        page.consumers.setValue(2)
        page.items.setValue(50)
        page.capacity.setValue(4)
        page.timeout.setValue(10)

        page.run_button.click()

        assert page.is_busy
        assert not page.run_button.isEnabled()
        assert not page.producers.isEnabled()

        assert not window.close()

        assert window.tabs.currentWidget() is page

        _await_completion(page, qt_app)

        result = page.result

        assert result is not None

        assert result.total_sent == 100
        assert result.total_received == 100
        assert result.unique_items == 100
        assert result.duplicates == 0
        assert result.missing == 0
        assert result.pipe_acks == 4
        assert result.orphans_terminated == 0
        assert result.integrity_ok

        assert page.sent_card.value.text() == "100"
        assert page.received_card.value.text() == "100"
        assert page.integrity_card.value.text() == "OK"

        assert page.run_button.isEnabled()
        assert page.producers.isEnabled()

        page.items.setValue(60)

        assert page.result is None
        assert page.sent_card.value.text() == "—"

    finally:
        if page.is_busy:
            _await_completion(page, qt_app)

        window.close()


def test_ipc_error_handling(
    qt_app: QApplication,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Comprueba que la GUI pueda presentar un error IPC."""

    def fail_demo(
        **_kwargs: object,
    ) -> IPCDemoResult:
        raise IPCDemoError("Fallo controlado de prueba")

    monkeypatch.setattr(
        "os_process_engine.gui.ipc_page.run_ipc_demo",
        fail_demo,
    )

    page = IPCPage()

    try:
        page.run_button.click()

        _await_completion(page, qt_app)

        assert page.result is None
        assert not page.is_busy
        assert page.run_button.isEnabled()

        assert "Error IPC" in page.status.text()

        assert "Fallo controlado de prueba" in page.status.text()

    finally:
        if page.is_busy:
            _await_completion(page, qt_app)

        page.close()
