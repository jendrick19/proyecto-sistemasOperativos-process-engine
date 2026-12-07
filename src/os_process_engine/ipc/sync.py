"""Primitivas de sincronización IPC para comunicación productor-consumidor.

Dueño: E3-B (Memoria compartida y sincronización).

Provee primitivas reales de ``multiprocessing`` compatibles con el método de
creación de procesos ``spawn`` en Windows, garantizando exclusión mutua y
prevención de *deadlocks* mediante orden estricto de adquisición: siempre se
adquiere el semáforo de ranuras (``empty_slots`` o ``full_slots``) **antes**
del ``Lock`` que protege la sección crítica.
"""

from __future__ import annotations

import logging
import math
import multiprocessing
from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import dataclass
from multiprocessing.context import BaseContext
from multiprocessing.synchronize import BoundedSemaphore, Lock, Semaphore

log = logging.getLogger(__name__)


class IPCError(Exception):
    """Excepción base para errores del subsistema de comunicación interprocesos."""


class SyncTimeoutError(IPCError, TimeoutError):
    """Se lanza cuando expira el tiempo de espera sobre una primitiva IPC."""


def validate_positive_int(value: object, name: str) -> int:
    """Valida que ``value`` sea un entero estrictamente positivo.

    Rechaza booleanos explícitamente porque ``bool`` es subclase de ``int``.
    """
    if isinstance(value, bool) or not isinstance(value, int):
        raise TypeError(f"{name} debe ser un entero, se recibió {type(value).__name__}")
    if value <= 0:
        raise ValueError(f"{name} debe ser mayor que cero (se recibió {value})")
    return value


def validate_timeout(timeout: float | None) -> float | None:
    """Valida un parámetro de tiempo de espera en segundos.

    Acepta ``None`` (espera indefinida) o un número finito no negativo.
    """
    if timeout is None:
        return None
    if isinstance(timeout, bool) or not isinstance(timeout, (int, float)):
        raise TypeError(f"timeout debe ser float, int o None; se recibió {type(timeout).__name__}")
    value = float(timeout)
    if math.isnan(value) or math.isinf(value) or value < 0.0:
        raise ValueError(f"timeout debe ser finito y no negativo (se recibió {timeout!r})")
    return value


def _acquire_semaphore(
    semaphore: Semaphore | BoundedSemaphore,
    timeout: float | None,
    timeout_message: str,
) -> None:
    """Adquiere un semáforo con manejo homogéneo de ``timeout``."""
    if timeout is None:
        acquired = semaphore.acquire(block=True)
    elif timeout == 0.0:
        acquired = semaphore.acquire(block=False)
    else:
        acquired = semaphore.acquire(block=True, timeout=timeout)

    if not acquired:
        raise SyncTimeoutError(timeout_message)


@dataclass(frozen=True, slots=True)
class ProducerConsumerSync:
    """Conjunto serializable de primitivas para sincronización productor-consumidor.

    Diseñado para pasar entre procesos en Windows (``spawn``) como parte de los
    argumentos de ``multiprocessing.Process``.

    Attributes:
        capacity: Capacidad total de ranuras del buffer protegido.
        mutex: Candado de exclusión mutua para la sección crítica.
        empty_slots: Semáforo acotado que contabiliza ranuras disponibles.
        full_slots: Semáforo que contabiliza ranuras ocupadas listas para leer.
    """

    capacity: int
    mutex: Lock
    empty_slots: BoundedSemaphore
    full_slots: Semaphore

    def __post_init__(self) -> None:
        validate_positive_int(self.capacity, "capacity")

    @classmethod
    def create(
        cls,
        capacity: int,
        *,
        mp_context: BaseContext | None = None,
    ) -> ProducerConsumerSync:
        """Crea un conjunto nuevo de primitivas para un buffer de capacidad ``capacity``.

        Args:
            capacity: Número de ranuras del buffer circular (entero > 0).
            mp_context: Contexto de ``multiprocessing`` a utilizar. Por defecto usa
                ``multiprocessing.get_context("spawn")`` para compatibilidad con Windows.
        """
        cap = validate_positive_int(capacity, "capacity")
        ctx = mp_context if mp_context is not None else multiprocessing.get_context("spawn")

        mutex = ctx.Lock()
        empty_slots = ctx.BoundedSemaphore(cap)
        # full_slots inicia en 0 y crece hasta cap; BoundedSemaphore(0) impediría
        # hacer release() por encima del valor inicial 0.
        full_slots = ctx.Semaphore(0)

        log.debug("Primitivas IPC creadas con capacidad=%d", cap)
        return cls(
            capacity=cap,
            mutex=mutex,
            empty_slots=empty_slots,
            full_slots=full_slots,
        )

    def acquire_write(self, timeout: float | None = None) -> None:
        """Reserva una ranura vacía antes de entrar a la sección crítica."""
        wait = validate_timeout(timeout)
        _acquire_semaphore(
            self.empty_slots,
            wait,
            "Tiempo de espera agotado esperando espacio libre en el buffer",
        )

    def release_write(self) -> None:
        """Notifica a los consumidores que hay una nueva ranura ocupada."""
        self.full_slots.release()

    def abort_write(self) -> None:
        """Restituye el permiso de escritura si la operación falla antes de completar."""
        self.empty_slots.release()

    def acquire_read(self, timeout: float | None = None) -> None:
        """Reserva una ranura ocupada antes de entrar a la sección crítica."""
        wait = validate_timeout(timeout)
        _acquire_semaphore(
            self.full_slots,
            wait,
            "Tiempo de espera agotado esperando datos disponibles en el buffer",
        )

    def release_read(self) -> None:
        """Notifica a los productores que se liberó una ranura."""
        self.empty_slots.release()

    def abort_read(self) -> None:
        """Restituye el permiso de lectura si la operación falla antes de completar."""
        self.full_slots.release()

    @contextmanager
    def critical_section(self) -> Iterator[None]:
        """Adquiere el ``mutex`` de forma segura garantizando su liberación."""
        self.mutex.acquire()
        try:
            yield
        finally:
            self.mutex.release()
