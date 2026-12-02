"""Pruebas de integración de métricas y visualizaciones de E4-C."""

from __future__ import annotations

import csv
from io import StringIO
from pathlib import Path

import pytest
from rich.console import Console

from os_process_engine.metrics.charts import (
    build_comparison_chart,
    export_comparison_png,
    export_gantt_png,
)
from os_process_engine.metrics.report import (
    export_process_csv,
    export_system_csv,
    render_report,
)
from os_process_engine.metrics.timeline import (
    ExecutionKind,
    timeline_from_ticks,
)
from os_process_engine.scheduling import (
    FCFSScheduler,
    Scheduler,
    SJFScheduler,
)
from os_process_engine.workloads.generator import load_builtin_scenario
from tests.scheduling.test_reference_cases import _simulate_reference


@pytest.mark.reference
@pytest.mark.parametrize(
    ("scheduler", "expected_waiting", "expected_order"),
    [
        (FCFSScheduler, 22 / 3, [1, 2, 3]),
        (SJFScheduler, 2.0, [2, 3, 1]),
    ],
)
def test_integracion_reporte_y_gantt(
    scheduler: type[Scheduler],
    expected_waiting: float,
    expected_order: list[int],
    tmp_path: Path,
) -> None:
    scenario = load_builtin_scenario("convoy")

    specs = [(p.pid, p.arrival_tick, p.cpu_bursts[0]) for p in scenario.build_processes()]

    result = _simulate_reference(scheduler(), specs)
    collector = result.collector
    timeline = timeline_from_ticks(result.timeline)
    system = collector.system_metrics(result.elapsed_ticks)

    assert collector.average_waiting_time == pytest.approx(expected_waiting)

    assert [i.pid for i in timeline] == expected_order

    assert sum(i.duration for i in timeline) == system.elapsed_ticks

    assert (
        sum(i.duration for i in timeline if i.kind is ExecutionKind.CPU)
        == system.cpu_execution_ticks
    )

    assert all(i.kind is ExecutionKind.CPU for i in timeline)

    output = StringIO()

    render_report(
        collector,
        result.elapsed_ticks,
        Console(file=output, width=120, color_system=None),
    )

    assert "Métricas por proceso" in output.getvalue()
    assert "100.00 %" in output.getvalue()

    process_path = export_process_csv(
        collector,
        tmp_path / "processes.csv",
    )

    system_path = export_system_csv(
        collector,
        result.elapsed_ticks,
        tmp_path / "system.csv",
    )

    gantt_path = export_gantt_png(
        timeline,
        tmp_path / "gantt.png",
    )

    with process_path.open(
        encoding="utf-8-sig",
        newline="",
    ) as stream:
        rows = list(csv.DictReader(stream))

    assert len(rows) == 3
    assert [row["pid"] for row in rows] == ["1", "2", "3"]

    with system_path.open(
        encoding="utf-8-sig",
        newline="",
    ) as stream:
        summary = next(csv.DictReader(stream))

    assert float(summary["average_waiting_time"]) == pytest.approx(expected_waiting)

    assert int(summary["elapsed_ticks"]) == 14
    assert float(summary["cpu_utilization"]) == 100.0

    assert gantt_path.read_bytes().startswith(b"\x89PNG\r\n\x1a\n")


@pytest.mark.reference
def test_integracion_comparacion_algoritmos(
    tmp_path: Path,
) -> None:
    scenario = load_builtin_scenario("convoy")

    specs = [(p.pid, p.arrival_tick, p.cpu_bursts[0]) for p in scenario.build_processes()]

    fcfs = _simulate_reference(FCFSScheduler(), specs)
    sjf = _simulate_reference(SJFScheduler(), specs)

    results = {
        "FCFS": (fcfs.collector, fcfs.elapsed_ticks),
        "SJF": (sjf.collector, sjf.elapsed_ticks),
    }

    figure = build_comparison_chart(results)

    expected = [
        [22 / 3, 2.0],
        [12.0, 20 / 3],
        [22 / 3, 2.0],
        [100.0, 100.0],
        [3 / 14, 3 / 14],
        [0.0, 0.0],
    ]

    assert len(figure.axes) == 6

    for axes, values in zip(figure.axes, expected, strict=True):
        assert [patch.get_height() for patch in axes.patches] == pytest.approx(values)

    figure.clear()

    path = export_comparison_png(
        results,
        tmp_path / "comparison.png",
    )

    assert path.read_bytes().startswith(b"\x89PNG\r\n\x1a\n")
