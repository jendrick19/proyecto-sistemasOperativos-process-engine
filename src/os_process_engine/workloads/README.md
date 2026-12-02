
# Generador de cargas y escenarios — E4-B

## Descripción

Este módulo proporciona especificaciones de procesos,
generación reproducible de cargas y escenarios TOML
para el motor de simulación OS-ProcessEngine.

No administra estados, no ejecuta procesos y no implementa
algoritmos de planificación.

## Componentes

| Componente | Responsabilidad |
|---|---|
| ProcessSpec | Especificación inicial de un proceso. |
| GenerationSpec | Configuración de generación automática. |
| Scenario | Configuración de un escenario. |
| WorkloadError | Error personalizado del módulo. |
| generate_workload | Generación automática de procesos. |
| load_scenario | Carga de archivos TOML personalizados. |
| load_builtin_scenario | Carga de escenarios preconfigurados. |
| BUILTIN_SCENARIOS | Nombres de escenarios disponibles. |

## Generar una carga

    from os_process_engine.workloads.generator import (
        GenerationSpec,
        generate_workload,
    )

    config = GenerationSpec(
        count=100,
        kind="mixed",
        seed=42,
        arrival_window=10,
    )

    processes = generate_workload(config)

Tipos disponibles:

- cpu_bound: una ráfaga CPU de 12 a 30 ticks.
- io_bound: entre 2 y 4 ráfagas CPU de 1 a 3 ticks,
  separadas por ráfagas E/S de 4 a 10 ticks.
- mixed: combinación alternada de ambos tipos.

La generación utiliza un generador aleatorio independiente.
Una misma configuración y semilla reproducen la carga
en el mismo entorno de ejecución.

El máximo permitido es de 100000 procesos.

## Cargar un escenario preconfigurado

    from os_process_engine.workloads.generator import (
        load_builtin_scenario,
    )

    scenario = load_builtin_scenario("convoy")
    processes = scenario.build_processes()

## Escenarios disponibles

| Nombre | Propósito |
|---|---|
| convoy | Comparar FCFS y SJF. |
| rr_quantum | Comparar quantum de Round Robin. |
| starvation | Evaluar espera prolongada y aging. |
| stress | Generar 1000 procesos mixtos. |

## Cargar un escenario personalizado

    from os_process_engine.workloads.generator import (
        load_scenario,
    )

    scenario = load_scenario("ruta/escenario.toml")
    processes = scenario.build_processes()

Los escenarios deben contener procesos explícitos
o una configuración generation, pero no ambas fuentes.

## Contrato de integración

Cada ProcessSpec proporciona:

- pid: identificador positivo y único dentro de la carga.
- arrival_tick: tick de llegada.
- priority: prioridad numérica no negativa.
- cpu_bursts: secuencia de ráfagas CPU.
- io_bursts: secuencia de ráfagas E/S.

Debe existir una ráfaga E/S entre cada par de ráfagas CPU.

Los procesos se devuelven ordenados por llegada y PID.

El objeto ProcessSpec es inmutable y representa únicamente
la configuración inicial de un proceso.

E1 y E5 deberán convertir estas especificaciones a instancias
del PCB, utilizando el contrato definitivo del núcleo.

Los parámetros context_switch_ticks, quantum_options
y aging_interval son configuraciones para el motor
y los planificadores correspondientes.

En starvation se presupone que un valor numérico menor
representa una prioridad mayor. Esta convención deberá
confirmarse con E2-B.

## Validaciones

- PID positivos y sin duplicados.
- Tiempos y prioridades válidos.
- Ráfagas CPU y E/S positivas.
- Alternancia correcta entre ráfagas.
- Rechazo de campos desconocidos.
- Manejo de archivos TOML inválidos o ausentes.

Los modelos utilizan ValidationError de Pydantic.
Las funciones de carga informan sus errores mediante WorkloadError.

## Pruebas

    pytest tests/workloads/test_generator.py -v

    pytest tests/reference_cases/test_e4_b_cases.py -v

    pytest -m reference

## Dependencias

Python 3.12 o superior y Pydantic.

No se requieren dependencias adicionales a las declaradas
en pyproject.toml.

## Responsabilidad

Escuadra E4, puesto B: generación de cargas,
escenarios y casos de referencia.
