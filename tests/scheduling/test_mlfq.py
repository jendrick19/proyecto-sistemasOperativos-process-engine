"""Pruebas unitarias del planificador MLFQ de 3 colas con boost (E2-B)."""

from __future__ import annotations

from dataclasses import dataclass

import pytest

from os_process_engine.scheduling.base import SchedulerTypeError, SchedulerValueError
from os_process_engine.scheduling.mlfq import MLFQScheduler


@dataclass
class _Proc:
    pid: int
    remaining_burst: int
    arrival_tick: int = 0
    priority: int = 0


def test_propiedades_basicas_y_cola_vacia() -> None:
    sched = MLFQScheduler(quantums=(2, 4, 8), boost_interval=15)

    assert sched.name == "MLFQ"
    assert sched.is_preemptive is True
    assert sched.quantums == (2, 4, 8)
    assert sched.boost_interval == 15
    assert sched.is_empty() is True
    assert len(sched) == 0
    assert sched.peek() is None
    assert sched.next(tick=0) is None
    assert sched.ready_queue() == ()
    assert sched.queue_levels() == ((), (), ())
    assert sched.remove(1, tick=0) is None
    assert sched.should_preempt(None, tick=0) is False


def test_validacion_parametros_mlfq() -> None:
    with pytest.raises(SchedulerTypeError):
        MLFQScheduler(quantums="248")  # type: ignore[arg-type]

    with pytest.raises(SchedulerValueError):
        MLFQScheduler(quantums=(2, 4))  # type: ignore[arg-type]

    with pytest.raises(SchedulerValueError):
        MLFQScheduler(quantums=(2, 0, 8))

    with pytest.raises(SchedulerTypeError):
        MLFQScheduler(quantums=(True, 4, 8))

    with pytest.raises(SchedulerValueError):
        MLFQScheduler(boost_interval=0)

    with pytest.raises(SchedulerTypeError):
        MLFQScheduler(boost_interval=False)


def test_descenso_de_colas_al_agotar_quantum() -> None:
    sched = MLFQScheduler(quantums=(2, 4, 8), boost_interval=100)
    p1 = _Proc(pid=1, remaining_burst=10)
    p2 = _Proc(pid=2, remaining_burst=1)

    sched.add(p1, tick=0)
    sched.add(p2, tick=0)
    assert sched.level_of(1) == 0
    assert sched.level_of(2) == 0

    # Despacha P1 en Q0 (quantum=2)
    assert sched.next(tick=0) is p1
    for t in (1, 2):
        p1.remaining_burst -= 1
        sched.on_tick(p1, tick=t)
    assert sched.should_preempt(p1, tick=2) is True

    # P1 agotó Q0 -> desciende a Q1 al reencolarse
    sched.add(p1, tick=2)
    assert sched.level_of(1) == 1
    q0, q1, q2 = sched.queue_levels()
    assert [p.pid for p in q0] == [2]
    assert [p.pid for p in q1] == [1]
    assert q2 == ()

    # P2 corre en Q0 y termina (remaining_burst=0)
    assert sched.next(tick=2) is p2
    p2.remaining_burst = 0
    sched.on_tick(p2, tick=3)
    assert sched.should_preempt(p2, tick=3) is False

    # Agregamos P3 para observar el descenso de P1 desde Q1 -> Q2
    p3 = _Proc(pid=3, remaining_burst=2)
    assert sched.next(tick=3) is p1  # ahora en Q1 (quantum=4)
    sched.add(p3, tick=7)  # llega P3 a Q0
    assert sched.should_preempt(p1, tick=7) is True  # por cola superior Q0

    # Si P1 agota los 4 ticks de Q1 antes de reencolarse, baja a Q2
    for t in range(4, 8):
        p1.remaining_burst -= 1
        sched.on_tick(p1, tick=t)
    assert sched.should_preempt(p1, tick=8) is True
    sched.add(p1, tick=8)
    assert sched.level_of(1) == 2


def test_desalojo_por_cola_superior_conserva_nivel() -> None:
    sched = MLFQScheduler(quantums=(2, 4, 8), boost_interval=100)
    p1 = _Proc(pid=1, remaining_burst=8)
    p2 = _Proc(pid=2, remaining_burst=2)

    sched.add(p1, tick=0)
    sched.add(p2, tick=0)
    assert sched.next(tick=0) is p1
    # Agota Q0 para bajar a Q1
    p1.remaining_burst -= 2
    sched.on_tick(p1, tick=1)
    sched.on_tick(p1, tick=2)
    sched.add(p1, tick=2)
    assert sched.level_of(1) == 1

    # Despacha P2 (Q0) y termina
    assert sched.next(tick=2) is p2
    p2.remaining_burst = 0
    sched.on_tick(p2, tick=3)

    # Despacha P1 desde Q1; tras solo 1 tick llega P3 a Q0
    assert sched.next(tick=3) is p1
    p1.remaining_burst -= 1
    sched.on_tick(p1, tick=4)

    p3 = _Proc(pid=3, remaining_burst=1)
    sched.add(p3, tick=4)
    assert sched.should_preempt(p1, tick=4) is True

    # P1 no agotó quantum de Q1 (1/4), así que conserva nivel 1
    sched.add(p1, tick=4)
    assert sched.level_of(1) == 1


def test_boost_periodico_promueve_todas_las_colas_a_q0() -> None:
    sched = MLFQScheduler(quantums=(1, 2, 4), boost_interval=5)
    p1 = _Proc(pid=1, remaining_burst=10)
    p2 = _Proc(pid=2, remaining_burst=10)

    sched.add(p1, tick=0)
    sched.add(p2, tick=0)

    # P1 consume 1 tick en Q0 y baja a Q1
    assert sched.next(tick=0) is p1
    p1.remaining_burst -= 1
    sched.on_tick(p1, tick=1)
    sched.add(p1, tick=1)
    assert sched.level_of(1) == 1

    # P2 consume 1 tick en Q0 y baja a Q1
    assert sched.next(tick=1) is p2
    p2.remaining_burst -= 1
    sched.on_tick(p2, tick=2)
    sched.add(p2, tick=2)
    assert sched.level_of(2) == 1

    # P1 consume 2 ticks en Q1 y baja a Q2
    assert sched.next(tick=2) is p1
    p1.remaining_burst -= 2
    sched.on_tick(p1, tick=3)
    sched.on_tick(p1, tick=4)
    sched.add(p1, tick=4)
    assert sched.level_of(1) == 2

    # Tick 5 dispara el boost periódico: ambos vuelven a Q0
    sched.on_tick(None, tick=5)
    assert sched.level_of(1) == 0
    assert sched.level_of(2) == 0
    q0, q1, q2 = sched.queue_levels()
    assert {p.pid for p in q0} == {1, 2}
    assert q1 == ()
    assert q2 == ()


def test_remove_clear_y_duplicados() -> None:
    sched = MLFQScheduler()
    p1 = _Proc(pid=1, remaining_burst=3)
    sched.add(p1, tick=0)

    with pytest.raises(SchedulerValueError):
        sched.add(_Proc(pid=1, remaining_burst=2), tick=1)

    assert sched.remove(1, tick=1) is p1
    assert sched.remove(99, tick=1) is None
    assert sched.level_of(1) is None

    sched.add(p1, tick=2)
    sched.clear()
    assert sched.is_empty() is True
    assert sched.level_of(1) is None
