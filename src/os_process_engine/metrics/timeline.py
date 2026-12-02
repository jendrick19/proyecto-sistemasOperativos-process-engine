"""Intervalos de ejecución de una simulación de CPU."""

from __future__ import annotations

from collections.abc import Iterable
from dataclasses import dataclass, replace
from enum import StrEnum
from typing import Literal


class ExecutionKind(StrEnum):
    """Tipos de actividad de la CPU."""

    CPU = "cpu"
    IDLE = "idle"
    CONTEXT_SWITCH = "context_switch"


TickValue = int | None | Literal["CS"]


@dataclass(frozen=True, slots=True, kw_only=True)
class ExecutionInterval:
    """Intervalo de ejecución semiabierto: [inicio, fin)."""

    start_tick: int
    end_tick: int
    kind: ExecutionKind
    pid: int | None = None

    def __post_init__(self) -> None:
        """Valida los tiempos, el tipo de actividad y el PID."""
        for tick in (self.start_tick, self.end_tick):
            if isinstance(tick, bool) or not isinstance(tick, int):
                raise TypeError("Los ticks deben ser enteros")

        if self.start_tick < 0 or self.end_tick <= self.start_tick:
            raise ValueError("El intervalo debe tener inicio válido y duración positiva")

        if not isinstance(self.kind, ExecutionKind):
            raise TypeError("kind debe ser un ExecutionKind")

        if self.kind is ExecutionKind.CPU:
            if self.pid is None:
                raise ValueError("Un intervalo CPU requiere un PID")

            if isinstance(self.pid, bool) or not isinstance(self.pid, int):
                raise TypeError("El PID debe ser un entero")

            if self.pid < 0:
                raise ValueError("El PID no puede ser negativo")

        elif self.pid is not None:
            raise ValueError("Los intervalos IDLE y CONTEXT_SWITCH no llevan PID")

    @property
    def duration(self) -> int:
        """Devuelve la duración en ticks."""
        return self.end_tick - self.start_tick


def normalize_timeline(
    intervals: Iterable[ExecutionInterval],
) -> tuple[ExecutionInterval, ...]:
    """Valida la continuidad y une intervalos consecutivos equivalentes."""
    normalized: list[ExecutionInterval] = []
    expected_start = 0

    for interval in intervals:
        if not isinstance(interval, ExecutionInterval):
            raise TypeError("Se esperaba un ExecutionInterval")

        if interval.start_tick != expected_start:
            raise ValueError("La línea temporal debe ser continua desde el tick 0")

        previous = normalized[-1] if normalized else None

        if previous is not None and previous.kind == interval.kind and previous.pid == interval.pid:
            normalized[-1] = replace(
                previous,
                end_tick=interval.end_tick,
            )
        else:
            normalized.append(interval)

        expected_start = interval.end_tick

    return tuple(normalized)


def _tick_interval(
    tick: int,
    value: TickValue,
) -> ExecutionInterval:
    """Convierte un registro de un tick en un intervalo."""
    if isinstance(value, int):
        kind = ExecutionKind.CPU
        pid: int | None = value
    elif value is None:
        kind = ExecutionKind.IDLE
        pid = None
    elif value == "CS":
        kind = ExecutionKind.CONTEXT_SWITCH
        pid = None
    else:
        raise TypeError("El registro debe ser un PID, None o CS")

    return ExecutionInterval(
        start_tick=tick,
        end_tick=tick + 1,
        kind=kind,
        pid=pid,
    )


def timeline_from_ticks(
    ticks: Iterable[TickValue],
) -> tuple[ExecutionInterval, ...]:
    """Agrupa registros de ticks en intervalos de ejecución consecutivos."""
    return normalize_timeline(_tick_interval(tick, value) for tick, value in enumerate(ticks))
