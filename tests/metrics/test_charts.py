"""Pruebas de las visualizaciones gráficas del simulador."""

from __future__ import annotations

from pathlib import Path

import pytest
from matplotlib.figure import Figure

from os_process_engine.metrics.charts import (
    build_comparison_chart,
    build_gantt_chart,
    export_comparison_png,
    export_gantt_png,
)
from os_process_engine.metrics.collector import (
    MetricsCollector,
    ProcessMetrics,
)
from os_process_engine.metrics.timeline import (
    ExecutionInterval,
    ExecutionKind,
    timeline_from_ticks,
)


def test_construir_gantt() -> None:
    timeline = timeline_from_ticks([1] * 5 + ["CS"] + [2] * 3 + [None])

    figure = build_gantt_chart(timeline)

    assert isinstance(figure, Figure)
    assert len(figure.axes) == 1

    axes = figure.axes[0]

    assert len(axes.patches) == 4
    assert axes.get_xlim() == (0, 10)

    assert axes.get_title() == ("OS-ProcessEngine — Diagrama de Gantt")

    assert axes.get_xlabel() == "Tiempo (ticks)"

    assert [p.get_x() for p in axes.patches] == [0, 5, 6, 9]

    assert [p.get_width() for p in axes.patches] == [5, 1, 3, 1]

    assert [text.get_text() for text in axes.texts] == ["P1", "CS", "P2", "IDLE"]

    figure.clear()


def test_colores_consistentes_y_leyenda() -> None:
    timeline = timeline_from_ticks([1, 1, "CS", 2, 2, "CS", 1, 1, 1])

    figure = build_gantt_chart(timeline)
    axes = figure.axes[0]

    assert len(axes.patches) == 5

    assert axes.patches[0].get_facecolor() == axes.patches[4].get_facecolor()

    assert axes.patches[1].get_facecolor() == axes.patches[3].get_facecolor()

    assert axes.patches[0].get_facecolor() != axes.patches[2].get_facecolor()

    legend = axes.get_legend()

    assert legend is not None

    assert [text.get_text() for text in legend.get_texts()] == ["P1", "CS", "P2"]

    figure.clear()


def test_gantt_vacio() -> None:
    figure = build_gantt_chart([])
    axes = figure.axes[0]

    assert len(axes.patches) == 0
    assert axes.get_xlim() == (0, 1)

    assert axes.texts[0].get_text() == ("Sin intervalos de ejecución")

    assert axes.get_legend() is None

    figure.clear()


def test_gantt_linea_temporal_invalida() -> None:
    interval = ExecutionInterval(
        start_tick=2,
        end_tick=5,
        kind=ExecutionKind.CPU,
        pid=1,
    )

    with pytest.raises(ValueError):
        build_gantt_chart([interval])


def test_gantt_carga_amplia() -> None:
    timeline = timeline_from_ticks(range(1, 31))

    figure = build_gantt_chart(timeline)
    axes = figure.axes[0]

    assert len(axes.patches) == 30
    assert axes.get_xlim() == (0, 30)

    # Evita saturar la gráfica con textos y leyendas.
    assert axes.get_legend() is None
    assert len(axes.texts) == 0

    figure.clear()


@pytest.mark.parametrize("use_string", [False, True])
def test_exportar_gantt_png(
    tmp_path: Path,
    use_string: bool,
) -> None:
    timeline = timeline_from_ticks([1, 1, "CS", 2, 2, None])

    path = tmp_path / "gantt.png"

    destination = str(path) if use_string else path

    result = export_gantt_png(timeline, destination)

    assert result == path
    assert path.is_file()
    assert path.stat().st_size > 0

    assert path.read_bytes().startswith(b"\x89PNG\r\n\x1a\n")


def test_exportar_gantt_extension_invalida(
    tmp_path: Path,
) -> None:
    path = tmp_path / "gantt.txt"

    with pytest.raises(ValueError):
        export_gantt_png(timeline_from_ticks([1]), path)

    assert not path.exists()


def test_exportar_gantt_invalido_no_sobrescribe(
    tmp_path: Path,
) -> None:
    path = tmp_path / "gantt.png"

    path.write_bytes(b"contenido anterior")

    interval = ExecutionInterval(
        start_tick=2,
        end_tick=5,
        kind=ExecutionKind.CPU,
        pid=1,
    )

    with pytest.raises(ValueError):
        export_gantt_png([interval], path)

    assert path.read_bytes() == b"contenido anterior"


@pytest.fixture
def comparison_results() -> dict[str, tuple[MetricsCollector, int]]:
    """Proporciona resultados de referencia de FCFS y SJF."""
    results: dict[str, tuple[MetricsCollector, int]] = {}

    executions = {
        "FCFS": [(1, 0, 10), (2, 10, 12), (3, 12, 14)],
        "SJF": [(2, 0, 2), (3, 2, 4), (1, 4, 14)],
    }

    for algorithm, intervals in executions.items():
        collector = MetricsCollector()

        for pid, start, end in intervals:
            collector.record_process(
                pid,
                ProcessMetrics(
                    arrival_tick=0,
                    first_run_tick=start,
                    finish_tick=end,
                    waiting_ticks=start,
                ),
            )

            collector.record_cpu_execution(end - start)

        results[algorithm] = (collector, 14)

    return results


def test_construir_comparacion(
    comparison_results: dict[str, tuple[MetricsCollector, int]],
) -> None:
    figure = build_comparison_chart(comparison_results)

    assert isinstance(figure, Figure)
    assert len(figure.axes) == 6

    expected = [
        ("Espera promedio", [22 / 3, 2.0]),
        ("Retorno promedio", [12.0, 20 / 3]),
        ("Respuesta promedio", [22 / 3, 2.0]),
        ("Utilización CPU", [100.0, 100.0]),
        ("Throughput", [3 / 14, 3 / 14]),
        ("Overhead", [0.0, 0.0]),
    ]

    for axes, (title, values) in zip(figure.axes, expected, strict=True):
        assert axes.get_title() == title
        assert len(axes.patches) == 2

        assert [patch.get_height() for patch in axes.patches] == pytest.approx(values)

        assert [tick.get_text() for tick in axes.get_xticklabels()] == ["FCFS", "SJF"]

    assert figure.axes[3].get_ylim() == (0, 100)
    assert figure.axes[5].get_ylim() == (0, 100)

    figure.clear()


def test_comparacion_tiempos_distintos() -> None:
    collector = MetricsCollector()

    collector.record_process(
        1,
        ProcessMetrics(
            arrival_tick=0,
            first_run_tick=2,
            finish_tick=10,
            waiting_ticks=2,
        ),
    )

    collector.record_cpu_execution(8)
    collector.record_context_switch(1)

    results = {
        "Simulación A": (collector, 10),
        "Simulación B": (MetricsCollector(), 0),
    }

    figure = build_comparison_chart(results)

    expected = [
        [2.0, 0.0],
        [10.0, 0.0],
        [2.0, 0.0],
        [80.0, 0.0],
        [0.1, 0.0],
        [10.0, 0.0],
    ]

    for axes, values in zip(figure.axes, expected, strict=True):
        assert [patch.get_height() for patch in axes.patches] == pytest.approx(values)

    figure.clear()


def test_comparacion_sin_resultados() -> None:
    with pytest.raises(ValueError):
        build_comparison_chart({})


def test_comparacion_nombre_invalido() -> None:
    results = {
        "   ": (MetricsCollector(), 0),
    }

    with pytest.raises(ValueError):
        build_comparison_chart(results)


def test_comparacion_tiempo_invalido(
    comparison_results: dict[str, tuple[MetricsCollector, int]],
) -> None:
    collector, _ = comparison_results["FCFS"]

    with pytest.raises(ValueError):
        build_comparison_chart({"FCFS": (collector, 1)})


@pytest.mark.parametrize("use_string", [False, True])
def test_exportar_comparacion_png(
    comparison_results: dict[str, tuple[MetricsCollector, int]],
    tmp_path: Path,
    use_string: bool,
) -> None:
    path = tmp_path / "comparison.png"

    destination = str(path) if use_string else path

    result = export_comparison_png(
        comparison_results,
        destination,
    )

    assert result == path
    assert path.is_file()
    assert path.stat().st_size > 0

    assert path.read_bytes().startswith(b"\x89PNG\r\n\x1a\n")


def test_comparacion_extension_invalida(
    comparison_results: dict[str, tuple[MetricsCollector, int]],
    tmp_path: Path,
) -> None:
    path = tmp_path / "comparison.txt"

    with pytest.raises(ValueError):
        export_comparison_png(
            comparison_results,
            path,
        )

    assert not path.exists()


def test_comparacion_invalida_no_sobrescribe(
    tmp_path: Path,
) -> None:
    path = tmp_path / "comparison.png"

    path.write_bytes(b"contenido anterior")

    with pytest.raises(ValueError):
        export_comparison_png({}, path)

    assert path.read_bytes() == b"contenido anterior"


def test_gantt_leyenda_dentro_de_imagen() -> None:
    timeline = timeline_from_ticks(range(1, 13))

    figure = build_gantt_chart(timeline)
    figure.canvas.draw()

    axes = figure.axes[0]
    legend = axes.get_legend()

    assert legend is not None

    bounds = legend.get_window_extent()

    assert bounds.x0 >= 0
    assert bounds.y0 >= 0
    assert bounds.x1 <= figure.bbox.width
    assert bounds.y1 <= figure.bbox.height

    cpu_label = axes.get_yticklabels()[0]
    label_bounds = cpu_label.get_window_extent()

    assert label_bounds.x0 >= 0

    figure.clear()
