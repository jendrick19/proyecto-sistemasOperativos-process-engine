from __future__ import annotations

import multiprocessing
from multiprocessing.shared_memory import SharedMemory
from multiprocessing.synchronize import Event
from unittest.mock import Mock

import pytest

from os_process_engine.ipc import (
    HEADER_SIZE,
    SLOT_HEADER_SIZE,
    BufferClosedError,
    BufferEmptyError,
    BufferFullError,
    InvalidMessageError,
    IPCError,
    ProducerConsumerSync,
    SharedBuffer,
    SharedBufferDescriptor,
    shared_buffer,
)


def _spawn_producer(
    descriptor: SharedBufferDescriptor,
    producer_id: int,
    count: int,
) -> None:
    """Productor multiproceso que envía mensajes etiquetados al buffer compartido."""
    with SharedBuffer.attach(descriptor) as buf:
        for seq in range(count):
            payload = f"p{producer_id}:{seq}".encode()
            buf.put(payload, timeout=5.0)


def _spawn_consumer(
    descriptor: SharedBufferDescriptor,
    items_to_read: int,
    result_queue: multiprocessing.Queue[list[bytes]],
) -> None:
    """Consumidor multiproceso que extrae exactamente ``items_to_read`` mensajes."""
    collected: list[bytes] = []
    with SharedBuffer.attach(descriptor) as buf:
        for _ in range(items_to_read):
            collected.append(buf.get(timeout=5.0))
    result_queue.put(collected)


def _spawn_attached_reader_close_only(
    descriptor: SharedBufferDescriptor,
    done_event: Event,
) -> None:
    """Proceso adjunto que intenta unlink() y sale cerrando solo su handle local."""
    with SharedBuffer.attach(descriptor) as buf:
        assert buf.is_owner is False
        msg = buf.get(timeout=5.0)
        assert msg == b"hola-spawn"
        # Incluso si un adjunto llama unlink(), no debe eliminar el segmento del SO
        buf.unlink()
    done_event.set()


@pytest.mark.parametrize(
    ("capacity", "slot_size", "expected_exc"),
    [
        (0, 16, ValueError),
        (-2, 16, ValueError),
        (4, 0, ValueError),
        (4, -8, ValueError),
        (True, 16, TypeError),
        (4, False, TypeError),
        ("4", 16, TypeError),
    ],
)
def test_configuracion_invalida_rechazada(
    capacity: object,
    slot_size: object,
    expected_exc: type[Exception],
) -> None:
    with pytest.raises(expected_exc):
        SharedBuffer(capacity=capacity, slot_size=slot_size)  # type: ignore[arg-type]


def test_attach_valida_descriptor_y_cabecera() -> None:
    with pytest.raises(TypeError):
        SharedBuffer.attach("no-es-descriptor")  # type: ignore[arg-type]

    with SharedBuffer(capacity=2, slot_size=16) as buf:
        bad_desc = SharedBufferDescriptor(
            shm_name=buf.name,
            capacity=99,  # no coincide con la cabecera real
            slot_size=16,
            sync=ProducerConsumerSync.create(2),
        )
        with pytest.raises(IPCError):
            SharedBuffer.attach(bad_desc)

    # Segmento con cabecera corrupta
    raw = SharedMemory(create=True, size=HEADER_SIZE + 2 * (SLOT_HEADER_SIZE + 8))
    try:
        assert raw.buf is not None
        raw.buf[:4] = b"BAD!"
        corrupt_desc = SharedBufferDescriptor(
            shm_name=raw.name,
            capacity=2,
            slot_size=8,
            sync=ProducerConsumerSync.create(2),
        )
        with pytest.raises(IPCError):
            SharedBuffer.attach(corrupt_desc)
    finally:
        raw.close()
        raw.unlink()


def test_validacion_de_mensajes() -> None:
    with SharedBuffer(capacity=2, slot_size=8) as buf:
        with pytest.raises(InvalidMessageError):
            buf.put("cadena-no-bytes")  # type: ignore[arg-type]

        with pytest.raises(InvalidMessageError):
            buf.put(12345)  # type: ignore[arg-type]

        with pytest.raises(InvalidMessageError):
            buf.put(b"123456789")  # 9 > 8 bytes

        # Acepta bytes, bytearray, memoryview y mensaje vacío b""
        buf.put(b"")
        buf.put(bytearray(b"abc"))
        assert buf.get(timeout=0.5) == b""
        assert buf.get(timeout=0.5) == b"abc"

        buf.put(memoryview(b"12345678"))
        assert buf.get(timeout=0.5) == b"12345678"


def test_buffer_lleno_y_vacio_con_timeouts() -> None:
    with SharedBuffer(capacity=2, slot_size=16) as buf:
        assert buf.is_empty is True
        assert buf.is_full is False

        with pytest.raises(BufferEmptyError):
            buf.get(timeout=0)

        with pytest.raises(BufferEmptyError):
            buf.get(timeout=0.03)

        buf.put(b"uno", timeout=0.1)
        buf.put(b"dos", timeout=0.1)
        assert buf.count == 2
        assert buf.is_full is True

        with pytest.raises(BufferFullError):
            buf.put(b"tres", timeout=0)

        with pytest.raises(BufferFullError):
            buf.put(b"tres", timeout=0.03)

        assert buf.get(timeout=0.1) == b"uno"
        assert buf.get(timeout=0.1) == b"dos"
        assert buf.is_empty is True


def test_envolvimiento_circular_wrap_around() -> None:
    with SharedBuffer(capacity=3, slot_size=32) as buf:
        # Insertar 2 y extraer 2 en cada ciclo (capacidad 3, primo con 2) fuerza que
        # head y tail avancen y den múltiples vueltas completas por todas las ranuras.
        esperados: list[bytes] = []
        recibidos: list[bytes] = []

        for ciclo in range(10):
            m1 = f"msg-{ciclo}-a".encode()
            m2 = f"msg-{ciclo}-b".encode()
            buf.put(m1, timeout=1.0)
            buf.put(m2, timeout=1.0)
            esperados.extend([m1, m2])
            recibidos.append(buf.get(timeout=1.0))
            recibidos.append(buf.get(timeout=1.0))

        assert recibidos == esperados
        snap = buf.snapshot()
        assert snap.count == 0
        assert snap.head == (20 % 3)
        assert snap.tail == (20 % 3)


def test_operaciones_sobre_buffer_cerrado_y_shutdown() -> None:
    buf = SharedBuffer(capacity=2, slot_size=16)
    try:
        attached = SharedBuffer.attach(buf.descriptor)
        try:
            buf.shutdown()
            with pytest.raises(BufferClosedError):
                attached.put(b"x", timeout=0.05)
        finally:
            attached.close()
    finally:
        buf.close()
        buf.unlink()

    assert buf.is_closed is True
    with pytest.raises(BufferClosedError):
        buf.put(b"hola")
    with pytest.raises(BufferClosedError):
        buf.get()
    with pytest.raises(BufferClosedError):
        buf.snapshot()
    with pytest.raises(BufferClosedError), buf:
        pass


def test_limpieza_idempotente_y_sin_fugas_ante_excepcion() -> None:
    shm_name = ""
    with (
        pytest.raises(RuntimeError, match="error provocado"),
        SharedBuffer(capacity=2, slot_size=16) as buf,
    ):
        shm_name = buf.name
        buf.put(b"temporal")
        raise RuntimeError("error provocado")

    assert shm_name != ""
    # El segmento debe estar desvinculado del SO
    with pytest.raises(FileNotFoundError):
        SharedMemory(name=shm_name, create=False)

    # Llamadas repetidas a close() y unlink() no deben lanzar error
    buf2 = SharedBuffer(capacity=1, slot_size=8)
    buf2.close()
    buf2.close()
    buf2.unlink()
    buf2.unlink()


def test_spawn_attached_no_desvincula_segmento_del_propietario() -> None:
    ctx = multiprocessing.get_context("spawn")
    with SharedBuffer(capacity=2, slot_size=32, mp_context=ctx) as buf:
        buf.put(b"hola-spawn", timeout=1.0)
        done = ctx.Event()
        proc = ctx.Process(
            target=_spawn_attached_reader_close_only,
            args=(buf.descriptor, done),
        )
        proc.start()
        try:
            assert done.wait(timeout=5.0) is True
            proc.join(timeout=5.0)
            assert proc.exitcode == 0

            # El segmento sigue vivo para el propietario hasta salir del `with`
            buf.put(b"despues-del-hijo", timeout=1.0)
            assert buf.get(timeout=1.0) == b"despues-del-hijo"
        finally:
            if proc.is_alive():
                proc.terminate()
                proc.join(timeout=2.0)


def test_spawn_multiproceso_productores_consumidores_integridad() -> None:
    ctx = multiprocessing.get_context("spawn")
    num_producers = 3
    msgs_per_producer = 25
    num_consumers = 2
    total_msgs = num_producers * msgs_per_producer

    counts_per_consumer = [total_msgs // num_consumers] * num_consumers
    counts_per_consumer[0] += total_msgs % num_consumers

    result_queue: multiprocessing.Queue[list[bytes]] = ctx.Queue()

    with SharedBuffer(capacity=4, slot_size=64, mp_context=ctx) as buf:
        producers = [
            ctx.Process(
                target=_spawn_producer,
                args=(buf.descriptor, pid, msgs_per_producer),
            )
            for pid in range(num_producers)
        ]
        consumers = [
            ctx.Process(
                target=_spawn_consumer,
                args=(buf.descriptor, qty, result_queue),
            )
            for qty in counts_per_consumer
        ]

        for proc in (*producers, *consumers):
            proc.start()

        try:
            for proc in (*producers, *consumers):
                proc.join(timeout=10.0)
                assert proc.exitcode == 0

            received: list[bytes] = []
            for _ in range(num_consumers):
                received.extend(result_queue.get(timeout=5.0))

            expected = {
                f"p{pid}:{seq}".encode()
                for pid in range(num_producers)
                for seq in range(msgs_per_producer)
            }
            assert len(received) == total_msgs
            assert set(received) == expected
            assert buf.is_empty is True
        finally:
            for proc in (*producers, *consumers):
                if proc.is_alive():
                    proc.terminate()
                    proc.join(timeout=2.0)


@pytest.mark.stress
def test_spawn_estres_concurrencia_alta_sin_perdidas() -> None:
    ctx = multiprocessing.get_context("spawn")
    num_producers = 4
    msgs_per_producer = 150
    num_consumers = 3
    total_msgs = num_producers * msgs_per_producer
    per_consumer = total_msgs // num_consumers

    result_queue: multiprocessing.Queue[list[bytes]] = ctx.Queue()

    with SharedBuffer(capacity=8, slot_size=64, mp_context=ctx) as buf:
        producers = [
            ctx.Process(
                target=_spawn_producer,
                args=(buf.descriptor, pid, msgs_per_producer),
            )
            for pid in range(num_producers)
        ]
        consumers = [
            ctx.Process(
                target=_spawn_consumer,
                args=(buf.descriptor, per_consumer, result_queue),
            )
            for _ in range(num_consumers)
        ]

        for proc in (*producers, *consumers):
            proc.start()

        try:
            for proc in (*producers, *consumers):
                proc.join(timeout=15.0)
                assert proc.exitcode == 0

            received: list[bytes] = []
            for _ in range(num_consumers):
                received.extend(result_queue.get(timeout=5.0))

            expected = {
                f"p{pid}:{seq}".encode()
                for pid in range(num_producers)
                for seq in range(msgs_per_producer)
            }
            assert len(received) == total_msgs
            assert set(received) == expected
            assert buf.is_empty is True
        finally:
            for proc in (*producers, *consumers):
                if proc.is_alive():
                    proc.terminate()
                    proc.join(timeout=2.0)


def test_attach_lee_cabecera_bajo_mutex(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """La lectura de la cabecera al adjuntarse debe estar sincronizada."""

    with SharedBuffer(capacity=2, slot_size=16) as owner:
        descriptor = owner.descriptor
        original = shared_buffer._HEADER_STRUCT
        probe = Mock(wraps=original)

        def unpack_locked(
            buf: memoryview,
            offset: int = 0,
        ) -> tuple[object, ...]:
            acquired = descriptor.sync.mutex.acquire(block=False)

            if acquired:
                descriptor.sync.mutex.release()

            assert not acquired, "attach() leyó la cabecera sin adquirir el mutex"

            return original.unpack_from(buf, offset)

        probe.unpack_from.side_effect = unpack_locked

        monkeypatch.setattr(
            shared_buffer,
            "_HEADER_STRUCT",
            probe,
        )

        with SharedBuffer.attach(descriptor) as attached:
            assert attached.capacity == 2
            assert attached.slot_size == 16

        probe.unpack_from.assert_called_once()
