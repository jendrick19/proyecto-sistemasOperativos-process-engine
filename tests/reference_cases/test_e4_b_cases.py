"""Casos de referencia de cargas y planificación para E4-B."""

from __future__ import annotations

import pytest

from os_process_engine.engine import simulate
from os_process_engine.scheduling import (
    FCFSScheduler,
    PriorityScheduler,
    Scheduler,
    SJFScheduler,
    SRTFScheduler,
)
from os_process_engine.workloads.generator import (
    ProcessSpec,
    Scenario,
    load_builtin_scenario,
)
from tests.scheduling.test_reference_cases import _simulate_reference


@pytest.mark.reference
@pytest.mark.parametrize(
    ("scheduler", "waiting", "turnaround", "timeline"),
    [
        (
            FCFSScheduler,
            22 / 3,
            12.0,
            [1] * 10 + [2] * 2 + [3] * 2,
        ),
        (
            SJFScheduler,
            2.0,
            20 / 3,
            [2] * 2 + [3] * 2 + [1] * 10,
        ),
    ],
)
def test_convoy_reference(
    scheduler: type[Scheduler],
    waiting: float,
    turnaround: float,
    timeline: list[int],
) -> None:
    scenario = load_builtin_scenario("convoy")

    specs = [(p.pid, p.arrival_tick, p.cpu_bursts[0]) for p in scenario.build_processes()]

    result = _simulate_reference(scheduler(), specs)
    collector = result.collector
    system = collector.system_metrics(result.elapsed_ticks)

    assert result.timeline == timeline
    assert result.elapsed_ticks == 14
    assert result.preemptions == 0

    assert collector.average_waiting_time == pytest.approx(waiting)
    assert collector.average_turnaround_time == pytest.approx(turnaround)
    assert collector.average_response_time == pytest.approx(waiting)

    assert system.completed_processes == 3
    assert system.cpu_execution_ticks == 14
    assert system.cpu_utilization == 100.0
    assert system.throughput == pytest.approx(3 / 14)
    assert system.context_switch_overhead == 0.0
    assert system.idle_ticks == 0


@pytest.mark.reference
def test_srtf_reference_with_idle() -> None:
    scenario = Scenario(
        name="srtf_reference",
        processes=(
            ProcessSpec(pid=1, arrival_tick=2, cpu_bursts=(6,)),
            ProcessSpec(pid=2, arrival_tick=4, cpu_bursts=(2,)),
            ProcessSpec(pid=3, arrival_tick=5, cpu_bursts=(1,)),
        ),
    )

    specs = [(p.pid, p.arrival_tick, p.cpu_bursts[0]) for p in scenario.build_processes()]

    result = _simulate_reference(SRTFScheduler(), specs)
    collector = result.collector
    system = collector.system_metrics(result.elapsed_ticks)

    assert result.timeline == [None, None, 1, 1, 2, 2, 3, 1, 1, 1, 1]

    assert result.elapsed_ticks == 11
    assert result.preemptions == 1

    metrics = collector.process_metrics

    assert metrics[1].waiting_time == 3
    assert metrics[2].waiting_time == 0
    assert metrics[3].waiting_time == 1

    assert metrics[1].turnaround_time == 9
    assert metrics[2].turnaround_time == 2
    assert metrics[3].turnaround_time == 2

    assert collector.average_waiting_time == pytest.approx(4 / 3)
    assert collector.average_turnaround_time == pytest.approx(13 / 3)
    assert collector.average_response_time == pytest.approx(1 / 3)

    assert system.completed_processes == 3
    assert system.cpu_execution_ticks == 9
    assert system.idle_ticks == 2
    assert system.cpu_utilization == pytest.approx(9 / 11 * 100)
    assert system.throughput == pytest.approx(3 / 11)
    assert system.context_switch_overhead == 0.0


@pytest.mark.reference
def test_starvation_aging_default() -> None:
    """Comprueba que el aging reduce la espera con la configuración estándar."""
    scenario = load_builtin_scenario("starvation")

    without_aging = simulate(
        PriorityScheduler(aging_interval=None),
        scenario,
    )

    with_aging = simulate(
        PriorityScheduler(
            aging_interval=scenario.aging_interval,
        ),
        scenario,
    )

    p1_without = without_aging.collector.process_metrics[1]
    p1_with = with_aging.collector.process_metrics[1]

    assert p1_without.waiting_time == 20
    assert p1_with.waiting_time == 12
    assert p1_with.waiting_time < p1_without.waiting_time

    assert p1_without.response_time == 20
    assert p1_with.response_time == 12

    assert without_aging.system.completed_processes == 6
    assert with_aging.system.completed_processes == 6

    assert without_aging.system.cpu_execution_ticks == 40
    assert with_aging.system.cpu_execution_ticks == 40
