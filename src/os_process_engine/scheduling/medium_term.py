"""Planificador a mediano plazo: suspensión y reanudación de procesos."""

from __future__ import annotations

from os_process_engine.core.pcb import PCB
from os_process_engine.core.state_machine import StateMachine
from os_process_engine.core.states import ProcessState
from os_process_engine.scheduling.base import (
    Scheduler,
)


class MediumTermError(Exception):
    """Excepción base del planificador a mediano plazo."""


class MediumTermTypeError(MediumTermError, TypeError):
    """Indica un tipo inválido en una operación del planificador mediano."""


class MediumTermValueError(MediumTermError, ValueError):
    """Indica un valor inválido en una operación del planificador mediano."""


class MediumTermScheduler:
    """Administra procesos suspendidos sin ejecutar o implementar scheduling a corto plazo."""

    def __init__(
        self,
        *,
        state_machine: StateMachine | None = None,
        max_ready: int | None = None,
    ) -> None:
        self.state_machine = state_machine or StateMachine()
        if max_ready is not None:
            if isinstance(max_ready, bool) or not isinstance(max_ready, int):
                raise MediumTermTypeError("max_ready debe ser un entero")
            if max_ready < 0:
                raise MediumTermValueError("max_ready no puede ser negativo")
        self.max_ready = max_ready
        self._suspended: dict[int, PCB] = {}

    @property
    def suspended_count(self) -> int:
        """Cantidad de procesos actualmente suspendidos."""
        return len(self._suspended)

    @property
    def suspended_processes(self) -> tuple[PCB, ...]:
        """Copia inmutable de los procesos suspendidos."""
        return tuple(self._suspended.values())

    def suspend(
        self,
        pcb: PCB,
        *,
        tick: int = 0,
        scheduler: Scheduler | None = None,
    ) -> PCB:
        """Suspende un proceso según si estaba listo o bloqueado."""
        self._validate_pcb(pcb)
        tick = self._validate_tick(tick)
        if scheduler is not None and not isinstance(scheduler, Scheduler):
            raise MediumTermTypeError(
                f"scheduler debe ser Scheduler o None, se recibió {type(scheduler).__name__}"
            )

        if scheduler is not None:
            scheduler.remove(pcb.pid, tick=tick)

        if pcb.state == ProcessState.READY:
            target = ProcessState.SUSPENDED_READY
        elif pcb.state == ProcessState.UNINTERRUPTIBLE_SLEEP:
            raise MediumTermValueError(f"PID {pcb.pid}: un proceso D no puede suspenderse")
        elif pcb.state == ProcessState.WAITING:
            target = ProcessState.SUSPENDED_BLOCKED
        elif pcb.state == ProcessState.RUNNING:
            target = ProcessState.SUSPENDED_READY
        else:
            raise MediumTermValueError(f"PID {pcb.pid}: no se puede suspender desde {pcb.state}")

        self.state_machine.transition(pcb, target, tick=tick)
        self._suspended[pcb.pid] = pcb
        return pcb

    def resume(
        self,
        pcb: PCB,
        *,
        tick: int = 0,
        scheduler: Scheduler | None = None,
    ) -> PCB:
        """Reanuda un proceso suspendido y lo devuelve a READY o WAITING."""
        self._validate_pcb(pcb)
        tick = self._validate_tick(tick)
        if scheduler is not None and not isinstance(scheduler, Scheduler):
            raise MediumTermTypeError(
                f"scheduler debe ser Scheduler o None, se recibió {type(scheduler).__name__}"
            )

        suspended = self._suspended.get(pcb.pid)
        if suspended is None:
            raise MediumTermValueError(
                f"PID {pcb.pid}: el proceso no está registrado como suspendido"
            )

        if pcb.state == ProcessState.SUSPENDED_READY:
            target = ProcessState.READY
        elif pcb.state == ProcessState.SUSPENDED_BLOCKED:
            target = ProcessState.WAITING
        else:
            raise MediumTermValueError(f"PID {pcb.pid}: no se puede reanudar desde {pcb.state}")

        if (
            target == ProcessState.READY
            and scheduler is not None
            and self.max_ready is not None
            and len(scheduler) >= self.max_ready
        ):
            raise MediumTermValueError(
                f"la carga READY alcanzó el límite max_ready={self.max_ready}"
            )

        self.state_machine.transition(pcb, target, tick=tick)
        del self._suspended[pcb.pid]

        if target == ProcessState.READY and scheduler is not None:
            scheduler.add(pcb, tick=tick)
        return pcb

    def is_suspended(self, pid: int) -> bool:
        """Indica si el PID está registrado como suspendido."""
        pid = self._validate_pid(pid)
        return pid in self._suspended

    def get_suspended(self, pid: int) -> PCB | None:
        """Devuelve el PCB suspendido correspondiente al PID."""
        pid = self._validate_pid(pid)
        return self._suspended.get(pid)

    def suspend_if_overloaded(
        self,
        pcb: PCB,
        ready_count: int,
        *,
        tick: int = 0,
        scheduler: Scheduler | None = None,
    ) -> bool:
        """Suspende si la carga excede ``max_ready``; devuelve si se realizó la acción."""
        if isinstance(ready_count, bool) or not isinstance(ready_count, int):
            raise MediumTermTypeError("ready_count debe ser un entero")
        if ready_count < 0:
            raise MediumTermValueError("ready_count no puede ser negativo")
        if self.max_ready is None:
            return False
        if ready_count > self.max_ready:
            self.suspend(pcb, tick=tick, scheduler=scheduler)
            return True
        return False

    def clear(self) -> None:
        """Elimina el registro interno sin alterar los estados de los PCB."""
        self._suspended.clear()

    @staticmethod
    def _validate_pcb(pcb: object) -> PCB:
        if not isinstance(pcb, PCB):
            raise MediumTermTypeError(f"pcb debe ser PCB, se recibió {type(pcb).__name__}")
        return pcb

    @staticmethod
    def _validate_tick(tick: object) -> int:
        if isinstance(tick, bool) or not isinstance(tick, int):
            raise MediumTermTypeError(f"tick debe ser entero, se recibió {type(tick).__name__}")
        if tick < 0:
            raise MediumTermValueError("tick no puede ser negativo")
        return tick

    @staticmethod
    def _validate_pid(pid: object) -> int:
        if isinstance(pid, bool) or not isinstance(pid, int):
            raise MediumTermTypeError(f"pid debe ser entero, se recibió {type(pid).__name__}")
        if pid < 0:
            raise MediumTermValueError("pid no puede ser negativo")
        return pid
