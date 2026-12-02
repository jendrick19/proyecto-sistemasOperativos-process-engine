"""Pruebas unitarias del planificador SJF no apropiativo (E2-A)."""

from __future__ import annotations

import logging
from dataclasses import dataclass

import pytest

from os_process_engine.scheduling import (
    SchedulerTypeError,
    SchedulerValueError,
    SJFScheduler,
)


@dataclass
class _Proc:
    pid: int
    remaining_burst: int
    arrival_tick: int = 0
    priority: int = 0


def test_propiedades_basicas_y_cola_vacia() -> None:
    sched = SJFScheduler()

    assert sched.name == "SJF"
    assert sched.is_preemptive is False
    assert sched.is_empty() is True
    assert len(sched) == 0
    assert sched.peek() is None
    assert sched.next(tick=0) is None
    assert sched.ready_queue() == ()
    assert sched.remove(1, tick=0) is None


def test_selecciona_menor_rafaga_primero() -> None:
    sched = SJFScheduler()
    p1 = _Proc(pid=1, remaining_burst=8, arrival_tick=0)
    p2 = _Proc(pid=2, remaining_burst=3, arrival_tick=0)
    p3 = _Proc(pid=3, remaining_burst=5, arrival_tick=0)

    for proc in (p1, p2, p3):
        sched.add(proc, tick=0)

    assert sched.peek() is p2
    assert [p.pid for p in sched.ready_queue()] == [2, 3, 1]
    assert [sched.next(tick=0), sched.next(tick=3), sched.next(tick=8)] == [p2, p3, p1]
    assert sched.next(tick=16) is None


def test_desempate_por_llegada_cuando_rafagas_son_iguales() -> None:
    sched = SJFScheduler()
    # Se insertan en orden inverso de llegada para confirmar que el criterio es arrival_tick
    p_tarde = _Proc(pid=1, remaining_burst=4, arrival_tick=5)
    p_temprano = _Proc(pid=2, remaining_burst=4, arrival_tick=1)
    p_medio = _Proc(pid=3, remaining_burst=4, arrival_tick=3)

    for proc in (p_tarde, p_medio, p_temprano):
        sched.add(proc, tick=5)

    assert [p.pid for p in sched.ready_queue()] == [2, 3, 1]
    assert [sched.next(tick=5), sched.next(tick=9), sched.next(tick=13)] == [
        p_temprano,
        p_medio,
        p_tarde,
    ]


def test_desempate_por_pid_cuando_rafaga_y_llegada_son_iguales() -> None:
    sched = SJFScheduler()
    p3 = _Proc(pid=30, remaining_burst=6, arrival_tick=2)
    p1 = _Proc(pid=10, remaining_burst=6, arrival_tick=2)
    p2 = _Proc(pid=20, remaining_burst=6, arrival_tick=2)

    for proc in (p3, p1, p2):
        sched.add(proc, tick=2)

    assert [p.pid for p in sched.ready_queue()] == [10, 20, 30]
    assert [sched.next(tick=2), sched.next(tick=8), sched.next(tick=14)] == [p1, p2, p3]


def test_sjf_es_no_apropiativo() -> None:
    sched = SJFScheduler()
    running = _Proc(pid=1, remaining_burst=10, arrival_tick=0)
    shorter = _Proc(pid=2, remaining_burst=1, arrival_tick=1)

    sched.add(shorter, tick=1)
    assert sched.should_preempt(running, tick=1) is False
    assert sched.should_preempt(None, tick=1) is False


def test_rechaza_pid_duplicado_y_permite_reencolar_tras_extraccion() -> None:
    sched = SJFScheduler()
    p1 = _Proc(pid=4, remaining_burst=5)
    sched.add(p1, tick=0)

    with pytest.raises(SchedulerValueError, match="PID 4"):
        sched.add(_Proc(pid=4, remaining_burst=2), tick=1)

    assert sched.next(tick=1) is p1
    p1.remaining_burst = 2
    sched.add(p1, tick=4)
    assert sched.next(tick=4) is p1


def test_remove_conserva_propiedad_de_monticulo() -> None:
    sched = SJFScheduler()
    p1 = _Proc(pid=1, remaining_burst=9, arrival_tick=0)
    p2 = _Proc(pid=2, remaining_burst=2, arrival_tick=0)
    p3 = _Proc(pid=3, remaining_burst=5, arrival_tick=0)
    p4 = _Proc(pid=4, remaining_burst=4, arrival_tick=0)
    for proc in (p1, p2, p3, p4):
        sched.add(proc, tick=0)

    # Retirar la raíz del montículo (PID 2) y un elemento intermedio (PID 3)
    assert sched.remove(99, tick=1) is None
    assert sched.remove(2, tick=1) is p2
    assert sched.peek() is p4
    assert sched.remove(3, tick=1) is p3
    assert [p.pid for p in sched.ready_queue()] == [4, 1]
    assert [sched.next(tick=1), sched.next(tick=5)] == [p4, p1]


def test_clear_vacia_el_monticulo() -> None:
    sched = SJFScheduler()
    p1 = _Proc(pid=1, remaining_burst=3)
    sched.add(p1, tick=0)
    sched.clear()

    assert sched.is_empty() is True
    assert sched.peek() is None
    sched.add(p1, tick=2)
    assert sched.next(tick=2) is p1


def test_validacion_de_entradas_invalidas() -> None:
    sched = SJFScheduler()
    with pytest.raises(SchedulerValueError):
        sched.add(_Proc(pid=1, remaining_burst=0), tick=0)
    with pytest.raises(SchedulerValueError):
        sched.next(tick=-1)
    with pytest.raises(SchedulerTypeError):
        sched.add(_Proc(pid=1, remaining_burst=3), tick=False)
    with pytest.raises(SchedulerValueError):
        sched.remove(-1, tick=0)


def test_logging_debug_incluye_tick(caplog: pytest.LogCaptureFixture) -> None:
    sched = SJFScheduler()
    p1 = _Proc(pid=5, remaining_burst=3, arrival_tick=1)

    with caplog.at_level(logging.DEBUG, logger="os_process_engine.scheduling.sjf"):
        sched.add(p1, tick=1)
        sched.next(tick=2)

    assert len(caplog.records) == 2
    assert getattr(caplog.records[0], "tick", None) == 1
    assert getattr(caplog.records[1], "tick", None) == 2
