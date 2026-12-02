"""Reportes de métricas individuales y globales del simulador."""

from __future__ import annotations

import csv
from pathlib import Path

from rich.console import Console
from rich.table import Table

from os_process_engine.metrics.collector import MetricsCollector


def build_process_table(collector: MetricsCollector) -> Table:
    """Construye una tabla con las métricas de los procesos finalizados."""
    table = Table(
        title="Métricas por proceso",
        header_style="bold cyan",
    )

    table.add_column("PID", justify="right")
    table.add_column("Llegada", justify="right")
    table.add_column("Primera CPU", justify="right")
    table.add_column("Finalización", justify="right")
    table.add_column("Espera", justify="right")
    table.add_column("Retorno", justify="right")
    table.add_column("Respuesta", justify="right")

    for pid, metrics in sorted(collector.process_metrics.items()):
        table.add_row(
            str(pid),
            str(metrics.arrival_tick),
            str(metrics.first_run_tick),
            str(metrics.finish_tick),
            str(metrics.waiting_time),
            str(metrics.turnaround_time),
            str(metrics.response_time),
        )

    return table


def build_system_table(
    collector: MetricsCollector,
    elapsed_ticks: int,
) -> Table:
    """Construye una tabla con las métricas globales del sistema."""
    metrics = collector.system_metrics(elapsed_ticks)

    table = Table(
        title="Métricas del sistema",
        header_style="bold cyan",
    )

    table.add_column("Métrica")
    table.add_column("Valor", justify="right")

    rows = (
        ("Procesos finalizados", str(metrics.completed_processes)),
        ("Tiempo total", f"{metrics.elapsed_ticks} ticks"),
        ("CPU útil", f"{metrics.cpu_execution_ticks} ticks"),
        ("CPU desocupada", f"{metrics.idle_ticks} ticks"),
        ("Cambios de contexto", f"{metrics.context_switch_ticks} ticks"),
        ("Utilización CPU", f"{metrics.cpu_utilization:.2f} %"),
        ("Throughput", f"{metrics.throughput:.4f} procesos/tick"),
        ("Overhead", f"{metrics.context_switch_overhead:.2f} %"),
        ("Espera promedio", f"{collector.average_waiting_time:.2f} ticks"),
        ("Retorno promedio", f"{collector.average_turnaround_time:.2f} ticks"),
        ("Respuesta promedio", f"{collector.average_response_time:.2f} ticks"),
    )

    for label, value in rows:
        table.add_row(label, value)

    return table


def render_report(
    collector: MetricsCollector,
    elapsed_ticks: int,
    console: Console,
) -> None:
    """Muestra las métricas individuales y globales en una consola."""
    process_table = build_process_table(collector)
    system_table = build_system_table(collector, elapsed_ticks)

    console.print(process_table)
    console.print(system_table)


def export_process_csv(
    collector: MetricsCollector,
    path: str | Path,
) -> Path:
    """Exporta las métricas individuales de los procesos a CSV."""
    destination = Path(path)

    with destination.open(
        "w",
        encoding="utf-8-sig",
        newline="",
    ) as stream:
        writer = csv.writer(stream)

        writer.writerow(
            (
                "pid",
                "arrival_tick",
                "first_run_tick",
                "finish_tick",
                "waiting_time",
                "turnaround_time",
                "response_time",
            )
        )

        for pid, metrics in sorted(collector.process_metrics.items()):
            writer.writerow(
                (
                    pid,
                    metrics.arrival_tick,
                    metrics.first_run_tick,
                    metrics.finish_tick,
                    metrics.waiting_time,
                    metrics.turnaround_time,
                    metrics.response_time,
                )
            )

    return destination


def export_system_csv(
    collector: MetricsCollector,
    elapsed_ticks: int,
    path: str | Path,
) -> Path:
    """Exporta las métricas globales de la simulación a CSV."""
    metrics = collector.system_metrics(elapsed_ticks)

    destination = Path(path)

    values: dict[str, int | float] = {
        "completed_processes": metrics.completed_processes,
        "elapsed_ticks": metrics.elapsed_ticks,
        "cpu_execution_ticks": metrics.cpu_execution_ticks,
        "idle_ticks": metrics.idle_ticks,
        "context_switch_ticks": metrics.context_switch_ticks,
        "cpu_utilization": metrics.cpu_utilization,
        "throughput": metrics.throughput,
        "context_switch_overhead": metrics.context_switch_overhead,
        "average_waiting_time": collector.average_waiting_time,
        "average_turnaround_time": collector.average_turnaround_time,
        "average_response_time": collector.average_response_time,
    }

    with destination.open(
        "w",
        encoding="utf-8-sig",
        newline="",
    ) as stream:
        writer = csv.DictWriter(
            stream,
            fieldnames=list(values),
        )

        writer.writeheader()
        writer.writerow(values)

    return destination
