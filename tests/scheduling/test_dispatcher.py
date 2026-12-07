from __future__ import annotations

import pytest

from os_process_engine.core.pcb import PCB
from os_process_engine.core.states import ProcessState
from os_process_engine.scheduling.dispatcher import (
    Dispatcher,
    DispatcherTypeError,
    DispatcherValueError,
)


def _pcb(pid: int, **kwargs: object) -> PCB:
    return PCB(pid=pid, remaining_burst=5, **kwargs)  # type: ignore[arg-type]


def test_primer_despacho_no_es_cambio_de_contexto() -> None:
    d = Dispatcher(context_switch_ticks=2)
    result = d.dispatch(_pcb(1), tick=0)
    assert result.outgoing_pid is None
    assert not result.is_context_switch
    assert result.cost_ticks == 0
    assert d.switch_count == 0
    assert d.last_pid == 1


def test_cambio_entre_procesos_distintos_cobra_el_costo() -> None:
    d = Dispatcher(context_switch_ticks=2)
    d.dispatch(_pcb(1))
    result = d.dispatch(_pcb(2), tick=4)
    assert result.is_context_switch
    assert (result.outgoing_pid, result.incoming_pid, result.cost_ticks) == (1, 2, 2)
    assert (d.switch_count, d.total_switch_ticks) == (1, 2)
    assert result.real_ns >= 0


def test_mismo_pid_no_cobra_ni_cuenta() -> None:
    d = Dispatcher(context_switch_ticks=3)
    p1 = _pcb(1)
    d.dispatch(p1)
    result = d.dispatch(p1, tick=7)
    assert not result.is_context_switch
    assert result.cost_ticks == 0
    assert d.switch_count == 0


def test_costo_cero_cuenta_el_cambio_sin_ticks() -> None:
    d = Dispatcher(context_switch_ticks=0)
    d.dispatch(_pcb(1))
    result = d.dispatch(_pcb(2))
    assert result.is_context_switch
    assert (d.switch_count, d.total_switch_ticks) == (1, 0)


def test_guarda_y_restaura_registros() -> None:
    d = Dispatcher()
    p1 = _pcb(1, registers={"ax": 1})
    p2 = _pcb(2, registers={"ax": 50})
    d.dispatch(p1)
    d.write_register("ax", 99)  # P1 modifica la CPU mientras ejecuta
    d.dispatch(p2)
    assert p1.registers == {"ax": 99}  # contexto de P1 guardado en su PCB
    assert d.cpu_registers == {"ax": 50}  # contexto de P2 cargado en la CPU
    d.dispatch(p1)
    assert d.cpu_registers == {"ax": 99}  # P1 recupera su contexto


def test_no_guarda_contexto_de_proceso_terminado() -> None:
    d = Dispatcher()
    p1 = _pcb(1, registers={"ax": 1})
    d.dispatch(p1)
    d.write_register("ax", 42)
    p1.state = ProcessState.TERMINATED
    d.dispatch(_pcb(2))
    assert p1.registers == {"ax": 1}


def test_no_despacha_proceso_terminado() -> None:
    p = _pcb(1)
    p.state = ProcessState.TERMINATED
    with pytest.raises(DispatcherValueError):
        Dispatcher().dispatch(p)


@pytest.mark.parametrize("costo", [-1, True, 1.5, "2"])
def test_costo_invalido(costo: object) -> None:
    with pytest.raises((DispatcherTypeError, DispatcherValueError)):
        Dispatcher(context_switch_ticks=costo)  # type: ignore[arg-type]


def test_entradas_invalidas_en_dispatch() -> None:
    d = Dispatcher()
    with pytest.raises(DispatcherTypeError):
        d.dispatch("P1")  # type: ignore[arg-type]
    with pytest.raises(DispatcherValueError):
        d.dispatch(_pcb(1), tick=-1)


def test_write_register_invalido() -> None:
    d = Dispatcher()
    with pytest.raises(DispatcherValueError):
        d.write_register(" ", 1)
    with pytest.raises(DispatcherTypeError):
        d.write_register("ax", True)


def test_reset() -> None:
    d = Dispatcher(context_switch_ticks=1)
    d.dispatch(_pcb(1))
    d.dispatch(_pcb(2))
    d.reset()
    assert (d.last_pid, d.switch_count, d.total_switch_ticks, d.total_real_ns) == (None, 0, 0, 0)
    assert d.cpu_registers == {}
