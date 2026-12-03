"""Planificador MLFQ (Multi-Level Feedback Queue) de 3 colas con *boost* periódico.

Dueño: E2 Planificación (puesto E2-B).

Arquitectura de 3 niveles:
    - ``Q0`` (nivel 0, máxima prioridad): quantum corto.
    - ``Q1`` (nivel 1, prioridad media): quantum intermedio.
    - ``Q2`` (nivel 2, mínima prioridad): quantum largo.

Reglas de realimentación:
    - Todo proceso nuevo ingresa a ``Q0``.
    - Si agota el *quantum* de su nivel al ser desalojado, desciende un nivel
      (``0 -> 1 -> 2``).
    - Si es desalojado antes de agotar su *quantum* (por la llegada de un proceso a una
      cola superior), conserva su nivel actual.
    - Cada ``boost_interval`` ticks, todos los procesos en ``Q1`` y ``Q2`` ascienden a
      ``Q0`` (*priority boost*) para prevenir inanición (*starvation*).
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

_NUM_QUEUES = 3


def _validate_positive_int(value: object, name: str) -> int:
    """Valida que ``value`` sea un entero positivo (excluyendo ``bool``)."""
    if isinstance(value, bool) or not isinstance(value, int):
        raise SchedulerTypeError(f"{name} debe ser un entero, se recibió {type(value).__name__}")
    if value <= 0:
        raise SchedulerValueError(f"{name} debe ser mayor que cero (se recibió {value})")
    return value


def _validate_quantums(quantums: object) -> tuple[int, int, int]:
    """Valida la tupla de 3 quantums positivos para las colas ``Q0``, ``Q1`` y ``Q2``."""
    if not isinstance(quantums, (tuple, list)):
        raise SchedulerTypeError(
            f"quantums debe ser una tupla de 3 enteros, se recibió {type(quantums).__name__}"
        )
    if len(quantums) != _NUM_QUEUES:
        raise SchedulerValueError(
            f"MLFQ requiere exactamente {_NUM_QUEUES} quantums, se recibieron {len(quantums)}"
        )
    q0 = _validate_positive_int(quantums[0], "quantums[0]")
    q1 = _validate_positive_int(quantums[1], "quantums[1]")
    q2 = _validate_positive_int(quantums[2], "quantums[2]")
    return (q0, q1, q2)


class MLFQScheduler(Scheduler):
    """Planificador Multi-Level Feedback Queue de 3 colas con *boost* periódico."""

    def __init__(
        self,
        quantums: tuple[int, int, int] = (2, 4, 8),
        boost_interval: int = 20,
    ) -> None:
        self._quantums: tuple[int, int, int] = _validate_quantums(quantums)
        self._boost_interval: int = _validate_positive_int(boost_interval, "boost_interval")

        self._queues: tuple[
            deque[SchedulableProcess],
            deque[SchedulableProcess],
            deque[SchedulableProcess],
        ] = (deque(), deque(), deque())
        self._pids: set[int] = set()
        self._levels: dict[int, int] = {}

        self._current_pid: int | None = None
        self._current_level: int = 0
        self._slice_elapsed: int = 0
        self._boost_elapsed: int = 0

    @property
    def name(self) -> str:
        """Nombre canónico del planificador."""
        return "MLFQ"

    @property
    def is_preemptive(self) -> bool:
        """MLFQ es apropiativo por expiración de quantum o llegada a cola superior."""
        return True

    @property
    def quantums(self) -> tuple[int, int, int]:
        """Quantums configurados para ``(Q0, Q1, Q2)``."""
        return self._quantums

    @property
    def boost_interval(self) -> int:
        """Periodo en ticks tras el cual todos los procesos ascienden a ``Q0``."""
        return self._boost_interval

    def level_of(self, pid: int) -> int | None:
        """Devuelve el nivel de cola actual (``0``, ``1`` o ``2``) del ``pid``, o ``None``."""
        validated_pid = validate_pid(pid)
        return self._levels.get(validated_pid)

    def queue_levels(
        self,
    ) -> tuple[
        tuple[SchedulableProcess, ...],
        tuple[SchedulableProcess, ...],
        tuple[SchedulableProcess, ...],
    ]:
        """Devuelve una vista inmutable de las 3 colas ``(Q0, Q1, Q2)``."""
        return (
            tuple(self._queues[0]),
            tuple(self._queues[1]),
            tuple(self._queues[2]),
        )

    def _highest_non_empty_level(self) -> int | None:
        for level, queue in enumerate(self._queues):
            if queue:
                return level
        return None

    def _apply_boost(self, tick: int) -> None:
        """Promueve todos los procesos en ``Q1`` y ``Q2`` hacia ``Q0``."""
        moved = 0
        for level in (1, 2):
            while self._queues[level]:
                proc = self._queues[level].popleft()
                self._queues[0].append(proc)
                self._levels[proc.pid] = 0
                moved += 1

        if self._current_pid is not None:
            self._current_level = 0
            self._levels[self._current_pid] = 0
            self._slice_elapsed = 0

        self._boost_elapsed = 0
        log.debug(
            "MLFQ: priority boost aplicado (procesos_promovidos=%d)",
            moved,
            extra={"tick": tick},
        )

    def add(self, process: SchedulableProcess, tick: int = 0) -> None:
        """Inserta ``process`` en la cola correspondiente (``Q0`` si es nuevo)."""
        validated_tick = validate_tick(tick)
        validated_process = validate_process(process, require_positive_burst=True)

        if validated_process.pid in self._pids:
            raise SchedulerValueError(
                f"El proceso con PID {validated_process.pid} ya está en la cola de listos"
            )

        if self._current_pid == validated_process.pid:
            # Si agotó el quantum de su nivel, desciende; si no, conserva nivel.
            if self._slice_elapsed >= self._quantums[self._current_level]:
                target_level = min(_NUM_QUEUES - 1, self._current_level + 1)
            else:
                target_level = self._current_level
            self._current_pid = None
            self._slice_elapsed = 0
        else:
            target_level = self._levels.get(validated_process.pid, 0)

        self._levels[validated_process.pid] = target_level
        self._queues[target_level].append(validated_process)
        self._pids.add(validated_process.pid)

        log.debug(
            "MLFQ: PID %d encolado en Q%d (ráfaga=%d, total_ready=%d)",
            validated_process.pid,
            target_level,
            validated_process.remaining_burst,
            len(self._pids),
            extra={"tick": validated_tick},
        )

    def next(self, tick: int = 0) -> SchedulableProcess | None:
        """Extrae el primer proceso de la cola no vacía de mayor prioridad."""
        validated_tick = validate_tick(tick)
        level = self._highest_non_empty_level()
        if level is None:
            self._current_pid = None
            self._current_level = 0
            self._slice_elapsed = 0
            return None

        selected = self._queues[level].popleft()
        self._pids.remove(selected.pid)
        self._current_pid = selected.pid
        self._current_level = level
        self._levels[selected.pid] = level
        self._slice_elapsed = 0

        log.debug(
            "MLFQ: PID %d seleccionado desde Q%d (quantum=%d, restantes=%d)",
            selected.pid,
            level,
            self._quantums[level],
            len(self._pids),
            extra={"tick": validated_tick},
        )
        return selected

    def peek(self) -> SchedulableProcess | None:
        """Observa el próximo proceso a despachar sin extraerlo."""
        level = self._highest_non_empty_level()
        return self._queues[level][0] if level is not None else None

    def remove(self, pid: int, tick: int = 0) -> SchedulableProcess | None:
        """Elimina y devuelve el proceso con ``pid`` de su cola actual, si existe."""
        validated_tick = validate_tick(tick)
        validated_pid = validate_pid(pid)

        if validated_pid not in self._pids:
            return None

        for level, queue in enumerate(self._queues):
            for idx, proc in enumerate(queue):
                if proc.pid == validated_pid:
                    del queue[idx]
                    self._pids.remove(validated_pid)
                    self._levels.pop(validated_pid, None)
                    log.debug(
                        "MLFQ: PID %d retirado de Q%d (restantes=%d)",
                        validated_pid,
                        level,
                        len(self._pids),
                        extra={"tick": validated_tick},
                    )
                    return proc
        return None  # pragma: no cover

    def ready_queue(self) -> tuple[SchedulableProcess, ...]:
        """Devuelve una vista inmutable de ``READY`` en orden ``Q0 + Q1 + Q2``."""
        return tuple(self._queues[0]) + tuple(self._queues[1]) + tuple(self._queues[2])

    def clear(self) -> None:
        """Vacía las 3 colas y reinicia contadores de quantum y *boost*."""
        for queue in self._queues:
            queue.clear()
        self._pids.clear()
        self._levels.clear()
        self._current_pid = None
        self._current_level = 0
        self._slice_elapsed = 0
        self._boost_elapsed = 0

    def __len__(self) -> int:
        return len(self._pids)

    def on_tick(self, current: SchedulableProcess | None = None, tick: int = 0) -> None:
        """Actualiza consumo de quantum del proceso en CPU y contador de *boost*."""
        validated_tick = validate_tick(tick)
        if current is None:
            self._current_pid = None
            self._current_level = 0
            self._slice_elapsed = 0
        else:
            validated_current = validate_process(current, require_positive_burst=False)
            if self._current_pid != validated_current.pid:
                self._current_pid = validated_current.pid
                self._current_level = self._levels.get(validated_current.pid, 0)
                self._levels[validated_current.pid] = self._current_level
                self._slice_elapsed = 0
            self._slice_elapsed += 1

        self._boost_elapsed += 1
        if self._boost_elapsed >= self._boost_interval:
            self._apply_boost(validated_tick)

    def should_preempt(self, current: SchedulableProcess | None, tick: int = 0) -> bool:
        """Desaloja si expiró el quantum (con cola no vacía) o hay proceso en cola superior."""
        validated_tick = validate_tick(tick)
        if current is None:
            return False

        validated_current = validate_process(current, require_positive_burst=False)
        if validated_current.remaining_burst == 0:
            return False
        if self._current_pid != validated_current.pid:
            return False

        highest_ready = self._highest_non_empty_level()
        if highest_ready is None:
            return False

        if highest_ready < self._current_level:
            log.debug(
                "MLFQ: llegada en Q%d desaloja a PID %d en Q%d",
                highest_ready,
                validated_current.pid,
                self._current_level,
                extra={"tick": validated_tick},
            )
            return True

        expired = self._slice_elapsed >= self._quantums[self._current_level]
        if expired:
            log.debug(
                "MLFQ: quantum expirado para PID %d en Q%d (%d/%d ticks)",
                validated_current.pid,
                self._current_level,
                self._slice_elapsed,
                self._quantums[self._current_level],
                extra={"tick": validated_tick},
            )
        return expired
