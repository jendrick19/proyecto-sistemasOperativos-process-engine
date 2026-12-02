from __future__ import annotations

import pytest

from os_process_engine.core.pcb import PCB
from os_process_engine.core.state_machine import StateMachine
from os_process_engine.core.states import (
    VALID_TRANSITIONS,
    InvalidTransitionError,
    ProcessState,
)


def test_enum_contiene_todos_los_estados_esperados() -> None:
    esperados = {
        "NEW",
        "READY",
        "RUNNING",
        "WAITING",
        "UNINTERRUPTIBLE_SLEEP",
        "SUSPENDED_READY",
        "SUSPENDED_BLOCKED",
        "TERMINATED",
    }
    assert {state.value for state in ProcessState} == esperados


def test_todas_las_transiciones_validas_estan_permitidas() -> None:
    sm = StateMachine()
    for origen, destinos in VALID_TRANSITIONS.items():
        assert sm.allowed_transitions(origen) == destinos
        for destino in destinos:
            assert sm.can_transition(origen, destino) is True
            pcb = PCB(pid=1, state=origen)
            nuevo = sm.transition(pcb, destino)
            assert nuevo == destino
            assert pcb.state is destino


def test_estado_d_solo_sale_a_ready() -> None:
    sm = StateMachine()
    assert sm.allowed_transitions(ProcessState.UNINTERRUPTIBLE_SLEEP) == frozenset(
        {ProcessState.READY}
    )

    pcb = PCB(pid=7, state=ProcessState.UNINTERRUPTIBLE_SLEEP)
    for destino in ProcessState:
        if destino == ProcessState.READY:
            continue
        assert sm.can_transition(ProcessState.UNINTERRUPTIBLE_SLEEP, destino) is False
        with pytest.raises(InvalidTransitionError, match="estado D"):
            sm.transition(pcb, destino)

    sm.transition(pcb, ProcessState.READY, tick=10)
    assert pcb.state is ProcessState.READY


def test_terminated_no_tiene_transiciones_salientes() -> None:
    sm = StateMachine()
    assert sm.allowed_transitions(ProcessState.TERMINATED) == frozenset()
    pcb = PCB(pid=3, state=ProcessState.TERMINATED)
    for destino in ProcessState:
        with pytest.raises(InvalidTransitionError):
            sm.transition(pcb, destino)


@pytest.mark.parametrize(
    ("origen", "destino"),
    [
        (ProcessState.NEW, ProcessState.RUNNING),
        (ProcessState.NEW, ProcessState.WAITING),
        (ProcessState.READY, ProcessState.WAITING),
        (ProcessState.READY, ProcessState.UNINTERRUPTIBLE_SLEEP),
        (ProcessState.WAITING, ProcessState.RUNNING),
        (ProcessState.SUSPENDED_READY, ProcessState.RUNNING),
    ],
)
def test_transiciones_invalidas_lanzan_error(origen: ProcessState, destino: ProcessState) -> None:
    sm = StateMachine()
    pcb = PCB(pid=2, state=origen)
    assert sm.can_transition(origen, destino) is False
    with pytest.raises(InvalidTransitionError) as exc_info:
        sm.transition(pcb, destino)
    assert exc_info.value.current_state == origen
    assert exc_info.value.target_state == destino
    assert exc_info.value.pid == 2
    assert pcb.state is origen


def test_flujo_completo_con_preemption_y_marcas_temporales() -> None:
    sm = StateMachine()
    pcb = PCB(pid=1, arrival_tick=0, remaining_burst=6)

    sm.transition(pcb, ProcessState.READY, tick=0)
    sm.transition(pcb, ProcessState.RUNNING, tick=2)
    assert pcb.start_tick == 2

    # Desalojo por quantum y posterior reanudación no deben alterar start_tick
    sm.transition(pcb, ProcessState.READY, tick=4)
    sm.transition(pcb, ProcessState.RUNNING, tick=6)
    assert pcb.start_tick == 2

    sm.transition(pcb, ProcessState.TERMINATED, tick=9)
    assert pcb.finish_tick == 9
    assert pcb.state is ProcessState.TERMINATED


def test_suspension_y_reanudacion() -> None:
    sm = StateMachine()
    pcb = PCB(pid=4, state=ProcessState.WAITING)

    sm.transition(pcb, ProcessState.SUSPENDED_BLOCKED)
    sm.transition(pcb, ProcessState.SUSPENDED_READY)
    sm.transition(pcb, ProcessState.READY)
    assert pcb.state is ProcessState.READY


def test_rechaza_estados_desconocidos_y_ticks_invalidos() -> None:
    sm = StateMachine()
    assert sm.can_transition("INVALIDO", ProcessState.READY) is False
    assert sm.can_transition(ProcessState.NEW, "INVALIDO") is False
    assert sm.can_transition(123, ProcessState.READY) is False  # type: ignore[arg-type]

    pcb = PCB(pid=1)
    with pytest.raises(InvalidTransitionError):
        sm.transition(pcb, "INVALIDO")

    with pytest.raises(InvalidTransitionError):
        sm.allowed_transitions("INVALIDO")

    with pytest.raises(ValueError, match="tick"):
        sm.transition(pcb, ProcessState.READY, tick=-1)

    with pytest.raises(ValueError, match="tick"):
        sm.transition(pcb, ProcessState.READY, tick=True)
