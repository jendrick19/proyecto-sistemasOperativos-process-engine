from __future__ import annotations

import pytest

from os_process_engine.core.clock import Clock
from os_process_engine.core.pcb import PCB
from os_process_engine.core.state_machine import StateMachine
from os_process_engine.core.states import ProcessState
from os_process_engine.engine import SimulationEngine, SimulationResult, simulate
from os_process_engine.metrics.collector import MetricsCollector, ProcessMetrics
from os_process_engine.metrics.timeline import ExecutionKind, timeline_from_ticks
from os_process_engine.scheduling import (
    Dispatcher,
    FCFSScheduler,
    MLFQScheduler,
    PriorityScheduler,
    RoundRobinScheduler,
    SchedulableProcess,
    Scheduler,
    SJFScheduler,
    SRTFScheduler,
)
from os_process_engine.workloads.generator import ProcessSpec, Scenario

SCHEDULER_FACTORIES = [
    FCFSScheduler,
    SJFScheduler,
    SRTFScheduler,
    PriorityScheduler,
    RoundRobinScheduler,
    MLFQScheduler,
]


def test_pcb_cumple_el_contrato_schedulable() -> None:
    """El PCB de E1 satisface el protocolo estructural que consume E2."""
    pcb = PCB(pid=1, remaining_burst=5)
    assert isinstance(pcb, SchedulableProcess)


@pytest.mark.parametrize("factory", SCHEDULER_FACTORIES)
def test_scheduler_respeta_el_contrato_basico(factory: type[Scheduler]) -> None:
    """Todo planificador acepta un PCB, lo expone con peek y lo entrega con next."""
    scheduler = factory()
    pcb = PCB(pid=1, remaining_burst=5)

    assert isinstance(scheduler, Scheduler)
    assert scheduler.is_empty()

    scheduler.add(pcb, tick=0)
    assert len(scheduler) == 1
    assert scheduler.peek() is pcb
    assert scheduler.next(tick=0) is pcb
    assert scheduler.is_empty()
    assert scheduler.next(tick=1) is None


def test_contrato_clock_y_state_machine() -> None:
    """E1 expone Clock monotónico y StateMachine sobre PCB."""
    clock = Clock()
    machine = StateMachine()
    pcb = PCB(pid=1, remaining_burst=3, arrival_tick=0)

    assert clock.advance() == 1
    machine.transition(pcb, ProcessState.READY, tick=0)
    machine.transition(pcb, ProcessState.RUNNING, tick=0)
    assert pcb.start_tick == 0


def test_contrato_dispatcher_y_motor() -> None:
    """E5-B consume Dispatcher (E2-C), Scenario (E4-B), collector y timeline."""
    dispatcher = Dispatcher(context_switch_cost=1)
    p1 = PCB(pid=1, remaining_burst=2)
    p2 = PCB(pid=2, remaining_burst=2)
    dispatcher.dispatch(None, p1, tick=0)
    dispatcher.dispatch(p1, p2, tick=2)
    assert dispatcher.switch_count == 1
    assert dispatcher.real_switch_ns == dispatcher.total_real_ns >= 0

    scenario = Scenario(
        name="contrato_minimo",
        context_switch_ticks=1,
        processes=(
            ProcessSpec(pid=1, arrival_tick=0, cpu_bursts=(2,)),
            ProcessSpec(pid=2, arrival_tick=0, cpu_bursts=(2,)),
        ),
    )
    result = simulate(FCFSScheduler(), scenario)
    assert isinstance(result, SimulationResult)
    assert result.elapsed_ticks == 5
    assert isinstance(result.collector, MetricsCollector)
    assert [i.kind for i in result.timeline] == [
        ExecutionKind.CPU,
        ExecutionKind.CONTEXT_SWITCH,
        ExecutionKind.CPU,
    ]
    assert result.timeline == timeline_from_ticks([1, 1, "CS", 2, 2])
    assert isinstance(result.collector.process_metrics[1], ProcessMetrics)
    assert isinstance(
        SimulationEngine(FCFSScheduler(), scenario.build_processes()), SimulationEngine
    )
