"""Pruebas unitarias del planificador SRTF apropiativo."""

from __future__ import annotations

import logging
from dataclasses import dataclass

import pytest

from os_process_engine.scheduling import (
    SchedulerTypeError,
    SchedulerValueError,
    SRTFScheduler,
)


@dataclass
class _Proc:
    pid: int
    remaining_burst: int
    arrival_tick: int = 0
    priority: int = 0


def test_propiedades_basicas_y_cola_vacia() -> None:
    sched = SRTFScheduler()

    assert sched.name == "SRTF"
    assert sched.is_preemptive is True
    assert sched.is_empty() is True
    assert len(sched) == 0
    assert sched.peek() is None
    assert sched.next(tick=0) is None
    assert sched.ready_queue() == ()
    assert sched.remove(1, tick=0) is None
    assert sched.should_preempt(None, tick=0) is False
    assert sched.should_preempt(_Proc(pid=1, remaining_burst=5), tick=0) is False


def test_seleccion_y_desempates_deterministas() -> None:
    sched = SRTFScheduler()
    p1 = _Proc(pid=3, remaining_burst=4, arrival_tick=2)
    p2 = _Proc(pid=2, remaining_burst=4, arrival_tick=1)
    p3 = _Proc(pid=1, remaining_burst=4, arrival_tick=1)
    p4 = _Proc(pid=4, remaining_burst=2, arrival_tick=5)

    for proc in (p1, p2, p3, p4):
        sched.add(proc, tick=5)

    # Orden esperado: P4 (burst 2), P3 (burst 4, arrival 1, pid 1),
    # P2 (burst 4, arrival 1, pid 2), P1 (burst 4, arrival 2, pid 3)
    assert [p.pid for p in sched.ready_queue()] == [4, 1, 2, 3]
    assert [sched.next(tick=5) for _ in range(4)] == [p4, p3, p2, p1]


def test_preemption_estrictamente_menor() -> None:
    sched = SRTFScheduler()
    running = _Proc(pid=1, remaining_burst=7, arrival_tick=0)
    longer = _Proc(pid=2, remaining_burst=9, arrival_tick=1)
    equal = _Proc(pid=3, remaining_burst=7, arrival_tick=1)
    shorter = _Proc(pid=4, remaining_burst=4, arrival_tick=1)

    # Mayor ráfaga -> NO desaloja
    sched.add(longer, tick=1)
    assert sched.should_preempt(running, tick=1) is False

    # Empate exacto -> NO desaloja (evita context switch innecesario)
    sched.add(equal, tick=1)
    assert sched.should_preempt(running, tick=1) is False

    # Estrictamente menor -> SÍ desaloja
    sched.add(shorter, tick=1)
    assert sched.should_preempt(running, tick=1) is True
    assert sched.peek() is shorter


def test_no_desaloja_cuando_proceso_actual_ya_termino() -> None:
    sched = SRTFScheduler()
    sched.add(_Proc(pid=2, remaining_burst=1, arrival_tick=1), tick=1)
    finished = _Proc(pid=1, remaining_burst=0, arrival_tick=0)

    assert sched.should_preempt(finished, tick=1) is False
    assert sched.should_preempt(None, tick=1) is False


def test_flujo_completo_de_desalojo_y_reencolado() -> None:
    sched = SRTFScheduler()
    p1 = _Proc(pid=1, remaining_burst=8, arrival_tick=0)
    p2 = _Proc(pid=2, remaining_burst=3, arrival_tick=2)

    # t=0: llega y sale P1
    sched.add(p1, tick=0)
    current = sched.next(tick=0)
    assert current is p1

    # P1 consume 2 ticks -> le quedan 6
    p1.remaining_burst -= 2

    # t=2: llega P2 con burst=3 < 6 -> desalojo
    sched.add(p2, tick=2)
    assert sched.should_preempt(current, tick=2) is True

    # Motor reencola P1 con su remaining_burst actualizado (6) y despacha P2
    sched.add(p1, tick=2)
    current = sched.next(tick=2)
    assert current is p2
    assert sched.peek() is p1

    # Cuando P2 termina en t=5, P1 se retoma con 6 ticks restantes
    current = sched.next(tick=5)
    assert current is p1
    assert current.remaining_burst == 6


def test_remove_clear_y_duplicados() -> None:
    sched = SRTFScheduler()
    p1 = _Proc(pid=1, remaining_burst=6)
    p2 = _Proc(pid=2, remaining_burst=2)
    p3 = _Proc(pid=3, remaining_burst=4)

    for proc in (p1, p2, p3):
        sched.add(proc, tick=0)

    with pytest.raises(SchedulerValueError, match="PID 2"):
        sched.add(_Proc(pid=2, remaining_burst=1), tick=0)

    assert sched.remove(99, tick=1) is None
    assert sched.remove(2, tick=1) is p2
    assert sched.peek() is p3
    assert [p.pid for p in sched.ready_queue()] == [3, 1]

    sched.clear()
    assert sched.is_empty() is True
    sched.add(p2, tick=2)
    assert sched.next(tick=2) is p2


def test_validacion_de_entradas_invalidas() -> None:
    sched = SRTFScheduler()
    with pytest.raises(SchedulerValueError):
        sched.add(_Proc(pid=1, remaining_burst=0), tick=0)
    with pytest.raises(SchedulerValueError):
        sched.should_preempt(_Proc(pid=1, remaining_burst=3), tick=-1)
    with pytest.raises(SchedulerTypeError):
        sched.should_preempt(object(), tick=0)  # type: ignore[arg-type]
    with pytest.raises(SchedulerTypeError):
        sched.next(tick=True)
    with pytest.raises(SchedulerValueError):
        sched.remove(-1, tick=0)


def test_logging_debug_en_preemption(caplog: pytest.LogCaptureFixture) -> None:
    sched = SRTFScheduler()
    running = _Proc(pid=1, remaining_burst=6, arrival_tick=0)
    shorter = _Proc(pid=2, remaining_burst=2, arrival_tick=1)

    with caplog.at_level(logging.DEBUG, logger="os_process_engine.scheduling.srtf"):
        sched.add(shorter, tick=1)
        assert sched.should_preempt(running, tick=1) is True
        sched.next(tick=1)

    assert len(caplog.records) == 3
    assert all(getattr(record, "tick", None) == 1 for record in caplog.records)
    assert "desalojo solicitado" in caplog.records[1].message
