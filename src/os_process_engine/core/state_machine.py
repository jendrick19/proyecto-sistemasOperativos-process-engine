"""Máquina de estados finitos para controlar transiciones del PCB."""

from __future__ import annotations

import logging
from collections.abc import Mapping

from os_process_engine.core.pcb import PCB
from os_process_engine.core.states import (
    VALID_TRANSITIONS,
    InvalidTransitionError,
    ProcessState,
)

log = logging.getLogger(__name__)


class StateMachine:
    """Valida y aplica transiciones de estado sobre instancias de ``PCB``."""

    def __init__(
        self,
        transitions: Mapping[ProcessState, frozenset[ProcessState]] | None = None,
    ) -> None:
        self._transitions = transitions if transitions is not None else VALID_TRANSITIONS

    def allowed_transitions(self, state: ProcessState | str) -> frozenset[ProcessState]:
        """Devuelve el conjunto de estados destino válidos desde ``state``."""
        current = self._coerce_state(state, current=state, target=state)
        return self._transitions.get(current, frozenset())

    def can_transition(self, current: ProcessState | str, target: ProcessState | str) -> bool:
        """Indica si ``current -> target`` es una transición válida."""
        try:
            src = self._coerce_state(current, current=current, target=target)
            dst = self._coerce_state(target, current=current, target=target)
        except InvalidTransitionError:
            return False
        return dst in self._transitions.get(src, frozenset())

    def transition(
        self,
        pcb: PCB,
        target: ProcessState | str,
        *,
        tick: int | None = None,
    ) -> ProcessState:
        """Aplica la transición al ``pcb`` y opcionalmente registra marcas de tiempo."""
        current = self._coerce_state(pcb.state, current=pcb.state, target=target, pid=pcb.pid)
        next_state = self._coerce_state(target, current=current, target=target, pid=pcb.pid)

        if next_state not in self._transitions.get(current, frozenset()):
            reason = (
                "estado D solo sale por fin de E/S"
                if current == ProcessState.UNINTERRUPTIBLE_SLEEP
                else ""
            )
            raise InvalidTransitionError(current, next_state, pid=pcb.pid, reason=reason)

        if tick is not None and (isinstance(tick, bool) or not isinstance(tick, int) or tick < 0):
            raise ValueError(f"tick debe ser un entero no negativo, se recibió {tick!r}")

        if tick is not None:
            if next_state == ProcessState.RUNNING and pcb.start_tick is None:
                pcb.record_start(tick)
            elif (
                next_state == ProcessState.TERMINATED
                and pcb.start_tick is not None
                and pcb.finish_tick is None
            ):
                pcb.record_finish(tick)
            pcb.state = next_state
            log.info("PID %d: %s -> %s", pcb.pid, current, next_state, extra={"tick": tick})
        else:
            pcb.state = next_state
            log.info("PID %d: %s -> %s", pcb.pid, current, next_state)

        return next_state

    @staticmethod
    def _coerce_state(
        value: ProcessState | str,
        *,
        current: ProcessState | str,
        target: ProcessState | str,
        pid: int | None = None,
    ) -> ProcessState:
        if isinstance(value, ProcessState):
            return value
        if isinstance(value, str):
            try:
                return ProcessState(value)
            except ValueError as exc:
                raise InvalidTransitionError(
                    current, target, pid=pid, reason=f"estado desconocido: {value!r}"
                ) from exc
        raise InvalidTransitionError(
            current,
            target,
            pid=pid,
            reason=f"tipo de estado inválido: {type(value).__name__}",
        )
