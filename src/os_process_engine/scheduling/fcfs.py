"""Planificador FCFS (First-Come, First-Served).

Política no apropiativa respaldada por una cola FIFO (``collections.deque``): los procesos
se despachan estrictamente en el orden en que ingresan a la cola de listos (``READY``).
Es susceptible al *efecto convoy* cuando un proceso CPU-bound de ráfaga larga llega antes
que procesos cortos o interactivos.
"""

from __future__ import annotations

import logging
from collections import deque

from os_process_engine.scheduling.base import (
    SchedulableProcess,
    Scheduler,
    SchedulerValueError,
    validate_pid,
    validate_process,
    validate_tick,
)

log = logging.getLogger(__name__)


class FCFSScheduler(Scheduler):
    """Planificador FIFO no apropiativo (First-Come, First-Served).

    Regla de ordenamiento y desempate:
        - Orden estricto de inserción en la cola ``READY`` (FIFO determinista).
        - No apropiativo: una vez asignada la CPU, el proceso no es desalojado por
          llegadas posteriores.
    """

    def __init__(self) -> None:
        self._queue: deque[SchedulableProcess] = deque()
        self._pids: set[int] = set()

    @property
    def name(self) -> str:
        """Nombre canónico del planificador."""
        return "FCFS"

    @property
    def is_preemptive(self) -> bool:
        """FCFS es estrictamente no apropiativo."""
        return False

    def add(self, process: SchedulableProcess, tick: int = 0) -> None:
        """Encola ``process`` al final de la cola FIFO de listos."""
        validated_tick = validate_tick(tick)
        validated_process = validate_process(process, require_positive_burst=True)

        if validated_process.pid in self._pids:
            raise SchedulerValueError(
                f"El proceso con PID {validated_process.pid} ya está en la cola de listos"
            )

        self._queue.append(validated_process)
        self._pids.add(validated_process.pid)
        log.debug(
            "FCFS: PID %d encolado en READY (ráfaga=%d, en_cola=%d)",
            validated_process.pid,
            validated_process.remaining_burst,
            len(self._queue),
            extra={"tick": validated_tick},
        )

    def next(self, tick: int = 0) -> SchedulableProcess | None:
        """Extrae el primer proceso de la cola FIFO o devuelve ``None`` si está vacía."""
        validated_tick = validate_tick(tick)
        if not self._queue:
            return None

        selected = self._queue.popleft()
        self._pids.remove(selected.pid)
        log.debug(
            "FCFS: PID %d seleccionado para CPU (ráfaga=%d, restantes=%d)",
            selected.pid,
            selected.remaining_burst,
            len(self._queue),
            extra={"tick": validated_tick},
        )
        return selected

    def peek(self) -> SchedulableProcess | None:
        """Observa el primer proceso de la cola FIFO sin extraerlo."""
        return self._queue[0] if self._queue else None

    def remove(self, pid: int, tick: int = 0) -> SchedulableProcess | None:
        """Retira el proceso con ``pid`` de la cola FIFO manteniendo el orden relativo."""
        validated_pid = validate_pid(pid)
        validated_tick = validate_tick(tick)
        if validated_pid not in self._pids:
            return None

        removed: SchedulableProcess | None = None
        new_queue: deque[SchedulableProcess] = deque()
        for proc in self._queue:
            if proc.pid == validated_pid:
                removed = proc
            else:
                new_queue.append(proc)

        self._queue = new_queue
        self._pids.remove(validated_pid)
        log.debug(
            "FCFS: PID %d retirado de READY (restantes=%d)",
            validated_pid,
            len(self._queue),
            extra={"tick": validated_tick},
        )
        return removed

    def ready_queue(self) -> tuple[SchedulableProcess, ...]:
        """Devuelve una tupla inmutable con los procesos en orden FIFO."""
        return tuple(self._queue)

    def clear(self) -> None:
        """Vacía la cola de listos."""
        self._queue.clear()
        self._pids.clear()

    def __len__(self) -> int:
        return len(self._queue)
