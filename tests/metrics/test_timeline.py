"""Pruebas de los intervalos de ejecución."""

from __future__ import annotations

from dataclasses import replace

import pytest

from os_process_engine.metrics.timeline import (
    ExecutionInterval,
    ExecutionKind,
    normalize_timeline,
    timeline_from_ticks,
)


def test_intervalo_cpu() -> None:
    interval = ExecutionInterval(
        start_tick=0,
        end_tick=5,
        kind=ExecutionKind.CPU,
        pid=1,
    )

    assert interval.duration == 5
    assert interval.pid == 1


@pytest.mark.parametrize(
    "kind",
    [ExecutionKind.IDLE, ExecutionKind.CONTEXT_SWITCH],
)
def test_intervalos_sin_pid(kind: ExecutionKind) -> None:
    interval = ExecutionInterval(
        start_tick=3,
        end_tick=5,
        kind=kind,
    )

    assert interval.pid is None
    assert interval.duration == 2


@pytest.mark.parametrize(
    ("changes", "error"),
    [
        ({"start_tick": -1}, ValueError),
        ({"start_tick": True}, TypeError),
        ({"end_tick": 0}, ValueError),
        ({"end_tick": 1.5}, TypeError),
        ({"kind": "cpu"}, TypeError),
        ({"pid": None}, ValueError),
        ({"pid": -1}, ValueError),
        ({"pid": True}, TypeError),
        ({"pid": 1.5}, TypeError),
        ({"kind": ExecutionKind.IDLE}, ValueError),
        ({"kind": ExecutionKind.CONTEXT_SWITCH}, ValueError),
    ],
)
def test_intervalo_invalido(
    changes: dict[str, object],
    error: type[Exception],
) -> None:
    base = ExecutionInterval(
        start_tick=0,
        end_tick=5,
        kind=ExecutionKind.CPU,
        pid=1,
    )

    with pytest.raises(error):
        replace(base, **changes)


def test_normalizar_intervalos() -> None:
    first = ExecutionInterval(
        start_tick=0,
        end_tick=2,
        kind=ExecutionKind.CPU,
        pid=1,
    )

    second = replace(
        first,
        start_tick=2,
        end_tick=5,
    )

    third = replace(
        second,
        start_tick=5,
        end_tick=6,
        pid=2,
    )

    assert normalize_timeline([first, second, third]) == (
        replace(first, end_tick=5),
        third,
    )

    assert first.end_tick == 2


def test_normalizar_vacio() -> None:
    assert normalize_timeline([]) == ()


@pytest.mark.parametrize("start", [1, 3, 5])
def test_normalizar_discontinuidad(start: int) -> None:
    first = ExecutionInterval(
        start_tick=0,
        end_tick=4,
        kind=ExecutionKind.IDLE,
    )

    second = ExecutionInterval(
        start_tick=start,
        end_tick=6,
        kind=ExecutionKind.IDLE,
    )

    with pytest.raises(ValueError):
        normalize_timeline([first, second])


def test_normalizar_inicio_no_cero() -> None:
    interval = ExecutionInterval(
        start_tick=1,
        end_tick=3,
        kind=ExecutionKind.IDLE,
    )

    with pytest.raises(ValueError):
        normalize_timeline([interval])


def test_normalizar_tipo_invalido() -> None:
    with pytest.raises(TypeError):
        normalize_timeline([None])


def test_desde_ticks() -> None:
    intervals = timeline_from_ticks([1] * 5 + ["CS"] + [2] * 3 + [None])

    assert [(i.start_tick, i.end_tick, i.kind, i.pid) for i in intervals] == [
        (0, 5, ExecutionKind.CPU, 1),
        (5, 6, ExecutionKind.CONTEXT_SWITCH, None),
        (6, 9, ExecutionKind.CPU, 2),
        (9, 10, ExecutionKind.IDLE, None),
    ]

    assert sum(i.duration for i in intervals) == 10


def test_desde_ticks_vacio() -> None:
    assert timeline_from_ticks([]) == ()


@pytest.mark.parametrize(
    ("value", "error"),
    [
        (True, TypeError),
        (-1, ValueError),
        ("invalid", TypeError),
    ],
)
def test_desde_ticks_invalidos(
    value: object,
    error: type[Exception],
) -> None:
    with pytest.raises(error):
        timeline_from_ticks([value])
