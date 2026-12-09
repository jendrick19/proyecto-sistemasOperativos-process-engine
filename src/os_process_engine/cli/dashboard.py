"""Dashboard en vivo con Rich para observar colas, estados y métricas (E5-C)."""

from __future__ import annotations

import time
from collections.abc import Iterable

from rich.console import Console, Group
from rich.live import Live
from rich.panel import Panel
from rich.table import Table
from rich.text import Text

from os_process_engine.core.states import ProcessState
from os_process_engine.engine import SimulationEngine, SimulationResult

_DEFAULT_REFRESH_PER_SECOND = 12.0

_STATE_STYLES: dict[ProcessState, str] = {
    ProcessState.NEW: "dim",
    ProcessState.READY: "cyan",
    ProcessState.RUNNING: "bold green",
    ProcessState.WAITING: "yellow",
    ProcessState.UNINTERRUPTIBLE_SLEEP: "bold red",
    ProcessState.SUSPENDED_READY: "magenta",
    ProcessState.SUSPENDED_BLOCKED: "red",
    ProcessState.TERMINATED: "dim white",
}


def build_dashboard_view(
    engine: SimulationEngine,
    scheduler_name: str,
    pids: Iterable[int],
) -> Panel:
    """Construye la vista instantánea del estado actual de la simulación."""
    pid_list = sorted(pids)
    running = engine.running_pid
    incoming = engine.incoming_pid

    if running is not None:
        cpu_text = f"[bold green]PID {running}[/]"
    elif incoming is not None:
        cpu_text = f"[bold magenta]CS -> PID {incoming}[/]"
    else:
        cpu_text = "[yellow]IDLE[/]"
    ready_str = ", ".join(f"P{pid}" for pid in engine.ready_pids) or "vacía"
    blocked_str = ", ".join(f"P{pid}" for pid in engine.blocked_pids) or "ninguno"
    suspended_str = ", ".join(f"P{pid}" for pid in engine.suspended_pids) or "ninguno"

    header = Text.from_markup(
        f"Planificador: [bold cyan]{scheduler_name}[/]  |  "
        f"Tick: [bold]{engine.now}[/]  |  "
        f"CPU: {cpu_text}\n"
        f"Modo CPU: [bold]{engine.cpu_mode.value}[/]  |  "
        f"Cambios de modo: [bold]{engine.mode_switches}[/]\n"
        f"Cola READY: [cyan]{ready_str}[/]  |  "
        f"Bloqueados E/S: [yellow]{blocked_str}[/]\n"
        f"Suspendidos: [magenta]{suspended_str}[/]"
    )

    last = engine.last_mode_transition

    if last is None:
        header.append("\nÚltima transición: ninguna")
    else:
        header.append(
            f"\nÚltima transición: {last.from_mode.value} -> "
            f"{last.to_mode.value} | {last.reason} | "
            f"PID {last.pid} | Tick {last.tick}"
        )

    table = Table(expand=True, header_style="bold cyan")
    table.add_column("PID", justify="right")
    table.add_column("Estado")
    table.add_column("Prio", justify="right")
    table.add_column("CPU rest.", justify="right")
    table.add_column("E/S pend.", justify="right")
    table.add_column("Espera", justify="right")
    table.add_column("Inicio", justify="right")
    table.add_column("Fin", justify="right")

    for pid in pid_list:
        pcb = engine.process(pid)
        style = _STATE_STYLES.get(pcb.state, "")
        table.add_row(
            str(pcb.pid),
            f"[{style}]{pcb.state.value}[/{style}]",
            str(pcb.priority),
            str(pcb.remaining_burst),
            str(pcb.pending_io_ticks),
            str(engine.waiting_ticks_for(pid)),
            "-" if pcb.start_tick is None else str(pcb.start_tick),
            "-" if pcb.finish_tick is None else str(pcb.finish_tick),
        )

    return Panel(
        Group(header, table),
        title="OS-ProcessEngine — Dashboard en vivo",
        border_style="blue",
    )


def run_with_dashboard(
    engine: SimulationEngine,
    scheduler_name: str,
    *,
    pids: Iterable[int],
    console: Console | None = None,
    tick_delay: float = 0.03,
) -> SimulationResult:
    """Ejecuta el motor tick a tick actualizando el dashboard ``rich.Live``."""
    if isinstance(tick_delay, bool) or not isinstance(tick_delay, int | float) or tick_delay < 0:
        raise ValueError(f"tick_delay debe ser >= 0 (se recibió {tick_delay!r})")

    pid_tuple = tuple(pids)
    target_console = console if console is not None else Console()

    with Live(
        build_dashboard_view(engine, scheduler_name, pid_tuple),
        console=target_console,
        refresh_per_second=_DEFAULT_REFRESH_PER_SECOND,
    ) as live:
        while not engine.finished:
            engine.step()
            live.update(build_dashboard_view(engine, scheduler_name, pid_tuple))
            if tick_delay > 0:
                time.sleep(tick_delay)

    return engine.result()
