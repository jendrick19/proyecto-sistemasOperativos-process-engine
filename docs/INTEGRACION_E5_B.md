
# Guía de Integración — Puesto E5-B (Motor de Simulación)

- **Escuadra:** E5 Integración (`engine.py`, `tests/integration/`, `docs/`)
- **Rama original de desarrollo:** `feat/e5b-motor-e2c-dispatcher`
- **Módulo principal:** `src/os_process_engine/engine.py`
- **Dependencia principal de despacho:** `src/os_process_engine/scheduling/dispatcher.py` (E2-C)

## 1. API pública para E5-C (`cli/` y `dashboard.py`)

### Puntos de entrada

- `simulate(scheduler: Scheduler, scenario: Scenario, **kwargs) -> SimulationResult`: ejecuta un escenario completo y devuelve el resultado final.
- `SimulationEngine(scheduler, processes, *, context_switch_ticks=0, uninterruptible_pids=(), d_state_alert_ticks=None, max_ticks=DEFAULT_MAX_TICKS, max_ready=None)`: inicializa el motor.
- `SimulationEngine.from_scenario(scheduler, scenario, **kwargs)`: construye el motor a partir de un escenario.

### Ejecución paso a paso

- `engine.step() -> None`: avanza exactamente un tick `[now, now + 1)`.
- `engine.run() -> SimulationResult`: ejecuta hasta que todos los procesos finalizan o lanza `SimulationError` si se alcanza el límite de ticks sin terminar.
- `engine.result() -> SimulationResult`: construye el resultado una vez finalizada la simulación.

### Propiedades de lectura

- `engine.now -> int`: tick actual.
- `engine.finished -> bool`: indica si todos los procesos terminaron.
- `engine.running_pid -> int | None`: PID en ejecución.
- `engine.incoming_pid -> int | None`: PID entrante durante un cambio de contexto.
- `engine.ready_pids -> tuple[int, ...]`: procesos en la cola READY, en el orden del planificador.
- `engine.blocked_pids -> tuple[int, ...]`: procesos bloqueados por E/S.
- `engine.suspended_pids -> tuple[int, ...]`: procesos suspendidos.
- `engine.cpu_mode -> CPUMode`: modo actual de CPU.
- `engine.mode_switches -> int`: cantidad de cambios de modo.
- `engine.last_mode_transition -> ModeTransitionRecord | None`: última transición de modo registrada.

### Métodos de consulta

- `engine.process(pid: int) -> PCB`: devuelve el PCB correspondiente.
- `engine.waiting_ticks_for(pid: int) -> int`: devuelve la espera acumulada hasta el tick actual, incluyendo el costo de despacho del proceso entrante.

### Resultado (`SimulationResult`)

Compatible con los componentes de E4-C (`metrics/report.py` y `metrics/charts.py`).

- `scheduler_name: str`: nombre del planificador.
- `collector: MetricsCollector`: métricas recopiladas.
- `system: SystemMetrics`: métricas globales del sistema.
- `elapsed_ticks: int`: duración total de la simulación.
- `timeline: tuple[ExecutionInterval, ...]`: traza temporal de CPU, IDLE y CONTEXT_SWITCH.
- `processes: tuple[PCB, ...]`: PCB finales ordenados por PID.
- `context_switches: int`: cantidad de cambios de contexto.
- `preemptions: int`: cantidad de desalojos.
- `context_switch_real_ns: int`: duración real acumulada del despacho en nanosegundos.
- `d_state_alerts: tuple[int, ...]`: PID identificados por el watchdog del estado D.
- `suspended_ready_ticks: tuple[tuple[int, int], ...]`: pares de PID y ticks acumulados de suspensión.
- `mode_transitions: tuple[ModeTransitionRecord, ...]`: historial de cambios USER/KERNEL.

## 2. Convenciones temporales y de estado

### Orden de ejecución de cada tick

1. Finalización de operaciones de E/S.
2. Admisión de nuevos procesos.
3. Reanudación de procesos suspendidos.
4. Evaluación de desalojo.
5. Despacho del siguiente proceso.
6. Nueva evaluación de reanudación de suspendidos.
7. Contabilización de espera del proceso entrante durante un cambio de contexto.
8. Ejecución de un tick de CPU útil, cambio de contexto o CPU ociosa.
9. Ejecución de `scheduler.on_tick` y avance de la E/S.
10. Avance del reloj.
11. Finalización del cambio de contexto, finalización de ráfagas y evaluación del watchdog.

La espera en READY se calcula a partir del instante de entrada a la cola y se acumula en el PCB cuando el proceso es seleccionado.

### Cambio de contexto

El tiempo de cambio de contexto cuenta como espera del proceso entrante.

Su costo simulado se registra una sola vez por cambio mediante `MetricsCollector.record_context_switch`.

El costo real de las operaciones de despacho se mide mediante `perf_counter_ns` y se almacena independientemente en `context_switch_real_ns`.

Los ticks simulados y los nanosegundos reales representan mediciones diferentes.

### Regla anti-thrashing

Después de completar un cambio de contexto con costo, el proceso entrante ejecuta al menos un tick de CPU antes de poder ser desalojado nuevamente.

Esta regla evita ciclos de cambios de contexto sin progreso efectivo.

### Estado D (`UNINTERRUPTIBLE_SLEEP`)

Los PID incluidos en `uninterruptible_pids` realizan sus operaciones de E/S en estado ininterrumpible.

Solo abandonan este estado al finalizar la E/S.

El watchdog registra una advertencia mediante `logging.WARNING` cuando el tiempo de bloqueo alcanza o supera `d_state_alert_ticks`, sin desbloquear artificialmente el proceso.

## 3. Integración con otras escuadras

### E1 — Núcleo y llamadas al sistema

Los módulos PCB, ProcessTable, StateMachine, CPUContext y SyscallHandler se encuentran integrados con el motor.

READ y EXIT se ejecutan automáticamente durante las simulaciones.

FORK, EXEC, WAIT, KILL y WRITE están implementadas en SyscallHandler y cuentan con pruebas independientes.

### E2 — Planificación

El motor utiliza la interfaz Scheduler para ejecutar los seis algoritmos de planificación disponibles.

Dispatcher gestiona los cambios de contexto y MediumTermScheduler controla opcionalmente la suspensión y reanudación de procesos READY.

### E3 — Comunicación interprocesos

El subsistema IPC se ejecuta mediante el comando `ipc-demo`.

Utiliza procesos reales del sistema operativo anfitrión, pipes, memoria compartida, mutex y semáforos.

El bloqueo observado con cargas masivas fue corregido mediante el PR #17. La sincronización de IPC fue reforzada mediante el PR #19.

La demostración IPC es independiente del planificador simulado. Los PCB del motor representan procesos simulados, mientras que IPC utiliza procesos reales de Python.

### E4 — Métricas, cargas y visualización

El motor consume las especificaciones de procesos y escenarios generados por el módulo workloads.

MetricsCollector recopila los indicadores de rendimiento.

Los resultados pueden presentarse mediante reportes de terminal, archivos CSV, diagramas de Gantt y gráficas comparativas.

### E5 — Integración

SimulationEngine coordina los componentes anteriores sin reimplementar sus responsabilidades.

La CLI y el dashboard ofrecen interfaces de ejecución, configuración, observación y exportación de resultados.

## 4. Integración del planificador a mediano plazo

El motor incorpora opcionalmente MediumTermScheduler mediante el parámetro `max_ready: int | None = None`.

Cuando la cantidad de procesos en la cola READY supera el límite configurado, el proceso adicional pasa a `SUSPENDED_READY`.

Al liberarse espacio, los procesos suspendidos se reanudan siguiendo un orden FIFO.

### Interfaces incorporadas

- `SimulationEngine(..., max_ready=None)`: configura el límite de READY.
- `engine.suspended_pids`: devuelve los PID actualmente suspendidos.
- `SimulationResult.suspended_ready_ticks`: devuelve pares de PID y tiempo acumulado de suspensión.

### Convenciones de métricas

El tiempo suspendido se registra independientemente del tiempo de espera en READY.

La relación temporal por proceso es:

Retorno = CPU + E/S + Espera + Suspensión.

El tiempo de cambio de contexto del proceso entrante permanece incluido en su espera.

### Demostración

```powershell
osengine run --algo fcfs --scenario convoy --max-ready 1 --live --delay 0.5
```

En este escenario, P3 acumula 10 ticks en SUSPENDED_READY y 2 ticks de espera en READY, conservando sus 14 ticks de retorno.

### Alcance

La política se encuentra desactivada por defecto.

Es compatible con los seis algoritmos de planificación y no modifica el comportamiento tradicional cuando `max_ready` es None.

La integración modela la suspensión lógica de procesos READY. No realiza intercambio físico de memoria a disco ni suspensión automática de procesos bloqueados por E/S.

El tiempo de suspensión se presenta mediante un reporte independiente de la CLI y no se incorpora a los CSV tradicionales ni a las gráficas comparativas de E4.

## 5. Integración de llamadas al sistema y modos de CPU

SimulationEngine utiliza CPUContext y SyscallHandler para ejecutar las llamadas al sistema READ y EXIT, reutilizando la misma tabla de procesos y máquina de estados.

### Funcionamiento

- READ: representa una solicitud de E/S al finalizar una ráfaga de CPU.
- EXIT: finaliza el proceso después de completar su última ráfaga.
- Cada llamada registra las transiciones USER → KERNEL → USER.
- READ admite bloqueo normal y bloqueo ininterrumpible en estado D.
- Las transiciones conservan el PID, tick y motivo del cambio de modo.

### Visualización

El dashboard muestra el modo actual, la cantidad de cambios de modo y la última transición registrada.

Para consultar el historial completo:

```powershell
osengine run --algo rr --scenario rr_quantum --quantum 4 --show-syscalls
```

### Convenciones temporales

Las syscalls no agregan ticks adicionales al modelo de simulación.

Los cambios de modo se registran como eventos instantáneos en el límite del tick.

Un cambio de modo no equivale a un cambio de contexto entre procesos. Ambos indicadores se mantienen separados.

El retorno a modo USER después de EXIT representa la restauración del modo del contexto simulado y no implica que el proceso terminado vuelva a ejecutarse.

### Alcance

READ y EXIT se ejecutan automáticamente desde el motor.

FORK, EXEC, WAIT, KILL y WRITE permanecen disponibles en SyscallHandler, con pruebas independientes.

Las transiciones USER/KERNEL son abstracciones de software. No representan modificaciones físicas del nivel de privilegio del procesador anfitrión.

La integración conserva los resultados de planificación, los tiempos de E/S, las métricas de rendimiento y el funcionamiento del watchdog del estado D.

## 6. Visualización de métricas en tiempo real

El dashboard utiliza Rich para presentar el estado del simulador desde la terminal.

### Información disponible

- Algoritmo de planificación.
- Tick actual.
- PID en ejecución.
- CPU ociosa.
- Cambio de contexto y PID entrante.
- Cola READY.
- Procesos bloqueados por E/S.
- Procesos suspendidos.
- Estados de los procesos.
- Prioridades.
- Ráfagas pendientes de CPU y E/S.
- Tiempo acumulado de espera.
- Instantes de inicio y finalización.
- Modo actual de CPU.
- Cantidad de cambios de modo.
- Última transición USER/KERNEL.

La espera mostrada incluye los ticks acumulados hasta el instante actual, sin modificar directamente el PCB ni duplicar la contabilización de tiempos.

Los ticks de suspensión se mantienen separados de la espera en READY.

La pausa configurada mediante `--delay` afecta únicamente la velocidad de presentación del dashboard, no el tiempo simulado ni las métricas basadas en ticks.

### Demostración

```powershell
osengine run --algo fcfs --scenario convoy --cs-cost 2 --live --delay 0.7 --show-syscalls
```

Resultados esperados:

| Indicador | Resultado |
|---|---:|
| Procesos finalizados | 3 |
| Tiempo total | 18 ticks |
| CPU útil | 14 ticks |
| CPU ociosa | 0 ticks |
| Cambios de contexto | 2 |
| Ticks de cambio de contexto | 4 |
| Utilización de CPU | 77.78 % |
| Overhead | 22.22 % |
| Cambios de modo | 6 |

## 7. Validación de la integración

La validación incluye pruebas unitarias, pruebas de integración, casos de referencia matemática, pruebas de CLI, dashboard y concurrencia.

Última validación local registrada después de las correcciones del dashboard:

- 470 pruebas automatizadas aprobadas.
- 20 pruebas de CLI y dashboard aprobadas.
- 100 % de cobertura del motor.
- 100 % de cobertura de CPUContext.
- 98 % de cobertura del dashboard.
- 96 % de cobertura general.
- Ruff y Mypy sin errores.
- Integración continua aprobada en Windows y Ubuntu.

### Comandos de verificación

```powershell
ruff check .
ruff format --check .
mypy
pytest
pre-commit run --all-files
```

## 8. Consideraciones finales

OS-ProcessEngine representa un modelo educativo del subsistema de gestión de procesos de un sistema operativo.

La arquitectura separa las responsabilidades del núcleo, planificación, IPC, métricas e integración, permitiendo comprobar individualmente cada componente y su participación en el funcionamiento general.

Los resultados de las pruebas aportan evidencia de precisión y estabilidad dentro de las condiciones evaluadas.

La implementación no pretende sustituir un kernel real, sino facilitar la comprensión, demostración y evaluación de los conceptos estudiados en la Unidad I de Sistemas Operativos.
