"""Planificador por Prioridad (apropiativo y no apropiativo) con *aging*.

Dueño: E2 Planificación (puesto E2-B).

Convención de prioridad:
    Menor valor numérico indica **mayor prioridad** (``0`` es la prioridad más alta).
    Para prevenir inanición (*starvation*) de procesos de baja prioridad, soporta
    envejecimiento (*aging*) configurable: cada ``aging_interval`` ticks en ``READY``,
    la prioridad efectiva del proceso en espera mejora en ``aging_step`` (con piso ``0``).
"""

from __future__ import annotations

import logging
from dataclasses import dataclass

from os_process_engine.scheduling.base import (
    SchedulableProcess,
    Scheduler,
    SchedulerTypeError,
    SchedulerValueError,
    validate_pid,
    validate_process,
    validate_tick,
)

log = logging.getLogger(__name__)


def _validate_positive_int(value: object, name: str) -> int:
    """Valida que ``value`` sea un entero positivo (excluyendo ``bool``)."""
    if isinstance(value, bool) or not isinstance(value, int):
        raise SchedulerTypeError(f"{name} debe ser un entero, se recibió {type(value).__name__}")
    if value <= 0:
        raise SchedulerValueError(f"{name} debe ser mayor que cero (se recibió {value})")
    return value


@dataclass(slots=True)
class _PriorityEntry:
    """Entrada interna de la cola ``READY`` con prioridad efectiva y contador de espera."""

    process: SchedulableProcess
    effective_priority: int
    seq: int
    wait_ticks: int = 0

    def sort_key(self) -> tuple[int, int, int, int]:
        """Clave determinista: ``(prioridad_efectiva, arrival_tick, pid, seq)``."""
        return (
            self.effective_priority,
            self.process.arrival_tick,
            self.process.pid,
            self.seq,
        )


class PriorityScheduler(Scheduler):
    """Planificador por Prioridad (apropiativo o no apropiativo) con *aging* anti-inanición.

    Reglas de selección y desempate determinista:
        1. Menor ``effective_priority`` (mayor prioridad).
        2. Menor ``arrival_tick`` (FCFS).
        3. Menor ``pid``.
        4. Menor secuencia de inserción (``seq``).
    """

    def __init__(
        self,
        *,
        preemptive: bool = False,
        aging_interval: int | None = None,
        aging_step: int = 1,
    ) -> None:
        if not isinstance(preemptive, bool):
            raise SchedulerTypeError(
                f"preemptive debe ser bool, se recibió {type(preemptive).__name__}"
            )
        if aging_interval is not None:
            _validate_positive_int(aging_interval, "aging_interval")
        validated_step = _validate_positive_int(aging_step, "aging_step")

        self._preemptive: bool = preemptive
        self._aging_interval: int | None = aging_interval
        self._aging_step: int = validated_step
        self._entries: dict[int, _PriorityEntry] = {}
        self._seq: int = 0
        self._current_pid: int | None = None
        self._current_priority: int | None = None

    @property
    def name(self) -> str:
        """Nombre canónico del planificador."""
        return "PRIORITY_PREEMPTIVE" if self._preemptive else "PRIORITY"

    @property
    def is_preemptive(self) -> bool:
        """Indica si el planificador desaloja ante un proceso de prioridad estrictamente mayor."""
        return self._preemptive

    @property
    def aging_interval(self) -> int | None:
        """Intervalo en ticks para aplicar envejecimiento en ``READY``, o ``None``."""
        return self._aging_interval

    @property
    def aging_step(self) -> int:
        """Reducción numérica aplicada a la prioridad efectiva en cada evento de *aging*."""
        return self._aging_step

    def effective_priority_of(self, pid: int) -> int | None:
        """Devuelve la prioridad efectiva actual de ``pid`` en ``READY``, o ``None`` si no está."""
        validated_pid = validate_pid(pid)
        entry = self._entries.get(validated_pid)
        return entry.effective_priority if entry is not None else None

    def _ordered_entries(self) -> list[_PriorityEntry]:
        return sorted(self._entries.values(), key=_PriorityEntry.sort_key)

    def add(self, process: SchedulableProcess, tick: int = 0) -> None:
        """Inserta ``process`` en la cola ``READY`` con su prioridad base."""
        validated_tick = validate_tick(tick)
        validated_process = validate_process(process, require_positive_burst=True)

        if validated_process.pid in self._entries:
            raise SchedulerValueError(
                f"El proceso con PID {validated_process.pid} ya está en la cola de listos"
            )

        self._entries[validated_process.pid] = _PriorityEntry(
            process=validated_process,
            effective_priority=validated_process.priority,
            seq=self._seq,
        )
        self._seq += 1

        if self._current_pid == validated_process.pid:
            self._current_pid = None
            self._current_priority = None

        log.debug(
            "PRIORITY: PID %d encolado (prio=%d, ráfaga=%d, en_cola=%d)",
            validated_process.pid,
            validated_process.priority,
            validated_process.remaining_burst,
            len(self._entries),
            extra={"tick": validated_tick},
        )

    def next(self, tick: int = 0) -> SchedulableProcess | None:
        """Extrae el proceso de mayor prioridad efectiva en ``READY``."""
        validated_tick = validate_tick(tick)
        if not self._entries:
            self._current_pid = None
            self._current_priority = None
            return None

        best = min(self._entries.values(), key=_PriorityEntry.sort_key)
        del self._entries[best.process.pid]
        self._current_pid = best.process.pid
        self._current_priority = best.effective_priority

        log.debug(
            "PRIORITY: PID %d seleccionado (prio_efectiva=%d, prio_base=%d, restantes=%d)",
            best.process.pid,
            best.effective_priority,
            best.process.priority,
            len(self._entries),
            extra={"tick": validated_tick},
        )
        return best.process

    def peek(self) -> SchedulableProcess | None:
        """Devuelve el proceso de mayor prioridad efectiva sin extraerlo."""
        if not self._entries:
            return None
        return min(self._entries.values(), key=_PriorityEntry.sort_key).process

    def remove(self, pid: int, tick: int = 0) -> SchedulableProcess | None:
        """Elimina y devuelve el proceso con ``pid`` de ``READY``, si existe."""
        validated_tick = validate_tick(tick)
        validated_pid = validate_pid(pid)
        entry = self._entries.pop(validated_pid, None)
        if entry is None:
            return None

        log.debug(
            "PRIORITY: PID %d retirado de READY (restantes=%d)",
            validated_pid,
            len(self._entries),
            extra={"tick": validated_tick},
        )
        return entry.process

    def ready_queue(self) -> tuple[SchedulableProcess, ...]:
        """Devuelve una vista inmutable de ``READY`` en orden de despacho."""
        return tuple(entry.process for entry in self._ordered_entries())

    def clear(self) -> None:
        """Vacía la cola ``READY`` y reinicia el estado interno."""
        self._entries.clear()
        self._seq = 0
        self._current_pid = None
        self._current_priority = None

    def __len__(self) -> int:
        return len(self._entries)

    def on_tick(self, current: SchedulableProcess | None = None, tick: int = 0) -> None:
        """Actualiza el *aging* de los procesos en espera en ``READY``."""
        validated_tick = validate_tick(tick)
        if current is None:
            self._current_pid = None
            self._current_priority = None
        else:
            validate_process(current, require_positive_burst=False)

        if self._aging_interval is None:
            return

        for entry in self._entries.values():
            entry.wait_ticks += 1
            if entry.wait_ticks >= self._aging_interval:
                entry.wait_ticks = 0
                if entry.effective_priority > 0:
                    old_prio = entry.effective_priority
                    entry.effective_priority = max(0, old_prio - self._aging_step)
                    log.debug(
                        "PRIORITY(aging): PID %d mejora prioridad %d -> %d",
                        entry.process.pid,
                        old_prio,
                        entry.effective_priority,
                        extra={"tick": validated_tick},
                    )

    def should_preempt(self, current: SchedulableProcess | None, tick: int = 0) -> bool:
        """En modo apropiativo, desaloja solo ante prioridad efectiva estrictamente mayor."""
        validated_tick = validate_tick(tick)
        if current is None:
            return False

        validated_current = validate_process(current, require_positive_burst=False)
        if not self._preemptive or validated_current.remaining_burst == 0:
            return False
        if not self._entries:
            return False

        running_priority = (
            self._current_priority
            if self._current_pid == validated_current.pid and self._current_priority is not None
            else validated_current.priority
        )
        best = min(self._entries.values(), key=_PriorityEntry.sort_key)
        preempt = best.effective_priority < running_priority
        if preempt:
            log.debug(
                "PRIORITY: PID %d (prio=%d) desaloja a PID %d (prio=%d)",
                best.process.pid,
                best.effective_priority,
                validated_current.pid,
                running_priority,
                extra={"tick": validated_tick},
            )
        return preempt
