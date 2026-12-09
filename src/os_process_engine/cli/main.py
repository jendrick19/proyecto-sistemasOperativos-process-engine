"""Punto de entrada de la CLI: ``osengine`` (E5-C)."""

from __future__ import annotations

import time
from pathlib import Path
from typing import Annotated

import typer
from rich.console import Console
from rich.table import Table

from os_process_engine import __version__
from os_process_engine.cli.dashboard import run_with_dashboard
from os_process_engine.engine import SimulationEngine, SimulationError, SimulationResult
from os_process_engine.ipc.demo import IPCDemoError, run_ipc_demo
from os_process_engine.logging_config import configure_logging
from os_process_engine.metrics.charts import export_comparison_png, export_gantt_png
from os_process_engine.metrics.collector import MetricsCollector
from os_process_engine.metrics.report import export_process_csv, export_system_csv, render_report
from os_process_engine.scheduling import (
    FCFSScheduler,
    MLFQScheduler,
    PriorityScheduler,
    RoundRobinScheduler,
    Scheduler,
    SchedulerError,
    SJFScheduler,
    SRTFScheduler,
)
from os_process_engine.workloads.generator import (
    BUILTIN_SCENARIOS,
    GenerationSpec,
    Scenario,
    WorkloadError,
    WorkloadKind,
    generate_workload,
    load_builtin_scenario,
    load_scenario,
)

SUPPORTED_ALGOS: tuple[str, ...] = ("fcfs", "sjf", "srtf", "priority", "rr", "mlfq")

app = typer.Typer(help="OS-ProcessEngine: simulador de procesos, planificación de CPU e IPC.")
_console = Console()


def _build_scheduler(
    algo: str,
    *,
    quantum: int = 4,
    aging: int | None = None,
    preemptive: bool = False,
) -> Scheduler:
    key = algo.strip().lower()
    if key == "fcfs":
        return FCFSScheduler()
    if key == "sjf":
        return SJFScheduler()
    if key == "srtf":
        return SRTFScheduler()
    if key == "priority":
        return PriorityScheduler(preemptive=preemptive, aging_interval=aging)
    if key == "rr":
        return RoundRobinScheduler(quantum=quantum)
    if key == "mlfq":
        return MLFQScheduler()
    raise typer.BadParameter(
        f"Algoritmo inválido {algo!r}. Opciones válidas: {', '.join(SUPPORTED_ALGOS)}"
    )


def _resolve_scenario(target: str) -> Scenario:
    if target in BUILTIN_SCENARIOS:
        return load_builtin_scenario(target)
    path = Path(target)
    if path.exists():
        return load_scenario(path)
    raise typer.BadParameter(
        f"Escenario no encontrado: {target!r}. "
        f"Use uno integrado ({', '.join(BUILTIN_SCENARIOS)}) o una ruta .toml válida."
    )


def _export_run_artifacts(result: SimulationResult, export_dir: Path) -> None:
    export_dir.mkdir(parents=True, exist_ok=True)
    export_process_csv(result.collector, export_dir / "processes.csv")
    export_system_csv(result.collector, result.elapsed_ticks, export_dir / "system.csv")
    export_gantt_png(result.timeline, export_dir / "gantt.png")


@app.callback()
def main(
    log_level: Annotated[
        str,
        typer.Option("--log-level", help="Nivel de logging (DEBUG, INFO, WARNING, ERROR)."),
    ] = "WARNING",
) -> None:
    """OS-ProcessEngine: simulador del subsistema de procesos."""
    try:
        configure_logging(log_level)
    except ValueError as exc:
        raise typer.BadParameter(str(exc), param_hint="--log-level") from exc


@app.command()
def version() -> None:
    """Muestra la versión instalada."""
    typer.echo(f"OS-ProcessEngine v{__version__}")


@app.command()
def run(  # noqa: PLR0913 - opciones explícitas de la CLI Typer
    *,
    algo: Annotated[
        str, typer.Option("--algo", help="Algoritmo: fcfs, sjf, srtf, priority, rr, mlfq.")
    ] = "rr",
    scenario: Annotated[
        str,
        typer.Option("--scenario", help="Escenario integrado o ruta a archivo .toml."),
    ] = "convoy",
    quantum: Annotated[int, typer.Option("--quantum", help="Quantum para Round Robin.")] = 4,
    cs_cost: Annotated[
        int | None,
        typer.Option("--cs-cost", help="Sobrescribe context_switch_ticks del escenario."),
    ] = None,
    aging: Annotated[
        int | None,
        typer.Option("--aging", help="Intervalo de aging para Priority."),
    ] = None,
    preemptive: Annotated[
        bool,
        typer.Option("--preemptive/--no-preemptive", help="Modo apropiativo en Priority."),
    ] = False,
    uninterruptible: Annotated[
        list[int] | None,
        typer.Option(
            "--uninterruptible", help="PID cuya E/S usa UNINTERRUPTIBLE_SLEEP (estado D)."
        ),
    ] = None,
    d_alert: Annotated[
        int | None,
        typer.Option("--d-alert", help="Umbral de ticks para alerta watchdog en estado D."),
    ] = None,
    max_ready: Annotated[
        int | None,
        typer.Option(
            "--max-ready",
            help="Límite de la cola READY; activa la suspensión.",
        ),
    ] = None,
    show_syscalls: Annotated[
        bool,
        typer.Option(
            "--show-syscalls",
            help="Muestra el historial de transiciones USER/KERNEL.",
        ),
    ] = False,
    live: Annotated[
        bool,
        typer.Option("--live/--no-live", help="Muestra el dashboard Rich en vivo."),
    ] = False,
    delay: Annotated[
        float,
        typer.Option("--delay", help="Pausa en segundos por tick cuando --live está activo."),
    ] = 0.03,
    export_dir: Annotated[
        Path | None,
        typer.Option("--export-dir", help="Directorio para exportar CSVs y diagrama de Gantt."),
    ] = None,
) -> None:
    """Ejecuta una simulación sobre un escenario y muestra el reporte de métricas."""
    try:
        loaded = _resolve_scenario(scenario)
        effective_aging = aging if aging is not None else loaded.aging_interval
        scheduler = _build_scheduler(
            algo,
            quantum=quantum,
            aging=effective_aging,
            preemptive=preemptive,
        )
        specs = loaded.build_processes()
        effective_cs = cs_cost if cs_cost is not None else loaded.context_switch_ticks
        engine = SimulationEngine(
            scheduler,
            specs,
            context_switch_ticks=effective_cs,
            uninterruptible_pids=uninterruptible or (),
            d_state_alert_ticks=d_alert,
            max_ready=max_ready,
        )
        result = (
            run_with_dashboard(
                engine,
                scheduler.name,
                pids=[spec.pid for spec in specs],
                console=_console,
                tick_delay=delay,
            )
            if live
            else engine.run()
        )
    except (WorkloadError, SchedulerError, SimulationError, ValueError, TypeError) as exc:
        _console.print(f"[bold red]Error:[/] {exc}")
        raise typer.Exit(code=1) from exc

    render_report(result.collector, result.elapsed_ticks, _console)
    _console.print(
        f"Cambios de contexto: [bold]{result.context_switches}[/]  |  "
        f"Desalojos: [bold]{result.preemptions}[/]  |  "
        f"Costo real CS: [bold]{result.context_switch_real_ns} ns[/]"
    )

    _console.print(f"Cambios de modo: [bold]{len(result.mode_transitions)}[/]")

    if show_syscalls:
        transitions = Table(
            title="Historial de transiciones USER/KERNEL",
            header_style="bold cyan",
        )

        transitions.add_column("Tick", justify="right")
        transitions.add_column("PID", justify="right")
        transitions.add_column("Desde")
        transitions.add_column("Hasta")
        transitions.add_column("Motivo")

        for event in result.mode_transitions:
            transitions.add_row(
                str(event.tick),
                str(event.pid),
                event.from_mode.value,
                event.to_mode.value,
                event.reason,
            )

        _console.print(transitions)

    if max_ready is not None:
        suspension = Table(title="Suspensión a mediano plazo")
        suspension.add_column("PID", justify="right")
        suspension.add_column("Ticks suspendido", justify="right")

        for pid, ticks in result.suspended_ready_ticks:
            suspension.add_row(str(pid), str(ticks))

        if result.suspended_ready_ticks:
            _console.print(suspension)
        else:
            _console.print("Suspensión a mediano plazo: ningún proceso suspendido.")

    if result.d_state_alerts:
        _console.print(f"[yellow]Alertas estado D (watchdog): PIDs {result.d_state_alerts}[/]")
    if export_dir is not None:
        _export_run_artifacts(result, export_dir)
        _console.print(f"Reportes y Gantt exportados en: [cyan]{export_dir}[/]")


@app.command()
def compare(
    scenario: Annotated[
        str,
        typer.Option("--scenario", help="Escenario integrado o ruta a archivo .toml."),
    ] = "convoy",
    algos: Annotated[
        list[str] | None,
        typer.Option("--algo", help="Algoritmos a comparar (repetible)."),
    ] = None,
    quantum: Annotated[int, typer.Option("--quantum", help="Quantum para Round Robin.")] = 4,
    cs_cost: Annotated[
        int | None,
        typer.Option("--cs-cost", help="Sobrescribe context_switch_ticks del escenario."),
    ] = None,
    export_png: Annotated[
        Path | None,
        typer.Option("--export-png", help="Ruta de salida .png para gráfica comparativa."),
    ] = None,
) -> None:
    """Compara múltiples algoritmos sobre un mismo escenario."""
    selected = algos or list(SUPPORTED_ALGOS)
    try:
        loaded = _resolve_scenario(scenario)
        specs = loaded.build_processes()
        effective_cs = cs_cost if cs_cost is not None else loaded.context_switch_ticks
        chart_inputs: dict[str, tuple[MetricsCollector, int]] = {}
        table = Table(
            title=f"Comparación de algoritmos — escenario {loaded.name!r}",
            header_style="bold cyan",
        )
        for col in (
            "Algoritmo",
            "Ticks",
            "Espera prom.",
            "Retorno prom.",
            "Resp. prom.",
            "Uso CPU",
            "Throughput",
            "Overhead",
            "CS",
        ):
            table.add_column(col, justify="right" if col != "Algoritmo" else "left")

        for algo_name in selected:
            scheduler = _build_scheduler(
                algo_name,
                quantum=quantum,
                aging=loaded.aging_interval,
            )
            result = SimulationEngine(
                scheduler,
                specs,
                context_switch_ticks=effective_cs,
            ).run()
            label = (
                f"{scheduler.name}(q={quantum})"
                if algo_name.strip().lower() == "rr"
                else scheduler.name
            )
            chart_inputs[label] = (result.collector, result.elapsed_ticks)
            sys_m = result.system
            table.add_row(
                label,
                str(result.elapsed_ticks),
                f"{result.collector.average_waiting_time:.2f}",
                f"{result.collector.average_turnaround_time:.2f}",
                f"{result.collector.average_response_time:.2f}",
                f"{sys_m.cpu_utilization:.2f} %",
                f"{sys_m.throughput:.4f}",
                f"{sys_m.context_switch_overhead:.2f} %",
                str(result.context_switches),
            )

        _console.print(table)
        if export_png is not None:
            export_comparison_png(chart_inputs, export_png)
            _console.print(f"Gráfica comparativa guardada en: [cyan]{export_png}[/]")
    except (WorkloadError, SchedulerError, SimulationError, ValueError, TypeError) as exc:
        _console.print(f"[bold red]Error:[/] {exc}")
        raise typer.Exit(code=1) from exc


@app.command("ipc-demo")
def ipc_demo(
    producers: Annotated[int, typer.Option("--producers", help="Número de productores.")] = 2,
    consumers: Annotated[int, typer.Option("--consumers", help="Número de consumidores.")] = 2,
    items: Annotated[int, typer.Option("--items", help="Mensajes por productor.")] = 20,
    capacity: Annotated[int, typer.Option("--capacity", help="Capacidad del SharedBuffer.")] = 8,
    timeout: Annotated[float, typer.Option("--timeout", help="Timeout máximo en segundos.")] = 10.0,
) -> None:
    """Ejecuta la demostración IPC productor-consumidor con procesos reales del SO."""
    try:
        res = run_ipc_demo(
            producers=producers,
            consumers=consumers,
            items_per_producer=items,
            capacity=capacity,
            timeout=timeout,
        )
    except (IPCDemoError, ValueError, TypeError) as exc:
        _console.print(f"[bold red]Error IPC:[/] {exc}")
        raise typer.Exit(code=1) from exc

    table = Table(title="Demostración IPC (SharedMemory + Pipes)", header_style="bold cyan")
    table.add_column("Indicador")
    table.add_column("Valor", justify="right")
    for label, value in (
        ("Productores / Consumidores", f"{res.producers} / {res.consumers}"),
        ("Mensajes enviados", str(res.total_sent)),
        ("Mensajes recibidos", str(res.total_received)),
        (
            "Únicos / Duplicados / Perdidos",
            f"{res.unique_items} / {res.duplicates} / {res.missing}",
        ),
        ("Confirmaciones por Pipe", str(res.pipe_acks)),
        ("Huérfanos terminados", str(res.orphans_terminated)),
        ("Duración real", f"{res.elapsed_ms:.2f} ms"),
        ("Integridad verificada", "OK" if res.integrity_ok else "FALLO"),
    ):
        table.add_row(label, value)
    _console.print(table)
    if not res.integrity_ok:
        raise typer.Exit(code=1)


@app.command()
def stress(  # noqa: PLR0913 - opciones explícitas de la CLI Typer
    *,
    count: Annotated[int, typer.Option("--count", help="Cantidad de procesos a generar.")] = 500,
    kind: Annotated[
        str,
        typer.Option("--kind", help="Tipo de carga: cpu_bound, io_bound o mixed."),
    ] = "mixed",
    algo: Annotated[str, typer.Option("--algo", help="Algoritmo de planificación.")] = "rr",
    quantum: Annotated[int, typer.Option("--quantum", help="Quantum para Round Robin.")] = 4,
    seed: Annotated[int, typer.Option("--seed", help="Semilla reproducible.")] = 42,
    arrival_window: Annotated[
        int,
        typer.Option("--arrival-window", help="Ventana de llegadas en ticks."),
    ] = 20,
    cs_cost: Annotated[int, typer.Option("--cs-cost", help="Costo de cambio de contexto.")] = 1,
) -> None:
    """Ejecuta una prueba de estrés masiva reproducible sobre el motor."""
    if kind not in ("cpu_bound", "io_bound", "mixed"):
        raise typer.BadParameter(
            f"Tipo de carga inválido {kind!r}. Use cpu_bound, io_bound o mixed."
        )
    workload_kind: WorkloadKind = kind  # type: ignore[assignment]
    try:
        spec = GenerationSpec(
            count=count,
            kind=workload_kind,
            seed=seed,
            arrival_window=arrival_window,
        )
        processes = generate_workload(spec)
        scheduler = _build_scheduler(algo, quantum=quantum)
        t0 = time.perf_counter_ns()
        result = SimulationEngine(scheduler, processes, context_switch_ticks=cs_cost).run()
        elapsed_ms = (time.perf_counter_ns() - t0) / 1_000_000
    except (WorkloadError, SchedulerError, SimulationError, ValueError, TypeError) as exc:
        _console.print(f"[bold red]Error:[/] {exc}")
        raise typer.Exit(code=1) from exc

    render_report(result.collector, result.elapsed_ticks, _console)
    _console.print(
        f"Estrés completado: {count} procesos en {elapsed_ms:.2f} ms reales "
        f"(CS={result.context_switches}, real_ns={result.context_switch_real_ns} ns)"
    )


if __name__ == "__main__":
    app()
