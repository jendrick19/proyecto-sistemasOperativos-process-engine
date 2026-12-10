"""Pruebas de exportación de resultados desde la GUI."""

import csv
import os
from pathlib import Path

import pytest

pytest.importorskip("PySide6.QtWidgets")

from PySide6.QtWidgets import (
    QApplication,
    QFileDialog,
    QMessageBox,
)

from os_process_engine.gui.comparison import (
    compare_algorithms,
)
from os_process_engine.gui.exports import (
    export_comparison,
    export_ipc,
    export_simulation,
)
from os_process_engine.gui.main import DesktopWindow
from os_process_engine.gui.simulation import (
    SimulationOptions,
    create_engine,
)
from os_process_engine.ipc import IPCDemoResult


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


def _read_csv(
    path: Path,
) -> list[dict[str, str]]:
    """Lee un archivo CSV exportado."""
    with path.open(
        encoding="utf-8-sig",
        newline="",
    ) as stream:
        return list(csv.DictReader(stream))


def _assert_png(path: Path) -> None:
    """Comprueba la firma de una imagen PNG."""
    assert path.read_bytes().startswith(b"\x89PNG\r\n\x1a\n")


@pytest.fixture
def ipc_result() -> IPCDemoResult:
    """Construye un resultado conocido para probar la exportación."""
    return IPCDemoResult(
        producers=2,
        consumers=2,
        items_per_producer=50,
        total_sent=100,
        total_received=100,
        unique_items=100,
        duplicates=0,
        missing=0,
        pipe_acks=4,
        orphans_terminated=0,
        elapsed_ms=250.0,
        integrity_ok=True,
    )


def test_export_simulation(
    tmp_path: Path,
) -> None:
    """Comprueba las métricas, el Gantt y las trazas exportadas."""
    engine = create_engine(
        "FCFS",
        "convoy",
        options=SimulationOptions(
            max_ready=1,
        ),
    )

    result = engine.run()

    destination = export_simulation(
        result,
        tmp_path,
    )

    assert {path.name for path in destination.iterdir()} == {
        "processes.csv",
        "system.csv",
        "gantt.png",
        "syscalls.csv",
        "suspension.csv",
    }

    processes = _read_csv(destination / "processes.csv")

    assert len(processes) == 3

    system = _read_csv(destination / "system.csv")[0]

    assert int(system["elapsed_ticks"]) == 14
    assert int(system["completed_processes"]) == 3

    assert float(system["cpu_utilization"]) == pytest.approx(100.0)

    transitions = _read_csv(destination / "syscalls.csv")

    assert len(transitions) == 6

    assert transitions[0]["reason"] == "syscall:exit"
    assert transitions[0]["from_mode"] == "USER"
    assert transitions[0]["to_mode"] == "KERNEL"

    suspension = _read_csv(destination / "suspension.csv")

    suspended = {int(row["pid"]): int(row["suspended_ready_ticks"]) for row in suspension}

    assert suspended[3] == 10

    _assert_png(destination / "gantt.png")

    second_destination = export_simulation(
        result,
        tmp_path,
    )

    assert second_destination != destination


def test_export_comparison(
    tmp_path: Path,
) -> None:
    """Comprueba el reporte comparativo de los seis algoritmos."""
    results = compare_algorithms("convoy")

    destination = export_comparison(
        results,
        tmp_path,
    )

    rows = _read_csv(destination / "comparison.csv")

    assert len(rows) == 6

    algorithms = {row["algorithm"]: row for row in rows}

    assert float(algorithms["FCFS"]["average_waiting_time"]) == pytest.approx(22 / 3)

    assert float(algorithms["SJF"]["average_waiting_time"]) == pytest.approx(2.0)

    assert float(algorithms["SRTF"]["average_waiting_time"]) == pytest.approx(2.0)

    _assert_png(destination / "comparison.png")


def test_export_ipc(
    tmp_path: Path,
    ipc_result: IPCDemoResult,
) -> None:
    """Comprueba la exportación de indicadores IPC."""
    destination = export_ipc(
        ipc_result,
        tmp_path,
    )

    row = _read_csv(destination / "ipc.csv")[0]

    assert row["total_sent"] == "100"
    assert row["total_received"] == "100"
    assert row["unique_items"] == "100"

    assert row["duplicates"] == "0"
    assert row["missing"] == "0"
    assert row["pipe_acks"] == "4"
    assert row["orphans_terminated"] == "0"
    assert row["integrity_ok"] == "True"


def test_desktop_export_current_page(
    qt_app: QApplication,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    ipc_result: IPCDemoResult,
) -> None:
    """Comprueba las exportaciones desde la navegación principal."""
    warnings: list[str] = []
    confirmations: list[str] = []

    def warning(
        *args: object,
    ) -> QMessageBox.StandardButton:
        warnings.append(str(args[-1]))

        return QMessageBox.StandardButton.Ok

    def information(
        *args: object,
    ) -> QMessageBox.StandardButton:
        confirmations.append(str(args[-1]))

        return QMessageBox.StandardButton.Ok

    monkeypatch.setattr(
        QFileDialog,
        "getExistingDirectory",
        lambda *_args: str(tmp_path),
    )

    monkeypatch.setattr(
        QMessageBox,
        "warning",
        warning,
    )

    monkeypatch.setattr(
        QMessageBox,
        "information",
        information,
    )

    window = DesktopWindow()

    try:
        window.export_button.click()

        assert len(warnings) == 1
        assert not list(tmp_path.iterdir())

        for _ in range(14):
            window.simulation_page.step_button.click()

        window.export_button.click()

        simulation_dirs = list(tmp_path.glob("simulacion-*"))

        assert len(simulation_dirs) == 1

        assert (simulation_dirs[0] / "system.csv").exists()

        window.tabs.setCurrentIndex(1)

        window.comparison_page.compare_button.click()
        window.export_button.click()

        comparison_dirs = list(tmp_path.glob("comparacion-*"))

        assert len(comparison_dirs) == 1

        assert (comparison_dirs[0] / "comparison.csv").exists()

        window.tabs.setCurrentIndex(2)

        window.export_button.click()

        assert len(warnings) == 2

        window.ipc_page.result = ipc_result

        window.export_button.click()

        ipc_dirs = list(tmp_path.glob("ipc-*"))

        assert len(ipc_dirs) == 1

        assert (ipc_dirs[0] / "ipc.csv").exists()

        assert len(confirmations) == 3

    finally:
        window.close()
