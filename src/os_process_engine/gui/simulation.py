"""Configuración de simulaciones desde la interfaz gráfica."""

from __future__ import annotations

from dataclasses import dataclass

from os_process_engine.engine import SimulationEngine
from os_process_engine.scheduling import (
    FCFSScheduler,
    MLFQScheduler,
    PriorityScheduler,
    RoundRobinScheduler,
    Scheduler,
    SJFScheduler,
    SRTFScheduler,
)
from os_process_engine.workloads.generator import load_builtin_scenario

ALGORITHMS: tuple[str, ...] = (
    "FCFS",
    "SJF",
    "SRTF",
    "Priority",
    "Round Robin",
    "MLFQ",
)

SCENARIOS: tuple[str, ...] = (
    "convoy",
    "rr_quantum",
    "starvation",
)


@dataclass(frozen=True, slots=True)
class SimulationOptions:
    """Opciones avanzadas de configuración del motor."""

    context_switch_ticks: int | None = None
    aging_interval: int | None = None
    preemptive: bool = False
    max_ready: int | None = None
    uninterruptible_pid: int | None = None
    d_state_alert_ticks: int | None = None


def create_engine(
    algorithm: str,
    scenario_name: str,
    *,
    quantum: int = 4,
    options: SimulationOptions | None = None,
) -> SimulationEngine:
    """Construye una simulación con los parámetros seleccionados."""
    options = options or SimulationOptions()

    scenario = load_builtin_scenario(scenario_name)

    aging = options.aging_interval

    if aging is None:
        aging = scenario.aging_interval
    elif aging == 0:
        aging = None

    scheduler: Scheduler

    match algorithm:
        case "FCFS":
            scheduler = FCFSScheduler()
        case "SJF":
            scheduler = SJFScheduler()
        case "SRTF":
            scheduler = SRTFScheduler()
        case "Priority":
            scheduler = PriorityScheduler(
                aging_interval=aging,
                preemptive=options.preemptive,
            )
        case "Round Robin":
            scheduler = RoundRobinScheduler(quantum=quantum)
        case "MLFQ":
            scheduler = MLFQScheduler()
        case _:
            raise ValueError(f"Algoritmo desconocido: {algorithm}")

    context_cost = (
        scenario.context_switch_ticks
        if options.context_switch_ticks is None
        else options.context_switch_ticks
    )

    uninterruptible = () if options.uninterruptible_pid is None else (options.uninterruptible_pid,)

    return SimulationEngine(
        scheduler,
        scenario.build_processes(),
        context_switch_ticks=context_cost,
        max_ready=options.max_ready,
        uninterruptible_pids=uninterruptible,
        d_state_alert_ticks=options.d_state_alert_ticks,
    )
