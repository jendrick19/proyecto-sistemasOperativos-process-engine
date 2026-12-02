# PCB, Estados y Máquina de Estados (E1-A)

## Diagrama de estados

```mermaid
stateDiagram-v2
    [*] --> NEW
    NEW --> READY: Admisión
    NEW --> SUSPENDED_READY: Admisión con swap-out
    NEW --> TERMINATED: Cancelación / kill

    READY --> RUNNING: Despacho (CPU)
    READY --> SUSPENDED_READY: Swap-out (mediano plazo)
    READY --> TERMINATED: kill

    RUNNING --> READY: Preemption / fin de quantum
    RUNNING --> WAITING: Solicitud de E/S o wait()
    RUNNING --> UNINTERRUPTIBLE_SLEEP: E/S crítica (estado D)
    RUNNING --> SUSPENDED_READY: Desalojo con swap-out
    RUNNING --> TERMINATED: exit() / kill

    WAITING --> READY: Fin de E/S / evento
    WAITING --> SUSPENDED_BLOCKED: Swap-out
    WAITING --> TERMINATED: kill

    UNINTERRUPTIBLE_SLEEP --> READY: Fin de E/S (única salida)

    SUSPENDED_READY --> READY: Swap-in
    SUSPENDED_READY --> TERMINATED: kill

    SUSPENDED_BLOCKED --> SUSPENDED_READY: Fin de E/S en disco
    SUSPENDED_BLOCKED --> WAITING: Swap-in
    SUSPENDED_BLOCKED --> TERMINATED: kill

    TERMINATED --> [*]
```

## Reglas clave

- **Estado `D` (`UNINTERRUPTIBLE_SLEEP`)**: representa una espera de E/S no interrumpible por señales. `kill` no puede sacarlo de este estado; su única transición válida es hacia `READY` cuando concluye la E/S.
- **Semántica de ticks**:
  - Los tiempos (`arrival_tick`, `start_tick`, `finish_tick`, `waiting_ticks`, `remaining_burst`, `pending_io_ticks`) son enteros no negativos.
  - Se sigue la convención de intervalos semiabiertos `[inicio, fin)` y una única fuente de tiempo (`Clock`).
  - `start_tick` registra únicamente el primer despacho a `RUNNING` (`arrival_tick <= start_tick <= finish_tick`).
  - `waiting_ticks` acumula exclusivamente el tiempo en cola `READY`, sin contar E/S ni suspensión.
