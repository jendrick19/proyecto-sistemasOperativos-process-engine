"""Pruebas de la CLI ``osengine`` y el dashboard ``rich`` (E5-C)."""

from __future__ import annotations

import re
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


def test_cli_run_medium_term() -> None:
    result = runner.invoke(
        app,
        [
            "run",
            "--algo",
            "fcfs",
            "--scenario",
            "convoy",
            "--max-ready",
            "1",
        ],
    )

    assert result.exit_code == 0
    assert "Suspensión a mediano plazo" in result.output
    assert "Ticks suspendido" in result.output

    assert re.search(
        r"│\s*3\s*│\s*10\s*│",
        result.output,
    )


def test_cli_medium_term_disabled() -> None:
    result = runner.invoke(
        app,
        ["run", "--algo", "fcfs", "--scenario", "convoy"],
    )

    assert result.exit_code == 0
    assert "Suspensión a mediano plazo" not in result.output


def test_cli_rejects_invalid_max_ready() -> None:
    result = runner.invoke(
        app,
        ["run", "--max-ready", "0"],
    )

    assert result.exit_code != 0
    assert "max_ready" in result.output


def test_dashboard_shows_suspended_processes() -> None:
    specs = (
        ProcessSpec(pid=1, arrival_tick=0, cpu_bursts=(10,)),
        ProcessSpec(pid=2, arrival_tick=0, cpu_bursts=(2,)),
        ProcessSpec(pid=3, arrival_tick=0, cpu_bursts=(2,)),
    )

    engine = SimulationEngine(
        FCFSScheduler(),
        specs,
        max_ready=1,
    )

    engine.step()

    output = StringIO()
    console = Console(
        file=output,
        width=120,
        color_system=None,
    )

    console.print(build_dashboard_view(engine, "FCFS", [1, 2, 3]))

    rendered = output.getvalue()

    assert "Suspendidos: P3" in rendered
    assert "SUSPENDED_READY" in rendered


def test_cli_shows_syscall_history() -> None:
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
            "--show-syscalls",
        ],
    )

    assert result.exit_code == 0
    assert "Cambios de modo: 12" in result.output
    assert "Historial de transiciones USER/KERNEL" in result.output
    assert "syscall:read" in result.output
    assert "return:read" in result.output
    assert "syscall:exit" in result.output
    assert "return:exit" in result.output


def test_cli_syscall_history_disabled_by_default() -> None:
    result = runner.invoke(
        app,
        ["run", "--algo", "fcfs", "--scenario", "convoy"],
    )

    assert result.exit_code == 0
    assert "Cambios de modo: 6" in result.output
    assert "Historial de transiciones USER/KERNEL" not in result.output


def test_dashboard_shows_cpu_mode_and_last_transition() -> None:
    specs = (
        ProcessSpec(
            pid=1,
            arrival_tick=0,
            cpu_bursts=(2, 1),
            io_bursts=(3,),
        ),
    )

    engine = SimulationEngine(FCFSScheduler(), specs)

    output = StringIO()
    console = Console(
        file=output,
        width=120,
        color_system=None,
    )

    console.print(build_dashboard_view(engine, "FCFS", [1]))

    initial = output.getvalue()

    assert "Modo CPU: USER" in initial
    assert "Cambios de modo: 0" in initial
    assert "Última transición: ninguna" in initial

    engine.step()
    engine.step()

    output.seek(0)
    output.truncate(0)

    console.print(build_dashboard_view(engine, "FCFS", [1]))

    rendered = output.getvalue()

    assert "Modo CPU: USER" in rendered
    assert "Cambios de modo: 2" in rendered
    assert "KERNEL -> USER" in rendered
    assert "return:read" in rendered
    assert "WAITING" in rendered


def test_dashboard_distinguishes_idle_and_context_switch() -> None:
    """Distingue CPU ociosa, ejecución y cambio de contexto."""
    specs = (
        ProcessSpec(pid=1, arrival_tick=0, cpu_bursts=(2,)),
        ProcessSpec(pid=2, arrival_tick=0, cpu_bursts=(1,)),
    )

    engine = SimulationEngine(
        FCFSScheduler(),
        specs,
        context_switch_ticks=2,
    )

    output = StringIO()
    console = Console(file=output, width=120, color_system=None)

    console.print(build_dashboard_view(engine, "FCFS", [1, 2]))

    assert "CPU: IDLE" in output.getvalue()
    assert engine.incoming_pid is None

    engine.step()

    assert engine.running_pid == 1
    assert engine.waiting_ticks_for(2) == 1

    output.seek(0)
    output.truncate(0)

    console.print(build_dashboard_view(engine, "FCFS", [1, 2]))

    assert "CPU: PID 1" in output.getvalue()

    engine.step()
    engine.step()

    assert engine.running_pid is None
    assert engine.incoming_pid == 2
    assert engine.waiting_ticks_for(2) == 3

    output.seek(0)
    output.truncate(0)

    console.print(build_dashboard_view(engine, "FCFS", [1, 2]))

    assert "CPU: CS -> PID 2" in output.getvalue()

    engine.step()

    assert engine.running_pid == 2
    assert engine.incoming_pid is None
    assert engine.waiting_ticks_for(2) == 4

    engine.run()

    assert engine.waiting_ticks_for(2) == 4
    assert engine.process(2).waiting_ticks == 4


def test_live_waiting_excludes_suspended_ticks() -> None:
    """La espera en READY no incluye el tiempo suspendido."""
    specs = (
        ProcessSpec(pid=1, arrival_tick=0, cpu_bursts=(10,)),
        ProcessSpec(pid=2, arrival_tick=0, cpu_bursts=(2,)),
        ProcessSpec(pid=3, arrival_tick=0, cpu_bursts=(2,)),
    )

    engine = SimulationEngine(
        FCFSScheduler(),
        specs,
        max_ready=1,
    )

    engine.step()

    assert engine.waiting_ticks_for(2) == 1
    assert engine.suspended_pids == (3,)
    assert engine.waiting_ticks_for(3) == 0

    result = engine.run()

    assert engine.waiting_ticks_for(3) == 2
    assert dict(result.suspended_ready_ticks)[3] == 10
