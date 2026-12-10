"""Motor de simulación del subsistema de procesos.

Dueño: E5 Integración (puesto E5-B).

El motor **orquesta** los módulos del resto de escuadras; no reimplementa ninguno:

    ========================  ===========================================  ========
    Pieza                     Módulo                                       Escuadra
    ========================  ===========================================  ========
    Reloj                     ``core.clock.Clock``                         E1/E5
    PCB y transiciones        ``core.pcb.PCB``, ``core.state_machine``     E1-A
    Tabla de procesos         ``core.process_table.ProcessTable``          E1-B
    Planificador (política)   cualquier ``scheduling.base.Scheduler``      E2-A/B
    Cambio de contexto        ``scheduling.dispatcher.Dispatcher``         E2-C
    Métricas                  ``metrics.collector.MetricsCollector``       E4-A
    Escenarios                ``workloads.generator.Scenario``             E4-B
    Traza para Gantt          ``metrics.timeline.timeline_from_ticks``     E4-C
    ========================  ===========================================  ========

Orden de cada tick ``[t, t+1)`` (igual al conductor de referencia de E2-A, para que los
resultados coincidan con los casos resueltos a mano):

    1. Fin de E/S: los procesos cuya E/S terminó pasan a READY.
    2. Llegadas: los procesos con ``arrival_tick == t`` pasan NEW -> READY.
    3. Desalojo: si el planificador es apropiativo y lo pide, RUNNING -> READY.
    4. Despacho: si la CPU está libre, el planificador elige y el dispatcher carga el
       contexto. Si hubo cambio de contexto con costo, la CPU queda ocupada en ``CS``.
    5. Espera: cada proceso en READY (y el entrante durante un ``CS``) suma 1 tick de espera.
    6. Ejecución: 1 tick de CPU útil, de cambio de contexto o idle.
    7. ``scheduler.on_tick`` (quantum, aging, boost) y avance de la E/S de los bloqueados
       (la E/S avanza también durante los cambios de contexto).
    8. Avanza el reloj. Si la ráfaga terminó: pasa a E/S (WAITING o UNINTERRUPTIBLE_SLEEP)
       o termina (TERMINATED) y se registran sus métricas una sola vez.

Estado D: los PID indicados en ``uninterruptible_pids`` hacen su E/S en
UNINTERRUPTIBLE_SLEEP. Solo salen cuando la E/S termina. El *watchdog* registra un
``WARNING`` si alguno pasa más de ``d_state_alert_ticks`` ticks en D, sin desbloquearlo.
"""

from __future__ import annotations

import logging
from collections import deque
from collections.abc import Iterable
from dataclasses import dataclass

from os_process_engine.core.clock import Clock
from os_process_engine.core.cpu_mode import (
    CPUContext,
    CPUMode,
    ModeTransitionRecord,
)
from os_process_engine.core.pcb import PCB
from os_process_engine.core.process_table import ProcessTable
from os_process_engine.core.state_machine import StateMachine
from os_process_engine.core.states import ProcessState
from os_process_engine.core.syscalls import (
    SyscallHandler,
    SyscallName,
    SyscallRequest,
)
from os_process_engine.metrics.collector import MetricsCollector, ProcessMetrics, SystemMetrics
from os_process_engine.metrics.timeline import (
    ExecutionInterval,
    ExecutionKind,
    TickValue,
    timeline_from_ticks,
)
from os_process_engine.scheduling.base import Scheduler
from os_process_engine.scheduling.dispatcher import Dispatcher
from os_process_engine.scheduling.medium_term import MediumTermScheduler
from os_process_engine.workloads.generator import ProcessSpec, Scenario

log = logging.getLogger(__name__)

DEFAULT_MAX_TICKS = 1_000_000


class SimulationError(Exception):
    """Error durante la simulación (por ejemplo, superar el límite de ticks)."""


class EngineConfigError(SimulationError, ValueError):
    """Configuración inválida del motor."""


@dataclass(frozen=True, slots=True, kw_only=True)
class SimulationResult:
    """Resultado completo de una simulación."""

    scheduler_name: str
    elapsed_ticks: int
    collector: MetricsCollector
    system: SystemMetrics
    timeline: tuple[ExecutionInterval, ...]
    """Traza continua desde el tick 0: CPU (con PID), IDLE y CONTEXT_SWITCH."""
    processes: tuple[PCB, ...]
    """PCB finales, ordenados por PID."""
    context_switches: int
    preemptions: int
    context_switch_real_ns: int
    """Costo real medido de los cambios de contexto (separado de los ticks simulados)."""
    d_state_alerts: tuple[int, ...]
    """PID sobre los que el watchdog alertó por espera prolongada en estado D."""
    suspended_ready_ticks: tuple[tuple[int, int], ...] = ()
    """Pares (PID, ticks en SUSPENDED_READY), separados de la espera en READY."""
    mode_transitions: tuple[ModeTransitionRecord, ...] = ()
    """Historial de transiciones entre modo usuario y kernel."""


def _validate_int(value: object, name: str, *, minimum: int) -> int:
    if isinstance(value, bool) or not isinstance(value, int):
        raise EngineConfigError(f"{name} debe ser un entero, se recibió {type(value).__name__}")
    if value < minimum:
        raise EngineConfigError(f"{name} debe ser >= {minimum} (se recibió {value})")
    return value


class SimulationEngine:
    """Simulación tick a tick de una CPU con un planificador dado."""

    def __init__(  # noqa: PLR0913 - parámetros de configuración, todos keyword-only
        self,
        scheduler: Scheduler,
        processes: Iterable[ProcessSpec],
        *,
        context_switch_ticks: int = 0,
        uninterruptible_pids: Iterable[int] = (),
        d_state_alert_ticks: int | None = None,
        max_ticks: int = DEFAULT_MAX_TICKS,
        max_ready: int | None = None,
    ) -> None:
        """Prepara la simulación.

        Args:
            scheduler: Planificador a corto plazo (debe tener la cola vacía).
            processes: Especificación de los procesos (llegada, prioridad y ráfagas).
            context_switch_ticks: Costo simulado de cada cambio de contexto.
            uninterruptible_pids: PID cuya E/S se hace en UNINTERRUPTIBLE_SLEEP.
            d_state_alert_ticks: Umbral del watchdog del estado D (``None`` = desactivado).
            max_ticks: Límite de seguridad contra bucles indefinidos.
            max_ready: Límite opcional de la cola READY; None desactiva la suspensión.

        Raises:
            EngineConfigError: si algún parámetro es inválido.
        """
        if not isinstance(scheduler, Scheduler):
            raise EngineConfigError(
                f"scheduler debe ser un Scheduler, se recibió {type(scheduler).__name__}"
            )
        if not scheduler.is_empty():
            raise EngineConfigError("El planificador debe empezar con la cola READY vacía")

        specs = list(processes)
        if not specs:
            raise EngineConfigError("Se necesita al menos un proceso para simular")
        for spec in specs:
            if not isinstance(spec, ProcessSpec):
                raise EngineConfigError(
                    f"Cada proceso debe ser ProcessSpec, se recibió {type(spec).__name__}"
                )
        pids = [spec.pid for spec in specs]
        if len(set(pids)) != len(pids):
            raise EngineConfigError("Los PID de los procesos deben ser únicos")

        self._uninterruptible = frozenset(uninterruptible_pids)
        unknown = self._uninterruptible - set(pids)
        if unknown:
            raise EngineConfigError(
                f"uninterruptible_pids contiene PID inexistentes: {sorted(unknown)}"
            )
        self._d_alert = (
            None
            if d_state_alert_ticks is None
            else _validate_int(d_state_alert_ticks, "d_state_alert_ticks", minimum=1)
        )
        self._max_ticks = _validate_int(max_ticks, "max_ticks", minimum=1)

        self._scheduler = scheduler
        self._clock = Clock()
        self._states = StateMachine()

        self._medium_term = (
            None
            if max_ready is None
            else MediumTermScheduler(
                state_machine=self._states,
                max_ready=_validate_int(max_ready, "max_ready", minimum=1),
            )
        )

        self._suspended_since: dict[int, int] = {}
        self._suspended_ticks: dict[int, int] = {}

        self._table = ProcessTable(state_machine=self._states)
        self._cpu = CPUContext()

        self._syscalls = SyscallHandler(
            cpu=self._cpu,
            process_table=self._table,
            state_machine=self._states,
        )
        self._collector = MetricsCollector()
        self._dispatcher = Dispatcher(
            _validate_int(context_switch_ticks, "context_switch_ticks", minimum=0)
        )

        ordered = sorted(specs, key=lambda s: (s.arrival_tick, s.pid))
        self._pending: deque[ProcessSpec] = deque(ordered)
        self._pcbs: dict[int, PCB] = {}
        self._cpu_left: dict[int, deque[int]] = {}
        self._io_left: dict[int, deque[int]] = {}
        for spec in ordered:
            self._pcbs[spec.pid] = PCB(
                pid=spec.pid,
                priority=spec.priority,
                remaining_burst=spec.cpu_bursts[0],
                arrival_tick=spec.arrival_tick,
                name=f"P{spec.pid}",
            )
            self._cpu_left[spec.pid] = deque(spec.cpu_bursts[1:])
            self._io_left[spec.pid] = deque(spec.io_bursts)

        self._running: PCB | None = None
        self._last_pcb: PCB | None = None
        self._incoming: PCB | None = None
        self._cs_remaining = 0
        self._ran_since_dispatch = True
        self._blocked: dict[int, int] = {}  # PID -> tick en que empezó a bloquearse
        self._ready_since: dict[int, int] = {}  # PID -> tick en que entró a READY
        self._io_done: list[int] = []
        self._alerted: list[int] = []
        self._ticks: list[TickValue] = []
        self._finished = 0
        self._preemptions = 0

    @classmethod
    def from_scenario(
        cls,
        scheduler: Scheduler,
        scenario: Scenario,
        **kwargs: object,
    ) -> SimulationEngine:
        """Crea el motor a partir de un escenario de E4-B (usa su ``context_switch_ticks``)."""
        if not isinstance(scenario, Scenario):
            raise EngineConfigError(
                f"scenario debe ser un Scenario, se recibió {type(scenario).__name__}"
            )
        return cls(
            scheduler,
            scenario.build_processes(),
            context_switch_ticks=scenario.context_switch_ticks,
            **kwargs,  # type: ignore[arg-type]
        )

    # ------------------------------------------------------------------ consultas
    @property
    def now(self) -> int:
        """Tick actual del reloj."""
        return self._clock.now

    @property
    def finished(self) -> bool:
        """Indica si todos los procesos terminaron."""
        return self._finished == len(self._pcbs)

    @property
    def running_pid(self) -> int | None:
        """PID en CPU, o ``None`` si está ociosa o en cambio de contexto."""
        return self._running.pid if self._running is not None else None

    @property
    def incoming_pid(self) -> int | None:
        """PID entrante durante un cambio de contexto."""
        return self._incoming.pid if self._incoming is not None else None

    @property
    def ready_pids(self) -> tuple[int, ...]:
        """PID en READY, en el orden de despacho del planificador."""
        return tuple(p.pid for p in self._scheduler.ready_queue())

    @property
    def blocked_pids(self) -> tuple[int, ...]:
        """PID bloqueados por E/S (WAITING o UNINTERRUPTIBLE_SLEEP)."""
        return tuple(self._blocked)

    @property
    def suspended_pids(self) -> tuple[int, ...]:
        """PID suspendidos, en orden FIFO de suspensión."""
        return tuple(self._suspended_since)

    @property
    def cpu_mode(self) -> CPUMode:
        """Modo actual del contexto de CPU."""
        return self._cpu.mode

    @property
    def mode_switches(self) -> int:
        """Cantidad de cambios entre modo usuario y kernel."""
        return self._cpu.mode_switches

    @property
    def last_mode_transition(self) -> ModeTransitionRecord | None:
        """Devuelve la última transición de modo registrada."""
        return self._cpu.history[-1] if self._cpu.history else None

    @property
    def d_state_alerts(self) -> tuple[int, ...]:
        """Devuelve los PID detectados por el watchdog."""
        return tuple(self._alerted)

    def process(self, pid: int) -> PCB:
        """Devuelve el PCB de ``pid`` (para el dashboard de E5-C)."""
        return self._pcbs[pid]

    def waiting_ticks_for(self, pid: int) -> int:
        """Devuelve la espera acumulada hasta el tick actual."""
        pcb = self._pcbs[pid]
        since = self._ready_since.get(pid)

        if since is None:
            return pcb.waiting_ticks

        return pcb.waiting_ticks + self.now - since

    def live_snapshot(
        self,
    ) -> tuple[tuple[ExecutionInterval, ...], SystemMetrics]:
        """Devuelve la traza y las métricas de los ticks transcurridos."""
        timeline = timeline_from_ticks(self._ticks)

        cpu_ticks = sum(
            interval.duration for interval in timeline if interval.kind is ExecutionKind.CPU
        )

        context_ticks = sum(
            interval.duration
            for interval in timeline
            if interval.kind is ExecutionKind.CONTEXT_SWITCH
        )

        metrics = SystemMetrics(
            elapsed_ticks=self.now,
            cpu_execution_ticks=cpu_ticks,
            context_switch_ticks=context_ticks,
            completed_processes=self._finished,
        )

        return timeline, metrics

    # ------------------------------------------------------------------ ejecución
    def run(self) -> SimulationResult:
        """Ejecuta la simulación completa y devuelve el resultado.

        Raises:
            SimulationError: si se supera ``max_ticks`` sin terminar.
        """
        while not self.finished:
            self.step()
        return self.result()

    def step(self) -> None:
        """Simula un tick ``[now, now+1)``.

        Raises:
            SimulationError: si la simulación ya terminó o se superó ``max_ticks``.
        """
        if self.finished:
            raise SimulationError("La simulación ya terminó")
        now = self._clock.now
        if now >= self._max_ticks:
            raise SimulationError(
                f"Se superó el límite de {self._max_ticks} ticks sin terminar la simulación"
            )

        self._wake_io(now)
        self._admit_arrivals(now)
        self._resume_ready(now)

        self._maybe_preempt(now)

        if self._running is None and self._incoming is None:
            self._dispatch(now)

        self._resume_ready(now)
        self._account_waiting()

        current = self._execute_tick()
        self._scheduler.on_tick(current, tick=now)
        self._advance_io()

        nxt = self._clock.advance()
        self._finish_context_switch(nxt)
        self._finish_burst(nxt)
        self._watchdog(nxt)

    def result(self) -> SimulationResult:
        """Construye el resultado (solo cuando la simulación terminó)."""
        if not self.finished:
            raise SimulationError("La simulación todavía no terminó")
        elapsed = self._clock.now
        return SimulationResult(
            scheduler_name=self._scheduler.name,
            elapsed_ticks=elapsed,
            collector=self._collector,
            system=self._collector.system_metrics(elapsed),
            timeline=timeline_from_ticks(self._ticks),
            processes=tuple(self._pcbs[pid] for pid in sorted(self._pcbs)),
            context_switches=self._dispatcher.switch_count,
            preemptions=self._preemptions,
            context_switch_real_ns=self._dispatcher.real_switch_ns,
            d_state_alerts=tuple(self._alerted),
            suspended_ready_ticks=tuple(sorted(self._suspended_ticks.items())),
            mode_transitions=tuple(self._cpu.history),
        )

    # ------------------------------------------------------------------ pasos

    def _make_ready(self, pcb: PCB, now: int) -> None:
        self._states.transition(pcb, ProcessState.READY, tick=now)
        self._ready_since[pcb.pid] = now
        self._scheduler.add(pcb, tick=now)

        medium = self._medium_term

        if medium is not None and medium.suspend_if_overloaded(
            pcb,
            len(self._scheduler),
            tick=now,
            scheduler=self._scheduler,
        ):
            del self._ready_since[pcb.pid]
            self._suspended_since[pcb.pid] = now

    def _resume_ready(self, now: int) -> None:
        """Reanuda por FIFO mientras haya espacio en la cola READY."""
        medium = self._medium_term

        if medium is None or medium.max_ready is None:
            return

        while self._suspended_since and len(self._scheduler) < medium.max_ready:
            pid = next(iter(self._suspended_since))
            since = self._suspended_since[pid]
            pcb = self._pcbs[pid]

            medium.resume(
                pcb,
                tick=now,
                scheduler=self._scheduler,
            )

            del self._suspended_since[pid]

            self._suspended_ticks[pid] = self._suspended_ticks.get(pid, 0) + now - since

            self._ready_since[pid] = now

    def _wake_io(self, now: int) -> None:
        for pid in self._io_done:
            pcb = self._pcbs[pid]
            del self._blocked[pid]
            pcb.remaining_burst = self._cpu_left[pid].popleft()
            self._make_ready(pcb, now)
        self._io_done.clear()

    def _admit_arrivals(self, now: int) -> None:
        while self._pending and self._pending[0].arrival_tick == now:
            pcb = self._pcbs[self._pending.popleft().pid]
            self._table.add(pcb)
            self._make_ready(pcb, now)

    def _maybe_preempt(self, now: int) -> None:
        running = self._running
        if running is None or not self._scheduler.is_preemptive:
            return
        if not self._ran_since_dispatch:
            # Tras un cambio de contexto con costo, el proceso ejecuta al menos 1 tick antes
            # de poder ser desalojado. Sin esta regla, un apropiativo podría expulsarlo una y
            # otra vez sin que avance (bucle infinito de cambios de contexto: *thrashing*).
            return
        if self._scheduler.should_preempt(running, tick=now):
            self._make_ready(running, now)
            self._running = None
            self._preemptions += 1

    def _dispatch(self, now: int) -> None:
        selected = self._scheduler.next(tick=now)
        if selected is None:
            return
        pcb = self._pcbs[selected.pid]
        ready_wait = now - self._ready_since.pop(pcb.pid)
        if ready_wait > 0:
            pcb.add_waiting_ticks(ready_wait)
        prev_switches = self._dispatcher.switch_count
        self._dispatcher.dispatch(self._last_pcb, pcb, tick=now)
        self._last_pcb = pcb
        cost_ticks = (
            self._dispatcher.context_switch_cost
            if self._dispatcher.switch_count > prev_switches
            else 0
        )
        if cost_ticks > 0:
            self._collector.record_context_switch(cost_ticks)
            self._incoming = pcb
            self._cs_remaining = cost_ticks
        else:
            self._states.transition(pcb, ProcessState.RUNNING, tick=now)
            self._running = pcb

    def _account_waiting(self) -> None:
        if self._incoming is not None:
            # Convención: el tiempo del cambio de contexto cuenta como espera del entrante.
            self._incoming.add_waiting_ticks(1)

    def _execute_tick(self) -> PCB | None:
        if self._incoming is not None:
            self._ticks.append("CS")
            self._cs_remaining -= 1
            return None
        if self._running is not None:
            self._ran_since_dispatch = True
            self._running.consume_cpu(1)
            self._collector.record_cpu_execution(1)
            self._ticks.append(self._running.pid)
            return self._running
        self._ticks.append(None)
        return None

    def _advance_io(self) -> None:
        for pid in self._blocked:
            if self._pcbs[pid].consume_io(1) == 0:
                self._io_done.append(pid)

    def _finish_context_switch(self, nxt: int) -> None:
        if self._incoming is not None and self._cs_remaining == 0:
            self._states.transition(self._incoming, ProcessState.RUNNING, tick=nxt)
            self._running = self._incoming
            self._incoming = None
            self._ran_since_dispatch = False

    def _finish_burst(self, nxt: int) -> None:
        pcb = self._running

        if pcb is None or pcb.remaining_burst > 0:
            return

        self._running = None
        pid = pcb.pid

        if self._io_left[pid]:
            self._syscalls.invoke(
                SyscallRequest(
                    syscall=SyscallName.READ,
                    caller_pid=pid,
                    tick=nxt,
                    io_ticks=self._io_left[pid].popleft(),
                    uninterruptible_io=pid in self._uninterruptible,
                )
            )

            self._blocked[pid] = nxt
            return

        self._syscalls.invoke(
            SyscallRequest(
                syscall=SyscallName.EXIT,
                caller_pid=pid,
                tick=nxt,
                exit_code=0,
            )
        )

        assert pcb.start_tick is not None
        assert pcb.finish_tick is not None

        self._collector.record_process(
            pid,
            ProcessMetrics(
                arrival_tick=pcb.arrival_tick,
                first_run_tick=pcb.start_tick,
                finish_tick=pcb.finish_tick,
                waiting_ticks=pcb.waiting_ticks,
            ),
        )

        self._finished += 1

    def _watchdog(self, nxt: int) -> None:
        if self._d_alert is None:
            return
        for pid, since in self._blocked.items():
            pcb = self._pcbs[pid]
            if (
                pcb.state is ProcessState.UNINTERRUPTIBLE_SLEEP
                and pid not in self._alerted
                and nxt - since >= self._d_alert
            ):
                self._alerted.append(pid)
                log.warning(
                    "Watchdog: PID %d lleva %d ticks en UNINTERRUPTIBLE_SLEEP (umbral %d)",
                    pid,
                    nxt - since,
                    self._d_alert,
                    extra={"tick": nxt},
                )


def simulate(
    scheduler: Scheduler,
    scenario: Scenario,
    **kwargs: object,
) -> SimulationResult:
    """Atajo: crea el motor desde un escenario y lo ejecuta completo."""
    return SimulationEngine.from_scenario(scheduler, scenario, **kwargs).run()
