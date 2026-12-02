"""Visualización gráfica del rendimiento y ejecución de procesos."""

from __future__ import annotations

from collections.abc import Iterable, Mapping
from pathlib import Path

from matplotlib.backends.backend_agg import FigureCanvasAgg
from matplotlib.figure import Figure

from os_process_engine.metrics.collector import MetricsCollector
from os_process_engine.metrics.timeline import (
    ExecutionInterval,
    ExecutionKind,
    normalize_timeline,
)

PROCESS_COLORS: tuple[str, ...] = (
    "#2563eb",
    "#16a34a",
    "#9333ea",
    "#0891b2",
    "#db2777",
    "#4f46e5",
    "#0d9488",
    "#be123c",
    "#65a30d",
    "#7c3aed",
)

IDLE_COLOR = "#64748b"
CONTEXT_SWITCH_COLOR = "#d97706"


def _interval_style(
    interval: ExecutionInterval,
) -> tuple[str, str]:
    """Obtiene la etiqueta y el color de un intervalo."""
    if interval.kind is ExecutionKind.IDLE:
        return "IDLE", IDLE_COLOR

    if interval.kind is ExecutionKind.CONTEXT_SWITCH:
        return "CS", CONTEXT_SWITCH_COLOR

    assert interval.pid is not None

    color = PROCESS_COLORS[(interval.pid - 1) % len(PROCESS_COLORS)]

    return f"P{interval.pid}", color


def build_gantt_chart(
    intervals: Iterable[ExecutionInterval],
) -> Figure:
    """Construye un diagrama de Gantt para una sola CPU."""
    timeline = normalize_timeline(intervals)

    figure = Figure(figsize=(12, 4.2))

    FigureCanvasAgg(figure)

    axes = figure.subplots()
    figure.subplots_adjust(
        left=0.08,
        right=0.97,
        bottom=0.36,
        top=0.85,
    )

    elapsed_ticks = timeline[-1].end_tick if timeline else 0
    labels: set[str] = set()

    for interval in timeline:
        label, color = _interval_style(interval)

        axes.barh(
            0,
            interval.duration,
            left=interval.start_tick,
            height=0.55,
            color=color,
            edgecolor="white",
            label=label if label not in labels else "_nolegend_",
        )

        labels.add(label)

        if interval.duration >= max(1, elapsed_ticks / 25):
            axes.text(
                interval.start_tick + interval.duration / 2,
                0,
                label,
                ha="center",
                va="center",
                color="white",
                fontsize=10,
                fontweight="bold",
            )

    axes.set_title("OS-ProcessEngine — Diagrama de Gantt")
    axes.set_xlabel("Tiempo (ticks)")
    axes.set_yticks([0], labels=["CPU"])
    axes.set_xlim(0, max(1, elapsed_ticks))
    axes.set_ylim(-0.7, 0.7)
    axes.set_axisbelow(True)
    axes.grid(axis="x", alpha=0.2)

    if not timeline:
        axes.text(
            0.5,
            0.5,
            "Sin intervalos de ejecución",
            transform=axes.transAxes,
            ha="center",
            va="center",
        )

    if 0 < len(labels) <= 12:
        axes.legend(
            loc="lower center",
            bbox_to_anchor=(0.5, 0.03),
            bbox_transform=figure.transFigure,
            ncols=min(4, len(labels)),
        )

    return figure


def export_gantt_png(
    intervals: Iterable[ExecutionInterval],
    path: str | Path,
) -> Path:
    """Exporta el diagrama de Gantt como una imagen PNG."""
    destination = Path(path)

    if destination.suffix.lower() != ".png":
        raise ValueError("El archivo de destino debe tener extensión .png")

    figure = build_gantt_chart(intervals)

    try:
        figure.savefig(
            destination,
            format="png",
            dpi=150,
        )
    finally:
        figure.clear()

    return destination


def build_comparison_chart(
    results: Mapping[str, tuple[MetricsCollector, int]],
) -> Figure:
    """Construye gráficas comparativas de rendimiento entre algoritmos."""
    if not results:
        raise ValueError("Se requiere al menos un resultado para la comparación")

    labels = list(results)

    if any(not label.strip() for label in labels):
        raise ValueError("Los nombres de los algoritmos no pueden estar vacíos")

    snapshots = [
        (collector, collector.system_metrics(elapsed_ticks))
        for collector, elapsed_ticks in results.values()
    ]

    comparisons = (
        (
            "Espera promedio",
            "ticks",
            [c.average_waiting_time for c, _ in snapshots],
        ),
        (
            "Retorno promedio",
            "ticks",
            [c.average_turnaround_time for c, _ in snapshots],
        ),
        (
            "Respuesta promedio",
            "ticks",
            [c.average_response_time for c, _ in snapshots],
        ),
        (
            "Utilización CPU",
            "%",
            [m.cpu_utilization for _, m in snapshots],
        ),
        (
            "Throughput",
            "procesos/tick",
            [m.throughput for _, m in snapshots],
        ),
        (
            "Overhead",
            "%",
            [m.context_switch_overhead for _, m in snapshots],
        ),
    )

    figure = Figure(
        figsize=(13, 7),
        layout="constrained",
    )

    FigureCanvasAgg(figure)

    figure.suptitle(
        "OS-ProcessEngine — Comparación de algoritmos",
        fontsize=16,
        fontweight="bold",
    )

    positions = list(range(len(labels)))

    colors = [PROCESS_COLORS[index % len(PROCESS_COLORS)] for index in positions]

    for index, (title, unit, values) in enumerate(comparisons, start=1):
        axes = figure.add_subplot(2, 3, index)

        axes.bar(
            positions,
            values,
            color=colors,
            width=0.65,
        )

        axes.set_title(title, fontweight="bold")
        axes.set_ylabel(unit)

        axes.set_xticks(
            positions,
            labels=labels,
            rotation=20,
            ha="right",
        )

        axes.set_axisbelow(True)
        axes.grid(axis="y", alpha=0.2)

        if unit == "%":
            axes.set_ylim(0, 100)
        else:
            axes.set_ylim(bottom=0)

    return figure


def export_comparison_png(
    results: Mapping[str, tuple[MetricsCollector, int]],
    path: str | Path,
) -> Path:
    """Exporta las gráficas comparativas como una imagen PNG."""
    destination = Path(path)

    if destination.suffix.lower() != ".png":
        raise ValueError("El archivo de destino debe tener extensión .png")

    figure = build_comparison_chart(results)

    try:
        figure.savefig(
            destination,
            format="png",
            dpi=150,
        )
    finally:
        figure.clear()

    return destination
