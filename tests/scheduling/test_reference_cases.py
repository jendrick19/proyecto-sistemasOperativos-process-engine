"""Casos de referencia resueltos a mano (Unidad I) para FCFS, SJF y SRTF (E2-A).

Contrastan la precisión matemática de los planificadores de E2-A integrados con el reloj
global ``Clock`` (E1/E5) y el recolector ``MetricsCollector`` (E4-A) mediante un conductor
local de prueba (no sustituye al motor ``engine.py`` de E5-B).
"""

from __future__ import annotations

from dataclasses import dataclass

import pytest

from os_process_engine.core.clock import Clock
from os_process_engine.metrics.collector import MetricsCollector, ProcessMetrics
from os_process_engine.scheduling import (
    FCFSScheduler,
    Scheduler,
    SJFScheduler,
    SRTFScheduler,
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
    """Resultado completo de una simulación de referencia tick a tick."""

    collector: MetricsCollector
    elapsed_ticks: int
    timeline: list[int | None]
    preemptions: int


def _simulate_reference(
    scheduler: Scheduler,
    specs: list[tuple[int, int, int]],
) -> _TraceResult:
    """Ejecuta una carga CPU-bound tick a tick usando ``Clock`` y ``MetricsCollector``.

    Args:
        scheduler: Planificador a evaluar (FCFS, SJF o SRTF).
        specs: Lista de tuplas ``(pid, arrival_tick, cpu_burst)``.
    """
    clock = Clock()
    collector = MetricsCollector()
    pending = sorted(
        (
            _SimProcess(pid=pid, arrival_tick=arrival, remaining_burst=burst)
            for pid, arrival, burst in specs
        ),
        key=lambda proc: (proc.arrival_tick, proc.pid),
    )
    arrived_index = 0
    current: _SimProcess | None = None
    timeline: list[int | None] = []
    preemptions = 0

    while arrived_index < len(pending) or current is not None or not scheduler.is_empty():
        now = clock.now

        # 1. Admitir llegadas en orden determinista (arrival_tick, pid)
        while arrived_index < len(pending) and pending[arrived_index].arrival_tick == now:
            scheduler.add(pending[arrived_index], tick=now)
            arrived_index += 1

        # 2. Verificar desalojo (preemption) si hay proceso en ejecución
        if current is not None and scheduler.should_preempt(current, tick=now):
            scheduler.add(current, tick=now)
            current = None
            preemptions += 1

        # 3. Despachar si la CPU está libre
        if current is None:
            selected = scheduler.next(tick=now)
            if selected is not None:
                assert isinstance(selected, _SimProcess)
                current = selected
                if current.first_run_tick is None:
                    current.first_run_tick = now

        # 4. Contabilizar 1 tick de espera a todos los procesos que permanecen en READY
        for ready_proc in scheduler.ready_queue():
            assert isinstance(ready_proc, _SimProcess)
            ready_proc.waiting_ticks += 1

        # 5. Ejecutar 1 tick en CPU o registrar tick ocioso (idle)
        if current is not None:
            current.remaining_burst -= 1
            collector.record_cpu_execution(1)
            timeline.append(current.pid)
        else:
            timeline.append(None)

        scheduler.on_tick(current, tick=now)
        next_tick = clock.advance(1)

        # 6. Registrar fin si el proceso agotó su ráfaga al cerrar [now, now+1)
        if current is not None and current.remaining_burst == 0:
            current.finish_tick = next_tick
            assert current.first_run_tick is not None
            collector.record_process(
                current.pid,
                ProcessMetrics(
                    arrival_tick=current.arrival_tick,
                    first_run_tick=current.first_run_tick,
                    finish_tick=current.finish_tick,
                    waiting_ticks=current.waiting_ticks,
                ),
            )
            current = None

    return _TraceResult(
        collector=collector,
        elapsed_ticks=clock.now,
        timeline=timeline,
        preemptions=preemptions,
    )


@pytest.mark.reference
def test_referencia_efecto_convoy_fcfs_vs_sjf() -> None:
    """Caso clásico Silberschatz: P1(0,24), P2(0,3), P3(0,3)."""
    carga = [(1, 0, 24), (2, 0, 3), (3, 0, 3)]

    fcfs = _simulate_reference(FCFSScheduler(), carga)
    assert fcfs.preemptions == 0
    assert fcfs.collector.average_waiting_time == pytest.approx(17.0)
    assert fcfs.collector.average_turnaround_time == pytest.approx(27.0)
    assert fcfs.collector.average_response_time == pytest.approx(17.0)
    assert fcfs.collector.system_metrics(fcfs.elapsed_ticks).cpu_utilization == pytest.approx(100.0)
    assert fcfs.collector.system_metrics(fcfs.elapsed_ticks).throughput == pytest.approx(0.1)

    sjf = _simulate_reference(SJFScheduler(), carga)
    assert sjf.preemptions == 0
    assert sjf.collector.average_waiting_time == pytest.approx(3.0)
    assert sjf.collector.average_turnaround_time == pytest.approx(13.0)
    assert sjf.collector.average_response_time == pytest.approx(3.0)
    # Empate entre P2 y P3 (ambos burst=3, arrival=0) se resuelve por PID: P2 luego P3
    assert sjf.timeline[:6] == [2, 2, 2, 3, 3, 3]


@pytest.mark.reference
def test_referencia_llegadas_escalonadas_fcfs_sjf_srtf() -> None:
    """Caso clásico Silberschatz Cap. 5: P1(0,8), P2(1,4), P3(2,9), P4(3,5)."""
    carga = [(1, 0, 8), (2, 1, 4), (3, 2, 9), (4, 3, 5)]

    # FCFS: P1[0,8), P2[8,12), P3[12,21), P4[21,26)
    fcfs = _simulate_reference(FCFSScheduler(), carga)
    assert fcfs.preemptions == 0
    assert fcfs.collector.average_waiting_time == pytest.approx(8.75)
    assert fcfs.collector.average_turnaround_time == pytest.approx(15.25)

    # SJF no apropiativo: P1[0,8), P2[8,12), P4[12,17), P3[17,26)
    sjf = _simulate_reference(SJFScheduler(), carga)
    assert sjf.preemptions == 0
    assert sjf.collector.average_waiting_time == pytest.approx(7.75)
    assert sjf.collector.average_turnaround_time == pytest.approx(14.25)

    # SRTF apropiativo: P1[0,1), P2[1,5), P4[5,10), P1[10,17), P3[17,26)
    srtf = _simulate_reference(SRTFScheduler(), carga)
    assert srtf.preemptions == 1
    assert srtf.collector.average_waiting_time == pytest.approx(6.5)
    assert srtf.collector.average_turnaround_time == pytest.approx(13.0)
    assert srtf.collector.average_response_time == pytest.approx(4.25)
    assert srtf.timeline == [1] * 1 + [2] * 4 + [4] * 5 + [1] * 7 + [3] * 9


@pytest.mark.reference
def test_referencia_cpu_idle_y_empate_sin_desalojo_en_srtf() -> None:
    """Verifica huecos de CPU ociosa y que un empate en SRTF no genera preemption."""
    # P1: [0, 2); IDLE: [2, 5); P2: [5, 9); P3 llega en t=7 con burst=2 == rem(P2)=2 -> NO desaloja
    carga = [(1, 0, 2), (2, 5, 4), (3, 7, 2)]

    srtf = _simulate_reference(SRTFScheduler(), carga)
    sys_metrics = srtf.collector.system_metrics(srtf.elapsed_ticks)

    assert srtf.preemptions == 0
    assert srtf.elapsed_ticks == 11
    assert sys_metrics.idle_ticks == 3
    assert sys_metrics.cpu_execution_ticks == 8
    assert srtf.timeline == [1, 1, None, None, None, 2, 2, 2, 2, 3, 3]
    assert srtf.collector.process_metrics[3].waiting_time == 2
    assert srtf.collector.process_metrics[3].turnaround_time == 4


@pytest.mark.reference
def test_referencia_multiples_desalojos_encadenados_en_srtf() -> None:
    """Cadena de desalojos: P1(0,10) desalojado por P2(2,5) y P2 desalojado por P3(4,1)."""
    # t=0..2: P1 (rem 10 -> 8)
    # t=2: llega P2(5) < 8 -> desaloja P1. t=2..4: P2 (rem 5 -> 3)
    # t=4: llega P3(1) < 3 -> desaloja P2. t=4..5: P3 termina.
    # t=5..8: P2 termina (rem 3 -> 0).
    # t=8..16: P1 termina (rem 8 -> 0).
    carga = [(1, 0, 10), (2, 2, 5), (3, 4, 1)]

    srtf = _simulate_reference(SRTFScheduler(), carga)
    assert srtf.preemptions == 2
    assert srtf.timeline == [1, 1, 2, 2, 3, 2, 2, 2] + [1] * 8

    pm = srtf.collector.process_metrics
    assert pm[1].waiting_time == 6
    assert pm[1].turnaround_time == 16
    assert pm[1].response_time == 0

    assert pm[2].waiting_time == 1
    assert pm[2].turnaround_time == 6
    assert pm[2].response_time == 0

    assert pm[3].waiting_time == 0
    assert pm[3].turnaround_time == 1
    assert pm[3].response_time == 0
