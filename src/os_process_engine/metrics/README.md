
# Métricas, reportes y visualizaciones — E4

## Descripción

Este paquete contiene los componentes encargados de recolectar,
presentar y visualizar las métricas de rendimiento del simulador
OS-ProcessEngine.

## Estructura

| Archivo | Responsabilidad |
|---|---|
| collector.py | Recolección de métricas individuales y globales. |
| report.py | Reportes Rich y exportación CSV. |
| timeline.py | Intervalos de ejecución y línea temporal. |
| charts.py | Diagramas de Gantt y gráficas comparativas. |

## 1. Recolección de métricas

    from os_process_engine.metrics.collector import (
        MetricsCollector,
        ProcessMetrics,
    )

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

    collector.record_cpu_execution(5)

    metrics = collector.system_metrics(5)

El motor debe registrar cada proceso una única vez,
cuando finalice.

Los tiempos se expresan en ticks.

La espera corresponde al tiempo acumulado en READY,
sin incluir los bloqueos por operaciones de E/S.

## 2. Reportes Rich

    from rich.console import Console
    from os_process_engine.metrics.report import (
        render_report,
        build_process_table,
        build_system_table,
    )

    render_report(collector, 5, Console())

Las funciones build_process_table y build_system_table
permiten reutilizar las tablas desde la CLI o el dashboard.

Los reportes individuales contienen los procesos finalizados,
ordenados por PID.

Los reportes globales contienen:

- Procesos finalizados.
- Tiempo total.
- Ticks de CPU útil.
- Ticks de CPU desocupada.
- Ticks de cambios de contexto.
- Utilización útil de CPU.
- Throughput.
- Overhead.
- Espera promedio.
- Retorno promedio.
- Respuesta promedio.

## 3. Exportación CSV

    from os_process_engine.metrics.report import (
        export_process_csv,
        export_system_csv,
    )

    export_process_csv(collector, "processes.csv")
    export_system_csv(collector, 5, "system.csv")

Los archivos utilizan UTF-8 con BOM y separadores de coma.

Las métricas se almacenan como valores numéricos,
sin unidades de texto ni redondeos adicionales.

La utilización y el overhead se expresan como valores
entre 0 y 100.

El directorio de destino debe existir previamente.

Una exportación válida puede sobrescribir un archivo existente.

## 4. Línea temporal

    from os_process_engine.metrics.timeline import (
        timeline_from_ticks,
    )

    timeline = timeline_from_ticks(
        [1, 1, "CS", 2, 2, None]
    )

Convenciones:

- Un entero representa el PID ejecutado.
- None representa un tick de CPU desocupada.
- "CS" representa un tick de cambio de contexto.

Cada registro representa un tick de simulación.

También pueden utilizarse directamente objetos
ExecutionInterval y la función normalize_timeline.

Los intervalos se representan como [inicio, fin).

La línea temporal debe ser continua desde el tick cero,
sin huecos ni superposiciones.

Los intervalos consecutivos del mismo tipo y PID
se agrupan automáticamente.

El módulo representa la actividad de una sola CPU.

## 5. Diagramas de Gantt

    from os_process_engine.metrics.charts import (
        build_gantt_chart,
        export_gantt_png,
    )

    figure = build_gantt_chart(timeline)

    export_gantt_png(timeline, "gantt.png")

    figure.clear()

Los diagramas distinguen:

- Ejecución de procesos mediante colores por PID.
- CPU desocupada mediante color gris.
- Cambios de contexto mediante color naranja.

La paleta de colores se reutiliza para PID numerosos.

Las gráficas muy grandes limitan las etiquetas y leyendas
para evitar saturación visual.

## 6. Comparación de algoritmos

La función de comparación recibe un diccionario que asocia
el nombre de cada algoritmo con su recolector y tiempo total.

    from os_process_engine.metrics.charts import (
        build_comparison_chart,
        export_comparison_png,
    )

    results = {
        "FCFS": (collector_fcfs, elapsed_fcfs),
        "SJF": (collector_sjf, elapsed_sjf),
    }

    export_comparison_png(results, "comparison.png")

Las métricas comparadas son:

- Espera promedio.
- Retorno promedio.
- Respuesta promedio.
- Utilización útil de CPU.
- Throughput.
- Overhead.

Para realizar una comparación válida, los algoritmos deben
ejecutarse sobre cargas equivalentes y condiciones comparables.

El módulo no ejecuta ni selecciona algoritmos.

## 7. Contrato con el motor principal

E5 debe proporcionar:

- El MetricsCollector correspondiente a cada ejecución.
- El tiempo total de simulación.
- La secuencia real de actividad de la CPU.
- Los resultados de los algoritmos que se desean comparar.

El motor debe contabilizar separadamente:

- Ticks de ejecución útil.
- Ticks de cambio de contexto.
- Ticks de CPU desocupada.

La utilización de CPU excluye los cambios de contexto.

Los intervalos gráficos deben ser consistentes con las
métricas globales registradas por el recolector.

Los promedios incluyen únicamente procesos finalizados.
Cuando no hay procesos finalizados, el recolector devuelve
promedios iguales a cero.

## 8. Renderizado y dependencias

Las gráficas utilizan Matplotlib y FigureCanvasAgg,
sin necesidad de una interfaz gráfica.

Los reportes utilizan Rich.

No se requieren nuevas dependencias adicionales a las
declaradas en pyproject.toml.

## 9. Pruebas

Ejecutar todas las pruebas de métricas:

    pytest tests/metrics -v

Ejecutar las pruebas de integración:

    pytest tests/reference_cases/test_e4_c_cases.py -v

Ejecutar todos los casos de referencia:

    pytest -m reference -v

Verificaciones generales:

    ruff check .
    mypy
    pytest

## 10. Alcance

Las pruebas de integración utilizan el conductor de referencia
de E2-A junto con FCFS y SJF.

La integración definitiva con el motor, la CLI, Round Robin,
aging, MLFQ y las operaciones de E/S depende de los
componentes correspondientes de las demás escuadras.

Los módulos de métricas no sustituyen al motor principal,
al dispatcher ni a los planificadores.

## Responsabilidades

- E4-A: recolección y cálculo de métricas.
- E4-B: generación de cargas y escenarios.
- E4-C: reportes, exportación y visualizaciones.
