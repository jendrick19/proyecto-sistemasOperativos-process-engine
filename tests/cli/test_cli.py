"""Pruebas de la CLI ``osengine`` y el dashboard ``rich`` (E5-C)."""

from __future__ import annotations

from io import StringIO
from pathlib import Path

import pytest
from rich.console import Console
from typer.testing import CliRunner

from os_process_engine.cli.dashboard import build_dashboard_view, run_with_dashboard
from os_process_engine.cli.main import app
from os_process_engine.engine import SimulationEngine
from os_process_engine.scheduling import FCFSScheduler
from os_process_engine.workloads.generator import ProcessSpec

runner = CliRunner()


def test_cli_run_convoy_y_exportacion(tmp_path: Path) -> None:
    export_dir = tmp_path / "salida"
    result = runner.invoke(
        app,
        [
            "run",
            "--algo",
            "sjf",
            "--scenario",
            "convoy",
            "--export-dir",
            str(export_dir),
        ],
    )
    assert result.exit_code == 0
    assert "Métricas por proceso" in result.output
    assert (export_dir / "processes.csv").exists()
    assert (export_dir / "system.csv").exists()
    assert (export_dir / "gantt.png").read_bytes().startswith(b"\x89PNG\r\n\x1a\n")


def test_cli_run_live_y_watchdog_estado_d() -> None:
    result = runner.invoke(
        app,
        [
            "run",
            "--algo",
            "rr",
            "--scenario",
            "rr_quantum",
            "--quantum",
            "4",
            "--uninterruptible",
            "2",
            "--d-alert",
            "3",
            "--live",
            "--delay",
            "0",
        ],
    )
    assert result.exit_code == 0
    assert "Alertas estado D" in result.output


def test_cli_compare_con_grafica(tmp_path: Path) -> None:
    png_path = tmp_path / "compare.png"
    result = runner.invoke(
        app,
        [
            "compare",
            "--scenario",
            "convoy",
            "--algo",
            "fcfs",
            "--algo",
            "sjf",
            "--export-png",
            str(png_path),
        ],
    )
    assert result.exit_code == 0
    assert "Comparación de algoritmos" in result.output
    assert png_path.read_bytes().startswith(b"\x89PNG\r\n\x1a\n")


def test_cli_ipc_demo_y_stress() -> None:
    ipc_res = runner.invoke(
        app,
        ["ipc-demo", "--producers", "2", "--consumers", "2", "--items", "5"],
    )
    assert ipc_res.exit_code == 0
    assert "Integridad verificada" in ipc_res.output
    assert "OK" in ipc_res.output

    stress_res = runner.invoke(
        app,
        ["stress", "--count", "30", "--kind", "mixed", "--algo", "rr", "--seed", "7"],
    )
    assert stress_res.exit_code == 0
    assert "Estrés completado: 30 procesos" in stress_res.output


@pytest.mark.parametrize(
    "args",
    [
        ["--log-level", "TRACE", "version"],
        ["run", "--algo", "invalido"],
        ["run", "--scenario", "no_existe"],
        ["run", "--algo", "rr", "--quantum", "0"],
        ["stress", "--kind", "desconocido"],
        ["ipc-demo", "--producers", "0"],
    ],
)
def test_cli_rechaza_parametros_invalidos(args: list[str]) -> None:
    result = runner.invoke(app, args)
    assert result.exit_code != 0


def test_dashboard_muestra_estado_y_valida_delay() -> None:
    specs = (
        ProcessSpec(pid=1, arrival_tick=0, cpu_bursts=(2,)),
        ProcessSpec(pid=2, arrival_tick=0, cpu_bursts=(1,)),
    )
    engine = SimulationEngine(FCFSScheduler(), specs)
    panel = build_dashboard_view(engine, "FCFS", [1, 2])
    assert panel.title == "OS-ProcessEngine — Dashboard en vivo"

    out = Console(file=StringIO(), width=120, color_system=None)
    result = run_with_dashboard(engine, "FCFS", pids=[1, 2], console=out, tick_delay=0.0)
    assert result.elapsed_ticks == 3

    with pytest.raises(ValueError, match="tick_delay"):
        run_with_dashboard(
            SimulationEngine(FCFSScheduler(), specs),
            "FCFS",
            pids=[1, 2],
            tick_delay=-0.1,
        )
