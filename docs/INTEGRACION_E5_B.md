# Guía de Integración — Puesto E5-B (Motor de Simulación)

- **Escuadra:** E5 Integración (`engine.py`, `tests/integration/`, `docs/`)
- **Rama:** `feat/e5b-motor-e2c-dispatcher`
- **Módulo principal:** `src/os_process_engine/engine.py`
- **Dependencia adelantada en esta rama:** `src/os_process_engine/scheduling/dispatcher.py` (E2-C)

## 1. API pública para E5-C (`cli/` y `dashboard.py`)

### Puntos de entrada
- `simulate(scheduler: Scheduler, scenario: Scenario, **kwargs) -> SimulationResult`: ejecuta un `Scenario` completo desde `from_scenario` y devuelve el resultado final.
- `SimulationEngine(scheduler, processes, *, context_switch_ticks=0, uninterruptible_pids=(), d_state_alert_ticks=None, max_ticks=DEFAULT_MAX_TICKS, max_ready=None)`
- `SimulationEngine.from_scenario(scheduler, scenario, **kwargs)`

### Ejecución paso a paso y consultas en vivo (dashboard)
- `engine.step() -> None`: avanza exactamente un tick `[now, now + 1)`.
- `engine.run() -> SimulationResult`: ejecuta hasta `engine.finished == True` (o lanza `SimulationError` si supera `max_ticks`).
- `engine.result() -> SimulationResult`: construye el resultado al finalizar.
- Propiedades de lectura en cada tick:
  - `engine.now -> int`
  - `engine.finished -> bool`
  - `engine.running_pid -> int | None` (`None` si la CPU está ociosa o en cambio de contexto)
  - `engine.ready_pids -> tuple[int, ...]`
  - `engine.blocked_pids -> tuple[int, ...]`
  - `engine.process(pid: int) -> PCB`
  - `engine.suspended_pids -> tuple[int, ...]`

### Resultado (`SimulationResult`)
Compatible directo con E4-C (`metrics/report.py` y `metrics/charts.py`):
- `collector: MetricsCollector`
- `elapsed_ticks: int`
- `timeline: tuple[ExecutionInterval, ...]` (`cpu`, `idle`, `context_switch` continuo desde el tick `0`)
- `processes: tuple[PCB, ...]`
- `context_switches: int`, `preemptions: int`, `context_switch_real_ns: int`, `d_state_alerts: tuple[int, ...]`
- `suspended_ready_ticks: tuple[tuple[int, int], ...]`

## 2. Convenciones temporales y de estado
1. **Orden del tick `[t, t + 1)`:** fin de E/S -> llegadas -> reanudación de suspendidos -> desalojo -> despacho -> reanudación de suspendidos -> espera en READY -> ejecución de 1 tick (`CPU`, `CS` o `IDLE`) -> `scheduler.on_tick` y avance de E/S -> avance de `Clock` -> fin de cambio de contexto / fin de ráfaga / watchdog estado D.
2. **Cambio de contexto (`CS`):** el tiempo del cambio de contexto cuenta como espera (`waiting_ticks`) del proceso entrante (`_incoming`), se registra una sola vez en `MetricsCollector.record_context_switch` y su costo real (`perf_counter_ns`) se guarda separado en `context_switch_real_ns`.
3. **Regla anti-thrashing:** tras terminar un cambio de contexto con costo, el proceso entrante ejecuta al menos 1 tick de CPU antes de poder ser desalojado.
4. **Estado `D` (`UNINTERRUPTIBLE_SLEEP`):** los PID incluidos en `uninterruptible_pids` realizan su E/S en `UNINTERRUPTIBLE_SLEEP` y solo salen cuando la E/S termina; el *watchdog* emite un `logging.WARNING` si superan `d_state_alert_ticks` sin desbloquearlos artificialmente.

## 3. Pendiente de coordinación con otros puestos

- **E1-C (`cpu_mode.py` / `syscalls.py`):** módulos integrados en `main` y validaciones corregidas mediante PR #16. Pendiente su integración funcional con `SimulationEngine`.
- **E3 (`ipc/`):** subsistema operativo mediante `ipc-demo`. Bloqueo con cargas masivas corregido mediante PR #17. Pendiente confirmar si el alcance del proyecto requiere un enlace adicional con el motor.

## 4. Integración del planificador a mediano plazo

El motor incorpora opcionalmente `MediumTermScheduler` mediante el parámetro `max_ready: int | None = None`.

Cuando la cantidad de procesos en la cola READY supera el límite configurado, el proceso adicional pasa a `SUSPENDED_READY`. Al liberarse espacio, los procesos suspendidos se reanudan siguiendo un orden FIFO.

### Interfaces incorporadas

- `SimulationEngine(..., max_ready=None)`: permite configurar el límite de READY.
- `engine.suspended_pids`: devuelve los PID actualmente suspendidos.
- `SimulationResult.suspended_ready_ticks`: devuelve pares de PID y tiempo acumulado de suspensión.

### Convenciones de métricas

El tiempo suspendido se registra independientemente del tiempo de espera en READY.

La relación temporal por proceso es:

Retorno = CPU + E/S + Espera + Suspensión.

El tiempo de cambio de contexto del proceso entrante continúa incluido en su espera.

### Demostración

```powershell
osengine run --algo fcfs --scenario convoy --max-ready 1 --live --delay 0.5
```

En este escenario, P3 acumula 10 ticks en SUSPENDED_READY y 2 ticks de espera en READY, conservando sus 14 ticks de retorno.

### Alcance

La política se encuentra desactivada por defecto. Es compatible con los seis algoritmos de planificación y no modifica el comportamiento de las simulaciones tradicionales cuando max_ready es None.

Esta integración modela la suspensión lógica de procesos READY. No realiza intercambio físico de memoria a disco ni suspensión automática de procesos bloqueados por E/S.

El tiempo de suspensión se muestra en un reporte independiente de la CLI y no se incorpora a los CSV tradicionales ni a las gráficas comparativas de E4.
