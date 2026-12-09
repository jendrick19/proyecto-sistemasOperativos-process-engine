"""Integración del planificador a mediano plazo con el motor."""

from collections.abc import Callable
from typing import cast

import pytest

from os_process_engine.core.states import ProcessState
from os_process_engine.engine import (
    EngineConfigError,
    SimulationEngine,
)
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


def test_medium_term_convoy() -> None:
    scenario = load_builtin_scenario("convoy")

    engine = SimulationEngine.from_scenario(
        FCFSScheduler(),
        scenario,
        max_ready=1,
    )

    engine.step()

    assert engine.running_pid == 1
    assert engine.ready_pids == (2,)
    assert engine.suspended_pids == (3,)
    assert engine.process(3).state is ProcessState.SUSPENDED_READY

    result = engine.run()

    assert result.elapsed_ticks == 14
    assert engine.suspended_pids == ()
    assert dict(result.suspended_ready_ticks) == {2: 0, 3: 10}

    assert result.collector.process_metrics[3].waiting_time == 2
    assert result.collector.process_metrics[3].response_time == 12


@pytest.mark.parametrize(
    "factory",
    [
        FCFSScheduler,
        SJFScheduler,
        SRTFScheduler,
        PriorityScheduler,
        RoundRobinScheduler,
        MLFQScheduler,
    ],
)
def test_medium_term_integrity(
    factory: Callable[[], Scheduler],
) -> None:
    scenario = load_builtin_scenario("rr_quantum")
    specs = scenario.build_processes()

    engine = SimulationEngine.from_scenario(
        factory(),
        scenario,
        max_ready=1,
    )

    while not engine.finished:
        engine.step()

        assert len(engine.ready_pids) <= 1

        assert not set(engine.ready_pids).intersection(engine.suspended_pids)

        for pid in engine.suspended_pids:
            assert engine.process(pid).state is ProcessState.SUSPENDED_READY

    result = engine.result()
    suspended = dict(result.suspended_ready_ticks)

    assert suspended
    assert engine.suspended_pids == ()

    assert result.system.completed_processes == len(specs)

    assert result.system.cpu_execution_ticks == sum(sum(p.cpu_bursts) for p in specs)

    for spec in specs:
        metrics = result.collector.process_metrics[spec.pid]

        assert metrics.turnaround_time == (
            sum(spec.cpu_bursts)
            + sum(spec.io_bursts)
            + metrics.waiting_time
            + suspended.get(spec.pid, 0)
        )


@pytest.mark.parametrize(
    "value",
    [0, -1, True, 1.5],
)
def test_medium_term_invalid_limit(value: object) -> None:
    scenario = load_builtin_scenario("convoy")

    with pytest.raises(EngineConfigError, match="max_ready"):
        SimulationEngine.from_scenario(
            FCFSScheduler(),
            scenario,
            max_ready=cast(int, value),
        )


def test_medium_term_disabled_preserves_results() -> None:
    scenario = load_builtin_scenario("rr_quantum")

    original = SimulationEngine.from_scenario(
        RoundRobinScheduler(),
        scenario,
    ).run()

    disabled = SimulationEngine.from_scenario(
        RoundRobinScheduler(),
        scenario,
        max_ready=None,
    ).run()

    assert original.timeline == disabled.timeline
    assert original.system == disabled.system

    assert original.collector.process_metrics == disabled.collector.process_metrics

    assert disabled.suspended_ready_ticks == ()
