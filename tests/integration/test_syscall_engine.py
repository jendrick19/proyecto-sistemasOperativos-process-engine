"""Pruebas de integración de syscalls con el motor de simulación."""

import pytest

from os_process_engine.core.cpu_mode import CPUMode
from os_process_engine.core.states import ProcessState
from os_process_engine.engine import SimulationEngine
from os_process_engine.scheduling import FCFSScheduler
from os_process_engine.workloads.generator import (
    ProcessSpec,
    load_builtin_scenario,
)


@pytest.mark.parametrize("uninterruptible", [False, True])
def test_engine_syscall_read_and_exit(
    uninterruptible: bool,
) -> None:
    """Comprueba READ, EXIT y sus transiciones de privilegio."""
    specs = (
        ProcessSpec(
            pid=1,
            arrival_tick=0,
            cpu_bursts=(2, 1),
            io_bursts=(3,),
        ),
    )

    engine = SimulationEngine(
        FCFSScheduler(),
        specs,
        uninterruptible_pids=(1,) if uninterruptible else (),
        d_state_alert_ticks=2,
    )

    assert engine.cpu_mode is CPUMode.USER
    assert engine.mode_switches == 0

    engine.step()
    engine.step()

    expected_state = ProcessState.UNINTERRUPTIBLE_SLEEP if uninterruptible else ProcessState.WAITING

    assert engine.process(1).state is expected_state
    assert engine.process(1).pending_io_ticks == 3
    assert engine.mode_switches == 2
    assert engine.cpu_mode is CPUMode.USER

    result = engine.run()

    assert result.elapsed_ticks == 6
    assert result.system.cpu_execution_ticks == 3
    assert result.system.idle_ticks == 3
    assert result.system.completed_processes == 1

    assert engine.process(1).state is ProcessState.TERMINATED
    assert engine.process(1).registers["exit_code"] == 0
    assert engine.cpu_mode is CPUMode.USER
    assert engine.mode_switches == 4

    transitions = [
        (event.from_mode, event.to_mode, event.reason, event.pid, event.tick)
        for event in result.mode_transitions
    ]

    assert transitions == [
        (CPUMode.USER, CPUMode.KERNEL, "syscall:read", 1, 2),
        (CPUMode.KERNEL, CPUMode.USER, "return:read", 1, 2),
        (CPUMode.USER, CPUMode.KERNEL, "syscall:exit", 1, 6),
        (CPUMode.KERNEL, CPUMode.USER, "return:exit", 1, 6),
    ]

    assert result.d_state_alerts == ((1,) if uninterruptible else ())


def test_engine_syscalls_preserve_convoy_metrics() -> None:
    """La integración no altera los resultados de referencia."""
    scenario = load_builtin_scenario("convoy")

    engine = SimulationEngine.from_scenario(
        FCFSScheduler(),
        scenario,
    )

    result = engine.run()

    assert result.elapsed_ticks == 14
    assert result.system.cpu_execution_ticks == 14
    assert result.system.completed_processes == 3

    assert result.collector.average_waiting_time == pytest.approx(22 / 3)

    assert engine.mode_switches == 6

    assert [(event.reason, event.pid, event.tick) for event in result.mode_transitions] == [
        ("syscall:exit", 1, 10),
        ("return:exit", 1, 10),
        ("syscall:exit", 2, 12),
        ("return:exit", 2, 12),
        ("syscall:exit", 3, 14),
        ("return:exit", 3, 14),
    ]
