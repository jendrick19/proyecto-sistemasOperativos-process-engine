"""Estados de proceso y tabla de transiciones válidas."""

from __future__ import annotations

from enum import StrEnum


class ProcessState(StrEnum):
    """Estados posibles de un proceso en el kernel simulado."""

    NEW = "NEW"
    READY = "READY"
    RUNNING = "RUNNING"
    WAITING = "WAITING"
    UNINTERRUPTIBLE_SLEEP = "UNINTERRUPTIBLE_SLEEP"
    SUSPENDED_READY = "SUSPENDED_READY"
    SUSPENDED_BLOCKED = "SUSPENDED_BLOCKED"
    TERMINATED = "TERMINATED"


class InvalidTransitionError(ValueError):
    """Error al intentar una transición de estado no permitida."""

    def __init__(
        self,
        current_state: ProcessState | str,
        target_state: ProcessState | str,
        pid: int | None = None,
        reason: str = "",
    ) -> None:
        self.current_state = current_state
        self.target_state = target_state
        self.pid = pid
        prefix = f"PID {pid}: " if pid is not None else ""
        detail = f" ({reason})" if reason else ""
        super().__init__(f"{prefix}transición inválida {current_state} -> {target_state}{detail}")


VALID_TRANSITIONS: dict[ProcessState, frozenset[ProcessState]] = {
    ProcessState.NEW: frozenset(
        {
            ProcessState.READY,
            ProcessState.SUSPENDED_READY,
            ProcessState.TERMINATED,
        }
    ),
    ProcessState.READY: frozenset(
        {
            ProcessState.RUNNING,
            ProcessState.SUSPENDED_READY,
            ProcessState.TERMINATED,
        }
    ),
    ProcessState.RUNNING: frozenset(
        {
            ProcessState.READY,
            ProcessState.WAITING,
            ProcessState.UNINTERRUPTIBLE_SLEEP,
            ProcessState.SUSPENDED_READY,
            ProcessState.TERMINATED,
        }
    ),
    ProcessState.WAITING: frozenset(
        {
            ProcessState.READY,
            ProcessState.SUSPENDED_BLOCKED,
            ProcessState.TERMINATED,
        }
    ),
    # El estado D solo sale por finalización de E/S; no puede ser interrumpido por kill.
    ProcessState.UNINTERRUPTIBLE_SLEEP: frozenset({ProcessState.READY}),
    ProcessState.SUSPENDED_READY: frozenset(
        {
            ProcessState.READY,
            ProcessState.TERMINATED,
        }
    ),
    ProcessState.SUSPENDED_BLOCKED: frozenset(
        {
            ProcessState.SUSPENDED_READY,
            ProcessState.WAITING,
            ProcessState.TERMINATED,
        }
    ),
    ProcessState.TERMINATED: frozenset(),
}
