# Arquitectura — OS-ProcessEngine (E5-C)

## 1. Visión general de módulos

```mermaid
flowchart LR
    CLI["cli/main.py + cli/dashboard.py (E5-C)"] --> Engine["engine.py: SimulationEngine (E5-B)"]
    CLI --> Workloads["workloads/generator.py (E4-B)"]
    CLI --> Report["metrics/report.py + charts.py (E4-C)"]
    CLI --> IPCDemo["ipc/demo.py (E3-C)"]

    Engine --> Core["core/: Clock, PCB, StateMachine, ProcessTable (E1)"]
    Engine --> Sched["scheduling/: Scheduler ABC, 6 algos, Dispatcher (E2)"]
    Engine --> Metrics["metrics/: MetricsCollector, timeline (E4-A/C)"]

    IPCDemo --> Pipes["ipc/pipe_channel.py (E3-A)"]
    IPCDemo --> Shm["ipc/shared_buffer.py + sync.py (E3-B)"]
```

## 2. Diagrama de clases principales

```mermaid
classDiagram
    class SimulationEngine {
        +now: int
        +finished: bool
        +running_pid: int | None
        +ready_pids: tuple[int, ...]
        +blocked_pids: tuple[int, ...]
        +step() None
        +run() SimulationResult
        +result() SimulationResult
    }
    class Scheduler {
        <<abstract>>
        +name: str
        +is_preemptive: bool
        +add(process, tick)
        +next(tick)
        +on_tick(current, tick)
        +should_preempt(current, tick) bool
    }
    class Dispatcher {
        +context_switch_cost: int
        +switch_count: int
        +real_switch_ns: int
        +dispatch(outgoing, incoming, tick)
    }
    class PCB {
        +pid: int
        +state: ProcessState
        +priority: int
        +pc: int
        +registers: dict
        +remaining_burst: int
        +waiting_ticks: int
    }
    class MetricsCollector {
        +record_process(pid, metrics)
        +record_cpu_execution(ticks)
        +record_context_switch(ticks)
        +system_metrics(elapsed_ticks) SystemMetrics
    }
    SimulationEngine --> Scheduler
    SimulationEngine --> Dispatcher
    SimulationEngine --> PCB
    SimulationEngine --> MetricsCollector
```

## 3. Ciclo por tick `[t, t + 1)` en el motor

1. **Fin de E/S:** procesos bloqueados cuya E/S terminó pasan a `READY`.
2. **Llegadas:** procesos con `arrival_tick == t` entran a `ProcessTable` y `READY`.
3. **Desalojo:** si el planificador es apropiativo y `should_preempt` devuelve `True` (respetando la regla de 1 tick tras un `CS`), `RUNNING -> READY`.
4. **Despacho:** si CPU está libre, `scheduler.next(t)` selecciona y `Dispatcher.dispatch` guarda/restaura contexto; si hay cambio entre PIDs distintos con costo > 0, la CPU entra en `CS`.
5. **Espera:** cada tick de `CS` suma espera al entrante; al despachar se acredita en `O(1)` el tiempo transcurrido en `READY`.
6. **Ejecución y reloj:** se ejecuta 1 tick (`CPU`, `CS` o `IDLE`), se llama `scheduler.on_tick`, avanza la E/S pendiente y avanza `Clock`.
7. **Cierre de tick:** se completa `CS` si llegó a 0, se pasa a `WAITING`/`UNINTERRUPTIBLE_SLEEP` o `TERMINATED` al agotar la ráfaga y el *watchdog* verifica el umbral del estado `D`.

## 4. Subsistema IPC real (`ipc/`)

- **`PipeChannel` (`multiprocessing.Pipe`):** comunicación entre padre e hijos compatible con `spawn` en Windows, con timeouts acotados (`poll(timeout)`) y detección explícita de `EOF` / tubería rota.
- **`SharedBuffer` (`SharedMemory`):** buffer circular acotado con cabecera binaria de 32 bytes (`magic`, `version`, `capacity`, `slot_size`, `head`, `tail`, `count`, `flags`), protegido por `Lock` y semáforos `empty_slots` / `full_slots` en orden estricto para evitar deadlocks. El creador es el único responsable de `unlink()`.
