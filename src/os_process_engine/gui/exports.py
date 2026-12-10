"""Exportación de resultados desde la interfaz gráfica."""

from __future__ import annotations

import csv
from collections.abc import Mapping
from dataclasses import asdict
from pathlib import Path
from tempfile import mkdtemp

from os_process_engine.engine import SimulationResult
from os_process_engine.ipc import IPCDemoResult
from os_process_engine.metrics.charts import (
    export_comparison_png,
    export_gantt_png,
)
from os_process_engine.metrics.report import (
    export_process_csv,
    export_system_csv,
)


def export_simulation(
    result: SimulationResult,
    parent: Path,
) -> Path:
    """Exporta las métricas y trazas de una simulación finalizada."""
    destination = Path(mkdtemp(prefix="simulacion-", dir=parent))

    export_process_csv(
        result.collector,
        destination / "processes.csv",
    )

    export_system_csv(
        result.collector,
        result.elapsed_ticks,
        destination / "system.csv",
    )

    export_gantt_png(
        result.timeline,
        destination / "gantt.png",
    )

    _export_syscalls(result, destination)
    _export_suspension(result, destination)

    return destination


def _export_syscalls(
    result: SimulationResult,
    destination: Path,
) -> None:
    """Exporta el historial de transiciones entre modos de CPU."""
    with (destination / "syscalls.csv").open(
        "w",
        encoding="utf-8-sig",
        newline="",
    ) as stream:
        writer = csv.writer(stream)

        writer.writerow(
            (
                "tick",
                "pid",
                "from_mode",
                "to_mode",
                "reason",
            )
        )

        for event in result.mode_transitions:
            writer.writerow(
                (
                    event.tick,
                    event.pid,
                    event.from_mode.value,
                    event.to_mode.value,
                    event.reason,
                )
            )


def _export_suspension(
    result: SimulationResult,
    destination: Path,
) -> None:
    """Exporta los tiempos de suspensión a mediano plazo."""
    with (destination / "suspension.csv").open(
        "w",
        encoding="utf-8-sig",
        newline="",
    ) as stream:
        writer = csv.writer(stream)

        writer.writerow(
            (
                "pid",
                "suspended_ready_ticks",
            )
        )

        writer.writerows(result.suspended_ready_ticks)


def export_comparison(
    results: Mapping[str, SimulationResult],
    parent: Path,
) -> Path:
    """Exporta una comparación de algoritmos a CSV y PNG."""
    if not results:
        raise ValueError("No hay resultados de comparación.")

    destination = Path(mkdtemp(prefix="comparacion-", dir=parent))

    with (destination / "comparison.csv").open(
        "w",
        encoding="utf-8-sig",
        newline="",
    ) as stream:
        writer = csv.writer(stream)

        writer.writerow(
            (
                "algorithm",
                "elapsed_ticks",
                "completed_processes",
                "average_waiting_time",
                "average_turnaround_time",
                "average_response_time",
                "cpu_utilization",
                "throughput",
                "context_switch_overhead",
                "context_switches",
                "preemptions",
                "cpu_execution_ticks",
                "idle_ticks",
                "context_switch_ticks",
            )
        )

        for name, result in results.items():
            collector = result.collector
            system = result.system

            writer.writerow(
                (
                    name,
                    result.elapsed_ticks,
                    system.completed_processes,
                    collector.average_waiting_time,
                    collector.average_turnaround_time,
                    collector.average_response_time,
                    system.cpu_utilization,
                    system.throughput,
                    system.context_switch_overhead,
                    result.context_switches,
                    result.preemptions,
                    system.cpu_execution_ticks,
                    system.idle_ticks,
                    system.context_switch_ticks,
                )
            )

    chart_inputs = {
        name: (
            result.collector,
            result.elapsed_ticks,
        )
        for name, result in results.items()
    }

    export_comparison_png(
        chart_inputs,
        destination / "comparison.png",
    )

    return destination


def export_ipc(
    result: IPCDemoResult,
    parent: Path,
) -> Path:
    """Exporta los indicadores reales de comunicación IPC."""
    destination = Path(mkdtemp(prefix="ipc-", dir=parent))

    values = asdict(result)

    with (destination / "ipc.csv").open(
        "w",
        encoding="utf-8-sig",
        newline="",
    ) as stream:
        writer = csv.writer(stream)

        writer.writerow(values.keys())
        writer.writerow(values.values())

    return destination
