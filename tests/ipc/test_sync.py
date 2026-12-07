from __future__ import annotations

import multiprocessing
from multiprocessing.synchronize import Event
from typing import Any

import pytest

from os_process_engine.ipc.sync import (
    IPCError,
    ProducerConsumerSync,
    SyncTimeoutError,
)


def _worker_increment_and_signal(
    sync: ProducerConsumerSync,
    shared_counter: Any,
    ready_event: Event,
) -> None:
    """Proceso hijo (spawn) que usa las primitivas serializadas."""
    sync.acquire_write(timeout=2.0)
    with sync.critical_section():
        shared_counter.value += 1
    sync.release_write()
    ready_event.set()


@pytest.mark.parametrize(
    ("bad_capacity", "expected_exc"),
    [
        (0, ValueError),
        (-3, ValueError),
        (True, TypeError),
        ("4", TypeError),
        (2.5, TypeError),
    ],
)
def test_create_rechaza_capacidad_invalida(
    bad_capacity: object,
    expected_exc: type[Exception],
) -> None:
    with pytest.raises(expected_exc):
        ProducerConsumerSync.create(bad_capacity)  # type: ignore[arg-type]


@pytest.mark.parametrize(
    ("bad_timeout", "expected_exc"),
    [
        (-0.1, ValueError),
        (float("nan"), ValueError),
        (float("inf"), ValueError),
        (True, TypeError),
        ("1.0", TypeError),
    ],
)
def test_acquire_rechaza_timeout_invalido(
    bad_timeout: object,
    expected_exc: type[Exception],
) -> None:
    sync = ProducerConsumerSync.create(2)
    with pytest.raises(expected_exc):
        sync.acquire_write(timeout=bad_timeout)  # type: ignore[arg-type]
    with pytest.raises(expected_exc):
        sync.acquire_read(timeout=bad_timeout)  # type: ignore[arg-type]


def test_flujo_semaforos_y_timeouts() -> None:
    sync = ProducerConsumerSync.create(2)

    assert isinstance(SyncTimeoutError("x"), IPCError)

    # Buffer inicialmente vacío: no puede leer sin datos
    with pytest.raises(SyncTimeoutError):
        sync.acquire_read(timeout=0)

    # Hay 2 ranuras vacías
    sync.acquire_write(timeout=0.05)
    sync.release_write()
    sync.acquire_write(timeout=0.05)
    sync.release_write()

    # Ya no quedan ranuras vacías
    with pytest.raises(SyncTimeoutError):
        sync.acquire_write(timeout=0.03)

    # Consumir 1 ranura libera espacio para 1 escritura más
    sync.acquire_read(timeout=0.05)
    sync.release_read()
    sync.acquire_write(timeout=0.05)
    sync.release_write()

    # Consumir las 2 restantes y verificar vacío de nuevo
    sync.acquire_read(timeout=0.05)
    sync.release_read()
    sync.acquire_read(timeout=0.05)
    sync.release_read()

    with pytest.raises(SyncTimeoutError):
        sync.acquire_read(timeout=0.03)


def test_abort_restituye_permisos() -> None:
    sync = ProducerConsumerSync.create(1)

    sync.acquire_write(timeout=0)
    with pytest.raises(SyncTimeoutError):
        sync.acquire_write(timeout=0)

    sync.abort_write()
    # El permiso fue restituido sin marcar ranura como llena
    with pytest.raises(SyncTimeoutError):
        sync.acquire_read(timeout=0)

    sync.acquire_write(timeout=0)
    sync.release_write()

    sync.acquire_read(timeout=0)
    sync.abort_read()
    # El dato sigue disponible para leerse
    sync.acquire_read(timeout=0)
    sync.release_read()


def test_critical_section_libera_mutex_ante_excepcion() -> None:
    sync = ProducerConsumerSync.create(1)

    with pytest.raises(RuntimeError, match="fallo simulado"), sync.critical_section():
        raise RuntimeError("fallo simulado")

    # Si el mutex quedó liberado, debe poder adquirirse nuevamente sin bloqueo
    acquired = sync.mutex.acquire(block=False)
    assert acquired is True
    sync.mutex.release()


def test_spawn_serializa_primitivas_en_proceso_hijo() -> None:
    ctx = multiprocessing.get_context("spawn")
    sync = ProducerConsumerSync.create(2, mp_context=ctx)
    counter = ctx.Value("i", 10)
    ready = ctx.Event()

    proc = ctx.Process(target=_worker_increment_and_signal, args=(sync, counter, ready))
    proc.start()
    try:
        assert ready.wait(timeout=5.0) is True
        sync.acquire_read(timeout=2.0)
        sync.release_read()
        with sync.critical_section():
            assert counter.value == 11
        proc.join(timeout=5.0)
        assert proc.exitcode == 0
    finally:
        if proc.is_alive():
            proc.terminate()
            proc.join(timeout=2.0)
