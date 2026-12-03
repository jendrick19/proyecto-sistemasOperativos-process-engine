"""Pruebas unitarias del planificador por Prioridad con aging (E2-B)."""

from __future__ import annotations

from dataclasses import dataclass

import pytest

from os_process_engine.scheduling.base import SchedulerTypeError, SchedulerValueError
from os_process_engine.scheduling.priority import PriorityScheduler


@dataclass
class _Proc:
    pid: int
    remaining_burst: int
    arrival_tick: int = 0
    priority: int = 0


def test_propiedades_basicas_y_cola_vacia() -> None:
    non_preempt = PriorityScheduler()
    preempt = PriorityScheduler(preemptive=True, aging_interval=5, aging_step=2)

    assert non_preempt.name == "PRIORITY"
    assert non_preempt.is_preemptive is False
    assert non_preempt.aging_interval is None
    assert non_preempt.aging_step == 1
    assert non_preempt.is_empty() is True
    assert non_preempt.peek() is None
    assert non_preempt.next(tick=0) is None
    assert non_preempt.remove(1, tick=0) is None
    assert non_preempt.ready_queue() == ()
    assert non_preempt.should_preempt(None, tick=0) is False

    assert preempt.name == "PRIORITY_PREEMPTIVE"
    assert preempt.is_preemptive is True
    assert preempt.aging_interval == 5
    assert preempt.aging_step == 2


def test_validacion_parametros_constructor() -> None:
    with pytest.raises(SchedulerTypeError):
        PriorityScheduler(preemptive="si")  # type: ignore[arg-type]

    with pytest.raises(SchedulerTypeError):
        PriorityScheduler(aging_interval=True)

    with pytest.raises(SchedulerValueError):
        PriorityScheduler(aging_interval=0)

    with pytest.raises(SchedulerValueError):
        PriorityScheduler(aging_step=0)


def test_orden_por_prioridad_y_desempate_determinista() -> None:
    sched = PriorityScheduler()
    p_low = _Proc(pid=1, remaining_burst=5, arrival_tick=0, priority=5)
    p_high = _Proc(pid=2, remaining_burst=4, arrival_tick=2, priority=1)
    p_tie_early = _Proc(pid=4, remaining_burst=3, arrival_tick=1, priority=3)
    p_tie_late_pid = _Proc(pid=3, remaining_burst=3, arrival_tick=2, priority=3)

    sched.add(p_low, tick=0)
    sched.add(p_tie_late_pid, tick=2)
    sched.add(p_tie_early, tick=1)
    sched.add(p_high, tick=2)

    assert [p.pid for p in sched.ready_queue()] == [2, 4, 3, 1]
    assert sched.peek() is p_high
    assert [
        sched.next(tick=2),
        sched.next(tick=6),
        sched.next(tick=9),
        sched.next(tick=12),
    ] == [p_high, p_tie_early, p_tie_late_pid, p_low]


def test_modo_no_apropiativo_vs_apropiativo() -> None:
    p_running = _Proc(pid=1, remaining_burst=4, arrival_tick=0, priority=4)
    p_same = _Proc(pid=2, remaining_burst=2, arrival_tick=1, priority=4)
    p_better = _Proc(pid=3, remaining_burst=2, arrival_tick=2, priority=1)

    non_preempt = PriorityScheduler(preemptive=False)
    non_preempt.add(p_running, tick=0)
    assert non_preempt.next(tick=0) is p_running
    non_preempt.add(p_better, tick=2)
    assert non_preempt.should_preempt(p_running, tick=2) is False

    preempt = PriorityScheduler(preemptive=True)
    preempt.add(p_running, tick=0)
    assert preempt.next(tick=0) is p_running
    preempt.add(p_same, tick=1)
    assert preempt.should_preempt(p_running, tick=1) is False

    preempt.add(p_better, tick=2)
    assert preempt.should_preempt(p_running, tick=2) is True

    # Si el proceso ya agotó su ráfaga, no es preemption
    p_running.remaining_burst = 0
    assert preempt.should_preempt(p_running, tick=4) is False


def test_aging_previene_inanicion() -> None:
    sched = PriorityScheduler(preemptive=True, aging_interval=3, aging_step=2)
    p_running = _Proc(pid=1, remaining_burst=10, arrival_tick=0, priority=2)
    p_starving = _Proc(pid=2, remaining_burst=3, arrival_tick=0, priority=5)

    sched.add(p_running, tick=0)
    sched.add(p_starving, tick=0)
    assert sched.next(tick=0) is p_running
    assert sched.effective_priority_of(2) == 5

    # Tras 3 ticks esperando, prio efectiva baja de 5 -> 3 (aún no supera 2)
    for t in range(1, 4):
        sched.on_tick(p_running, tick=t)
    assert sched.effective_priority_of(2) == 3
    assert sched.should_preempt(p_running, tick=3) is False

    # Tras otros 3 ticks, prio efectiva baja de 3 -> 1 (< 2) -> desaloja a P1
    for t in range(4, 7):
        sched.on_tick(p_running, tick=t)
    assert sched.effective_priority_of(2) == 1
    assert sched.should_preempt(p_running, tick=6) is True

    # Reencola P1 y despacha P2 rescatado por aging
    sched.add(p_running, tick=6)
    assert sched.next(tick=6) is p_starving


def test_remove_clear_y_duplicados() -> None:
    sched = PriorityScheduler(preemptive=True, aging_interval=2)
    p1 = _Proc(pid=1, remaining_burst=3, priority=1)
    p2 = _Proc(pid=2, remaining_burst=3, priority=2)
    sched.add(p1, tick=0)
    sched.add(p2, tick=0)

    with pytest.raises(SchedulerValueError):
        sched.add(_Proc(pid=1, remaining_burst=2, priority=0), tick=1)

    assert sched.remove(1, tick=1) is p1
    assert sched.remove(99, tick=1) is None
    assert sched.effective_priority_of(1) is None
    assert [p.pid for p in sched.ready_queue()] == [2]

    sched.clear()
    assert sched.is_empty() is True
    assert sched.effective_priority_of(2) is None
