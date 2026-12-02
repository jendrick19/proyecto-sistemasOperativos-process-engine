from __future__ import annotations

import pytest

from os_process_engine.core.pcb import (
    PCB,
    PCBError,
    PCBTypeError,
    PCBValidationError,
)
from os_process_engine.core.states import ProcessState


def test_creacion_minima_por_defecto() -> None:
    pcb = PCB(pid=1)
    assert pcb.pid == 1
    assert pcb.ppid is None
    assert pcb.state is ProcessState.NEW
    assert pcb.priority == 0
    assert pcb.pc == 0
    assert pcb.registers == {}
    assert pcb.remaining_burst == 0
    assert pcb.arrival_tick == 0
    assert pcb.start_tick is None
    assert pcb.finish_tick is None
    assert pcb.pending_io_ticks == 0
    assert pcb.waiting_ticks == 0
    assert pcb.name == ""
    assert pcb.is_finished is True
    assert pcb.has_pending_io is False


def test_creacion_completa_valida() -> None:
    regs = {"AX": 10, "BX": -4}
    pcb = PCB(
        pid=2,
        ppid=1,
        state="READY",
        priority=3,
        pc=5,
        registers=regs,
        remaining_burst=12,
        arrival_tick=2,
        start_tick=4,
        finish_tick=16,
        pending_io_ticks=3,
        waiting_ticks=2,
        name="worker",
    )
    assert pcb.pid == 2
    assert pcb.ppid == 1
    assert pcb.state == "READY"
    assert pcb.priority == 3
    assert pcb.pc == 5
    assert pcb.registers == {"AX": 10, "BX": -4}
    assert pcb.remaining_burst == 12
    assert pcb.arrival_tick == 2
    assert pcb.start_tick == 4
    assert pcb.finish_tick == 16
    assert pcb.pending_io_ticks == 3
    assert pcb.waiting_ticks == 2
    assert pcb.name == "worker"
    assert pcb.is_finished is False
    assert pcb.has_pending_io is True

    # El diccionario interno debe ser una copia defensiva del recibido
    regs["AX"] = 999
    assert pcb.registers["AX"] == 10


def test_jerarquia_de_excepciones() -> None:
    assert issubclass(PCBTypeError, PCBError)
    assert issubclass(PCBTypeError, TypeError)
    assert issubclass(PCBValidationError, PCBError)
    assert issubclass(PCBValidationError, ValueError)


@pytest.mark.parametrize("valor_invalido", [True, False, 1.5, "1", None])
def test_rechaza_tipos_no_enteros_en_pid(valor_invalido: object) -> None:
    with pytest.raises(PCBTypeError):
        PCB(pid=valor_invalido)  # type: ignore[arg-type]


@pytest.mark.parametrize(
    "campo",
    [
        "priority",
        "pc",
        "remaining_burst",
        "arrival_tick",
        "pending_io_ticks",
        "waiting_ticks",
    ],
)
def test_rechaza_negativos_y_booleanos_en_campos_enteros(campo: str) -> None:
    with pytest.raises(PCBValidationError):
        PCB(pid=1, **{campo: -1})  # type: ignore[arg-type]

    with pytest.raises(PCBTypeError):
        PCB(pid=1, **{campo: True})  # type: ignore[arg-type]


def test_rechaza_pid_negativo_o_autoparentesco() -> None:
    with pytest.raises(PCBValidationError):
        PCB(pid=-1)

    with pytest.raises(PCBValidationError, match="padre de sí mismo"):
        PCB(pid=5, ppid=5)

    with pytest.raises(PCBValidationError):
        PCB(pid=5, ppid=-2)


def test_rechaza_state_o_name_invalidos() -> None:
    with pytest.raises(PCBTypeError):
        PCB(pid=1, state=123)  # type: ignore[arg-type]

    with pytest.raises(PCBValidationError):
        PCB(pid=1, state="   ")

    with pytest.raises(PCBValidationError):
        PCB(pid=1, state="UNKNOWN")

    with pytest.raises(PCBTypeError):
        PCB(pid=1, name=42)  # type: ignore[arg-type]


def test_validacion_de_registros() -> None:
    with pytest.raises(PCBTypeError):
        PCB(pid=1, registers=["AX"])  # type: ignore[arg-type]

    with pytest.raises(PCBValidationError):
        PCB(pid=1, registers={"": 1})

    with pytest.raises(PCBTypeError):
        PCB(pid=1, registers={"AX": True})

    with pytest.raises(PCBTypeError):
        PCB(pid=1, registers={"AX": "10"})  # type: ignore[dict-item]


def test_validacion_orden_temporal_en_construccion() -> None:
    with pytest.raises(PCBValidationError, match="start_tick"):
        PCB(pid=1, arrival_tick=5, start_tick=3)

    with pytest.raises(PCBValidationError, match="start_tick"):
        PCB(pid=1, arrival_tick=0, finish_tick=10)

    with pytest.raises(PCBValidationError, match="finish_tick"):
        PCB(pid=1, arrival_tick=0, start_tick=6, finish_tick=4)


def test_consume_cpu_avanza_pc_y_descuenta_rafaga() -> None:
    pcb = PCB(pid=1, pc=0, remaining_burst=5)
    restante = pcb.consume_cpu(2)
    assert restante == 3
    assert pcb.remaining_burst == 3
    assert pcb.pc == 2
    assert pcb.is_finished is False

    restante = pcb.consume_cpu(3)
    assert restante == 0
    assert pcb.pc == 5
    assert pcb.is_finished is True


def test_consume_cpu_rechaza_valores_invalidos() -> None:
    pcb = PCB(pid=1, remaining_burst=3)
    with pytest.raises(PCBValidationError):
        pcb.consume_cpu(0)
    with pytest.raises(PCBValidationError):
        pcb.consume_cpu(-1)
    with pytest.raises(PCBValidationError):
        pcb.consume_cpu(4)
    with pytest.raises(PCBTypeError):
        pcb.consume_cpu(True)


def test_io_pendiente_schedule_y_consume() -> None:
    pcb = PCB(pid=1)
    pcb.schedule_io(4)
    assert pcb.pending_io_ticks == 4
    assert pcb.has_pending_io is True

    assert pcb.consume_io(1) == 3
    assert pcb.consume_io(3) == 0
    assert pcb.has_pending_io is False

    with pytest.raises(PCBValidationError):
        pcb.consume_io(1)
    with pytest.raises(PCBValidationError):
        pcb.schedule_io(0)


def test_add_waiting_ticks() -> None:
    pcb = PCB(pid=1)
    pcb.add_waiting_ticks()
    pcb.add_waiting_ticks(4)
    pcb.add_waiting_ticks(0)
    assert pcb.waiting_ticks == 5

    with pytest.raises(PCBValidationError):
        pcb.add_waiting_ticks(-1)


def test_record_start_y_record_finish() -> None:
    pcb = PCB(pid=1, arrival_tick=3, remaining_burst=4)

    with pytest.raises(PCBValidationError):
        pcb.record_finish(5)  # sin start_tick

    with pytest.raises(PCBValidationError):
        pcb.record_start(2)  # menor que arrival_tick

    pcb.record_start(5)
    pcb.record_start(8)  # no sobrescribe el primer inicio
    assert pcb.start_tick == 5

    with pytest.raises(PCBValidationError):
        pcb.record_finish(4)  # menor que start_tick

    pcb.record_finish(9)
    assert pcb.finish_tick == 9

    with pytest.raises(PCBValidationError):
        pcb.record_finish(10)  # ya finalizado


def test_conservacion_de_contexto() -> None:
    pcb = PCB(pid=1, pc=10, registers={"R0": 1, "R1": 2})
    pc, regs = pcb.restore_context()
    assert pc == 10
    assert regs == {"R0": 1, "R1": 2}

    # Modificar el diccionario restaurado no debe alterar el PCB
    regs["R0"] = 999
    assert pcb.registers["R0"] == 1

    # Guardar nuevo contexto
    nuevo_ctx = {"R0": 42, "R1": 7}
    pcb.save_context(pc=25, registers=nuevo_ctx)
    nuevo_ctx["R0"] = -1  # copia defensiva al guardar
    assert pcb.restore_context() == (25, {"R0": 42, "R1": 7})
