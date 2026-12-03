"""Pruebas unitarias del planificador Round Robin (E2-B)."""

from __future__ import annotations

from dataclasses import dataclass

import pytest

from os_process_engine.scheduling.base import SchedulerTypeError, SchedulerValueError
from os_process_engine.scheduling.round_robin import RoundRobinScheduler


@dataclass
class _Proc:
    pid: int
    remaining_burst: int
    arrival_tick: int = 0
    priority: int = 0


def test_propiedades_basicas_y_cola_vacia() -> None:
    sched = RoundRobinScheduler(quantum=3)

    assert sched.name == "RR"
    assert sched.is_preemptive is True
    assert sched.quantum == 3
    assert sched.slice_elapsed == 0
    assert sched.is_empty() is True
    assert len(sched) == 0
    assert sched.peek() is None
    assert sched.next(tick=0) is None
    assert sched.ready_queue() == ()
    assert sched.remove(1, tick=0) is None
    assert sched.should_preempt(None, tick=0) is False


@pytest.mark.parametrize("bad_quantum", [0, -1, -10])
def test_quantum_no_positivo_lanza_value_error(bad_quantum: int) -> None:
    with pytest.raises(SchedulerValueError):
        RoundRobinScheduler(quantum=bad_quantum)


@pytest.mark.parametrize("bad_quantum", [True, False, 2.5, "2", None])
def test_quantum_tipo_invalido_lanza_type_error(bad_quantum: object) -> None:
    with pytest.raises(SchedulerTypeError):
        RoundRobinScheduler(quantum=bad_quantum)  # type: ignore[arg-type]


def test_expiracion_de_quantum_y_reencolado_fifo() -> None:
    sched = RoundRobinScheduler(quantum=2)
    p1 = _Proc(pid=1, remaining_burst=5)
    p2 = _Proc(pid=2, remaining_burst=3)

    sched.add(p1, tick=0)
    sched.add(p2, tick=0)

    current = sched.next(tick=0)
    assert current is p1
    assert sched.slice_elapsed == 0

    # Tick 1: aún no expira quantum (1/2)
    p1.remaining_burst -= 1
    sched.on_tick(p1, tick=1)
    assert sched.slice_elapsed == 1
    assert sched.should_preempt(p1, tick=1) is False

    # Tick 2: expira quantum (2/2) y hay P2 en READY -> desalojo
    p1.remaining_burst -= 1
    sched.on_tick(p1, tick=2)
    assert sched.slice_elapsed == 2
    assert sched.should_preempt(p1, tick=2) is True

    # Motor reencola a P1 al final y despacha a P2
    sched.add(p1, tick=2)
    assert [p.pid for p in sched.ready_queue()] == [2, 1]

    current2 = sched.next(tick=2)
    assert current2 is p2
    assert sched.slice_elapsed == 0


def test_no_desaloja_si_cola_ready_esta_vacia_o_proceso_termino() -> None:
    sched = RoundRobinScheduler(quantum=2)
    p1 = _Proc(pid=1, remaining_burst=4)
    sched.add(p1, tick=0)
    assert sched.next(tick=0) is p1

    # Consume 2 ticks con cola READY vacía -> no desaloja innecesariamente
    p1.remaining_burst = 2
    sched.on_tick(p1, tick=1)
    sched.on_tick(p1, tick=2)
    assert sched.should_preempt(p1, tick=2) is False

    # Si llega P2 luego de que P1 agotó su ráfaga (remaining_burst == 0), tampoco es preemption
    p2 = _Proc(pid=2, remaining_burst=2)
    sched.add(p2, tick=2)
    p1.remaining_burst = 0
    assert sched.should_preempt(p1, tick=2) is False


def test_on_tick_idle_y_cambio_externo_de_proceso() -> None:
    sched = RoundRobinScheduler(quantum=2)
    p1 = _Proc(pid=1, remaining_burst=3)
    p2 = _Proc(pid=2, remaining_burst=3)

    sched.on_tick(None, tick=0)
    assert sched.slice_elapsed == 0

    # Si on_tick recibe un proceso distinto al último despachado, reinicia contador
    sched.on_tick(p1, tick=1)
    assert sched.slice_elapsed == 1
    assert sched.should_preempt(p2, tick=1) is False

    sched.on_tick(p2, tick=2)
    assert sched.slice_elapsed == 1

    sched.on_tick(None, tick=3)
    assert sched.slice_elapsed == 0


def test_remove_clear_y_errores_de_entrada() -> None:
    sched = RoundRobinScheduler(quantum=2)
    p1 = _Proc(pid=1, remaining_burst=3)
    p2 = _Proc(pid=2, remaining_burst=4)

    sched.add(p1, tick=0)
    sched.add(p2, tick=0)

    with pytest.raises(SchedulerValueError):
        sched.add(_Proc(pid=1, remaining_burst=2), tick=1)

    with pytest.raises(SchedulerValueError):
        sched.add(_Proc(pid=3, remaining_burst=0), tick=1)

    with pytest.raises(SchedulerTypeError):
        sched.add("no-es-pcb", tick=0)  # type: ignore[arg-type]

    removed = sched.remove(1, tick=1)
    assert removed is p1
    assert sched.remove(99, tick=1) is None
    assert [p.pid for p in sched.ready_queue()] == [2]

    sched.clear()
    assert sched.is_empty() is True
    assert sched.slice_elapsed == 0
