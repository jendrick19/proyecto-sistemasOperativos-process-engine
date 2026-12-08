"""Modo de ejecución de CPU (User Mode / Kernel Mode) del kernel simulado."""

from __future__ import annotations

import logging
from dataclasses import dataclass, field
from enum import StrEnum

log = logging.getLogger(__name__)


class CPUMode(StrEnum):
    """Modos de privilegio de la CPU."""

    USER = "USER"
    KERNEL = "KERNEL"


class PrivilegeError(PermissionError):
    """Se lanza cuando se intenta una operación privilegiada fuera de KERNEL mode."""


@dataclass(slots=True)
class ModeTransitionRecord:
    """Registro de un cambio de modo de CPU."""

    from_mode: CPUMode
    to_mode: CPUMode
    reason: str
    pid: int | None = None
    tick: int | None = None


@dataclass
class CPUContext:
    """Controla el modo actual de CPU y sus transiciones User <-> Kernel."""

    mode: CPUMode = CPUMode.USER
    mode_switches: int = 0
    history: list[ModeTransitionRecord] = field(default_factory=list)

    @property
    def is_kernel(self) -> bool:
        """Indica si la CPU está ejecutando en modo kernel."""
        return self.mode == CPUMode.KERNEL

    @property
    def is_user(self) -> bool:
        """Indica si la CPU está ejecutando en modo usuario."""
        return self.mode == CPUMode.USER

    def enter_kernel(
        self,
        reason: str = "syscall",
        *,
        pid: int | None = None,
        tick: int | None = None,
    ) -> CPUMode:
        """Cambia a modo KERNEL (o mantiene KERNEL si ya está en él)."""
        if self.mode != CPUMode.KERNEL:
            previous = self.mode
            self.mode = CPUMode.KERNEL
            self.mode_switches += 1
            self.history.append(
                ModeTransitionRecord(
                    from_mode=previous,
                    to_mode=CPUMode.KERNEL,
                    reason=reason,
                    pid=pid,
                    tick=tick,
                )
            )
            log.debug("CPU -> KERNEL (motivo=%s, pid=%s, tick=%s)", reason, pid, tick)
        return self.mode

    def exit_to_user(
        self,
        reason: str = "syscall_return",
        *,
        pid: int | None = None,
        tick: int | None = None,
    ) -> CPUMode:
        """Regresa a modo USER al completar una llamada o rutina del kernel."""
        if self.mode != CPUMode.USER:
            previous = self.mode
            self.mode = CPUMode.USER
            self.mode_switches += 1
            self.history.append(
                ModeTransitionRecord(
                    from_mode=previous,
                    to_mode=CPUMode.USER,
                    reason=reason,
                    pid=pid,
                    tick=tick,
                )
            )
            log.debug("CPU -> USER (motivo=%s, pid=%s, tick=%s)", reason, pid, tick)
        return self.mode

    def require_kernel(self, operation: str = "operación privilegiada") -> None:
        """Verifica que la CPU esté en KERNEL mode antes de ejecutar una acción privilegiada."""
        if not self.is_kernel:
            raise PrivilegeError(
                f"Se requiere modo KERNEL para ejecutar {operation} (modo actual: {self.mode})"
            )
