"""Generación reproducible de cargas de procesos del simulador."""

from __future__ import annotations

import random
import tomllib
from pathlib import Path
from typing import Annotated, Literal, Self

from pydantic import BaseModel, ConfigDict, Field, ValidationError, model_validator

NonNegativeInt = Annotated[int, Field(strict=True, ge=0)]
PositiveInt = Annotated[int, Field(strict=True, gt=0)]

WorkloadKind = Literal["cpu_bound", "io_bound", "mixed"]


class WorkloadError(ValueError):
    """Indica una configuración de carga o escenario inválida."""


class ProcessSpec(BaseModel):
    """Datos iniciales e inmutables de un proceso."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    pid: PositiveInt
    arrival_tick: NonNegativeInt
    priority: NonNegativeInt = 0
    cpu_bursts: tuple[PositiveInt, ...] = Field(min_length=1)
    io_bursts: tuple[PositiveInt, ...] = ()

    @model_validator(mode="after")
    def validate_bursts(self) -> Self:
        """Valida la alternancia entre ráfagas de CPU y E/S."""
        if len(self.io_bursts) != len(self.cpu_bursts) - 1:
            raise WorkloadError("Debe existir una ráfaga E/S entre cada par de ráfagas CPU")

        return self


class GenerationSpec(BaseModel):
    """Parámetros para generar una carga reproducible."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    count: Annotated[int, Field(strict=True, gt=0, le=100_000)]
    kind: WorkloadKind
    seed: NonNegativeInt = 42
    arrival_window: NonNegativeInt = 0


def generate_workload(spec: GenerationSpec) -> tuple[ProcessSpec, ...]:
    """Genera una carga de procesos reproducible mediante una semilla."""
    rng = random.Random(spec.seed)
    processes: list[ProcessSpec] = []

    for pid in range(1, spec.count + 1):
        kind = spec.kind

        if kind == "mixed":
            kind = "cpu_bound" if pid % 2 else "io_bound"

        if kind == "cpu_bound":
            cpu: tuple[int, ...] = (rng.randint(12, 30),)
            io: tuple[int, ...] = ()
        else:
            burst_count = rng.randint(2, 4)

            cpu = tuple(rng.randint(1, 3) for _ in range(burst_count))

            io = tuple(rng.randint(4, 10) for _ in range(burst_count - 1))

        processes.append(
            ProcessSpec(
                pid=pid,
                arrival_tick=rng.randint(0, spec.arrival_window),
                priority=rng.randint(0, 9),
                cpu_bursts=cpu,
                io_bursts=io,
            )
        )

    return tuple(
        sorted(
            processes,
            key=lambda process: (process.arrival_tick, process.pid),
        )
    )


class Scenario(BaseModel):
    """Configuración de un escenario de simulación."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    name: Annotated[str, Field(min_length=1)]
    description: str = ""
    context_switch_ticks: NonNegativeInt = 0
    quantum_options: tuple[PositiveInt, ...] = ()
    aging_interval: PositiveInt | None = None
    processes: tuple[ProcessSpec, ...] = ()
    generation: GenerationSpec | None = None

    @model_validator(mode="after")
    def validate_source(self) -> Self:
        """Valida el origen de los procesos y sus identificadores."""
        if bool(self.processes) == (self.generation is not None):
            raise WorkloadError("Indique procesos explícitos o generation, pero no ambos")

        pids = {process.pid for process in self.processes}

        if len(pids) != len(self.processes):
            raise WorkloadError("Los PID del escenario deben ser únicos")

        return self

    def build_processes(self) -> tuple[ProcessSpec, ...]:
        """Obtiene los procesos ordenados por llegada y PID."""
        if self.generation is not None:
            return generate_workload(self.generation)

        return tuple(
            sorted(
                self.processes,
                key=lambda process: (process.arrival_tick, process.pid),
            )
        )


def load_scenario(path: str | Path) -> Scenario:
    """Carga y valida un escenario desde un archivo TOML."""
    try:
        with Path(path).open("rb") as stream:
            data = tomllib.load(stream)

        return Scenario.model_validate(data)

    except (
        OSError,
        UnicodeError,
        tomllib.TOMLDecodeError,
        ValidationError,
    ) as exc:
        raise WorkloadError(f"No se pudo cargar el escenario {path}: {exc}") from exc


BUILTIN_SCENARIOS: tuple[str, ...] = (
    "convoy",
    "rr_quantum",
    "starvation",
    "stress",
)


def load_builtin_scenario(name: str) -> Scenario:
    """Carga un escenario preconfigurado incluido en el proyecto."""
    if name not in BUILTIN_SCENARIOS:
        available = ", ".join(BUILTIN_SCENARIOS)

        raise WorkloadError(f"Escenario desconocido: {name}. Disponibles: {available}")

    directory = Path(__file__).resolve().parent / "scenarios"

    return load_scenario(directory / f"{name}.toml")
