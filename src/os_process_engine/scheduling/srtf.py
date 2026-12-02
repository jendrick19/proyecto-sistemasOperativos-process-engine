"""Planificador SRTF (Shortest Remaining Time First, apropiativo).

Dueño: E2 Planificación (puesto E2-A).

Versión apropiativa de SJF: ante la llegada de un proceso a la cola de listos (``READY``)
con ráfaga restante **estrictamente menor** que la del proceso actualmente en ``RUNNING``,
solicita el desalojo (*preemption*) mediante ``should_preempt``. En caso de empate exacto
de ráfaga restante, NO desaloja para evitar cambios de contexto innecesarios.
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
class _SRTFEntry:
    """Entrada ordenada del montículo mínimo para SRTF.

    Clave de ordenación determinista:
        1. ``remaining_burst``: menor tiempo restante de CPU primero.
        2. ``arrival_tick``: en empate de tiempo restante, quien llegó antes (FCFS).
        3. ``pid``: en empate de tiempo restante y llegada, menor PID primero.
        4. ``seq``: contador monotónico de inserción para orden total estricto.
    """

    remaining_burst: int
    arrival_tick: int
    pid: int
    seq: int
    process: SchedulableProcess = field(compare=False)


class SRTFScheduler(Scheduler):
    """Planificador Shortest Remaining Time First apropiativo respaldado por ``heapq``.

    Regla de selección y desempate determinista:
        ``(remaining_burst, arrival_tick, pid, secuencia_de_inserción)``.

    Regla de desalojo (*preemption*):
        ``should_preempt(current, tick)`` devuelve ``True`` si y solo si existe un proceso
        en ``READY`` con ``candidate.remaining_burst < current.remaining_burst``.
        Los empates (``==``) no provocan desalojo para evitar overhead de cambio de contexto.
    """

    def __init__(self) -> None:
        self._heap: list[_SRTFEntry] = []
        self._pids: set[int] = set()
        self._seq: int = 0

    @property
    def name(self) -> str:
        """Nombre canónico del planificador."""
        return "SRTF"

    @property
    def is_preemptive(self) -> bool:
        """SRTF es apropiativo."""
        return True

    def add(self, process: SchedulableProcess, tick: int = 0) -> None:
        """Inserta ``process`` en el montículo mínimo ordenado por tiempo restante."""
        validated_tick = validate_tick(tick)
        validated_process = validate_process(process, require_positive_burst=True)

        if validated_process.pid in self._pids:
            raise SchedulerValueError(
                f"El proceso con PID {validated_process.pid} ya está en la cola de listos"
            )

        entry = _SRTFEntry(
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
            "SRTF: PID %d encolado en READY (restante=%d, llegada=%d, en_cola=%d)",
            validated_process.pid,
            validated_process.remaining_burst,
            validated_process.arrival_tick,
            len(self._heap),
            extra={"tick": validated_tick},
        )

    def next(self, tick: int = 0) -> SchedulableProcess | None:
        """Extrae el proceso con menor tiempo restante o devuelve ``None`` si está vacía."""
        validated_tick = validate_tick(tick)
        if not self._heap:
            return None

        selected = heapq.heappop(self._heap).process
        self._pids.remove(selected.pid)
        log.debug(
            "SRTF: PID %d seleccionado para CPU (restante=%d, en_cola=%d)",
            selected.pid,
            selected.remaining_burst,
            len(self._heap),
            extra={"tick": validated_tick},
        )
        return selected

    def peek(self) -> SchedulableProcess | None:
        """Observa el proceso con menor tiempo restante sin extraerlo."""
        return self._heap[0].process if self._heap else None

    def should_preempt(self, current: SchedulableProcess | None, tick: int = 0) -> bool:
        """Decide si un proceso en ``READY`` debe desalojar al proceso ``current``.

        Solo desaloja si el mejor candidato en ``READY`` tiene un ``remaining_burst``
        estrictamente menor al de ``current``. Si ``current`` es ``None`` o la cola de
        listos está vacía, devuelve ``False``.
        """
        validated_tick = validate_tick(tick)
        if current is None:
            return False

        validated_current = validate_process(current, require_positive_burst=False)
        best = self.peek()
        if best is None:
            return False

        preempt = best.remaining_burst < validated_current.remaining_burst
        if preempt:
            log.debug(
                "SRTF: desalojo solicitado — candidato PID %d (restante=%d) "
                "< actual PID %d (restante=%d)",
                best.pid,
                best.remaining_burst,
                validated_current.pid,
                validated_current.remaining_burst,
                extra={"tick": validated_tick},
            )
        return preempt

    def remove(self, pid: int, tick: int = 0) -> SchedulableProcess | None:
        """Retira el proceso con ``pid`` del montículo y restaura la propiedad de heap."""
        validated_pid = validate_pid(pid)
        validated_tick = validate_tick(tick)
        if validated_pid not in self._pids:
            return None

        removed: SchedulableProcess | None = None
        remaining_entries: list[_SRTFEntry] = []
        for entry in self._heap:
            if entry.pid == validated_pid:
                removed = entry.process
            else:
                remaining_entries.append(entry)

        heapq.heapify(remaining_entries)
        self._heap = remaining_entries
        self._pids.remove(validated_pid)
        log.debug(
            "SRTF: PID %d retirado de READY (restantes=%d)",
            validated_pid,
            len(self._heap),
            extra={"tick": validated_tick},
        )
        return removed

    def ready_queue(self) -> tuple[SchedulableProcess, ...]:
        """Devuelve una tupla inmutable ordenada según la prioridad de despacho SRTF."""
        return tuple(entry.process for entry in sorted(self._heap))

    def clear(self) -> None:
        """Vacía el montículo y reinicia el contador de desempate."""
        self._heap.clear()
        self._pids.clear()
        self._seq = 0

    def __len__(self) -> int:
        return len(self._heap)
