"""Pruebas unitarias del planificador FCFS (E2-A)."""

from __future__ import annotations

import logging
from dataclasses import dataclass

import pytest

from os_process_engine.scheduling import (
    FCFSScheduler,
    SchedulerTypeError,
    SchedulerValueError,
)


@dataclass
class _Proc:
    pid: int
    remaining_burst: int
    arrival_tick: int = 0
    priority: int = 0


def test_propiedades_basicas_y_cola_vacia() -> None:
    sched = FCFSScheduler()

    assert sched.name == "FCFS"
    assert sched.is_preemptive is False
    assert sched.is_empty() is True
    assert len(sched) == 0
    assert sched.peek() is None
    assert sched.next(tick=0) is None
    assert sched.ready_queue() == ()
    assert sched.remove(1, tick=0) is None


def test_orden_fifo_estricto_con_efecto_convoy() -> None:
    sched = FCFSScheduler()
    p1 = _Proc(pid=1, remaining_burst=24, arrival_tick=0)
    p2 = _Proc(pid=2, remaining_burst=3, arrival_tick=0)
    p3 = _Proc(pid=3, remaining_burst=3, arrival_tick=0)

    sched.add(p1, tick=0)
    sched.add(p2, tick=0)
    sched.add(p3, tick=0)

    assert len(sched) == 3
    assert sched.peek() is p1
    assert [p.pid for p in sched.ready_queue()] == [1, 2, 3]

    assert sched.next(tick=0) is p1
    assert sched.next(tick=24) is p2
    assert sched.next(tick=27) is p3
    assert sched.next(tick=30) is None
    assert sched.is_empty() is True


def test_llegadas_escalonadas_y_reencolado_tras_salida() -> None:
    sched = FCFSScheduler()
    p1 = _Proc(pid=1, remaining_burst=5, arrival_tick=0)
    p2 = _Proc(pid=2, remaining_burst=2, arrival_tick=2)
    p3 = _Proc(pid=3, remaining_burst=4, arrival_tick=4)

    sched.add(p1, tick=0)
    assert sched.next(tick=0) is p1

    # Mientras P1 está fuera (ejecutando o en E/S), llegan P2 y P3
    sched.add(p2, tick=2)
    sched.add(p3, tick=4)
    # P1 vuelve a READY después de P2 y P3 -> entra al final de la cola FIFO
    p1.remaining_burst = 3
    sched.add(p1, tick=5)

    assert [p.pid for p in sched.ready_queue()] == [2, 3, 1]
    assert [sched.next(tick=5), sched.next(tick=7), sched.next(tick=11)] == [p2, p3, p1]


def test_fcfs_nunca_solicita_preemption() -> None:
    sched = FCFSScheduler()
    running = _Proc(pid=1, remaining_burst=20, arrival_tick=0)
    shorter = _Proc(pid=2, remaining_burst=1, arrival_tick=1)

    sched.add(shorter, tick=1)
    assert sched.should_preempt(running, tick=1) is False
    assert sched.should_preempt(None, tick=1) is False


def test_rechaza_pid_duplicado_en_cola() -> None:
    sched = FCFSScheduler()
    p1 = _Proc(pid=7, remaining_burst=5)
    sched.add(p1, tick=0)

    with pytest.raises(SchedulerValueError, match="PID 7"):
        sched.add(_Proc(pid=7, remaining_burst=2), tick=1)

    assert len(sched) == 1


def test_remove_conserva_orden_fifo() -> None:
    sched = FCFSScheduler()
    p1 = _Proc(pid=1, remaining_burst=4)
    p2 = _Proc(pid=2, remaining_burst=6)
    p3 = _Proc(pid=3, remaining_burst=2)
    for proc in (p1, p2, p3):
        sched.add(proc, tick=0)

    assert sched.remove(99, tick=1) is None
    assert sched.remove(2, tick=1) is p2
    assert [p.pid for p in sched.ready_queue()] == [1, 3]
    assert len(sched) == 2

    # Tras retirar PID 2, se puede volver a encolar sin error de duplicado
    sched.add(p2, tick=2)
    assert [p.pid for p in sched.ready_queue()] == [1, 3, 2]


def test_clear_vacia_y_reinicia_estado() -> None:
    sched = FCFSScheduler()
    p1 = _Proc(pid=1, remaining_burst=5)
    sched.add(p1, tick=0)
    sched.clear()

    assert sched.is_empty() is True
    assert sched.peek() is None
    sched.add(p1, tick=1)
    assert sched.next(tick=1) is p1


def test_validacion_de_entradas_invalidas() -> None:
    sched = FCFSScheduler()
    with pytest.raises(SchedulerValueError):
        sched.add(_Proc(pid=1, remaining_burst=0), tick=0)
    with pytest.raises(SchedulerValueError):
        sched.add(_Proc(pid=1, remaining_burst=3), tick=-1)
    with pytest.raises(SchedulerTypeError):
        sched.add(_Proc(pid=1, remaining_burst=3), tick=True)
    with pytest.raises(SchedulerValueError):
        sched.next(tick=-2)
    with pytest.raises(SchedulerTypeError):
        sched.remove(True, tick=0)  # type: ignore[arg-type]


def test_logging_debug_incluye_tick(caplog: pytest.LogCaptureFixture) -> None:
    sched = FCFSScheduler()
    p1 = _Proc(pid=10, remaining_burst=4)

    with caplog.at_level(logging.DEBUG, logger="os_process_engine.scheduling.fcfs"):
        sched.add(p1, tick=3)
        sched.next(tick=5)

    assert len(caplog.records) == 2
    assert getattr(caplog.records[0], "tick", None) == 3
    assert getattr(caplog.records[1], "tick", None) == 5
