
# Casos de referencia — E4-B

## Objetivo

Comprobar la precisión de los algoritmos de planificación mediante
cargas controladas y resultados calculados manualmente.

Componentes involucrados:

- E4-A: MetricsCollector.
- E4-B: ProcessSpec, Scenario y generador de cargas.
- E2-A: FCFS, SJF y SRTF.

Se reutiliza el conductor de pruebas de referencia de E2-A.
Este conductor no sustituye al motor principal de simulación.

## Caso 1: Efecto convoy

Escenario: convoy.toml.

Todos los procesos llegan en el tick 0.
No existen operaciones de E/S ni costo de cambio de contexto.

| PID | Llegada | CPU |
|---|---:|---:|
| P1 | 0 | 10 |
| P2 | 0 | 2 |
| P3 | 0 | 2 |

### FCFS

Orden de ejecución:

P1 [0,10), P2 [10,12), P3 [12,14).

| PID | Espera | Retorno | Respuesta |
|---|---:|---:|---:|
| P1 | 0 | 10 | 0 |
| P2 | 10 | 12 | 10 |
| P3 | 12 | 14 | 12 |

- Espera promedio: 22/3 = 7.3333 ticks.
- Retorno promedio: 36/3 = 12 ticks.
- Respuesta promedio: 22/3 = 7.3333 ticks.
- Utilización útil de CPU: 100%.
- Throughput: 3/14 procesos por tick.

### SJF

Orden de ejecución:

P2 [0,2), P3 [2,4), P1 [4,14).

| PID | Espera | Retorno | Respuesta |
|---|---:|---:|---:|
| P1 | 4 | 14 | 4 |
| P2 | 0 | 2 | 0 |
| P3 | 2 | 4 | 2 |

- Espera promedio: 6/3 = 2 ticks.
- Retorno promedio: 20/3 = 6.6667 ticks.
- Respuesta promedio: 6/3 = 2 ticks.
- Utilización útil de CPU: 100%.
- Throughput: 3/14 procesos por tick.

SJF reduce la espera promedio respecto a FCFS en esta carga.

## Caso 2: SRTF con CPU desocupada

No existe costo de cambio de contexto.

| PID | Llegada | CPU |
|---|---:|---:|
| P1 | 2 | 6 |
| P2 | 4 | 2 |
| P3 | 5 | 1 |

Orden esperado:

- IDLE: [0,2).
- P1: [2,4).
- P2: [4,6).
- P3: [6,7).
- P1: [7,11).

En el tick 4, P2 desaloja a P1.
En el tick 5, P2 y P3 tienen un tick restante.
El empate no produce un nuevo desalojo.

| PID | Espera | Retorno | Respuesta |
|---|---:|---:|---:|
| P1 | 3 | 9 | 0 |
| P2 | 0 | 2 | 0 |
| P3 | 1 | 2 | 1 |

Resultados esperados:

- Tiempo total: 11 ticks.
- CPU útil: 9 ticks.
- CPU desocupada: 2 ticks.
- Desalojos: 1.
- Espera promedio: 4/3 ticks.
- Retorno promedio: 13/3 ticks.
- Respuesta promedio: 1/3 ticks.
- Utilización útil de CPU: 9/11 * 100 = 81.8182%.
- Throughput: 3/11 procesos por tick.
- Overhead: 0%.

## Ejecución de las pruebas

    pytest tests/reference_cases/test_e4_b_cases.py -v

Para ejecutar todos los casos de referencia del proyecto:

    pytest -m reference

## Alcance

Estos casos verifican cargas CPU-bound, sin operaciones de E/S
ni costo de cambio de contexto.

La validación de Round Robin, aging, E/S y cambios de contexto
con costo deberá completarse al integrar los módulos
correspondientes con el motor principal.
