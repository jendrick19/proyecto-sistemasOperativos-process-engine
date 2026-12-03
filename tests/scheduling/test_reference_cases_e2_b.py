"""Casos de referencia resueltos a mano (Unidad I) para RR, Prioridad y MLFQ (E2-B).

Contrastan la precisión matemática de los planificadores de E2-B integrados con
``Clock`` y ``MetricsCollector`` mediante un conductor local de prueba.
"""

from __future__ import annotations

from dataclasses import dataclass

import pytest

from os_process_engine.core.clock import Clock
from os_process_engine.metrics.collector import MetricsCollector, ProcessMetrics
from os_process_engine.scheduling import (
    MLFQScheduler,
    PriorityScheduler,
    RoundRobinScheduler,
    Scheduler,
)


@dataclass
class _SimProcess:
    """Doble de prueba de PCB compatible con ``SchedulableProcess``."""

    pid: int
    arrival_tick: int
    remaining_burst: int
    priority: int = 0
    first_run_tick: int | None = None
    finish_tick: int | None = None
    waiting_ticks: int = 0


@dataclass(frozen=True)
class _TraceResult:
    """Resultado de una simulación de referencia tick a tick."""

    collector: MetricsCollector
    elapsed_ticks: int
    timeline: list[int | None]
    preemptions: int


def _simulate_reference(
    scheduler: Scheduler,
    specs: list[tuple[int, int, int, int]],
) -> _TraceResult:
    """Ejecuta una carga CPU-bound tick a tick con ``Clock`` y ``MetricsCollector``.

    Args:
        scheduler: Planificador a evaluar.
        specs: Lista de tuplas ``(pid, arrival_tick, cpu_burst, priority)``.
    """
    clock = Clock()
    collector = MetricsCollector()
    pending = sorted(
        (
            _SimProcess(pid=pid, arrival_tick=arr, remaining_burst=burst, priority=prio)
            for pid, arr, burst, prio in specs
        ),
        key=lambda p: (p.arrival_tick, p.pid),
    )
    total_processes = len(pending)
    finished_count = 0
    running: _SimProcess | None = None
    timeline: list[int | None] = []
    preemptions = 0

    while finished_count < total_processes:
        now = clock.now
        while pending and pending[0].arrival_tick == now:
            scheduler.add(pending.pop(0), tick=now)

        if running is not None and scheduler.should_preempt(running, tick=now):
            scheduler.add(running, tick=now)
            running = None
            preemptions += 1

        if running is None:
            running = scheduler.next(tick=now)
            if running is not None and running.first_run_tick is None:
                running.first_run_tick = now

        if running is not None:
            timeline.append(running.pid)
            collector.record_cpu_execution(1)
            running.remaining_burst -= 1
        else:
            timeline.append(None)

        for ready_proc in scheduler.ready_queue():
            assert isinstance(ready_proc, _SimProcess)
            ready_proc.waiting_ticks += 1

        next_tick = clock.advance()
        scheduler.on_tick(running, tick=next_tick)

        if running is not None and running.remaining_burst == 0:
            running.finish_tick = next_tick
            assert running.first_run_tick is not None
            collector.record_process(
                running.pid,
                ProcessMetrics(
                    arrival_tick=running.arrival_tick,
                    first_run_tick=running.first_run_tick,
                    finish_tick=running.finish_tick,
                    waiting_ticks=running.waiting_ticks,
                ),
            )
            running = None
            finished_count += 1

    return _TraceResult(
        collector=collector,
        elapsed_ticks=clock.now,
        timeline=timeline,
        preemptions=preemptions,
    )


@pytest.mark.reference
def test_referencia_round_robin_quantum_2() -> None:
    """Caso clásico RR (q=2): P1(0, 5), P2(0, 3), P3(0, 2).

    Traza esperada [0, 10):
      [0,2): P1 | [2,4): P2 | [4,6): P3 | [6,8): P1 | [8,9): P2 | [9,10): P1
    Métricas:
      - P1: finish=10, turnaround=10, waiting=5, response=0
      - P2: finish=9,  turnaround=9,  waiting=6, response=2
      - P3: finish=6,  turnaround=6,  waiting=4, response=4
      - Promedio espera = 15 / 3 = 5.0, retorno = 25 / 3
    """
    res = _simulate_reference(
        RoundRobinScheduler(quantum=2),
        [(1, 0, 5, 0), (2, 0, 3, 0), (3, 0, 2, 0)],
    )

    assert res.elapsed_ticks == 10
    assert res.timeline == [1, 1, 2, 2, 3, 3, 1, 1, 2, 1]
    assert res.preemptions == 3
    assert res.collector.average_waiting_time == pytest.approx(5.0)
    assert res.collector.average_turnaround_time == pytest.approx(25 / 3)
    assert res.collector.process_metrics[1].response_time == 0
    assert res.collector.process_metrics[2].response_time == 2
    assert res.collector.process_metrics[3].response_time == 4


@pytest.mark.reference
def test_referencia_prioridad_apropiativa_con_aging() -> None:
    """Caso Prioridad apropiativa con aging: P1(0, 5, prio=2) y P2(0, 2, prio=3).

    Con aging_interval=2 y aging_step=2:
      - [0,2): corre P1 (remaining=3). En tick 2, P2 sube de prio 3 -> 1 (< 2).
      - tick 2: P2 desaloja a P1 y corre [2,4) hasta terminar.
      - [4,7): P1 retoma y termina en tick 7.
    """
    res = _simulate_reference(
        PriorityScheduler(preemptive=True, aging_interval=2, aging_step=2),
        [(1, 0, 5, 2), (2, 0, 2, 3)],
    )

    assert res.elapsed_ticks == 7
    assert res.timeline == [1, 1, 2, 2, 1, 1, 1]
    assert res.preemptions == 1
    assert res.collector.process_metrics[2].finish_tick == 4
    assert res.collector.process_metrics[2].waiting_time == 2
    assert res.collector.process_metrics[1].finish_tick == 7
    assert res.collector.process_metrics[1].waiting_time == 2


@pytest.mark.reference
def test_referencia_mlfq_descenso_y_boost() -> None:
    """Caso MLFQ (quantums=(2, 4, 8), boost_interval=6): P1(0, 5), P2(0, 3).

    Traza esperada:
      - [0,2): P1 en Q0 -> agota quantum, baja a Q1.
      - [2,4): P2 en Q0 -> agota quantum, baja a Q1.
      - [4,6): P1 en Q1 -> en tick 6 ocurre boost (ambos suben a Q0).
      - [6,7): P1 termina en Q0 (1 tick restante).
      - [7,8): P2 termina en Q0 (1 tick restante).
    """
    res = _simulate_reference(
        MLFQScheduler(quantums=(2, 4, 8), boost_interval=6),
        [(1, 0, 5, 0), (2, 0, 3, 0)],
    )

    assert res.elapsed_ticks == 8
    assert res.timeline == [1, 1, 2, 2, 1, 1, 1, 2]
    assert res.collector.process_metrics[1].finish_tick == 7
    assert res.collector.process_metrics[2].finish_tick == 8
    assert res.collector.average_waiting_time == pytest.approx(3.5)
