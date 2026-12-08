# Registro de Decisiones de Diseño (E5-A)

Este documento resume las decisiones técnicas y acuerdos entre escuadras vigentes en `main` para **OS-ProcessEngine**.

## 1. Stack y calidad del código
- **Python 3.12** con tipado estricto (`mypy --strict`), formateo/lint con `ruff` (reglas `E, F, W, I, N, UP, B, SIM, RUF, PL`, longitud máxima `100`) y `pytest` + `pytest-cov` + `pytest-timeout` + `hypothesis`.
- **Logging y errores:** sin `print` en la librería (`src/os_process_engine/` usa `logging`); solo la CLI imprime con `rich`. Excepciones propias por subsistema y validación explícita de booleanos donde se esperan enteros (`isinstance(v, bool)` rechazado).
- **CI multiplataforma:** GitHub Actions ejecuta `ruff check .`, `ruff format --check .`, `mypy` y `pytest` en `windows-latest` y `ubuntu-latest`.

## 2. Simulación por eventos discretos y reglas temporales
- **Única fuente de tiempo:** `Clock` (`core/clock.py`) avanza en **ticks enteros** desde `0`, evitando errores de punto flotante y garantizando determinismo frente a los casos de referencia resueltos a mano.
- **Intervalos semiabiertos `[inicio, fin)`:** adoptados en el motor (`engine.py`), `MetricsCollector` (`metrics/collector.py`) y `ExecutionInterval` (`metrics/timeline.py`).
- **Orden del tick `[t, t + 1)` en `SimulationEngine`:**
  1. Fin de E/S -> `READY`.
  2. Llegadas (`arrival_tick == t`) -> `NEW -> READY`.
  3. Desalojo apropiativo (`should_preempt`) -> `RUNNING -> READY`.
  4. Despacho (`Dispatcher.dispatch`) cuando la CPU está libre.
  5. Conteo de espera en `READY` (el tiempo de cambio de contexto `CS` cuenta como espera del proceso entrante).
  6. Ejecución de 1 tick (`CPU`, `CS` o `IDLE`).
  7. `scheduler.on_tick` y avance de E/S (la E/S sigue avanzando durante los cambios de contexto).
  8. Avance de `Clock` -> cierre de `CS`, fin de ráfaga (E/S o `TERMINATED`) y *watchdog*.
- **Regla anti-*thrashing*:** tras completar un cambio de contexto con costo, el proceso entrante ejecuta al menos 1 tick de CPU antes de poder ser desalojado.

## 3. Estados POSIX, estado `D` y modo dual
- **Estados (`core/states.py`):** `NEW`, `READY`, `RUNNING`, `WAITING`, `UNINTERRUPTIBLE_SLEEP`, `SUSPENDED_READY`, `SUSPENDED_BLOCKED`, `TERMINATED`, con tabla `VALID_TRANSITIONS` e `InvalidTransitionError`.
- **Estado `D` (`UNINTERRUPTIBLE_SLEEP`):** no es interrumpible por `kill` y su única salida válida es `READY` al finalizar la E/S. El *watchdog* de `SimulationEngine` solo registra una alerta `WARNING` cuando supera `d_state_alert_ticks`, sin desbloquear el proceso artificialmente.
- **Modo dual y syscalls (`core/cpu_mode.py`, `core/syscalls.py`):** abstracción simulada `USER <-> KERNEL` con `SyscallHandler` para `fork`, `exec`, `wait`, `exit`, `kill`, `read`, `write`; no usa ni sustituye llamadas nativas del SO.

## 4. Planificación y cambio de contexto
- **Contrato común (`scheduling/base.py`):** `SchedulableProcess` (`Protocol`) + `Scheduler` (`ABC`) con desempates deterministas por algoritmo.
- **Despacho y doble medición (`scheduling/dispatcher.py`):**
  - El primer despacho y el reingreso del mismo PID (incluso tras un periodo `IDLE`) no generan cambio de contexto ni costo.
  - El costo simulado (`context_switch_cost` en ticks) y el costo real medido con `time.perf_counter_ns()` (`real_switch_ns`) se registran por separado y nunca se mezclan.
  - Cada cambio se reporta una única vez a `MetricsCollector.record_context_switch`.
- **Anti-inanición:** *aging* en `PriorityScheduler`, *quantum* FIFO en `RoundRobinScheduler` y *boost* periódico en `MLFQScheduler` (3 colas).

## 5. IPC real con procesos del SO
- **Multiprocessing nativo (`ipc/`):** `PipeChannel` sobre `multiprocessing.Pipe` y `SharedBuffer` circular sobre `multiprocessing.shared_memory.SharedMemory`, `Lock` y semáforos `empty`/`full` (`ipc/sync.py`), diseñados para `spawn` en Windows y con limpieza garantizada (`with` / `try...finally` y `unlink()` controlado).

## 6. Métricas, cargas y reportes
- **Separación de responsabilidades (`metrics/` y `workloads/`):**
  - `MetricsCollector` (`metrics/collector.py`) es la única fuente de cálculo de métricas (`waiting_time`, `turnaround_time`, `response_time`, `cpu_utilization`, `throughput`, `context_switch_overhead`, `idle_ticks`). `report.py` y `charts.py` solo consumen sus resultados.
  - `ExecutionInterval` y `timeline_from_ticks` (`metrics/timeline.py`) producen la traza continua para Gantt sin acoplar `MetricsCollector` al diagrama.
  - Los escenarios TOML y el generador (`workloads/generator.py`) usan `pydantic` v2 con validación estricta y semilla fija reproducible.
