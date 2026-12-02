"""Pruebas unitarias del contrato base Scheduler y sus validadores (E2-A)."""

from __future__ import annotations

from dataclasses import dataclass

import pytest

from os_process_engine.scheduling.base import (
    SchedulableProcess,
    Scheduler,
    SchedulerError,
    SchedulerTypeError,
    SchedulerValueError,
    validate_pid,
    validate_process,
    validate_tick,
)


@dataclass
class _StubProcess:
    pid: int
    remaining_burst: int
    arrival_tick: int = 0
    priority: int = 0


class _MinimalScheduler(Scheduler):
    """Implementación mínima concreta para probar el comportamiento heredado del ABC."""

    def __init__(self) -> None:
        self._items: list[SchedulableProcess] = []

    @property
    def name(self) -> str:
        return "MINIMAL"

    def add(self, process: SchedulableProcess, tick: int = 0) -> None:
        validate_tick(tick)
        self._items.append(validate_process(process))

    def next(self, tick: int = 0) -> SchedulableProcess | None:
        validate_tick(tick)
        return self._items.pop(0) if self._items else None

    def peek(self) -> SchedulableProcess | None:
        return self._items[0] if self._items else None

    def remove(self, pid: int, tick: int = 0) -> SchedulableProcess | None:
        validate_pid(pid)
        validate_tick(tick)
        for index, proc in enumerate(self._items):
            if proc.pid == pid:
                return self._items.pop(index)
        return None

    def ready_queue(self) -> tuple[SchedulableProcess, ...]:
        return tuple(self._items)

    def clear(self) -> None:
        self._items.clear()

    def __len__(self) -> int:
        return len(self._items)


def test_scheduler_abc_no_se_puede_instanciar() -> None:
    with pytest.raises(TypeError):
        Scheduler()  # type: ignore[abstract]


def test_jerarquia_de_excepciones() -> None:
    assert issubclass(SchedulerTypeError, SchedulerError)
    assert issubclass(SchedulerTypeError, TypeError)
    assert issubclass(SchedulerValueError, SchedulerError)
    assert issubclass(SchedulerValueError, ValueError)


def test_protocolo_schedulable_process() -> None:
    proc = _StubProcess(pid=1, remaining_burst=5, arrival_tick=0, priority=2)
    assert isinstance(proc, SchedulableProcess)
    assert not isinstance(object(), SchedulableProcess)


def test_metodos_por_defecto_de_scheduler() -> None:
    sched = _MinimalScheduler()
    proc = _StubProcess(pid=1, remaining_burst=4)

    assert sched.name == "MINIMAL"
    assert sched.is_preemptive is False
    assert sched.is_empty() is True
    assert repr(sched) == "_MinimalScheduler(ready=0)"

    sched.add(proc, tick=0)
    assert sched.is_empty() is False
    assert repr(sched) == "_MinimalScheduler(ready=1)"
    assert sched.should_preempt(proc, tick=1) is False
    assert sched.should_preempt(None, tick=1) is False

    # on_tick no lanza errores con argumentos válidos (incluyendo remaining_burst=0)
    finished = _StubProcess(pid=2, remaining_burst=0)
    sched.on_tick(None, tick=1)
    sched.on_tick(finished, tick=2)
    assert sched.should_preempt(finished, tick=2) is False


@pytest.mark.parametrize("tick", [0, 1, 100])
def test_validate_tick_validos(tick: int) -> None:
    assert validate_tick(tick) == tick


@pytest.mark.parametrize("tick", [True, False, 1.5, "0", None])
def test_validate_tick_tipo_invalido(tick: object) -> None:
    with pytest.raises(SchedulerTypeError):
        validate_tick(tick)


def test_validate_tick_negativo() -> None:
    with pytest.raises(SchedulerValueError, match="negativo"):
        validate_tick(-1)


@pytest.mark.parametrize("pid", [0, 1, 42])
def test_validate_pid_validos(pid: int) -> None:
    assert validate_pid(pid) == pid


@pytest.mark.parametrize("pid", [True, False, 2.0, "1", None])
def test_validate_pid_tipo_invalido(pid: object) -> None:
    with pytest.raises(SchedulerTypeError):
        validate_pid(pid)


def test_validate_pid_negativo() -> None:
    with pytest.raises(SchedulerValueError, match="negativo"):
        validate_pid(-5)


def test_validate_process_objeto_invalido() -> None:
    with pytest.raises(SchedulerTypeError, match="SchedulableProcess"):
        validate_process({"pid": 1, "remaining_burst": 5})


def test_validate_process_rafaga_cero() -> None:
    finished = _StubProcess(pid=1, remaining_burst=0)
    with pytest.raises(SchedulerValueError, match="remaining_burst=0"):
        validate_process(finished, require_positive_burst=True)

    assert validate_process(finished, require_positive_burst=False) is finished


@pytest.mark.parametrize(
    ("kwargs", "expected_error"),
    [
        ({"pid": -1, "remaining_burst": 3}, SchedulerValueError),
        ({"pid": True, "remaining_burst": 3}, SchedulerTypeError),
        ({"pid": 1, "remaining_burst": -2}, SchedulerValueError),
        ({"pid": 1, "remaining_burst": False}, SchedulerTypeError),
        ({"pid": 1, "remaining_burst": 3, "arrival_tick": -1}, SchedulerValueError),
        ({"pid": 1, "remaining_burst": 3, "arrival_tick": True}, SchedulerTypeError),
        ({"pid": 1, "remaining_burst": 3, "priority": -1}, SchedulerValueError),
        ({"pid": 1, "remaining_burst": 3, "priority": "alta"}, SchedulerTypeError),
    ],
)
def test_validate_process_campos_invalidos(
    kwargs: dict[str, object],
    expected_error: type[Exception],
) -> None:
    proc = _StubProcess(**kwargs)  # type: ignore[arg-type]
    with pytest.raises(expected_error):
        validate_process(proc)


def test_on_tick_y_should_preempt_validan_entradas() -> None:
    sched = _MinimalScheduler()
    with pytest.raises(SchedulerValueError):
        sched.on_tick(None, tick=-1)
    with pytest.raises(SchedulerTypeError):
        sched.on_tick(object(), tick=0)  # type: ignore[arg-type]
    with pytest.raises(SchedulerValueError):
        sched.should_preempt(None, tick=-1)
    with pytest.raises(SchedulerTypeError):
        sched.should_preempt(object(), tick=0)  # type: ignore[arg-type]
