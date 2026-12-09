"""Buffer circular productor-consumidor sobre memoria compartida real del SO.

Dueño: E3-B (Memoria compartida y sincronización).

Implementa un buffer acotado FIFO sobre ``multiprocessing.shared_memory.SharedMemory``
con layout binario explícito, exclusión mutua y semáforos reales compatibles con
Windows (``spawn``). Distingue estrictamente el proceso propietario (*owner*, quien
crea el segmento y ejecuta ``unlink()``) de los procesos adjuntos (*attached*, que
solo llaman a ``close()``).
"""

from __future__ import annotations

import logging
import struct
from contextlib import suppress
from dataclasses import dataclass
from multiprocessing.context import BaseContext
from multiprocessing.shared_memory import SharedMemory
from types import TracebackType

from os_process_engine.ipc.sync import (
    IPCError,
    ProducerConsumerSync,
    SyncTimeoutError,
    validate_positive_int,
    validate_timeout,
)

log = logging.getLogger(__name__)

_MAGIC = b"OSPE"
_FORMAT_VERSION = 1
_HEADER_STRUCT = struct.Struct("<4s7I")
_SLOT_LEN_STRUCT = struct.Struct("<I")

HEADER_SIZE = _HEADER_STRUCT.size
SLOT_HEADER_SIZE = _SLOT_LEN_STRUCT.size

_FLAG_ACTIVE = 0
_FLAG_CLOSED = 1


class BufferFullError(IPCError, TimeoutError):
    """Se lanza cuando el buffer está lleno y expira el tiempo de espera en ``put``."""


class BufferEmptyError(IPCError, TimeoutError):
    """Se lanza cuando el buffer está vacío y expira el tiempo de espera en ``get``."""


class BufferClosedError(IPCError, RuntimeError):
    """Se lanza al operar sobre un descriptor de buffer cerrado o terminado."""


class InvalidMessageError(IPCError, ValueError):
    """Se lanza cuando el mensaje no es binario válido o excede ``slot_size``."""


@dataclass(frozen=True, slots=True)
class SharedBufferDescriptor:
    """Descriptor serializable (*picklable*) para adjuntar procesos hijos en ``spawn``.

    Se pasa explícitamente como argumento a ``multiprocessing.Process`` en Windows
    para reconstruir el acceso al mismo segmento ``SharedMemory`` y primitivas IPC.
    """

    shm_name: str
    capacity: int
    slot_size: int
    sync: ProducerConsumerSync


@dataclass(frozen=True, slots=True)
class BufferState:
    """Instantánea consistente de los índices y ocupación del buffer circular."""

    head: int
    tail: int
    count: int
    capacity: int
    slot_size: int


def _coerce_payload(data: object, slot_size: int) -> bytes:
    """Valida que ``data`` sea un objeto binario dentro de ``slot_size`` bytes."""
    if not isinstance(data, bytes | bytearray | memoryview):
        raise InvalidMessageError(
            f"El mensaje debe ser bytes, bytearray o memoryview; se recibió {type(data).__name__}"
        )
    payload = bytes(data)
    if len(payload) > slot_size:
        raise InvalidMessageError(
            f"El mensaje de {len(payload)} bytes excede el máximo de ranura ({slot_size} bytes)"
        )
    return payload


class SharedBuffer:
    """Buffer circular productor-consumidor respaldado por ``SharedMemory``.

    Layout binario en memoria compartida:
        - Cabecera fija de 32 bytes (``<4s7I``): ``magic``, ``version``, ``capacity``,
          ``slot_size``, ``head``, ``tail``, ``count``, ``flags``.
        - ``capacity`` ranuras contiguas de ``4 + slot_size`` bytes cada una:
          longitud del payload (``<I``) seguida de ``slot_size`` bytes de datos.
    """

    _shm: SharedMemory
    _capacity: int
    _slot_size: int
    _sync: ProducerConsumerSync
    _is_owner: bool
    _closed: bool
    _unlinked: bool

    def __init__(
        self,
        capacity: int,
        slot_size: int,
        *,
        name: str | None = None,
        mp_context: BaseContext | None = None,
    ) -> None:
        """Crea un nuevo segmento de memoria compartida como proceso propietario.

        Args:
            capacity: Número de ranuras del buffer circular (> 0).
            slot_size: Tamaño máximo en bytes de cada mensaje (> 0).
            name: Nombre opcional del segmento ``SharedMemory`` en el SO.
            mp_context: Contexto ``multiprocessing`` (por defecto ``spawn``).
        """
        cap = validate_positive_int(capacity, "capacity")
        slot = validate_positive_int(slot_size, "slot_size")
        total_size = HEADER_SIZE + cap * (SLOT_HEADER_SIZE + slot)

        sync = ProducerConsumerSync.create(cap, mp_context=mp_context)
        shm = SharedMemory(name=name, create=True, size=total_size)
        try:
            buf = shm.buf
            if buf is None:  # pragma: no cover - defensivo para mypy
                raise IPCError("El segmento de memoria compartida no expone buffer válido")
            _HEADER_STRUCT.pack_into(
                buf,
                0,
                _MAGIC,
                _FORMAT_VERSION,
                cap,
                slot,
                0,
                0,
                0,
                _FLAG_ACTIVE,
            )
        except Exception:
            shm.close()
            with suppress(FileNotFoundError):
                shm.unlink()
            raise

        self._init_handle(
            shm=shm,
            descriptor=SharedBufferDescriptor(
                shm_name=shm.name,
                capacity=cap,
                slot_size=slot,
                sync=sync,
            ),
            is_owner=True,
        )
        log.info(
            "SharedBuffer creado: name=%s, capacity=%d, slot_size=%d, bytes=%d",
            shm.name,
            cap,
            slot,
            total_size,
        )

    def _init_handle(
        self,
        *,
        shm: SharedMemory,
        descriptor: SharedBufferDescriptor,
        is_owner: bool,
    ) -> None:
        self._shm = shm
        self._capacity = descriptor.capacity
        self._slot_size = descriptor.slot_size
        self._sync = descriptor.sync
        self._is_owner = is_owner
        self._closed = False
        self._unlinked = False

    @classmethod
    def attach(cls, descriptor: SharedBufferDescriptor) -> SharedBuffer:
        """Adjunta el proceso actual a un ``SharedBuffer`` existente sin ser propietario.

        Args:
            descriptor: Descriptor serializable obtenido mediante ``buffer.descriptor``.

        Raises:
            TypeError: Si ``descriptor`` no es una instancia de ``SharedBufferDescriptor``.
            IPCError: Si la cabecera del segmento es inválida o incompatible.
        """
        if not isinstance(descriptor, SharedBufferDescriptor):
            raise TypeError(
                "descriptor debe ser SharedBufferDescriptor, se recibió "
                f"{type(descriptor).__name__}"
            )

        shm = SharedMemory(name=descriptor.shm_name, create=False)
        try:
            buf = shm.buf
            if buf is None or len(buf) < HEADER_SIZE:
                raise IPCError("Segmento de memoria compartida truncado o inválido")

            with descriptor.sync.critical_section():
                magic, version, cap, slot, _head, _tail, _count, _flags = (
                    _HEADER_STRUCT.unpack_from(buf, 0)
                )
            if magic != _MAGIC or version != _FORMAT_VERSION:
                raise IPCError("Cabecera de memoria compartida incompatible o corrupta")
            if cap != descriptor.capacity or slot != descriptor.slot_size:
                raise IPCError(
                    "Los metadatos del descriptor no coinciden con la memoria compartida"
                )

            expected_min = HEADER_SIZE + cap * (SLOT_HEADER_SIZE + slot)
            if len(buf) < expected_min:
                raise IPCError("El tamaño del segmento es menor al requerido por el layout")
        except Exception:
            shm.close()
            raise

        instance = cls.__new__(cls)
        instance._init_handle(
            shm=shm,
            descriptor=descriptor,
            is_owner=False,
        )
        log.debug("Proceso adjuntado a SharedBuffer: name=%s", shm.name)
        return instance

    @property
    def name(self) -> str:
        """Nombre del segmento de memoria compartida en el sistema operativo."""
        return self._shm.name

    @property
    def capacity(self) -> int:
        """Número máximo de mensajes que puede almacenar el buffer."""
        return self._capacity

    @property
    def slot_size(self) -> int:
        """Tamaño máximo de payload por mensaje en bytes."""
        return self._slot_size

    @property
    def is_owner(self) -> bool:
        """Indica si esta instancia creó el segmento y debe ejecutar ``unlink()``."""
        return self._is_owner

    @property
    def is_closed(self) -> bool:
        """Indica si el handle local del segmento ya fue cerrado."""
        return self._closed

    @property
    def descriptor(self) -> SharedBufferDescriptor:
        """Devuelve un descriptor serializable para compartir con procesos hijos."""
        return SharedBufferDescriptor(
            shm_name=self._shm.name,
            capacity=self._capacity,
            slot_size=self._slot_size,
            sync=self._sync,
        )

    @property
    def count(self) -> int:
        """Cantidad actual de mensajes en el buffer (lectura sincronizada)."""
        return self.snapshot().count

    @property
    def is_empty(self) -> bool:
        """Indica si el buffer no contiene mensajes en este instante."""
        return self.count == 0

    @property
    def is_full(self) -> bool:
        """Indica si todas las ranuras del buffer están ocupadas en este instante."""
        return self.count == self._capacity

    def snapshot(self) -> BufferState:
        """Obtiene una instantánea atómica de los índices y conteo bajo ``mutex``."""
        self._ensure_open()
        with self._sync.critical_section():
            self._ensure_open()
            buf = self._require_buf()
            _magic, _ver, cap, slot, head, tail, count, _flags = _HEADER_STRUCT.unpack_from(buf, 0)
            return BufferState(
                head=head,
                tail=tail,
                count=count,
                capacity=cap,
                slot_size=slot,
            )

    def put(self, data: bytes | bytearray | memoryview, *, timeout: float | None = None) -> None:
        """Inserta un mensaje en la cola circular, esperando si el buffer está lleno.

        Orden de bloqueo estricto para evitar deadlocks: adquiere el semáforo
        ``empty_slots`` antes del ``mutex``, escribe en la ranura ``tail``,
        actualiza índices en O(1), libera ``mutex`` y finalmente señala ``full_slots``.

        Raises:
            BufferClosedError: Si el buffer está cerrado localmente o terminado.
            InvalidMessageError: Si ``data`` no es binario o supera ``slot_size``.
            BufferFullError: Si expira ``timeout`` sin espacio disponible.
        """
        self._ensure_open()
        wait = validate_timeout(timeout)
        payload = _coerce_payload(data, self._slot_size)

        try:
            self._sync.acquire_write(timeout=wait)
        except SyncTimeoutError as exc:
            raise BufferFullError(f"Buffer '{self._shm.name}' lleno tras esperar {wait} s") from exc

        try:
            with self._sync.critical_section():
                self._ensure_open()
                buf = self._require_buf()
                magic, version, cap, slot, head, tail, count, flags = _HEADER_STRUCT.unpack_from(
                    buf, 0
                )
                if flags & _FLAG_CLOSED:
                    raise BufferClosedError("El buffer compartido fue marcado como cerrado")

                slot_offset = self._slot_offset(tail)
                payload_len = len(payload)
                _SLOT_LEN_STRUCT.pack_into(buf, slot_offset, payload_len)
                payload_start = slot_offset + SLOT_HEADER_SIZE
                buf[payload_start : payload_start + payload_len] = payload

                new_tail = (tail + 1) % cap
                new_count = count + 1
                _HEADER_STRUCT.pack_into(
                    buf,
                    0,
                    magic,
                    version,
                    cap,
                    slot,
                    head,
                    new_tail,
                    new_count,
                    flags,
                )
        except Exception:
            self._sync.abort_write()
            raise

        self._sync.release_write()

    def get(self, *, timeout: float | None = None) -> bytes:
        """Extrae el mensaje más antiguo del buffer en orden FIFO.

        Orden de bloqueo estricto: adquiere el semáforo ``full_slots`` antes del
        ``mutex``, lee desde la ranura ``head``, avanza ``head`` circularmente,
        libera ``mutex`` y finalmente señala ``empty_slots``.

        Raises:
            BufferClosedError: Si el buffer está cerrado localmente o terminado.
            BufferEmptyError: Si expira ``timeout`` sin mensajes disponibles.
        """
        self._ensure_open()
        wait = validate_timeout(timeout)

        try:
            self._sync.acquire_read(timeout=wait)
        except SyncTimeoutError as exc:
            raise BufferEmptyError(
                f"Buffer '{self._shm.name}' vacío tras esperar {wait} s"
            ) from exc

        try:
            with self._sync.critical_section():
                self._ensure_open()
                buf = self._require_buf()
                magic, version, cap, slot, head, tail, count, flags = _HEADER_STRUCT.unpack_from(
                    buf, 0
                )
                if flags & _FLAG_CLOSED:
                    raise BufferClosedError("El buffer compartido fue marcado como cerrado")

                slot_offset = self._slot_offset(head)
                (payload_len,) = _SLOT_LEN_STRUCT.unpack_from(buf, slot_offset)
                if payload_len > slot:
                    raise IPCError(
                        f"Longitud de ranura corrupta ({payload_len} > {slot}) en índice {head}"
                    )

                payload_start = slot_offset + SLOT_HEADER_SIZE
                payload = bytes(buf[payload_start : payload_start + payload_len])

                new_head = (head + 1) % cap
                new_count = count - 1
                _HEADER_STRUCT.pack_into(
                    buf,
                    0,
                    magic,
                    version,
                    cap,
                    slot,
                    new_head,
                    tail,
                    new_count,
                    flags,
                )
        except Exception:
            self._sync.abort_read()
            raise

        self._sync.release_read()
        return payload

    def shutdown(self) -> None:
        """Marca el buffer como cerrado globalmente en la cabecera compartida."""
        self._ensure_open()
        with self._sync.critical_section():
            self._ensure_open()
            buf = self._require_buf()
            magic, version, cap, slot, head, tail, count, flags = _HEADER_STRUCT.unpack_from(buf, 0)
            _HEADER_STRUCT.pack_into(
                buf,
                0,
                magic,
                version,
                cap,
                slot,
                head,
                tail,
                count,
                flags | _FLAG_CLOSED,
            )
        log.info("SharedBuffer marcado como cerrado globalmente: name=%s", self._shm.name)

    def close(self) -> None:
        """Cierra el mapeo local de ``SharedMemory`` de forma idempotente."""
        if self._closed:
            return
        self._closed = True
        self._shm.close()
        log.debug("Handle local de SharedBuffer cerrado: name=%s", self._shm.name)

    def unlink(self) -> None:
        """Desvincula el segmento del sistema operativo (solo propietario, idempotente).

        Los procesos adjuntos (``is_owner=False``) nunca desvinculan el segmento
        para evitar invalidar otros procesos activos.
        """
        if not self._is_owner:
            log.warning(
                "Proceso adjunto omitió unlink() sobre SharedBuffer '%s' (no es propietario)",
                self._shm.name,
            )
            return
        if self._unlinked:
            return

        self._unlinked = True
        try:
            self._shm.unlink()
            log.info("SharedBuffer desvinculado del SO: name=%s", self._shm.name)
        except FileNotFoundError:
            log.debug("SharedBuffer ya había sido desvinculado: name=%s", self._shm.name)

    def __enter__(self) -> SharedBuffer:
        """Permite usar ``SharedBuffer`` dentro de un bloque ``with``."""
        self._ensure_open()
        return self

    def __exit__(
        self,
        exc_type: type[BaseException] | None,
        exc_val: BaseException | None,
        exc_tb: TracebackType | None,
    ) -> None:
        """Garantiza cierre local y desvinculación del propietario incluso ante fallos."""
        try:
            self.close()
        finally:
            if self._is_owner:
                self.unlink()

    def _slot_offset(self, index: int) -> int:
        """Calcula el desplazamiento en bytes de la ranura ``index``."""
        return HEADER_SIZE + index * (SLOT_HEADER_SIZE + self._slot_size)

    def _ensure_open(self) -> None:
        """Verifica que el handle local siga abierto."""
        if self._closed:
            raise BufferClosedError(f"El handle de SharedBuffer '{self._shm.name}' está cerrado")

    def _require_buf(self) -> memoryview:
        """Devuelve la vista ``memoryview`` activa del segmento."""
        buf = self._shm.buf
        if buf is None:
            raise BufferClosedError(f"El buffer '{self._shm.name}' ya fue liberado")
        return buf
