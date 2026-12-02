"""Pruebas de los reportes de métricas del simulador."""

from __future__ import annotations

import csv
from io import StringIO
from pathlib import Path

import pytest
from rich.console import Console

from os_process_engine.metrics.collector import (
    MetricsCollector,
    ProcessMetrics,
)
from os_process_engine.metrics.report import (
    build_process_table,
    build_system_table,
    export_process_csv,
    export_system_csv,
    render_report,
)


@pytest.fixture
def collector() -> MetricsCollector:
    """Proporciona métricas de una simulación controlada."""
    result = MetricsCollector()

    result.record_process(
        2,
        ProcessMetrics(
            arrival_tick=0,
            first_run_tick=6,
            finish_tick=9,
            waiting_ticks=6,
        ),
    )

    result.record_process(
        1,
        ProcessMetrics(
            arrival_tick=0,
            first_run_tick=0,
            finish_tick=5,
            waiting_ticks=0,
        ),
    )

    result.record_cpu_execution(8)
    result.record_context_switch(1)

    return result


def test_tabla_procesos(collector: MetricsCollector) -> None:
    table = build_process_table(collector)

    assert table.title == "Métricas por proceso"
    assert table.row_count == 2
    assert len(table.columns) == 7

    assert list(table.columns[0].cells) == ["1", "2"]
    assert list(table.columns[1].cells) == ["0", "0"]
    assert list(table.columns[2].cells) == ["0", "6"]
    assert list(table.columns[3].cells) == ["5", "9"]
    assert list(table.columns[4].cells) == ["0", "6"]
    assert list(table.columns[5].cells) == ["5", "9"]
    assert list(table.columns[6].cells) == ["0", "6"]


def test_tabla_procesos_vacia() -> None:
    table = build_process_table(MetricsCollector())

    assert table.row_count == 0
    assert len(table.columns) == 7


def test_tabla_sistema(collector: MetricsCollector) -> None:
    table = build_system_table(collector, 10)

    assert table.title == "Métricas del sistema"
    assert table.row_count == 11

    values = dict(
        zip(
            table.columns[0].cells,
            table.columns[1].cells,
            strict=True,
        )
    )

    assert values == {
        "Procesos finalizados": "2",
        "Tiempo total": "10 ticks",
        "CPU útil": "8 ticks",
        "CPU desocupada": "1 ticks",
        "Cambios de contexto": "1 ticks",
        "Utilización CPU": "80.00 %",
        "Throughput": "0.2000 procesos/tick",
        "Overhead": "10.00 %",
        "Espera promedio": "3.00 ticks",
        "Retorno promedio": "7.00 ticks",
        "Respuesta promedio": "3.00 ticks",
    }


def test_tabla_sistema_vacia() -> None:
    table = build_system_table(MetricsCollector(), 0)

    values = dict(
        zip(
            table.columns[0].cells,
            table.columns[1].cells,
            strict=True,
        )
    )

    assert values["Procesos finalizados"] == "0"
    assert values["Tiempo total"] == "0 ticks"
    assert values["Utilización CPU"] == "0.00 %"
    assert values["Throughput"] == "0.0000 procesos/tick"
    assert values["Overhead"] == "0.00 %"
    assert values["Espera promedio"] == "0.00 ticks"
    assert values["Retorno promedio"] == "0.00 ticks"
    assert values["Respuesta promedio"] == "0.00 ticks"
    assert values["Cambios de contexto"] == "0 ticks"


def test_rechaza_tiempo_total_invalido(
    collector: MetricsCollector,
) -> None:
    with pytest.raises(ValueError):
        build_system_table(collector, 5)


def test_render_report(collector: MetricsCollector) -> None:
    output = StringIO()

    console = Console(
        file=output,
        width=120,
        color_system=None,
    )

    render_report(collector, 10, console)

    content = output.getvalue()

    assert "Métricas por proceso" in content
    assert "Métricas del sistema" in content
    assert "80.00 %" in content
    assert "0.2000 procesos/tick" in content
    assert "10.00 %" in content
    assert "7.00 ticks" in content


def test_reporte_invalido_no_genera_salida(
    collector: MetricsCollector,
) -> None:
    output = StringIO()
    console = Console(file=output)

    with pytest.raises(ValueError):
        render_report(collector, 5, console)

    assert output.getvalue() == ""


def test_exportar_procesos_csv(
    collector: MetricsCollector,
    tmp_path: Path,
) -> None:
    path = tmp_path / "process_metrics.csv"

    result = export_process_csv(collector, path)

    assert result == path
    assert path.is_file()

    with path.open(encoding="utf-8-sig", newline="") as stream:
        reader = csv.DictReader(stream)
        rows = list(reader)

    assert rows == [
        {
            "pid": "1",
            "arrival_tick": "0",
            "first_run_tick": "0",
            "finish_tick": "5",
            "waiting_time": "0",
            "turnaround_time": "5",
            "response_time": "0",
        },
        {
            "pid": "2",
            "arrival_tick": "0",
            "first_run_tick": "6",
            "finish_tick": "9",
            "waiting_time": "6",
            "turnaround_time": "9",
            "response_time": "6",
        },
    ]


def test_exportar_procesos_vacios_csv(
    tmp_path: Path,
) -> None:
    path = tmp_path / "empty_processes.csv"

    export_process_csv(MetricsCollector(), path)

    with path.open(encoding="utf-8-sig", newline="") as stream:
        reader = csv.DictReader(stream)

        assert reader.fieldnames == [
            "pid",
            "arrival_tick",
            "first_run_tick",
            "finish_tick",
            "waiting_time",
            "turnaround_time",
            "response_time",
        ]

        assert list(reader) == []


def test_exportar_sistema_csv(
    collector: MetricsCollector,
    tmp_path: Path,
) -> None:
    path = tmp_path / "system_metrics.csv"

    result = export_system_csv(collector, 10, path)

    assert result == path
    assert path.is_file()

    with path.open(encoding="utf-8-sig", newline="") as stream:
        rows = list(csv.DictReader(stream))

    assert len(rows) == 1

    assert rows[0] == {
        "completed_processes": "2",
        "elapsed_ticks": "10",
        "cpu_execution_ticks": "8",
        "idle_ticks": "1",
        "context_switch_ticks": "1",
        "cpu_utilization": "80.0",
        "throughput": "0.2",
        "context_switch_overhead": "10.0",
        "average_waiting_time": "3.0",
        "average_turnaround_time": "7.0",
        "average_response_time": "3.0",
    }


def test_exportar_sistema_vacio_csv(
    tmp_path: Path,
) -> None:
    path = tmp_path / "empty_system.csv"

    export_system_csv(MetricsCollector(), 0, path)

    with path.open(encoding="utf-8-sig", newline="") as stream:
        rows = list(csv.DictReader(stream))

    assert len(rows) == 1
    assert len(rows[0]) == 11
    assert all(float(value) == 0.0 for value in rows[0].values())


def test_exportar_csv_ruta_string(
    collector: MetricsCollector,
    tmp_path: Path,
) -> None:
    path = tmp_path / "processes.csv"

    result = export_process_csv(collector, str(path))

    assert result == path
    assert path.is_file()


def test_exportacion_invalida_no_sobrescribe(
    collector: MetricsCollector,
    tmp_path: Path,
) -> None:
    path = tmp_path / "system_metrics.csv"

    path.write_text("contenido anterior", encoding="utf-8")

    with pytest.raises(ValueError):
        export_system_csv(collector, 5, path)

    assert path.read_text(encoding="utf-8") == "contenido anterior"
