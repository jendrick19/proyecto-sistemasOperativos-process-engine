"""Pruebas del dispatcher y planificador a mediano plazo (E2-C)."""

from __future__ import annotations

import pytest

from os_process_engine.core.pcb import PCB
from os_process_engine.core.states import ProcessState
from os_process_engine.scheduling import (
    Dispatcher,
    DispatcherTypeError,
    DispatcherValueError,
    MediumTermScheduler,
    MediumTermTypeError,
    MediumTermValueError,
)
from os_process_engine.scheduling.fcfs import FCFSScheduler


def test_primer_despacho_no_es_cambio_de_contexto() -> None:
    dispatcher = Dispatcher(context_switch_cost=3)
    process = PCB(pid=1, state=ProcessState.READY, pc=10, registers={"ax": 7})

    assert dispatcher.dispatch(None, process, tick=0) is process
    assert dispatcher.context_switches == 0
    assert dispatcher.simulated_ticks == 0
    assert process.pc == 10
    assert process.registers == {"ax": 7}


def test_cambia_contexto_guarda_y_restaura_solo_entre_pids_distintos() -> None:
    dispatcher = Dispatcher(context_switch_cost=2)
    first = PCB(pid=1, state=ProcessState.RUNNING, pc=15, registers={"ax": 4})
    second = PCB(pid=2, state=ProcessState.READY, pc=20, registers={"bx": 8})

    dispatcher.dispatch(None, first)
    assert dispatcher.dispatch(first, first) is first
    assert dispatcher.context_switches == 0

    assert dispatcher.dispatch(first, second) is second
    assert dispatcher.context_switches == 1
    assert dispatcher.total_context_switch_ticks == 2
    assert dispatcher.last_real_switch_ns >= 0
    assert first.pc == 15
    assert first.registers == {"ax": 4}
    assert second.pc == 20
    assert second.registers == {"bx": 8}


def test_costo_cero_positivo_y_alias_cs_cost() -> None:
    dispatcher = Dispatcher(cs_cost=5)
    assert dispatcher.cs_cost == 5

    first = PCB(pid=1, state=ProcessState.RUNNING)
    second = PCB(pid=2, state=ProcessState.READY)
    dispatcher.dispatch(None, first)
    dispatcher.dispatch(first, second)
    assert dispatcher.context_switches == 1
    assert dispatcher.simulated_ticks == 5

    zero = Dispatcher()
    zero.dispatch(None, first)
    zero.dispatch(first, second)
    assert zero.simulated_ticks == 0


@pytest.mark.parametrize("cost", [-1, True, 1.5, "2"])
def test_costos_invalidos(cost: object) -> None:
    with pytest.raises((DispatcherTypeError, DispatcherValueError)):
        Dispatcher(cost)  # type: ignore[arg-type]


def test_dispatch_rechaza_objetos_invalidos() -> None:
    dispatcher = Dispatcher()
    with pytest.raises(DispatcherTypeError):
        dispatcher.dispatch(object(), None)  # type: ignore[arg-type]


def test_reset_counts() -> None:
    dispatcher = Dispatcher(context_switch_cost=1)
    first = PCB(pid=1, state=ProcessState.RUNNING)
    second = PCB(pid=2, state=ProcessState.READY)
    dispatcher.dispatch(None, first)
    dispatcher.dispatch(first, second)

    dispatcher.reset_counts()
    assert dispatcher.context_switches == 0
    assert dispatcher.simulated_ticks == 0
    assert dispatcher.real_switch_ns == 0
    assert dispatcher.current_pid is None


def test_suspende_y_reanuda_ready() -> None:
    scheduler = FCFSScheduler()
    medium = MediumTermScheduler(max_ready=2)
    process = PCB(pid=1, state=ProcessState.READY, remaining_burst=4)
    scheduler.add(process)

    assert medium.suspend(process, tick=3, scheduler=scheduler) is process
    assert process.state == ProcessState.SUSPENDED_READY
    assert medium.is_suspended(1)
    assert len(scheduler) == 0

    assert medium.resume(process, tick=5, scheduler=scheduler) is process
    assert process.state == ProcessState.READY
    assert not medium.is_suspended(1)
    assert len(scheduler) == 1


def test_suspende_waiting_y_reanuda_a_waiting() -> None:
    medium = MediumTermScheduler()
    process = PCB(pid=2, state=ProcessState.WAITING)

    medium.suspend(process)
    assert process.state == ProcessState.SUSPENDED_BLOCKED
    medium.resume(process)
    assert process.state == ProcessState.WAITING


def test_no_suspende_estado_d() -> None:
    medium = MediumTermScheduler()
    process = PCB(pid=3, state=ProcessState.UNINTERRUPTIBLE_SLEEP)

    with pytest.raises(MediumTermValueError, match="D"):
        medium.suspend(process)
    assert process.state == ProcessState.UNINTERRUPTIBLE_SLEEP
    assert medium.suspended_count == 0


def test_suspend_if_overloaded() -> None:
    medium = MediumTermScheduler(max_ready=1)
    process = PCB(pid=4, state=ProcessState.READY, remaining_burst=2)

    assert medium.suspend_if_overloaded(process, ready_count=2) is True
    assert process.state == ProcessState.SUSPENDED_READY
    assert medium.suspend_if_overloaded(process, ready_count=1) is False


def test_idle_y_mismo_pid_no_cobra_cambio_de_contexto() -> None:
    dispatcher = Dispatcher(context_switch_cost=2)
    p1 = PCB(pid=1, state=ProcessState.READY)
    p2 = PCB(pid=2, state=ProcessState.READY)

    dispatcher.dispatch(None, p1, tick=0)
    dispatcher.dispatch(p1, None, tick=2)  # CPU ociosa
    assert dispatcher.current_pid is None
    dispatcher.dispatch(None, p1, tick=4)  # vuelve el mismo PID
    assert dispatcher.context_switches == 0

    dispatcher.dispatch(p1, None, tick=5)
    dispatcher.dispatch(None, p2, tick=6)  # cambia a PID distinto tras idle
    assert dispatcher.context_switches == 1
    assert dispatcher.total_real_ns == dispatcher.real_switch_ns


def test_medium_term_validaciones_y_casos_borde() -> None:
    scheduler = FCFSScheduler()
    medium = MediumTermScheduler(max_ready=1)
    p1 = PCB(pid=1, state=ProcessState.READY, remaining_burst=3)
    p2 = PCB(pid=2, state=ProcessState.RUNNING, remaining_burst=2)
    p3 = PCB(pid=3, state=ProcessState.NEW, remaining_burst=1)
    scheduler.add(p1)

    with pytest.raises(MediumTermValueError):
        MediumTermScheduler(max_ready=-1)
    with pytest.raises(MediumTermTypeError):
        MediumTermScheduler(max_ready=True)  # type: ignore[arg-type]

    assert medium.suspend(p2, tick=1) is p2
    assert p2.state == ProcessState.SUSPENDED_READY
    assert medium.get_suspended(2) is p2
    assert medium.suspended_processes == (p2,)

    with pytest.raises(MediumTermValueError):
        medium.suspend(p3)
    with pytest.raises(MediumTermValueError):
        medium.resume(p1)
    with pytest.raises(MediumTermValueError):
        medium.resume(p2, scheduler=scheduler)

    medium.clear()
    assert medium.suspended_count == 0
    assert medium.get_suspended(2) is None
    assert MediumTermScheduler().suspend_if_overloaded(p1, ready_count=5) is False

    with pytest.raises(MediumTermTypeError):
        medium.suspend("no-pcb")  # type: ignore[arg-type]
    with pytest.raises(MediumTermTypeError):
        medium.suspend(p1, tick=True)  # type: ignore[arg-type]
    with pytest.raises(MediumTermValueError):
        medium.suspend(p1, tick=-1)
    with pytest.raises(MediumTermTypeError):
        medium.suspend(p1, scheduler="FCFS")  # type: ignore[arg-type]
    with pytest.raises(MediumTermTypeError):
        medium.is_suspended(True)  # type: ignore[arg-type]
    with pytest.raises(MediumTermValueError):
        medium.is_suspended(-1)
    with pytest.raises(MediumTermTypeError):
        medium.suspend_if_overloaded(p1, ready_count=True)  # type: ignore[arg-type]
    with pytest.raises(MediumTermValueError):
        medium.suspend_if_overloaded(p1, ready_count=-1)
