"""Despacho de CPU y medición del cambio de contexto."""

from __future__ import annotations

import time

from os_process_engine.core.pcb import PCB


class DispatcherError(Exception):
    """Excepción base del dispatcher."""


class DispatcherTypeError(DispatcherError, TypeError):
    """Indica un tipo de dato inválido en una operación del dispatcher."""


class DispatcherValueError(DispatcherError, ValueError):
    """Indica un valor inválido en una operación del dispatcher."""


class Dispatcher:
    """Guarda/restaura contexto y contabiliza cambios de contexto reales y simulados."""

    def __init__(
        self,
        context_switch_cost: int = 0,
        *,
        cs_cost: int | None = None,
    ) -> None:
        if cs_cost is not None:
            if context_switch_cost != 0:
                raise DispatcherValueError("use context_switch_cost o cs_cost, no ambos argumentos")
            context_switch_cost = cs_cost
        self.context_switch_cost = self._validate_ticks(context_switch_cost)
        self._context_switches = 0
        self._simulated_ticks = 0
        self._real_ns = 0
        self._last_real_ns = 0
        self._current_pid: int | None = None
        self._last_pid: int | None = None

    @property
    def cs_cost(self) -> int:
        """Alias compatible con la nomenclatura ``cs_cost`` usada en el proyecto."""
        return self.context_switch_cost

    @property
    def context_switches(self) -> int:
        """Cantidad de cambios entre PIDs diferentes."""
        return self._context_switches

    @property
    def switch_count(self) -> int:
        """Alias de ``context_switches``."""
        return self._context_switches

    @property
    def simulated_ticks(self) -> int:
        """Suma acumulada del costo simulado de cambios de contexto."""
        return self._simulated_ticks

    @property
    def total_context_switch_ticks(self) -> int:
        """Alias de ``simulated_ticks``."""
        return self._simulated_ticks

    @property
    def real_switch_ns(self) -> int:
        """Suma acumulada del costo real medido en nanosegundos."""
        return self._real_ns

    @property
    def total_real_ns(self) -> int:
        """Alias de ``real_switch_ns``."""
        return self._real_ns

    @property
    def last_real_switch_ns(self) -> int:
        """Duración real del último cambio medido en nanosegundos."""
        return self._last_real_ns

    @property
    def current_pid(self) -> int | None:
        """PID que actualmente ocupa la CPU, o ``None`` si está ociosa."""
        return self._current_pid

    def dispatch(
        self,
        outgoing: PCB | None,
        incoming: PCB | None = None,
        tick: int = 0,
    ) -> PCB | None:
        """Despacha ``incoming`` y guarda el contexto de ``outgoing``.

        El primer despacho no cuenta como cambio de contexto. Tampoco cuenta cuando
        el mismo PID vuelve a ocupar la CPU. Solo los cambios entre PIDs diferentes
        suman costo simulado y real.
        """
        tick = self._validate_ticks(tick)
        self._validate_pcb(outgoing, "outgoing")
        self._validate_pcb(incoming, "incoming")

        incoming_pid = incoming.pid if incoming is not None else None
        is_first_dispatch = outgoing is None and self._last_pid is None
        is_same_process = incoming is not None and (
            (outgoing is not None and outgoing.pid == incoming.pid)
            or (outgoing is None and self._last_pid == incoming.pid)
        )
        is_idle_target = incoming is None
        is_switch = not is_first_dispatch and not is_same_process and not is_idle_target

        start = time.perf_counter_ns()
        if outgoing is not None:
            outgoing.save_context(outgoing.pc, outgoing.registers)
        if incoming is not None:
            pc, registers = incoming.restore_context()
            incoming.pc = pc
            incoming.registers = dict(registers)
        elapsed = time.perf_counter_ns() - start

        if is_switch:
            self._context_switches += 1
            self._simulated_ticks += self.context_switch_cost
            self._last_real_ns = elapsed
            self._real_ns += elapsed

        self._current_pid = incoming_pid
        if incoming_pid is not None:
            self._last_pid = incoming_pid
        return incoming

    def switch(
        self,
        outgoing: PCB | None,
        incoming: PCB | None = None,
        tick: int = 0,
    ) -> PCB | None:
        """Alias explícito de ``dispatch``."""
        return self.dispatch(outgoing, incoming, tick=tick)

    def save_context(self, pcb: PCB) -> tuple[int, dict[str, int]]:
        """Guarda una copia del contexto actual del PCB."""
        self._validate_pcb(pcb, "pcb")
        pcb.save_context(pcb.pc, pcb.registers)
        return pcb.pc, dict(pcb.registers)

    def restore_context(self, pcb: PCB) -> tuple[int, dict[str, int]]:
        """Restaura una copia del contexto guardado en el PCB."""
        self._validate_pcb(pcb, "pcb")
        pc, registers = pcb.restore_context()
        pcb.pc = pc
        pcb.registers = dict(registers)
        return pc, dict(pcb.registers)

    def reset_counts(self) -> None:
        """Reinicia contadores conservando el costo configurado."""
        self._context_switches = 0
        self._simulated_ticks = 0
        self._real_ns = 0
        self._last_real_ns = 0
        self._current_pid = None
        self._last_pid = None

    @staticmethod
    def _validate_pcb(pcb: PCB | None, name: str) -> None:
        if pcb is not None and not isinstance(pcb, PCB):
            raise DispatcherTypeError(
                f"{name} debe ser PCB o None, se recibió {type(pcb).__name__}"
            )

    @staticmethod
    def _validate_ticks(value: object) -> int:
        if isinstance(value, bool) or not isinstance(value, int):
            raise DispatcherTypeError(
                f"el costo o tick debe ser entero, se recibió {type(value).__name__}"
            )
        if value < 0:
            raise DispatcherValueError("el costo o tick no puede ser negativo")
        return value
