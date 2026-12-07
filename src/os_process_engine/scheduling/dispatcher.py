"""Dispatcher: mecanismo de cambio de contexto entre procesos.

Dueño: E2 Planificación (puesto E2-C).

El planificador (``Scheduler``) decide *qué* proceso ejecuta; el dispatcher ejecuta esa
decisión: guarda el contexto de CPU (PC y registros simulados) del proceso saliente en su
PCB, carga el contexto del entrante y devuelve el costo del cambio en ticks simulados.

Convenciones (acordadas con E5-B):
    - **Primer despacho**: no hay proceso saliente, así que no hay cambio de contexto ni costo.
    - **Mismo PID**: si vuelve a la CPU el mismo proceso que la ocupó por última vez (por
      ejemplo, tras un periodo idle o al expirar su quantum sin competencia), su contexto
      sigue cargado: no hay cambio ni costo.
    - **Idle**: la CPU ociosa no cuenta como proceso; el siguiente despacho se compara con el
      último proceso que ejecutó.
    - **Sin doble conteo**: el costo se calcula una sola vez aquí; el motor lo reporta una vez
      a ``MetricsCollector.record_context_switch``.
    - El costo **simulado** (ticks) y el costo **real** medido con ``perf_counter_ns`` se
      guardan por separado y nunca se mezclan.
"""

from __future__ import annotations

import logging
from dataclasses import dataclass
from time import perf_counter_ns

from os_process_engine.core.pcb import PCB
from os_process_engine.core.states import ProcessState

log = logging.getLogger(__name__)


class DispatcherError(Exception):
    """Excepción base para errores del dispatcher."""


class DispatcherTypeError(DispatcherError, TypeError):
    """Indica un tipo de dato inválido en una operación del dispatcher."""


class DispatcherValueError(DispatcherError, ValueError):
    """Indica un valor inválido en una operación del dispatcher."""


def _validate_non_negative_int(value: object, name: str) -> int:
    """Valida que ``value`` sea un entero (no booleano) mayor o igual a cero."""
    if isinstance(value, bool) or not isinstance(value, int):
        raise DispatcherTypeError(f"{name} debe ser un entero, se recibió {type(value).__name__}")
    if value < 0:
        raise DispatcherValueError(f"{name} no puede ser negativo (se recibió {value})")
    return value


@dataclass(frozen=True, slots=True, kw_only=True)
class DispatchResult:
    """Resultado de un despacho a CPU."""

    outgoing_pid: int | None
    """Último proceso que ocupó la CPU (``None`` en el primer despacho)."""
    incoming_pid: int
    """Proceso que pasa a ocupar la CPU."""
    is_context_switch: bool
    """``True`` si hubo cambio de contexto entre procesos distintos."""
    cost_ticks: int
    """Ticks simulados que la CPU dedica al cambio (0 si no hubo cambio)."""
    real_ns: int
    """Tiempo real medido al guardar y restaurar el contexto, en nanosegundos."""


class Dispatcher:
    """Guarda y restaura contextos de CPU y contabiliza el costo de los cambios."""

    def __init__(self, context_switch_ticks: int = 0) -> None:
        """Crea el dispatcher.

        Args:
            context_switch_ticks: Costo simulado de cada cambio de contexto, en ticks.

        Raises:
            DispatcherTypeError: si el costo no es un entero.
            DispatcherValueError: si el costo es negativo.
        """
        self._cost = _validate_non_negative_int(context_switch_ticks, "context_switch_ticks")
        self._current: PCB | None = None
        self._cpu_registers: dict[str, int] = {}
        self._switch_count = 0
        self._switch_ticks = 0
        self._real_ns = 0

    @property
    def context_switch_ticks(self) -> int:
        """Costo simulado de un cambio de contexto, en ticks."""
        return self._cost

    @property
    def last_pid(self) -> int | None:
        """PID del último proceso cargado en la CPU, o ``None`` si nunca hubo despacho."""
        return self._current.pid if self._current is not None else None

    @property
    def cpu_registers(self) -> dict[str, int]:
        """Copia de los registros simulados cargados actualmente en la CPU."""
        return dict(self._cpu_registers)

    @property
    def switch_count(self) -> int:
        """Cantidad de cambios de contexto realizados."""
        return self._switch_count

    @property
    def total_switch_ticks(self) -> int:
        """Ticks simulados acumulados en cambios de contexto."""
        return self._switch_ticks

    @property
    def total_real_ns(self) -> int:
        """Nanosegundos reales acumulados guardando y restaurando contextos."""
        return self._real_ns

    def dispatch(self, incoming: PCB, tick: int = 0) -> DispatchResult:
        """Carga ``incoming`` en la CPU y devuelve el costo del despacho.

        No cambia el estado del proceso ni avanza el reloj: eso lo hace el motor (E5-B).

        Raises:
            DispatcherTypeError: si ``incoming`` no es un ``PCB`` o ``tick`` no es entero.
            DispatcherValueError: si ``tick`` es negativo o ``incoming`` ya terminó.
        """
        if not isinstance(incoming, PCB):
            raise DispatcherTypeError(
                f"incoming debe ser un PCB, se recibió {type(incoming).__name__}"
            )
        validated_tick = _validate_non_negative_int(tick, "tick")
        if incoming.state is ProcessState.TERMINATED:
            raise DispatcherValueError(
                f"PID {incoming.pid}: no se puede despachar un proceso TERMINATED"
            )

        outgoing = self._current
        outgoing_pid = outgoing.pid if outgoing is not None else None

        if outgoing is not None and outgoing.pid == incoming.pid:
            # Mismo proceso: su contexto sigue cargado en la CPU.
            return DispatchResult(
                outgoing_pid=outgoing_pid,
                incoming_pid=incoming.pid,
                is_context_switch=False,
                cost_ticks=0,
                real_ns=0,
            )

        start = perf_counter_ns()
        if outgoing is not None and outgoing.state is not ProcessState.TERMINATED:
            outgoing.save_context(outgoing.pc, self._cpu_registers)
        _, registers = incoming.restore_context()
        self._cpu_registers = registers
        self._current = incoming
        real_ns = perf_counter_ns() - start

        is_switch = outgoing is not None
        cost = self._cost if is_switch else 0
        if is_switch:
            self._switch_count += 1
            self._switch_ticks += cost
            self._real_ns += real_ns
            log.debug(
                "Cambio de contexto PID %s -> PID %d (costo=%d ticks, real=%d ns)",
                outgoing_pid,
                incoming.pid,
                cost,
                real_ns,
                extra={"tick": validated_tick},
            )
        else:
            log.debug("Primer despacho: PID %d", incoming.pid, extra={"tick": validated_tick})

        return DispatchResult(
            outgoing_pid=outgoing_pid,
            incoming_pid=incoming.pid,
            is_context_switch=is_switch,
            cost_ticks=cost,
            real_ns=real_ns if is_switch else 0,
        )

    def write_register(self, name: str, value: int) -> None:
        """Modifica un registro simulado de la CPU (lo usa el proceso en ejecución).

        Raises:
            DispatcherValueError: si ``name`` está vacío.
            DispatcherTypeError: si ``value`` no es entero.
        """
        if not isinstance(name, str) or not name.strip():
            raise DispatcherValueError("El nombre del registro debe ser una cadena no vacía")
        if isinstance(value, bool) or not isinstance(value, int):
            raise DispatcherTypeError(
                f"El valor del registro debe ser un entero, se recibió {type(value).__name__}"
            )
        self._cpu_registers[name] = value

    def reset(self) -> None:
        """Vacía la CPU y reinicia los contadores (para empezar otra simulación)."""
        self._current = None
        self._cpu_registers = {}
        self._switch_count = 0
        self._switch_ticks = 0
        self._real_ns = 0
