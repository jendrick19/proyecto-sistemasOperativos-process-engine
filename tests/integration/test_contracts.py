from __future__ import annotations

import pytest

from os_process_engine.core.pcb import PCB
from os_process_engine.scheduling import (
    FCFSScheduler,
    MLFQScheduler,
    PriorityScheduler,
    RoundRobinScheduler,
    SchedulableProcess,
    Scheduler,
    SJFScheduler,
    SRTFScheduler,
)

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
