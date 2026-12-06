"""Canal de comunicación interprocesos (IPC) basado en tuberías del sistema operativo.

Implementa una abstracción segura sobre ``multiprocessing.Pipe`` compatible con
el modelo de creación de procesos ``spawn`` en Windows, garantizando cierre
determinista de descriptores, tiempos de espera acotados y manejo explícito
de errores de fin de flujo (EOF) o tubería rota.
"""

from __future__ import annotations

import logging
from dataclasses import dataclass
from multiprocessing import Pipe
from types import TracebackType
from typing import Any, Protocol, Self

logger = logging.getLogger(__name__)

# Tipos serializables mediante pickle permitidos en el canal.
PipePayload = str | int | float | bool | bytes | None | list[object] | dict[str, object]


class _PipeConnection(Protocol):
    """Protocolo mínimo para conexiones de tubería (Connection / PipeConnection)."""

    @property
    def closed(self) -> bool: ...

    def send(self, obj: Any) -> None: ...

    def recv(self) -> Any: ...

    def poll(self, timeout: float | None = 0.0) -> bool: ...

    def close(self) -> None: ...


class PipeChannelError(Exception):
    """Excepción base para errores ocurridos en un canal de tubería IPC."""


class PipeClosedError(PipeChannelError):
    """Se lanza al intentar operar sobre un extremo de tubería ya cerrado."""


class PipeTimeoutError(PipeChannelError):
    """Se lanza cuando la espera de lectura excede el timeout configurado."""


@dataclass(frozen=True, slots=True)
class PipeMessage:
    """Estructura tipada para el intercambio de mensajes entre procesos.

    Attributes:
        sender_pid: Identificador del proceso emisor.
        kind: Tipo o etiqueta del mensaje (ej. ``"DATA"``, ``"ACK"``, ``"STOP"``).
        payload: Carga útil serializable transportada por la tubería.
    """

    sender_pid: int
    kind: str
    payload: PipePayload = None


class PipeEndpoint:
    """Extremo individual de una tubería IPC (apto para pasarse a procesos hijos).

    En Windows (``spawn``), un proceso padre crea el ``PipeChannel`` y envía
    uno de los ``PipeEndpoint`` como argumento al ``Process(target=..., args=(endpoint,))``.
    Cada proceso debe cerrar su extremo al finalizar mediante ``with`` o ``close()``.
    """

    def __init__(self, connection: _PipeConnection, name: str = "endpoint") -> None:
        """Inicializa el extremo envolviendo una conexión nativa del SO.

        Args:
            connection: Objeto de conexión provisto por ``multiprocessing.Pipe``.
            name: Etiqueta descriptiva del extremo para trazas de depuración.
        """
        self._conn: _PipeConnection = connection
        self._name: str = name
        self._closed: bool = False

    @property
    def name(self) -> str:
        """Devuelve el nombre identificador del extremo."""
        return self._name

    @property
    def closed(self) -> bool:
        """Indica si el extremo de la tubería ya fue cerrado."""
        return self._closed or self._conn.closed

    def send(self, message: PipeMessage | PipePayload) -> None:
        """Envía un mensaje a través de la tubería hacia el extremo opuesto.

        Args:
            message: Mensaje estructurado (``PipeMessage``) o carga útil serializable.

        Raises:
            PipeClosedError: Si el extremo local está cerrado o el remoto se cerró.
            PipeChannelError: Si ocurre un error de serialización o de E/S del SO.
        """
        if self.closed:
            raise PipeClosedError(f"No se puede enviar: el extremo '{self._name}' está cerrado.")

        try:
            self._conn.send(message)
            logger.debug("Mensaje enviado por extremo '%s'.", self._name)
        except (BrokenPipeError, EOFError, OSError) as exc:
            self.close()
            raise PipeClosedError(
                f"Tubería rota o cerrada en el extremo remoto al enviar desde '{self._name}'."
            ) from exc
        except Exception as exc:
            raise PipeChannelError(
                f"Error al serializar o transmitir mensaje por '{self._name}': {exc}"
            ) from exc

    def receive(self, timeout: float | None = None) -> PipeMessage | PipePayload:
        """Recibe un mensaje desde el extremo opuesto de la tubería.

        Args:
            timeout: Tiempo máximo de espera en segundos. ``None`` bloquea hasta
                recibir datos; ``0.0`` realiza una comprobación no bloqueante.

        Returns:
            El objeto recibido desde el proceso emisor.

        Raises:
            ValueError: Si ``timeout`` es negativo.
            PipeClosedError: Si el extremo está cerrado o alcanza fin de archivo (EOF).
            PipeTimeoutError: Si vence el tiempo de espera sin datos disponibles.
            PipeChannelError: Si ocurre un fallo de lectura en el descriptor del SO.
        """
        if timeout is not None and timeout < 0:
            raise ValueError("El parámetro 'timeout' no puede ser negativo.")

        if self.closed:
            raise PipeClosedError(f"No se puede recibir: el extremo '{self._name}' está cerrado.")

        try:
            if timeout is not None and not self._conn.poll(timeout):
                raise PipeTimeoutError(
                    f"Tiempo de espera agotado ({timeout}s) en el extremo '{self._name}'."
                )
            data = self._conn.recv()
            logger.debug("Mensaje recibido en extremo '%s'.", self._name)
            return data  # type: ignore[no-any-return]
        except PipeTimeoutError:
            raise
        except (EOFError, BrokenPipeError) as exc:
            self.close()
            raise PipeClosedError(
                f"Fin de flujo (EOF): el extremo remoto de '{self._name}' fue cerrado."
            ) from exc
        except OSError as exc:
            self.close()
            raise PipeChannelError(
                f"Error de E/S del sistema operativo en extremo '{self._name}': {exc}"
            ) from exc

    def has_data(self, timeout: float = 0.0) -> bool:
        """Verifica si existen datos listos para leer sin extraerlos del buffer.

        Args:
            timeout: Segundos a esperar por disponibilidad de datos.

        Returns:
            ``True`` si hay datos pendientes de lectura; ``False`` en caso contrario.

        Raises:
            ValueError: Si ``timeout`` es negativo.
            PipeClosedError: Si el extremo ya fue cerrado.
        """
        if timeout < 0:
            raise ValueError("El parámetro 'timeout' no puede ser negativo.")
        if self.closed:
            raise PipeClosedError(f"El extremo '{self._name}' está cerrado.")
        try:
            return self._conn.poll(timeout)
        except OSError as exc:
            self.close()
            raise PipeClosedError(f"Extremo '{self._name}' inválido o cerrado.") from exc

    def close(self) -> None:
        """Cierra de forma idempotente el descriptor de este extremo de tubería."""
        if self._closed:
            return
        self._closed = True
        try:
            if not self._conn.closed:
                self._conn.close()
                logger.debug("Extremo de tubería '%s' cerrado correctamente.", self._name)
        except OSError:
            logger.debug("Descriptor ya liberado al cerrar '%s'.", self._name)

    def __enter__(self) -> Self:
        """Permite gestionar el ciclo de vida del extremo mediante ``with``."""
        return self

    def __exit__(
        self,
        exc_type: type[BaseException] | None,
        exc_val: BaseException | None,
        exc_tb: TracebackType | None,
    ) -> None:
        """Garantiza el cierre del descriptor al salir del bloque ``with``."""
        self.close()


class PipeChannel:
    """Canal IPC que encapsula un par de extremos conectados por ``multiprocessing.Pipe``.

    Attributes:
        parent: Extremo destinado al proceso creador o coordinador.
        child: Extremo destinado al proceso trabajador (hijo).
        duplex: Indica si la comunicación es bidireccional (``True``) o
            unidireccional desde ``child`` hacia ``parent`` (``False``).
    """

    def __init__(self, duplex: bool = True) -> None:
        """Crea una tubería nativa del sistema operativo con dos extremos.

        Args:
            duplex: Si es ``True``, ambos extremos pueden leer y escribir. Si es
                ``False``, ``child`` solo escribe y ``parent`` solo lee.
        """
        conn_parent, conn_child = Pipe(duplex=duplex)
        self._duplex: bool = duplex
        self._parent: PipeEndpoint = PipeEndpoint(conn_parent, name="parent")
        self._child: PipeEndpoint = PipeEndpoint(conn_child, name="child")
        logger.debug("PipeChannel creado (duplex=%s).", duplex)

    @property
    def duplex(self) -> bool:
        """Indica si el canal permite comunicación bidireccional."""
        return self._duplex

    @property
    def parent(self) -> PipeEndpoint:
        """Devuelve el extremo asociado al proceso padre."""
        return self._parent

    @property
    def child(self) -> PipeEndpoint:
        """Devuelve el extremo asociado al proceso hijo."""
        return self._child

    def close(self) -> None:
        """Cierra ambos extremos de la tubería de forma segura."""
        self._parent.close()
        self._child.close()

    def __enter__(self) -> Self:
        """Inicia el contexto de administración de recursos del canal."""
        return self

    def __exit__(
        self,
        exc_type: type[BaseException] | None,
        exc_val: BaseException | None,
        exc_tb: TracebackType | None,
    ) -> None:
        """Libera ambos extremos al salir del bloque ``with``."""
        self.close()
