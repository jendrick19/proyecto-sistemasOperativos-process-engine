"""Pruebas de las consultas de rendimiento en tiempo real."""

from os_process_engine.engine import SimulationEngine
from os_process_engine.metrics.timeline import ExecutionKind
from os_process_engine.scheduling import FCFSScheduler
from os_process_engine.workloads.generator import ProcessSpec


def test_live_snapshot_partial_context_switch() -> None:
    """Solo contabiliza los ticks de contexto transcurridos."""
    specs = (
        ProcessSpec(
            pid=1,
            arrival_tick=0,
            cpu_bursts=(2,),
        ),
        ProcessSpec(
            pid=2,
            arrival_tick=0,
            cpu_bursts=(1,),
        ),
    )

    engine = SimulationEngine(
        FCFSScheduler(),
        specs,
        context_switch_ticks=2,
    )

    timeline, metrics = engine.live_snapshot()

    assert timeline == ()
    assert metrics.elapsed_ticks == 0
    assert metrics.cpu_utilization == 0.0

    engine.step()
    engine.step()
    engine.step()

    timeline, metrics = engine.live_snapshot()

    assert metrics.elapsed_ticks == 3
    assert metrics.cpu_execution_ticks == 2
    assert metrics.context_switch_ticks == 1
    assert metrics.completed_processes == 1
    assert metrics.idle_ticks == 0

    assert timeline[-1].kind is ExecutionKind.CONTEXT_SWITCH
    assert timeline[-1].duration == 1

    result = engine.run()

    timeline, metrics = engine.live_snapshot()

    assert result.elapsed_ticks == 5
    assert timeline == result.timeline
    assert metrics == result.system


def test_live_snapshot_tracks_idle_ticks() -> None:
    """Comprueba el tiempo ocioso antes de la llegada de un proceso."""
    specs = (
        ProcessSpec(
            pid=1,
            arrival_tick=2,
            cpu_bursts=(1,),
        ),
    )

    engine = SimulationEngine(
        FCFSScheduler(),
        specs,
    )

    engine.step()

    timeline, metrics = engine.live_snapshot()

    assert metrics.elapsed_ticks == 1
    assert metrics.idle_ticks == 1
    assert metrics.cpu_execution_ticks == 0
    assert metrics.completed_processes == 0

    assert timeline[0].kind is ExecutionKind.IDLE

    result = engine.run()

    timeline, metrics = engine.live_snapshot()

    assert metrics.elapsed_ticks == 3
    assert metrics.idle_ticks == 2
    assert metrics.cpu_execution_ticks == 1
    assert metrics.completed_processes == 1

    assert timeline == result.timeline
    assert metrics == result.system
