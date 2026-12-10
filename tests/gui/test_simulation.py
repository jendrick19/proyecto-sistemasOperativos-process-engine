"""Pruebas de configuración del motor desde la interfaz gráfica."""

import pytest

from os_process_engine.gui.simulation import (
    ALGORITHMS,
    SimulationOptions,
    create_engine,
)


@pytest.mark.parametrize("algorithm", ALGORITHMS)
def test_gui_supports_all_algorithms(algorithm: str) -> None:
    """Verifica los seis algoritmos disponibles."""
    engine = create_engine(algorithm, "convoy")
    result = engine.run()

    assert engine.finished
    assert result.elapsed_ticks == 14


def test_gui_round_robin_quantum() -> None:
    """Comprueba el resultado de referencia de RR."""
    engine = create_engine(
        "Round Robin",
        "rr_quantum",
        quantum=4,
    )

    result = engine.run()

    assert result.elapsed_ticks == 31
    assert result.context_switches == 7
    assert len(result.mode_transitions) == 12


def test_gui_rejects_invalid_algorithm() -> None:
    """Rechaza algoritmos inexistentes."""
    with pytest.raises(ValueError, match="Algoritmo desconocido"):
        create_engine("invalid", "convoy")


def test_gui_context_switch_cost() -> None:
    """Comprueba la configuración del costo de contexto."""
    engine = create_engine(
        "FCFS",
        "convoy",
        options=SimulationOptions(context_switch_ticks=2),
    )

    result = engine.run()

    assert result.elapsed_ticks == 18
    assert result.system.cpu_execution_ticks == 14
    assert result.system.context_switch_ticks == 4


def test_gui_medium_term_scheduler() -> None:
    """Comprueba la planificación a mediano plazo."""
    engine = create_engine(
        "FCFS",
        "convoy",
        options=SimulationOptions(max_ready=1),
    )

    engine.step()

    assert engine.suspended_pids == (3,)

    result = engine.run()

    assert dict(result.suspended_ready_ticks)[3] == 10
    assert engine.process(3).waiting_ticks == 2


def test_gui_uninterruptible_io() -> None:
    """Comprueba el estado D y las alertas del watchdog."""
    engine = create_engine(
        "Round Robin",
        "rr_quantum",
        quantum=4,
        options=SimulationOptions(
            uninterruptible_pid=2,
            d_state_alert_ticks=3,
        ),
    )

    assert engine.d_state_alerts == ()

    result = engine.run()

    assert result.d_state_alerts == (2,)
    assert engine.d_state_alerts == (2,)
    assert result.elapsed_ticks == 31


def test_gui_priority_advanced_options() -> None:
    """Comprueba Priority con aging y desalojo."""
    engine = create_engine(
        "Priority",
        "starvation",
        options=SimulationOptions(
            aging_interval=1,
            preemptive=True,
        ),
    )

    result = engine.run()

    assert engine.finished
    assert result.system.completed_processes == 6
    assert engine.process(1).waiting_ticks == 12
