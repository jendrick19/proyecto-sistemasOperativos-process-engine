"""Planificador SJF (Shortest Job First, no apropiativo).

Dueño: E2 Planificación (puesto E2-A).

Selecciona siempre el proceso de la cola de listos (``READY``) con menor ráfaga de CPU
restante, minimizando el tiempo promedio de espera para un conjunto fijo de procesos.
Al ser no apropiativo, no desaloja al proceso en ejecución aunque llegue otro más corto.
"""

from __future__ import annotations

import heapq
import logging
from dataclasses import dataclass, field

from os_process_engine.scheduling.base import (
    SchedulableProcess,
    Scheduler,
    SchedulerValueError,
    validate_pid,
    validate_process,
    validate_tick,
)

log = logging.getLogger(__name__)


@dataclass(order=True, frozen=True, slots=True)
class _SJFEntry:
    """Entrada ordenada del montículo mínimo para SJF.

    Clave de ordenación determinista:
        1. ``remaining_burst``: menor ráfaga de CPU primero.
        2. ``arrival_tick``: en empate de ráfaga, quien llegó antes (FCFS).
        3. ``pid``: en empate de ráfaga y llegada, menor PID primero.
        4. ``seq``: contador monotónico de inserción para orden total estricto.
    """

    remaining_burst: int
    arrival_tick: int
    pid: int
    seq: int
    process: SchedulableProcess = field(compare=False)


class SJFScheduler(Scheduler):
    """Planificador Shortest Job First no apropiativo respaldado por ``heapq``.

    Regla de selección y desempate determinista:
        ``(remaining_burst, arrival_tick, pid, secuencia_de_inserción)``.
    """

    def __init__(self) -> None:
        self._heap: list[_SJFEntry] = []
        self._pids: set[int] = set()
        self._seq: int = 0

    @property
    def name(self) -> str:
        """Nombre canónico del planificador."""
        return "SJF"

    @property
    def is_preemptive(self) -> bool:
        """SJF es estrictamente no apropiativo."""
        return False

    def add(self, process: SchedulableProcess, tick: int = 0) -> None:
        """Inserta ``process`` en el montículo mínimo ordenado por menor ráfaga."""
        validated_tick = validate_tick(tick)
        validated_process = validate_process(process, require_positive_burst=True)

        if validated_process.pid in self._pids:
            raise SchedulerValueError(
                f"El proceso con PID {validated_process.pid} ya está en la cola de listos"
            )

        entry = _SJFEntry(
            remaining_burst=validated_process.remaining_burst,
            arrival_tick=validated_process.arrival_tick,
            pid=validated_process.pid,
            seq=self._seq,
            process=validated_process,
        )
        self._seq += 1
        heapq.heappush(self._heap, entry)
        self._pids.add(validated_process.pid)
        log.debug(
            "SJF: PID %d encolado en READY (ráfaga=%d, llegada=%d, en_cola=%d)",
            validated_process.pid,
            validated_process.remaining_burst,
            validated_process.arrival_tick,
            len(self._heap),
            extra={"tick": validated_tick},
        )

    def next(self, tick: int = 0) -> SchedulableProcess | None:
        """Extrae el proceso con menor ráfaga restante o devuelve ``None`` si está vacía."""
        validated_tick = validate_tick(tick)
        if not self._heap:
            return None

        selected = heapq.heappop(self._heap).process
        self._pids.remove(selected.pid)
        log.debug(
            "SJF: PID %d seleccionado para CPU (ráfaga=%d, restantes=%d)",
            selected.pid,
            selected.remaining_burst,
            len(self._heap),
            extra={"tick": validated_tick},
        )
        return selected

    def peek(self) -> SchedulableProcess | None:
        """Observa el proceso con menor ráfaga restante sin extraerlo."""
        return self._heap[0].process if self._heap else None

    def remove(self, pid: int, tick: int = 0) -> SchedulableProcess | None:
        """Retira el proceso con ``pid`` del montículo y restaura la propiedad de heap."""
        validated_pid = validate_pid(pid)
        validated_tick = validate_tick(tick)
        if validated_pid not in self._pids:
            return None

        removed: SchedulableProcess | None = None
        remaining_entries: list[_SJFEntry] = []
        for entry in self._heap:
            if entry.pid == validated_pid:
                removed = entry.process
            else:
                remaining_entries.append(entry)

        heapq.heapify(remaining_entries)
        self._heap = remaining_entries
        self._pids.remove(validated_pid)
        log.debug(
            "SJF: PID %d retirado de READY (restantes=%d)",
            validated_pid,
            len(self._heap),
            extra={"tick": validated_tick},
        )
        return removed

    def ready_queue(self) -> tuple[SchedulableProcess, ...]:
        """Devuelve una tupla inmutable ordenada según la prioridad de despacho SJF."""
        return tuple(entry.process for entry in sorted(self._heap))

    def clear(self) -> None:
        """Vacía el montículo y reinicia el contador de desempate."""
        self._heap.clear()
        self._pids.clear()
        self._seq = 0

    def __len__(self) -> int:
        return len(self._heap)
