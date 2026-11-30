from __future__ import annotations

import pytest

from os_process_engine.metrics.collector import (
    MetricsCollector,
    ProcessMetrics,
    SystemMetrics,
)


def test_metricas_de_proceso_cpu_bound() -> None:
    metrics = ProcessMetrics(arrival_tick=2, first_run_tick=5, finish_tick=10, waiting_ticks=3)

    assert metrics.turnaround_time == 8
    assert metrics.response_time == 3
    assert metrics.waiting_time == 3


def test_espera_no_incluye_bloqueos_por_io() -> None:
    metrics = ProcessMetrics(arrival_tick=0, first_run_tick=3, finish_tick=12, waiting_ticks=4)

    assert metrics.turnaround_time == 12
    assert metrics.response_time == 3
    assert metrics.waiting_time == 4


def test_proceso_sin_espera() -> None:
    metrics = ProcessMetrics(arrival_tick=0, first_run_tick=0, finish_tick=5, waiting_ticks=0)

    assert metrics.turnaround_time == 5
    assert metrics.response_time == 0
    assert metrics.waiting_time == 0


@pytest.mark.parametrize(
    ("arrival", "first_run", "finish", "waiting"),
    [(5, 2, 10, 0), (0, 8, 5, 0), (0, 1, 5, 6), (0, 1, 5, -1)],
)
def test_rechaza_tiempos_invalidos(arrival: int, first_run: int, finish: int, waiting: int) -> None:
    with pytest.raises(ValueError):
        ProcessMetrics(
            arrival_tick=arrival,
            first_run_tick=first_run,
            finish_tick=finish,
            waiting_ticks=waiting,
        )


def test_rechaza_tiempo_booleano() -> None:
    with pytest.raises(TypeError):
        ProcessMetrics(arrival_tick=True, first_run_tick=1, finish_tick=5, waiting_ticks=0)


def test_metricas_globales() -> None:
    metrics = SystemMetrics(
        elapsed_ticks=20,
        cpu_execution_ticks=16,
        context_switch_ticks=2,
        completed_processes=4,
    )

    assert metrics.cpu_utilization == pytest.approx(80.0)
    assert metrics.throughput == pytest.approx(0.2)
    assert metrics.context_switch_overhead == pytest.approx(10.0)
    assert metrics.idle_ticks == 2


def test_cpu_completamente_ocupada() -> None:
    metrics = SystemMetrics(
        elapsed_ticks=10,
        cpu_execution_ticks=10,
        context_switch_ticks=0,
        completed_processes=2,
    )

    assert metrics.cpu_utilization == 100.0
    assert metrics.context_switch_overhead == 0.0
    assert metrics.idle_ticks == 0


def test_cpu_completamente_desocupada() -> None:
    metrics = SystemMetrics(
        elapsed_ticks=10,
        cpu_execution_ticks=0,
        context_switch_ticks=0,
        completed_processes=0,
    )

    assert metrics.cpu_utilization == 0.0
    assert metrics.throughput == 0.0
    assert metrics.idle_ticks == 10


def test_simulacion_sin_tiempo_transcurrido() -> None:
    metrics = SystemMetrics(
        elapsed_ticks=0,
        cpu_execution_ticks=0,
        context_switch_ticks=0,
        completed_processes=0,
    )

    assert metrics.cpu_utilization == 0.0
    assert metrics.throughput == 0.0
    assert metrics.context_switch_overhead == 0.0
    assert metrics.idle_ticks == 0


@pytest.mark.parametrize(
    ("elapsed", "execution", "overhead", "completed"),
    [
        (-1, 0, 0, 0),
        (10, -1, 0, 0),
        (10, 5, -1, 0),
        (10, 5, 1, -1),
        (10, 8, 5, 2),
    ],
)
def test_rechaza_metricas_globales_invalidas(
    elapsed: int, execution: int, overhead: int, completed: int
) -> None:
    with pytest.raises(ValueError):
        SystemMetrics(
            elapsed_ticks=elapsed,
            cpu_execution_ticks=execution,
            context_switch_ticks=overhead,
            completed_processes=completed,
        )


def test_rechaza_valor_global_booleano() -> None:
    with pytest.raises(TypeError):
        SystemMetrics(
            elapsed_ticks=True,
            cpu_execution_ticks=0,
            context_switch_ticks=0,
            completed_processes=0,
        )


def test_recolector_promedios() -> None:
    collector = MetricsCollector()

    collector.record_process(
        1,
        ProcessMetrics(
            arrival_tick=0,
            first_run_tick=0,
            finish_tick=5,
            waiting_ticks=0,
        ),
    )

    collector.record_process(
        2,
        ProcessMetrics(
            arrival_tick=0,
            first_run_tick=5,
            finish_tick=8,
            waiting_ticks=5,
        ),
    )

    collector.record_process(
        3,
        ProcessMetrics(
            arrival_tick=0,
            first_run_tick=8,
            finish_tick=10,
            waiting_ticks=8,
        ),
    )

    collector.record_cpu_execution(5)
    collector.record_cpu_execution(3)
    collector.record_cpu_execution(2)

    assert collector.average_waiting_time == pytest.approx(13 / 3)
    assert collector.average_turnaround_time == pytest.approx(23 / 3)
    assert collector.average_response_time == pytest.approx(13 / 3)

    system = collector.system_metrics(10)

    assert system.completed_processes == 3
    assert system.cpu_utilization == 100.0
    assert system.throughput == pytest.approx(0.3)
    assert system.idle_ticks == 0


def test_recolector_vacio() -> None:
    collector = MetricsCollector()

    assert collector.process_metrics == {}
    assert collector.average_waiting_time == 0.0
    assert collector.average_turnaround_time == 0.0
    assert collector.average_response_time == 0.0
    assert collector.system_metrics(0).completed_processes == 0


def test_acumulacion_de_tiempos() -> None:
    collector = MetricsCollector()

    collector.record_cpu_execution(10)
    collector.record_cpu_execution(6)
    collector.record_context_switch(1)
    collector.record_context_switch(1)

    system = collector.system_metrics(20)

    assert system.cpu_execution_ticks == 16
    assert system.context_switch_ticks == 2
    assert system.cpu_utilization == 80.0
    assert system.context_switch_overhead == 10.0
    assert system.idle_ticks == 2


def test_rechaza_proceso_duplicado() -> None:
    collector = MetricsCollector()

    metrics = ProcessMetrics(
        arrival_tick=0,
        first_run_tick=0,
        finish_tick=5,
        waiting_ticks=0,
    )

    collector.record_process(1, metrics)

    with pytest.raises(ValueError):
        collector.record_process(1, metrics)


def test_proteccion_de_registros() -> None:
    collector = MetricsCollector()

    metrics = ProcessMetrics(
        arrival_tick=0,
        first_run_tick=0,
        finish_tick=5,
        waiting_ticks=0,
    )

    collector.record_process(1, metrics)

    records = collector.process_metrics
    records.clear()

    assert collector.process_metrics == {1: metrics}


@pytest.mark.parametrize(
    ("pid", "expected_error"),
    [(-1, ValueError), (True, TypeError)],
)
def test_rechaza_pid_invalido(pid: int, expected_error: type[Exception]) -> None:
    collector = MetricsCollector()

    metrics = ProcessMetrics(
        arrival_tick=0,
        first_run_tick=0,
        finish_tick=5,
        waiting_ticks=0,
    )

    with pytest.raises(expected_error):
        collector.record_process(pid, metrics)


def test_rechaza_ticks_negativos() -> None:
    collector = MetricsCollector()

    with pytest.raises(ValueError):
        collector.record_cpu_execution(-1)

    with pytest.raises(ValueError):
        collector.record_context_switch(-1)


def test_rechaza_ticks_booleanos() -> None:
    collector = MetricsCollector()

    with pytest.raises(TypeError):
        collector.record_cpu_execution(True)

    with pytest.raises(TypeError):
        collector.record_context_switch(True)


def test_rechaza_consulta_temporal_invalida() -> None:
    collector = MetricsCollector()

    collector.record_process(
        1,
        ProcessMetrics(
            arrival_tick=0,
            first_run_tick=0,
            finish_tick=10,
            waiting_ticks=0,
        ),
    )

    with pytest.raises(ValueError):
        collector.system_metrics(5)
