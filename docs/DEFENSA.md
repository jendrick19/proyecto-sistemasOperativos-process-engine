# Guía de Defensa — OS-ProcessEngine (E5-C)

## 1. Guion de demostración en vivo (comandos reproducibles)

1. **Efecto convoy (FCFS vs SJF):**
   ```powershell
   osengine compare --scenario convoy --algo fcfs --algo sjf --export-png convoy_compare.png
   ```
   Mostrar cómo un proceso largo al inicio (`P1=10`) eleva la espera promedio en FCFS (`7.33` ticks) y cómo SJF la reduce a `2.00` ticks.

2. **Round Robin, quantum y costo de context switch:**
   ```powershell
   osengine run --algo rr --scenario rr_quantum --quantum 4 --export-dir salida_rr
   osengine compare --scenario rr_quantum --algo rr --quantum 1
   osengine compare --scenario rr_quantum --algo rr --quantum 8
   ```
   Mostrar el Gantt exportado (`salida_rr/gantt.png`) y cómo un quantum demasiado pequeño dispara el overhead de cambios de contexto.

3. **Dashboard en vivo y estado `D` (`UNINTERRUPTIBLE_SLEEP`) + watchdog:**
   ```powershell
   osengine run --algo rr --scenario rr_quantum --uninterruptible 2 --d-alert 3 --live --delay 0.08
   ```

4. **IPC real sincronizado (SharedMemory + Pipes):**
   ```powershell
   osengine ipc-demo --producers 3 --consumers 2 --items 30 --capacity 6
   ```

5. **Prueba de estrés reproducible:**
   ```powershell
   osengine stress --count 500 --kind mixed --algo rr --quantum 4 --seed 42
   ```

## 2. Banco de preguntas de auditoría

- **¿Cómo se modela y mide el costo del context switch?**
  El `Dispatcher` guarda `pc` y `registers` del proceso saliente y restaura los del entrante. Contabiliza dos métricas separadas: ticks simulados (`context_switch_cost`) para la línea temporal y nanosegundos reales medidos con `time.perf_counter_ns()` (`real_switch_ns`). El primer despacho, el reingreso del mismo PID (incluso tras `IDLE`) y el estado `IDLE` no cobran cambio.
- **¿Cómo se previene la inanición (*starvation*)?**
  Con *aging* configurable en `PriorityScheduler` (mejora la prioridad efectiva mientras espera en `READY`), *quantum* FIFO en `RoundRobinScheduler` y *boost* periódico en `MLFQScheduler` que sube procesos a `Q0`.
- **¿Qué es `UNINTERRUPTIBLE_SLEEP` (estado `D`) y qué hace el *watchdog*?**
  Representa espera de E/S crítica no interrumpible por señales (`kill` no lo saca de `D`; `SyscallHandler` difiere la señal). Su única salida válida en `VALID_TRANSITIONS` es `READY` al terminar la E/S. El *watchdog* solo registra un `WARNING` cuando supera `d_state_alert_ticks` sin desbloquearlo artificialmente.
- **¿Cómo se garantiza la integridad de buffers en IPC?**
  `SharedBuffer` usa memoria compartida real (`SharedMemory`) con layout binario explícito, exclusión mutua (`Lock`) y semáforos `empty`/`full` adquiridos siempre antes del mutex para evitar *deadlocks*. Solo el proceso creador ejecuta `unlink()`, y `run_ipc_demo` verifica que `total_sent == total_received == unique_items` con 0 duplicados, 0 pérdidas y 0 procesos huérfanos.

## 3. Lista de verificación para los 2 ensayos
- [ ] Ensayo 1 (12 min): arquitectura, demo de 5 comandos, explicación de `engine.py` / `dispatcher.py` / `shared_buffer.py` y ronda de preguntas.
- [ ] Ensayo 2 (12 min): rotación de expositores para que todos los integrantes respondan sobre cualquier módulo y verificación de entorno limpio (`pytest` + `osengine --help`).
