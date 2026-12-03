"""Bloque de Control de Proceso (PCB) del kernel simulado."""

from __future__ import annotations

import logging
from dataclasses import dataclass, field

from os_process_engine.core.states import ProcessState

log = logging.getLogger(__name__)


class PCBError(Exception):
    """Excepción base para errores relacionados con el PCB."""


class PCBTypeError(PCBError, TypeError):
    """Indica un tipo de dato inválido en un campo o operación del PCB."""


class PCBValidationError(PCBError, ValueError):
    """Indica un valor o invariante inválido en el PCB."""


def _validate_non_negative_int(value: object, name: str) -> int:
    """Valida que ``value`` sea un entero (no booleano) mayor o igual a cero."""
    if isinstance(value, bool) or not isinstance(value, int):
        raise PCBTypeError(f"{name} debe ser un entero, se recibió {type(value).__name__}")
    if value < 0:
        raise PCBValidationError(f"{name} no puede ser negativo (se recibió {value})")
    return value


def _validate_positive_int(value: object, name: str) -> int:
    """Valida que ``value`` sea un entero (no booleano) estrictamente positivo."""
    validated = _validate_non_negative_int(value, name)
    if validated == 0:
        raise PCBValidationError(f"{name} debe ser mayor que cero (se recibió 0)")
    return validated


def _validate_registers(registers: object) -> dict[str, int]:
    """Valida el diccionario de registros simulados y devuelve una copia defensiva."""
    if not isinstance(registers, dict):
        raise PCBTypeError(
            f"registers debe ser un diccionario, se recibió {type(registers).__name__}"
        )
    validated: dict[str, int] = {}
    for reg_name, reg_value in registers.items():
        if not isinstance(reg_name, str) or not reg_name.strip():
            raise PCBValidationError("Los nombres de registro deben ser cadenas no vacías")
        if isinstance(reg_value, bool) or not isinstance(reg_value, int):
            raise PCBTypeError(
                f"El valor del registro {reg_name!r} debe ser un entero, "
                f"se recibió {type(reg_value).__name__}"
            )
        validated[reg_name] = reg_value
    return validated


@dataclass(slots=True)
class PCB:
    """Bloque de Control de Proceso (Process Control Block)."""

    pid: int
    ppid: int | None = None
    state: ProcessState = ProcessState.NEW
    priority: int = 0
    pc: int = 0
    registers: dict[str, int] = field(default_factory=dict)
    remaining_burst: int = 0
    arrival_tick: int = 0
    start_tick: int | None = None
    finish_tick: int | None = None
    pending_io_ticks: int = 0
    waiting_ticks: int = 0
    name: str = ""

    def __post_init__(self) -> None:
        """Valida tipos, rangos e invariantes temporales al construir el PCB."""
        self.pid = _validate_non_negative_int(self.pid, "pid")
        if self.ppid is not None:
            self.ppid = _validate_non_negative_int(self.ppid, "ppid")
            if self.ppid == self.pid:
                raise PCBValidationError(
                    f"Un proceso no puede ser padre de sí mismo (pid={self.pid})"
                )

        if not isinstance(self.state, (ProcessState, str)):
            raise PCBTypeError(
                f"state debe ser ProcessState o cadena, se recibió {type(self.state).__name__}"
            )
        try:
            self.state = ProcessState(self.state)
        except ValueError as exc:
            raise PCBValidationError(f"state inválido: {self.state!r}") from exc

        if not isinstance(self.name, str):
            raise PCBTypeError(f"name debe ser una cadena, se recibió {type(self.name).__name__}")

        self.priority = _validate_non_negative_int(self.priority, "priority")
        self.pc = _validate_non_negative_int(self.pc, "pc")
        self.registers = _validate_registers(self.registers)
        self.remaining_burst = _validate_non_negative_int(self.remaining_burst, "remaining_burst")
        self.arrival_tick = _validate_non_negative_int(self.arrival_tick, "arrival_tick")
        self.pending_io_ticks = _validate_non_negative_int(
            self.pending_io_ticks, "pending_io_ticks"
        )
        self.waiting_ticks = _validate_non_negative_int(self.waiting_ticks, "waiting_ticks")

        if self.start_tick is not None:
            self.start_tick = _validate_non_negative_int(self.start_tick, "start_tick")
            if self.start_tick < self.arrival_tick:
                raise PCBValidationError(
                    f"start_tick ({self.start_tick}) no puede ser menor que "
                    f"arrival_tick ({self.arrival_tick})"
                )

        if self.finish_tick is not None:
            self.finish_tick = _validate_non_negative_int(self.finish_tick, "finish_tick")
            if self.start_tick is None:
                raise PCBValidationError("finish_tick requiere que start_tick esté definido")
            if self.finish_tick < self.start_tick:
                raise PCBValidationError(
                    f"finish_tick ({self.finish_tick}) no puede ser menor que "
                    f"start_tick ({self.start_tick})"
                )

    @property
    def is_finished(self) -> bool:
        """Indica si el proceso ya no tiene ráfaga de CPU pendiente."""
        return self.remaining_burst == 0

    @property
    def has_pending_io(self) -> bool:
        """Indica si el proceso tiene una operación de E/S pendiente."""
        return self.pending_io_ticks > 0

    def consume_cpu(self, ticks: int = 1) -> int:
        """Consume ``ticks`` de ráfaga de CPU, avanza ``pc`` y devuelve lo restante."""
        consumed = _validate_positive_int(ticks, "ticks")
        if consumed > self.remaining_burst:
            raise PCBValidationError(
                f"PID {self.pid}: no se pueden consumir {consumed} ticks de CPU "
                f"con solo {self.remaining_burst} restantes"
            )
        self.remaining_burst -= consumed
        self.pc += consumed
        log.debug(
            "PID %d consume %d ticks de CPU (restante=%d, pc=%d)",
            self.pid,
            consumed,
            self.remaining_burst,
            self.pc,
        )
        return self.remaining_burst

    def schedule_io(self, ticks: int) -> None:
        """Agrega ``ticks`` de E/S pendiente al proceso."""
        added = _validate_positive_int(ticks, "ticks")
        self.pending_io_ticks += added

    def consume_io(self, ticks: int = 1) -> int:
        """Descuenta ``ticks`` de la E/S pendiente y devuelve los restantes."""
        consumed = _validate_positive_int(ticks, "ticks")
        if consumed > self.pending_io_ticks:
            raise PCBValidationError(
                f"PID {self.pid}: no se pueden consumir {consumed} ticks de E/S "
                f"con solo {self.pending_io_ticks} pendientes"
            )
        self.pending_io_ticks -= consumed
        return self.pending_io_ticks

    def add_waiting_ticks(self, ticks: int = 1) -> None:
        """Acumula ``ticks`` de espera en cola READY."""
        self.waiting_ticks += _validate_non_negative_int(ticks, "ticks")

    def record_start(self, tick: int) -> None:
        """Registra el tick de primera ejecución en CPU si aún no fue fijado."""
        start = _validate_non_negative_int(tick, "tick")
        if start < self.arrival_tick:
            raise PCBValidationError(
                f"PID {self.pid}: start_tick ({start}) no puede ser menor que "
                f"arrival_tick ({self.arrival_tick})"
            )
        if self.start_tick is None:
            self.start_tick = start

    def record_finish(self, tick: int) -> None:
        """Registra el tick de finalización del proceso."""
        finish = _validate_non_negative_int(tick, "tick")
        if self.start_tick is None:
            raise PCBValidationError(
                f"PID {self.pid}: no se puede registrar fin sin haber iniciado (start_tick=None)"
            )
        if self.finish_tick is not None:
            raise PCBValidationError(
                f"PID {self.pid}: finish_tick ya fue registrado en {self.finish_tick}"
            )
        if finish < self.start_tick:
            raise PCBValidationError(
                f"PID {self.pid}: finish_tick ({finish}) no puede ser menor que "
                f"start_tick ({self.start_tick})"
            )
        self.finish_tick = finish

    def save_context(self, pc: int, registers: dict[str, int]) -> None:
        """Guarda el contexto de CPU (PC y registros) al desalojar el proceso."""
        validated_pc = _validate_non_negative_int(pc, "pc")
        validated_regs = _validate_registers(registers)
        self.pc = validated_pc
        self.registers = validated_regs
        log.debug("PID %d contexto guardado (pc=%d)", self.pid, self.pc)

    def restore_context(self) -> tuple[int, dict[str, int]]:
        """Devuelve una copia del contexto guardado ``(pc, registers)`` para reanudar CPU."""
        return self.pc, dict(self.registers)
