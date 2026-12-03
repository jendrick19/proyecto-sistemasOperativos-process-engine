"""Planificador Round Robin (RR) con quantum configurable.

Dueño: E2 Planificación (puesto E2-B).

Política apropiativa respaldada por una cola FIFO (``collections.deque``): cada proceso
recibe un *quantum* máximo de CPU por despacho. Al agotar el *quantum* mientras existan
otros procesos en la cola ``READY``, ``should_preempt`` solicita el desalojo para que el
motor lo reencole al final de la cola y despache al siguiente.
"""

from __future__ import annotations

import logging
from collections import deque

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


def _validate_quantum(quantum: object) -> int:
    """Valida que ``quantum`` sea un entero positivo (excluyendo ``bool``)."""
    if isinstance(quantum, bool) or not isinstance(quantum, int):
        raise SchedulerTypeError(f"quantum debe ser un entero, se recibió {type(quantum).__name__}")
    if quantum <= 0:
        raise SchedulerValueError(f"quantum debe ser mayor que cero (se recibió {quantum})")
    return quantum


class RoundRobinScheduler(Scheduler):
    """Planificador Round Robin apropiativo con cola FIFO y *quantum* configurable.

    Convenciones de reencolado e interrupción:
        - Al despachar con ``next()``, se reinicia el contador de *quantum* consumido.
        - Cada llamada a ``on_tick(current, tick)`` incrementa el contador del proceso en
          ``RUNNING``.
        - ``should_preempt(current, tick)`` devuelve ``True`` cuando ``current`` tiene
          ráfaga restante > 0, consumió al menos ``quantum`` ticks y hay al menos otro
          proceso esperando en ``READY`` (evita cambios de contexto inútiles si la cola
          está vacía).
        - Cuando el motor desaloja a ``current``, debe reencolarlo llamando a ``add()``.
    """

    def __init__(self, quantum: int = 2) -> None:
        self._quantum: int = _validate_quantum(quantum)
        self._queue: deque[SchedulableProcess] = deque()
        self._pids: set[int] = set()
        self._current_pid: int | None = None
        self._slice_elapsed: int = 0

    @property
    def name(self) -> str:
        """Nombre canónico del planificador."""
        return "RR"

    @property
    def is_preemptive(self) -> bool:
        """Round Robin es apropiativo por expiración de quantum."""
        return True

    @property
    def quantum(self) -> int:
        """Cantidad máxima de ticks por turno de CPU."""
        return self._quantum

    @property
    def slice_elapsed(self) -> int:
        """Ticks consumidos en el turno actual del proceso en ejecución."""
        return self._slice_elapsed

    def add(self, process: SchedulableProcess, tick: int = 0) -> None:
        """Inserta ``process`` al final de la cola FIFO de listos."""
        validated_tick = validate_tick(tick)
        validated_process = validate_process(process, require_positive_burst=True)

        if validated_process.pid in self._pids:
            raise SchedulerValueError(
                f"El proceso con PID {validated_process.pid} ya está en la cola de listos"
            )

        self._queue.append(validated_process)
        self._pids.add(validated_process.pid)
        if self._current_pid == validated_process.pid:
            self._current_pid = None
            self._slice_elapsed = 0

        log.debug(
            "RR(q=%d): PID %d encolado en READY (ráfaga=%d, en_cola=%d)",
            self._quantum,
            validated_process.pid,
            validated_process.remaining_burst,
            len(self._queue),
            extra={"tick": validated_tick},
        )

    def next(self, tick: int = 0) -> SchedulableProcess | None:
        """Extrae el primer proceso de la cola FIFO y reinicia el contador de quantum."""
        validated_tick = validate_tick(tick)
        if not self._queue:
            self._current_pid = None
            self._slice_elapsed = 0
            return None

        selected = self._queue.popleft()
        self._pids.remove(selected.pid)
        self._current_pid = selected.pid
        self._slice_elapsed = 0

        log.debug(
            "RR(q=%d): PID %d seleccionado para CPU (ráfaga=%d, restantes=%d)",
            self._quantum,
            selected.pid,
            selected.remaining_burst,
            len(self._queue),
            extra={"tick": validated_tick},
        )
        return selected

    def peek(self) -> SchedulableProcess | None:
        """Devuelve el próximo proceso en la cola FIFO sin extraerlo."""
        return self._queue[0] if self._queue else None

    def remove(self, pid: int, tick: int = 0) -> SchedulableProcess | None:
        """Elimina y devuelve el proceso con ``pid`` de la cola de listos, si existe."""
        validated_tick = validate_tick(tick)
        validated_pid = validate_pid(pid)

        if validated_pid not in self._pids:
            return None

        for idx, proc in enumerate(self._queue):
            if proc.pid == validated_pid:
                del self._queue[idx]
                self._pids.remove(validated_pid)
                log.debug(
                    "RR(q=%d): PID %d retirado de READY (restantes=%d)",
                    self._quantum,
                    validated_pid,
                    len(self._queue),
                    extra={"tick": validated_tick},
                )
                return proc
        return None  # pragma: no cover

    def ready_queue(self) -> tuple[SchedulableProcess, ...]:
        """Devuelve una vista inmutable de la cola ``READY`` en orden FIFO."""
        return tuple(self._queue)

    def clear(self) -> None:
        """Vacía la cola de listos y reinicia el estado de quantum."""
        self._queue.clear()
        self._pids.clear()
        self._current_pid = None
        self._slice_elapsed = 0

    def __len__(self) -> int:
        return len(self._queue)

    def on_tick(self, current: SchedulableProcess | None = None, tick: int = 0) -> None:
        """Contabiliza un tick consumido por ``current`` dentro de su quantum."""
        validate_tick(tick)
        if current is None:
            self._current_pid = None
            self._slice_elapsed = 0
            return

        validated_current = validate_process(current, require_positive_burst=False)
        if self._current_pid != validated_current.pid:
            self._current_pid = validated_current.pid
            self._slice_elapsed = 0
        self._slice_elapsed += 1

    def should_preempt(self, current: SchedulableProcess | None, tick: int = 0) -> bool:
        """Solicita desalojo si expiró el quantum y hay otro proceso esperando en ``READY``."""
        validated_tick = validate_tick(tick)
        if current is None:
            return False

        validated_current = validate_process(current, require_positive_burst=False)
        if validated_current.remaining_burst == 0:
            return False
        if self._current_pid != validated_current.pid:
            return False
        if not self._queue:
            return False

        expired = self._slice_elapsed >= self._quantum
        if expired:
            log.debug(
                "RR(q=%d): quantum expirado para PID %d (%d/%d ticks), solicitando desalojo",
                self._quantum,
                validated_current.pid,
                self._slice_elapsed,
                self._quantum,
                extra={"tick": validated_tick},
            )
        return expired
