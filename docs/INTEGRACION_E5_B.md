# Guía de Integración — Puesto E5-B (Motor de Simulación)

- **Escuadra:** E5 Integración (`engine.py`, `tests/integration/`, `docs/`)
- **Rama:** `feat/e5b-motor-e2c-dispatcher`
- **Módulo principal:** `src/os_process_engine/engine.py`
- **Dependencia adelantada en esta rama:** `src/os_process_engine/scheduling/dispatcher.py` (E2-C)

## 1. API pública para E5-C (`cli/` y `dashboard.py`)

### Puntos de entrada
- `simulate(scheduler: Scheduler, scenario: Scenario, **kwargs) -> SimulationResult`: ejecuta un `Scenario` completo desde `from_scenario` y devuelve el resultado final.
- `SimulationEngine(scheduler, processes, *, context_switch_ticks=0, uninterruptible_pids=(), d_state_alert_ticks=None, max_ticks=DEFAULT_MAX_TICKS)`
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

### Resultado (`SimulationResult`)
Compatible directo con E4-C (`metrics/report.py` y `metrics/charts.py`):
- `collector: MetricsCollector`
- `elapsed_ticks: int`
- `timeline: tuple[ExecutionInterval, ...]` (`cpu`, `idle`, `context_switch` continuo desde el tick `0`)
- `processes: tuple[PCB, ...]`
- `context_switches: int`, `preemptions: int`, `context_switch_real_ns: int`, `d_state_alerts: tuple[int, ...]`

## 2. Convenciones temporales y de estado
1. **Orden del tick `[t, t + 1)`:** fin de E/S -> llegadas (`arrival_tick == t`) -> desalojo (`should_preempt`) -> despacho (`Dispatcher.dispatch`) -> espera en `READY` -> ejecución de 1 tick (`CPU`, `CS` o `IDLE`) -> `scheduler.on_tick` y avance de E/S -> avance de `Clock` -> fin de cambio de contexto / fin de ráfaga / *watchdog* estado `D`.
2. **Cambio de contexto (`CS`):** el tiempo del cambio de contexto cuenta como espera (`waiting_ticks`) del proceso entrante (`_incoming`), se registra una sola vez en `MetricsCollector.record_context_switch` y su costo real (`perf_counter_ns`) se guarda separado en `context_switch_real_ns`.
3. **Regla anti-thrashing:** tras terminar un cambio de contexto con costo, el proceso entrante ejecuta al menos 1 tick de CPU antes de poder ser desalojado.
4. **Estado `D` (`UNINTERRUPTIBLE_SLEEP`):** los PID incluidos en `uninterruptible_pids` realizan su E/S en `UNINTERRUPTIBLE_SLEEP` y solo salen cuando la E/S termina; el *watchdog* emite un `logging.WARNING` si superan `d_state_alert_ticks` sin desbloquearlos artificialmente.

## 3. Pendiente de coordinación con otros puestos
- **E2-C (`medium_term.py`):** cuando exista el planificador a mediano plazo, acordar si el motor gestionará `SUSPENDED_READY` / `SUSPENDED_BLOCKED`.
- **E1-C (`cpu_mode.py` / `syscalls.py`):** pendiente de fusión en `main` (`origin/feat/e1-c-cpu-mode-syscalls`) y de acuerdo sobre si `SimulationEngine` debe invocarlo.
- **E3 (`ipc/`):** confirmar si permanece desacoplado en `ipc-demo` (E5-C) o requiere enlace con el motor.
