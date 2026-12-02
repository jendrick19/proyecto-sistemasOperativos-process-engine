"""Contrato base de planificadores de CPU (corto plazo).

Define el protocolo estructural ``SchedulableProcess`` (compatible con el ``PCB`` de E1-A),
las excepciones propias del subsistema de planificación y la clase abstracta ``Scheduler``
que deben implementar todos los algoritmos de planificación (E2-A y E2-B) y consumir el
motor de simulación (E5-B) y el dispatcher/planificador mediano (E2-C).
"""

from __future__ import annotations

from abc import ABC, abstractmethod
from typing import Protocol, runtime_checkable


class SchedulerError(Exception):
    """Excepción base para errores del subsistema de planificación de CPU."""


class SchedulerTypeError(SchedulerError, TypeError):
    """Indica un tipo de dato inválido en una operación del planificador."""


class SchedulerValueError(SchedulerError, ValueError):
    """Indica un valor o invariante inválido en una operación del planificador."""


@runtime_checkable
class SchedulableProcess(Protocol):
    """Contrato estructural mínimo que debe exponer un PCB para ser planificado.

    Permite desacoplar el paquete ``scheduling`` de la clase concreta ``PCB`` de E1-A,
    garantizando compatibilidad directa mediante tipado estructural (``Protocol``) y
    facilitando dobles de prueba en pruebas unitarias.
    """

    @property
    def pid(self) -> int:
        """Identificador único del proceso (entero no negativo)."""

    @property
    def remaining_burst(self) -> int:
        """Ticks restantes de la ráfaga actual de CPU."""

    @property
    def arrival_tick(self) -> int:
        """Tick en el que el proceso ingresó al sistema."""

    @property
    def priority(self) -> int:
        """Prioridad numérica del proceso (entero no negativo)."""


def _validate_non_negative_int(value: object, name: str) -> int:
    """Valida que ``value`` sea un entero (no booleano) mayor o igual a cero."""
    if isinstance(value, bool) or not isinstance(value, int):
        raise SchedulerTypeError(f"{name} debe ser un entero, se recibió {type(value).__name__}")
    if value < 0:
        raise SchedulerValueError(f"{name} no puede ser negativo (se recibió {value})")
    return value


def validate_tick(tick: object) -> int:
    """Valida un tick de simulación (entero no negativo, excluyendo ``bool``).

    Raises:
        SchedulerTypeError: si ``tick`` no es un entero o es ``bool``.
        SchedulerValueError: si ``tick`` es negativo.
    """
    return _validate_non_negative_int(tick, "tick")


def validate_pid(pid: object) -> int:
    """Valida un identificador de proceso (entero no negativo, excluyendo ``bool``).

    Raises:
        SchedulerTypeError: si ``pid`` no es un entero o es ``bool``.
        SchedulerValueError: si ``pid`` es negativo.
    """
    return _validate_non_negative_int(pid, "pid")


def validate_process(
    process: object,
    *,
    require_positive_burst: bool = True,
) -> SchedulableProcess:
    """Valida que ``process`` cumpla ``SchedulableProcess`` y sus campos sean válidos.

    Args:
        process: Objeto que representa un proceso (habitualmente un ``PCB``).
        require_positive_burst: Si es ``True`` (por defecto, al encolar en READY), exige
            ``remaining_burst > 0``; si es ``False`` (por ejemplo, al consultar preemption
            sobre un proceso que acaba de agotar su ráfaga), admite ``remaining_burst >= 0``.

    Raises:
        SchedulerTypeError: si el objeto no implementa el contrato o algún campo numérico
            no es un entero válido.
        SchedulerValueError: si algún campo viola sus restricciones de rango.
    """
    if not isinstance(process, SchedulableProcess):
        raise SchedulerTypeError(
            "process debe implementar SchedulableProcess "
            "(atributos pid, remaining_burst, arrival_tick y priority), "
            f"se recibió {type(process).__name__}"
        )

    _validate_non_negative_int(process.pid, "pid")
    _validate_non_negative_int(process.arrival_tick, "arrival_tick")
    _validate_non_negative_int(process.priority, "priority")
    remaining = _validate_non_negative_int(process.remaining_burst, "remaining_burst")

    if require_positive_burst and remaining == 0:
        raise SchedulerValueError(
            f"PID {process.pid}: no se puede encolar un proceso con remaining_burst=0"
        )

    return process


class Scheduler(ABC):
    """Interfaz abstracta para los planificadores de CPU a corto plazo.

    El planificador administra exclusivamente la cola de listos (``READY``) y las decisiones
    de selección y desalojo (*preemption*). No avanza el reloj global ni ejecuta procesos:
    esa orquestación pertenece al motor de simulación (E5-B) y al dispatcher (E2-C).
    """

    @property
    @abstractmethod
    def name(self) -> str:
        """Nombre canónico del algoritmo de planificación (p. ej. ``'FCFS'``)."""

    @property
    def is_preemptive(self) -> bool:
        """Indica si el algoritmo puede desalojar al proceso en ejecución (``RUNNING``)."""
        return False

    @abstractmethod
    def add(self, process: SchedulableProcess, tick: int = 0) -> None:
        """Inserta un proceso en la cola de listos (``READY``).

        Args:
            process: Proceso listo para ejecutar con ``remaining_burst > 0``.
            tick: Tick actual de simulación en el que ingresa a la cola ``READY``.

        Raises:
            SchedulerTypeError: si ``process`` o ``tick`` tienen tipo inválido.
            SchedulerValueError: si algún valor es inválido o el ``pid`` ya está en la cola.
        """

    @abstractmethod
    def next(self, tick: int = 0) -> SchedulableProcess | None:
        """Extrae y devuelve el próximo proceso a despachar a la CPU, o ``None`` si está vacía.

        Args:
            tick: Tick actual de simulación en el que se realiza la selección.

        Raises:
            SchedulerTypeError: si ``tick`` no es un entero válido.
            SchedulerValueError: si ``tick`` es negativo.
        """

    @abstractmethod
    def peek(self) -> SchedulableProcess | None:
        """Devuelve el próximo proceso candidato sin extraerlo de la cola de listos."""

    @abstractmethod
    def remove(self, pid: int, tick: int = 0) -> SchedulableProcess | None:
        """Elimina y devuelve el proceso con ``pid`` de la cola de listos, si existe.

        Útil para suspensión a mediano plazo (E2-C) o terminación por señal ``kill`` (E1-C).

        Args:
            pid: Identificador del proceso a retirar.
            tick: Tick actual de simulación.

        Returns:
            El proceso retirado si estaba en la cola de listos, o ``None`` en caso contrario.
        """

    @abstractmethod
    def ready_queue(self) -> tuple[SchedulableProcess, ...]:
        """Devuelve una vista inmutable de la cola ``READY`` en orden de prioridad de despacho."""

    @abstractmethod
    def clear(self) -> None:
        """Vacía por completo la cola de listos y reinicia el estado interno del planificador."""

    @abstractmethod
    def __len__(self) -> int:
        """Cantidad de procesos actualmente esperando en la cola de listos."""

    def is_empty(self) -> bool:
        """Indica si la cola de listos no contiene procesos."""
        return len(self) == 0

    def on_tick(self, current: SchedulableProcess | None = None, tick: int = 0) -> None:
        """Notifica al planificador que transcurrió un tick de simulación.

        Los algoritmos sin estado por tick (FCFS, SJF, SRTF) solo validan los argumentos.
        Algoritmos como Round Robin (conteo de quantum), Prioridad con *aging* o MLFQ
        (*boost* periódico) sobrescriben este gancho para actualizar su estado interno.

        Args:
            current: Proceso actualmente en ``RUNNING``, o ``None`` si la CPU está ociosa.
            tick: Tick actual del reloj global.
        """
        validate_tick(tick)
        if current is not None:
            validate_process(current, require_positive_burst=False)

    def should_preempt(self, current: SchedulableProcess | None, tick: int = 0) -> bool:
        """Determina si el proceso en ``RUNNING`` debe ser desalojado (*preempted*).

        Por defecto devuelve ``False`` (algoritmos no apropiativos). Los planificadores
        apropiativos sobrescriben este método según su política (p. ej., menor ráfaga
        restante en SRTF, quantum agotado en RR o mayor prioridad en Prioridad/MLFQ).

        Args:
            current: Proceso actualmente en ejecución en CPU, o ``None`` si la CPU está ociosa.
            tick: Tick actual del reloj global.

        Returns:
            ``True`` si el motor debe desalojar a ``current`` y reencolarlo; ``False`` en caso
            contrario.
        """
        validate_tick(tick)
        if current is not None:
            validate_process(current, require_positive_burst=False)
        return False

    def __repr__(self) -> str:
        return f"{type(self).__name__}(ready={len(self)})"
