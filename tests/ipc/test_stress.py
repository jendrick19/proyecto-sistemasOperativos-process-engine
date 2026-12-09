"""Pruebas de estrés, propiedades y fugas de memoria para IPC (E3-C)."""

from __future__ import annotations

import tracemalloc
from multiprocessing.shared_memory import SharedMemory

import pytest
from hypothesis import given, settings
from hypothesis import strategies as st

from os_process_engine.ipc import (
    PipeChannel,
    SharedBuffer,
    run_ipc_demo,
)


def test_demo_ipc_multiproceso_sin_perdidas_ni_duplicados() -> None:
    result = run_ipc_demo(
        producers=2,
        consumers=2,
        items_per_producer=25,
        capacity=4,
        timeout=10.0,
    )
    assert result.integrity_ok
    assert result.total_sent == 50
    assert result.total_received == 50
    assert result.unique_items == 50
    assert result.duplicates == 0
    assert result.missing == 0
    assert result.pipe_acks == 4
    assert result.orphans_terminated == 0
    assert result.elapsed_ms > 0


@pytest.mark.stress
def test_estres_asimetrico_n_productores_m_consumidores() -> None:
    result = run_ipc_demo(
        producers=3,
        consumers=2,
        items_per_producer=40,
        capacity=6,
        timeout=15.0,
    )
    assert result.integrity_ok
    assert result.total_sent == 120
    assert result.total_received == 120
    assert result.unique_items == 120
    assert result.pipe_acks == 5


@given(
    mensajes=st.lists(
        st.binary(min_size=0, max_size=32),
        min_size=1,
        max_size=24,
    )
)
@settings(max_examples=20, deadline=None)
def test_propiedad_fifo_e_integridad_en_shared_buffer(mensajes: list[bytes]) -> None:
    with SharedBuffer(capacity=4, slot_size=32) as buffer:
        recibidos: list[bytes] = []
        pendientes = list(mensajes)

        while pendientes or not buffer.is_empty:
            while pendientes and not buffer.is_full:
                buffer.put(pendientes.pop(0), timeout=1.0)
            if not buffer.is_empty:
                recibidos.append(buffer.get(timeout=1.0))

        assert recibidos == mensajes
        assert buffer.is_empty


def test_limpieza_de_recursos_so_y_sin_fugas_en_tracemalloc() -> None:
    nombres_shm: list[str] = []
    tracemalloc.start()
    try:
        for _ in range(10):
            with PipeChannel() as pipe, SharedBuffer(capacity=4, slot_size=32) as buf:
                nombres_shm.append(buf.name)
                buf.put(b"ok", timeout=1.0)
                assert buf.get(timeout=1.0) == b"ok"
                pipe.parent.send("ping")
                assert pipe.child.receive(timeout=1.0) == "ping"

        snap_1 = tracemalloc.take_snapshot()
        for _ in range(10):
            with PipeChannel() as pipe, SharedBuffer(capacity=4, slot_size=32) as buf:
                nombres_shm.append(buf.name)
                buf.put(b"ok", timeout=1.0)
                assert buf.get(timeout=1.0) == b"ok"
                pipe.parent.send("ping")
                assert pipe.child.receive(timeout=1.0) == "ping"
        snap_2 = tracemalloc.take_snapshot()
    finally:
        tracemalloc.stop()

    crecimiento = sum(stat.size_diff for stat in snap_2.compare_to(snap_1, "lineno"))
    assert crecimiento < 512 * 1024

    for name in nombres_shm:
        with pytest.raises(FileNotFoundError):
            SharedMemory(name=name, create=False)


@pytest.mark.parametrize(
    ("kwargs", "exc_type"),
    [
        ({"producers": 0}, ValueError),
        ({"consumers": True}, TypeError),
        ({"items_per_producer": -1}, ValueError),
        ({"slot_size": 4}, ValueError),
        ({"timeout": 0.0}, ValueError),
    ],
)
def test_demo_ipc_rechaza_parametros_invalidos(
    kwargs: dict[str, object], exc_type: type[Exception]
) -> None:
    with pytest.raises(exc_type):
        run_ipc_demo(**kwargs)  # type: ignore[arg-type]


@pytest.mark.stress
@pytest.mark.parametrize(
    ("producers", "consumers", "items"),
    [
        (3, 2, 1000),
        (2, 2, 10000),
        (1, 1, 20000),
    ],
)
def test_demo_ipc_cargas_grandes_sin_bloqueo(
    producers: int,
    consumers: int,
    items: int,
) -> None:
    """Comprueba la recepción de cargas grandes sin bloquear los pipes."""
    result = run_ipc_demo(
        producers=producers,
        consumers=consumers,
        items_per_producer=items,
        capacity=8,
        timeout=10.0,
    )

    expected = producers * items

    assert result.integrity_ok
    assert result.total_sent == expected
    assert result.total_received == expected
    assert result.unique_items == expected
    assert result.duplicates == 0
    assert result.missing == 0
    assert result.pipe_acks == producers + consumers
    assert result.orphans_terminated == 0
