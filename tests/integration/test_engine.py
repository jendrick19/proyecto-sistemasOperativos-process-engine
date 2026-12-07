"""Pruebas de integración del motor (E5-B) con los módulos reales de E1, E2 y E4."""

from __future__ import annotations

import csv
import logging
from collections.abc import Callable
from io import StringIO
from pathlib import Path

import pytest
from rich.console import Console

from os_process_engine.core.pcb import PCB
from os_process_engine.core.states import ProcessState
from os_process_engine.engine import (
    EngineConfigError,
    SimulationEngine,
    SimulationError,
    SimulationResult,
    simulate,
)
from os_process_engine.metrics.charts import export_comparison_png, export_gantt_png
from os_process_engine.metrics.report import (
    export_process_csv,
    export_system_csv,
    render_report,
)
from os_process_engine.metrics.timeline import ExecutionKind
from os_process_engine.scheduling import (
    FCFSScheduler,
    MLFQScheduler,
    PriorityScheduler,
    RoundRobinScheduler,
    Scheduler,
    SJFScheduler,
    SRTFScheduler,
)
from os_process_engine.workloads.generator import (
    GenerationSpec,
    ProcessSpec,
    generate_workload,
    load_builtin_scenario,
)


def _p(
    pid: int, arrival: int, cpu: list[int], io: list[int] | None = None, prio: int = 0
) -> ProcessSpec:
    return ProcessSpec(
        pid=pid,
        arrival_tick=arrival,
        priority=prio,
        cpu_bursts=tuple(cpu),
        io_bursts=tuple(io or ()),
    )


def _run(scheduler: Scheduler, specs: list[ProcessSpec], **kwargs: object) -> SimulationResult:
    return SimulationEngine(scheduler, specs, **kwargs).run()  # type: ignore[arg-type]


def _waits(result: SimulationResult) -> dict[int, int]:
    return {pid: m.waiting_time for pid, m in result.collector.process_metrics.items()}


def _gantt(result: SimulationResult) -> list[tuple[str, int | None, int, int]]:
    return [(i.kind.value, i.pid, i.start_tick, i.end_tick) for i in result.timeline]


# ---------------------------------------------------------------- casos de referencia
@pytest.mark.reference
def test_convoy_fcfs_coincide_con_caso_de_referencia_e4b() -> None:
    result = simulate(FCFSScheduler(), load_builtin_scenario("convoy"))
    assert _waits(result) == {1: 0, 2: 10, 3: 12}
    assert result.collector.average_waiting_time == pytest.approx(22 / 3)
    assert result.collector.average_turnaround_time == pytest.approx(12)
    assert result.elapsed_ticks == 14
    assert result.system.throughput == pytest.approx(3 / 14)


@pytest.mark.reference
def test_convoy_sjf_elimina_el_efecto_convoy() -> None:
    result = simulate(SJFScheduler(), load_builtin_scenario("convoy"))
    assert _waits(result) == {1: 4, 2: 0, 3: 2}
    assert result.collector.average_waiting_time == pytest.approx(2)


@pytest.mark.reference
def test_round_robin_quantum_4_silberschatz() -> None:
    specs = [_p(1, 0, [24]), _p(2, 0, [3]), _p(3, 0, [3])]
    result = _run(RoundRobinScheduler(quantum=4), specs)
    assert _waits(result) == {1: 6, 2: 4, 3: 7}
    assert result.collector.average_waiting_time == pytest.approx(17 / 3)
    assert _gantt(result)[:3] == [("cpu", 1, 0, 4), ("cpu", 2, 4, 7), ("cpu", 3, 7, 10)]
    assert result.preemptions == 1


@pytest.mark.reference
def test_srtf_con_llegadas_escalonadas() -> None:
    specs = [_p(1, 0, [8]), _p(2, 1, [4]), _p(3, 2, [9]), _p(4, 3, [5])]
    result = _run(SRTFScheduler(), specs)
    assert _waits(result) == {1: 9, 2: 0, 3: 15, 4: 2}
    assert result.collector.average_waiting_time == pytest.approx(6.5)


# ---------------------------------------------------------------- cambio de contexto
def test_costo_de_cambio_de_contexto_en_fcfs() -> None:
    result = _run(FCFSScheduler(), [_p(1, 0, [3]), _p(2, 0, [2])], context_switch_ticks=1)
    assert _gantt(result) == [
        ("cpu", 1, 0, 3),
        ("context_switch", None, 3, 4),
        ("cpu", 2, 4, 6),
    ]
    assert result.elapsed_ticks == 6
    assert result.context_switches == 1
    assert result.system.context_switch_ticks == 1
    assert result.system.cpu_execution_ticks == 5
    # El tick del cambio cuenta como espera del entrante (convención E5-B).
    assert _waits(result) == {1: 0, 2: 4}
    assert result.context_switch_real_ns >= 0


def test_round_robin_con_costo_cuenta_cada_cambio_una_vez() -> None:
    specs = [_p(1, 0, [3]), _p(2, 0, [1])]
    result = _run(RoundRobinScheduler(quantum=2), specs, context_switch_ticks=1)
    assert _gantt(result) == [
        ("cpu", 1, 0, 2),
        ("context_switch", None, 2, 3),
        ("cpu", 2, 3, 4),
        ("context_switch", None, 4, 5),
        ("cpu", 1, 5, 6),
    ]
    assert (result.context_switches, result.system.context_switch_ticks) == (2, 2)
    assert _waits(result) == {1: 3, 2: 3}


def test_tras_cambio_de_contexto_ejecuta_un_tick_antes_de_ser_desalojado() -> None:
    # P3 llega justo cuando P2 termina su cambio de contexto: P2 ejecuta 1 tick y luego
    # SRTF lo desaloja. Evita el bucle infinito de cambios de contexto (thrashing).
    specs = [_p(1, 0, [2]), _p(2, 0, [8]), _p(3, 3, [1])]
    result = _run(SRTFScheduler(), specs, context_switch_ticks=1)
    assert _gantt(result) == [
        ("cpu", 1, 0, 2),
        ("context_switch", None, 2, 3),
        ("cpu", 2, 3, 4),
        ("context_switch", None, 4, 5),
        ("cpu", 3, 5, 6),
        ("context_switch", None, 6, 7),
        ("cpu", 2, 7, 14),
    ]
    assert result.preemptions == 1


def test_mismo_pid_no_genera_cambio_de_contexto() -> None:
    result = _run(RoundRobinScheduler(quantum=1), [_p(1, 0, [3])], context_switch_ticks=5)
    assert result.context_switches == 0
    assert result.elapsed_ticks == 3


# ---------------------------------------------------------------- E/S, idle y estado D
def test_proceso_con_es_deja_la_cpu_ociosa() -> None:
    result = _run(FCFSScheduler(), [_p(1, 0, [2, 1], [3])])
    assert _gantt(result) == [("cpu", 1, 0, 2), ("idle", None, 2, 5), ("cpu", 1, 5, 6)]
    metrics = result.collector.process_metrics[1]
    assert (metrics.waiting_time, metrics.turnaround_time) == (0, 6)
    assert result.system.idle_ticks == 3


def test_es_se_solapa_con_otro_proceso_en_cpu() -> None:
    specs = [_p(1, 0, [2, 1], [3]), _p(2, 0, [4])]
    result = _run(FCFSScheduler(), specs)
    assert _gantt(result) == [("cpu", 1, 0, 2), ("cpu", 2, 2, 6), ("cpu", 1, 6, 7)]
    assert _waits(result) == {1: 1, 2: 2}


def test_llegada_tardia_deja_cpu_ociosa_al_inicio() -> None:
    result = _run(FCFSScheduler(), [_p(1, 3, [2])])
    assert _gantt(result) == [("idle", None, 0, 3), ("cpu", 1, 3, 5)]
    assert result.collector.process_metrics[1].response_time == 0


def test_es_ininterrumpible_y_watchdog(caplog: pytest.LogCaptureFixture) -> None:
    engine = SimulationEngine(
        FCFSScheduler(),
        [_p(1, 0, [1, 1], [5])],
        uninterruptible_pids={1},
        d_state_alert_ticks=3,
    )
    engine.step()
    assert engine.process(1).state is ProcessState.UNINTERRUPTIBLE_SLEEP
    assert engine.blocked_pids == (1,)
    with caplog.at_level(logging.WARNING, logger="os_process_engine.engine"):
        result = engine.run()
    assert result.d_state_alerts == (1,)
    assert "UNINTERRUPTIBLE_SLEEP" in caplog.text
    # El watchdog solo alerta: el proceso sale de D cuando termina su E/S.
    assert result.elapsed_ticks == 7


def test_es_normal_pasa_por_waiting() -> None:
    engine = SimulationEngine(FCFSScheduler(), [_p(1, 0, [1, 1], [2])])
    engine.step()
    assert engine.process(1).state is ProcessState.WAITING


# ---------------------------------------------------------------- todos los algoritmos
_ALGORITMOS: dict[str, Callable[[], Scheduler]] = {
    "fcfs": FCFSScheduler,
    "sjf": SJFScheduler,
    "srtf": SRTFScheduler,
    "priority": lambda: PriorityScheduler(preemptive=True, aging_interval=5),
    "rr": lambda: RoundRobinScheduler(quantum=4),
    "mlfq": MLFQScheduler,
}


@pytest.mark.parametrize("nombre", list(_ALGORITMOS))
def test_carga_mixta_con_es_en_todos_los_algoritmos(nombre: str) -> None:
    specs = list(
        generate_workload(GenerationSpec(count=40, kind="mixed", seed=7, arrival_window=20))
    )
    result = _run(_ALGORITMOS[nombre](), specs, context_switch_ticks=1)

    assert len(result.collector.process_metrics) == 40
    assert all(p.state is ProcessState.TERMINATED for p in result.processes)
    # La CPU útil es exactamente la suma de las ráfagas de CPU.
    assert result.system.cpu_execution_ticks == sum(sum(s.cpu_bursts) for s in specs)
    # La traza es continua desde 0 y cubre todo el tiempo simulado, sin doble conteo.
    assert result.timeline[0].start_tick == 0
    assert result.timeline[-1].end_tick == result.elapsed_ticks
    cs_ticks = sum(i.duration for i in result.timeline if i.kind is ExecutionKind.CONTEXT_SWITCH)
    assert cs_ticks == result.system.context_switch_ticks == result.context_switches


def test_la_simulacion_es_determinista() -> None:
    scenario = load_builtin_scenario("starvation")
    a = simulate(PriorityScheduler(aging_interval=5), scenario)
    b = simulate(PriorityScheduler(aging_interval=5), scenario)
    assert a.timeline == b.timeline
    assert a.collector.process_metrics == b.collector.process_metrics


@pytest.mark.stress
def test_escenario_de_estres_mil_procesos() -> None:
    result = simulate(RoundRobinScheduler(quantum=4), load_builtin_scenario("stress"))
    assert len(result.collector.process_metrics) == 1000
    assert result.timeline[-1].end_tick == result.elapsed_ticks


# ---------------------------------------------------------------- robustez
def test_limite_de_ticks_evita_bucle_indefinido() -> None:
    with pytest.raises(SimulationError, match="límite"):
        _run(FCFSScheduler(), [_p(1, 0, [50])], max_ticks=10)


def test_step_y_result_fuera_de_tiempo() -> None:
    engine = SimulationEngine(FCFSScheduler(), [_p(1, 0, [1])])
    with pytest.raises(SimulationError):
        engine.result()
    engine.run()
    with pytest.raises(SimulationError):
        engine.step()


@pytest.mark.parametrize(
    ("kwargs", "specs"),
    [
        ({}, []),
        ({}, [_p(1, 0, [1]), _p(1, 2, [1])]),
        ({"context_switch_ticks": -1}, [_p(1, 0, [1])]),
        ({"context_switch_ticks": True}, [_p(1, 0, [1])]),
        ({"max_ticks": 0}, [_p(1, 0, [1])]),
        ({"uninterruptible_pids": {9}}, [_p(1, 0, [1])]),
        ({"d_state_alert_ticks": 0}, [_p(1, 0, [1])]),
    ],
)
def test_configuracion_invalida(kwargs: dict[str, object], specs: list[ProcessSpec]) -> None:
    with pytest.raises(EngineConfigError):
        SimulationEngine(FCFSScheduler(), specs, **kwargs)  # type: ignore[arg-type]


def test_rechaza_scheduler_y_procesos_invalidos() -> None:
    with pytest.raises(EngineConfigError):
        SimulationEngine("FCFS", [_p(1, 0, [1])])  # type: ignore[arg-type]
    with pytest.raises(EngineConfigError):
        SimulationEngine(FCFSScheduler(), [PCB(pid=1, remaining_burst=1)])  # type: ignore[list-item]
    with pytest.raises(EngineConfigError):
        SimulationEngine.from_scenario(FCFSScheduler(), "convoy")  # type: ignore[arg-type]


def test_rechaza_scheduler_con_cola_ocupada() -> None:
    scheduler = FCFSScheduler()
    scheduler.add(PCB(pid=9, remaining_burst=1))
    with pytest.raises(EngineConfigError, match="vacía"):
        SimulationEngine(scheduler, [_p(1, 0, [1])])


def test_consultas_para_el_dashboard() -> None:
    engine = SimulationEngine(FCFSScheduler(), [_p(1, 0, [2]), _p(2, 0, [1])])
    engine.step()
    assert engine.now == 1
    assert engine.running_pid == 1
    assert engine.ready_pids == (2,)
    assert not engine.finished


def test_escenario_rr_quantum_con_es_y_context_switch() -> None:
    scenario = load_builtin_scenario("rr_quantum")
    expected_cpu = sum(sum(p.cpu_bursts) for p in scenario.build_processes())

    for quantum in scenario.quantum_options:
        result = simulate(RoundRobinScheduler(quantum=quantum), scenario)
        assert len(result.collector.process_metrics) == 3
        assert result.system.cpu_execution_ticks == expected_cpu
        assert result.timeline[0].start_tick == 0
        assert result.timeline[-1].end_tick == result.elapsed_ticks


def test_escenario_starvation_con_aging_resuelve_inanicion() -> None:
    scenario = load_builtin_scenario("starvation")
    con_aging = simulate(
        PriorityScheduler(aging_interval=scenario.aging_interval, aging_step=3), scenario
    )
    sin_aging = simulate(PriorityScheduler(aging_interval=None), scenario)

    assert len(con_aging.collector.process_metrics) == 6
    p1_aging = con_aging.collector.process_metrics[1]
    p1_sin_aging = sin_aging.collector.process_metrics[1]
    assert p1_aging.first_run_tick < p1_sin_aging.first_run_tick


def test_integracion_motor_con_reportes_y_graficas_e4c(tmp_path: Path) -> None:
    rr_result = simulate(RoundRobinScheduler(quantum=4), load_builtin_scenario("rr_quantum"))
    io_cs_result = _run(
        FCFSScheduler(),
        [_p(1, 0, [2, 1], [3]), _p(2, 0, [1])],
        context_switch_ticks=1,
    )
    fcfs_convoy = simulate(FCFSScheduler(), load_builtin_scenario("convoy"))
    sjf_convoy = simulate(SJFScheduler(), load_builtin_scenario("convoy"))

    assert {ExecutionKind.CPU, ExecutionKind.CONTEXT_SWITCH} <= {i.kind for i in rr_result.timeline}
    assert {ExecutionKind.CPU, ExecutionKind.IDLE, ExecutionKind.CONTEXT_SWITCH} <= {
        i.kind for i in io_cs_result.timeline
    }

    salida = StringIO()
    render_report(
        rr_result.collector,
        rr_result.elapsed_ticks,
        Console(file=salida, width=120, color_system=None),
    )
    assert "Métricas por proceso" in salida.getvalue()
    assert "Métricas del sistema" in salida.getvalue()

    process_csv = export_process_csv(rr_result.collector, tmp_path / "processes.csv")
    system_csv = export_system_csv(
        rr_result.collector, rr_result.elapsed_ticks, tmp_path / "system.csv"
    )
    gantt_png = export_gantt_png(io_cs_result.timeline, tmp_path / "gantt.png")
    comparison_png = export_comparison_png(
        {
            "FCFS": (fcfs_convoy.collector, fcfs_convoy.elapsed_ticks),
            "SJF": (sjf_convoy.collector, sjf_convoy.elapsed_ticks),
        },
        tmp_path / "comparison.png",
    )

    with process_csv.open(encoding="utf-8-sig", newline="") as stream:
        assert len(list(csv.DictReader(stream))) == 3
    with system_csv.open(encoding="utf-8-sig", newline="") as stream:
        summary = next(csv.DictReader(stream))
        assert int(summary["elapsed_ticks"]) == rr_result.elapsed_ticks
    assert gantt_png.read_bytes().startswith(b"\x89PNG\r\n\x1a\n")
    assert comparison_png.read_bytes().startswith(b"\x89PNG\r\n\x1a\n")
