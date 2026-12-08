# Guía de contribución

## Flujo de trabajo
`main` **no tiene protección**: no hace falta pedir aprobación a nadie para subir cambios.
Se puede hacer push directo a `main` o, si prefieres que alguien revise, abrir un PR y
fusionarlo tú mismo.

1. Toma una issue del tablero y asígnatela.
2. Trae lo último antes de empezar: `git switch main` y `git pull`.
3. Commits pequeños con [Conventional Commits](https://www.conventionalcommits.org/es/):
   `feat(scheduling): agregar Round Robin`, `test(ipc): estrés productor-consumidor`.
4. Antes de subir: `ruff check . ; ruff format . ; mypy ; pytest` (todo en verde).
   Nadie bloquea tu push, así que esta revisión depende de ti.
5. Vuelve a hacer `git pull` justo antes de `git push`, para no pisar el trabajo de otros.
   Si hay conflictos, resuélvelos en tu PC y corre las pruebas otra vez.
6. Si cierras una issue, menciónala en el commit (`Closes #12`).

**Reglas para no romper `main`:**
- Nunca uses `git push --force` (ni `-f`) sobre `main`: borra el trabajo de los demás.
- El CI sigue corriendo en cada push. Si se pone en rojo, quien lo rompió lo arregla primero.
- Si un cambio toca archivos de otra escuadra, avisa en el chat antes de subirlo.

## Reglas de código
- Tipado completo (`mypy --strict`). Nada de `Any` sin justificación.
- Docstrings en español con vocabulario de SO (PCB, ráfaga, quantum, context switch...).
- Sin `print` en la librería: usa `logging`. Solo la CLI imprime (con `rich`).
- Errores con excepciones propias y mensajes claros; nunca `except:` vacío.
- Recursos (pipes, memoria compartida, procesos) siempre con `with` o `try/finally`.
- Cada función pública nueva viene con su test.
- Tiempos en *ticks* enteros; la simulación debe ser determinista (semilla fija).

## Interfaces entre escuadras
Las interfaces vigentes están congeladas en `main` y verificadas por `tests/integration/test_contracts.py`
(ver también `docs/DECISIONES.md` y `docs/INTEGRACION_E5_B.md`).
Agregar un miembro opcional requiere avisar en el chat de líderes; renombrar o quitar un contrato existente requiere acuerdo de los 5 líderes.

| Archivo | Símbolos clave | Escuadra dueña | Estado |
|---|---|---|---|
| `src/os_process_engine/core/clock.py` | `Clock` | E1 (adelantado E5) | Congelada |
| `src/os_process_engine/core/states.py` | `ProcessState`, `VALID_TRANSITIONS`, `InvalidTransitionError` | E1-A | Congelada |
| `src/os_process_engine/core/pcb.py` | `PCB` | E1-A | Congelada |
| `src/os_process_engine/core/state_machine.py` | `StateMachine` | E1-A | Congelada |
| `src/os_process_engine/core/process_table.py` | `ProcessTable` | E1-B | Congelada |
| `src/os_process_engine/scheduling/base.py` | `SchedulableProcess`, `Scheduler` | E2-A | Congelada |
| `src/os_process_engine/scheduling/dispatcher.py` | `Dispatcher` | E2-C | Congelada |
| `src/os_process_engine/metrics/collector.py` | `MetricsCollector`, `ProcessMetrics`, `SystemMetrics` | E4-A | Congelada |
| `src/os_process_engine/metrics/timeline.py` | `ExecutionInterval`, `ExecutionKind`, `timeline_from_ticks` | E4-C | Congelada |
| `src/os_process_engine/workloads/generator.py` | `ProcessSpec`, `GenerationSpec`, `Scenario` | E4-B | Congelada |
| `src/os_process_engine/engine.py` | `SimulationEngine`, `SimulationResult`, `simulate` | E5-B | Congelada |
