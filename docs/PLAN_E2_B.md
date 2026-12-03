# Plan de Trabajo — Puesto E2-B (Prioridad, Round Robin y MLFQ)

- **Escuadra:** E2 — Planificación de CPU (`scheduling/` y `tests/scheduling/`)
- **Puesto:** E2-B
- **Rama de trabajo:** `feat/e2-b-schedulers` (creada desde `main` en commit `03ed875`)
- **Fuentes de referencia:** Enunciado del profesor, `OS-ProcessEngine_Guia_de_coordinacion.pdf`, `docs/PLAN_PROYECTO.md`, `CONTRIBUTING.md`, `pyproject.toml` y `src/os_process_engine/scheduling/base.py`.

---

## 1. Alcance exacto de tu puesto

### Qué SÍ te corresponde crear/modificar
- **Código fuente en `src/os_process_engine/scheduling/`:**
  - `priority.py` → `PriorityScheduler` (apropiativo y no apropiativo, con *aging*)
  - `round_robin.py` → `RoundRobinScheduler` (cola FIFO con *quantum* configurable)
  - `mlfq.py` → `MLFQScheduler` (3 colas multinivel con descenso y *boost* periódico)
  - `__init__.py` → exportar `PriorityScheduler`, `RoundRobinScheduler` y `MLFQScheduler` en `__all__`
- **Pruebas en `tests/scheduling/`:**
  - `test_priority.py`
  - `test_round_robin.py`
  - `test_mlfq.py`
  - Casos de referencia resueltos a mano (`@pytest.mark.reference`) integrados con `Clock` y `MetricsCollector` (siguiendo el patrón de `tests/scheduling/test_reference_cases.py`).

### Qué NO debes tocar ni reimplementar
- **No modificar** `scheduling/base.py` (contrato ya definido por E2-A) ni `fcfs.py`, `sjf.py`, `srtf.py`.
- **No implementar un motor de simulación paralelo** (eso pertenece a E5-B en `engine.py`).
- **No reimplementar** `Clock` (`core/clock.py`), `logging_config.py` ni `MetricsCollector` (`metrics/collector.py`).
- **No tocar** carpetas de otras escuadras (`core/`, `ipc/`, `metrics/`, `workloads/`, `cli/`).

---

## 2. Contrato técnico obligatorio (`scheduling/base.py`)

Tus tres clases deben heredar de `Scheduler` y respetar exactamente:

- **Propiedades:**
  - `name -> str`: nombre canónico (`"PRIORITY"`, `"RR"`, `"MLFQ"` o equivalente claro).
  - `is_preemptive -> bool`: `True` en RR, `True` en MLFQ, y configurable (`bool`) en Prioridad.
- **Métodos de cola `READY`:**
  - `add(process: SchedulableProcess, tick: int = 0) -> None`
  - `next(tick: int = 0) -> SchedulableProcess | None`
  - `peek() -> SchedulableProcess | None`
  - `remove(pid: int, tick: int = 0) -> SchedulableProcess | None`
  - `ready_queue() -> tuple[SchedulableProcess, ...]`
  - `clear() -> None`
  - `__len__() -> int` (e `is_empty()` heredado)
- **Ganchos por tick y desalojo:**
  - `on_tick(current: SchedulableProcess | None = None, tick: int = 0) -> None`: actualiza estado interno por tick (consumo de *quantum*, *aging* de procesos en espera, contador de *boost* en MLFQ).
  - `should_preempt(current: SchedulableProcess | None, tick: int = 0) -> bool`: indica al motor si `current` debe ser desalojado y reencolado.
- **Validación y errores:**
  - Reutilizar `validate_tick`, `validate_pid`, `validate_process` de `scheduling/base.py`.
  - Lanzar `SchedulerTypeError` o `SchedulerValueError` ante tipos o valores inválidos (rechazar `bool` como entero, valores negativos, `quantum <= 0`, PIDs duplicados, etc.).

---

## 3. Especificación de los 3 algoritmos

### A. `PriorityScheduler` (`priority.py`)
- **Modos:** configurable `preemptive: bool = False` (soporta apropiativo y no apropiativo).
- **Convención de prioridad:** definir y documentar explícitamente la convención (por ejemplo, menor valor numérico = mayor prioridad, estándar POSIX/nice, con tope `>= 0`).
- **Aging (anti-inanición):**
  - Parámetro configurable (ej. `aging_interval: int | None` o `aging_step`) que incremente la prioridad efectiva de los procesos que permanecen esperando en `READY` durante `on_tick`.
  - Evitar que un proceso de baja prioridad quede en inanición indefinida.
- **Desempate determinista:** `(effective_priority, arrival_tick, pid, seq)`.
- **Preemption (si `preemptive=True`):** `should_preempt` devuelve `True` solo si existe un proceso en `READY` con prioridad efectiva **estrictamente mayor** que `current` (evitar desalojos innecesarios en empates).

### B. `RoundRobinScheduler` (`round_robin.py`)
- **Estructura:** cola FIFO (`collections.deque`) + seguimiento del proceso actualmente despachado y ticks consumidos en su *quantum* actual.
- **Parámetro:** `quantum: int` obligatorio/por defecto positivo (`quantum >= 1`); validar con `SchedulerTypeError` / `SchedulerValueError` (rechazar `bool` y `<= 0`).
- **Ciclo de quantum:**
  - Al despachar un proceso con `next(tick)`, reiniciar el contador de ticks consumidos del *quantum* a `0`.
  - En `on_tick(current, tick)`: si `current` no es `None`, incrementar los ticks consumidos en el *quantum* actual.
  - En `should_preempt(current, tick)`: devolver `True` cuando `current` ha alcanzado/agotado el `quantum` (y haya procesos en `READY` o según política documentada; documentar exactamente qué ocurre si `READY` está vacía).
  - Documentar claramente cuándo el motor debe reencolar (`add`) al proceso desalojado vs. cuando termina su ráfaga o se bloquea en E/S.

### C. `MLFQScheduler` (`mlfq.py`)
- **Estructura:** **3 colas** FIFO de prioridad decreciente (`Q0` máxima, `Q1` media, `Q2` baja).
- **Parámetros configurables y validados:**
  - `quantums: tuple[int, int, int]` (todos enteros positivos, p. ej. `(2, 4, 8)`).
  - `boost_interval: int` (entero positivo, p. ej. `20`): cada `boost_interval` ticks en `on_tick`, todos los procesos en `Q1` y `Q2` suben a `Q0` (y se reinicia su nivel/quantum) para prevenir inanición.
- **Reglas de movimiento entre colas:**
  - Todo proceso nuevo entra a `Q0` (o conserva su nivel registrado si fue desalojado por otro de mayor prioridad sin agotar quantum; documentar el criterio).
  - Si agota el *quantum* de su nivel (`Q0 -> Q1`, `Q1 -> Q2`, en `Q2` permanece en `Q2` en Round Robin), desciende un nivel al reencolarse.
  - `next()` siempre selecciona de la cola no vacía de mayor nivel (`Q0` primero, luego `Q1`, luego `Q2`).
  - `should_preempt()` devuelve `True` si se agotó el *quantum* del nivel actual o si hay un proceso esperando en una cola de nivel estrictamente superior al del proceso `current`.

---

## 4. Plan de pruebas (cobertura objetivo >= 80 %)

1. **Pruebas unitarias por algoritmo (`test_priority.py`, `test_round_robin.py`, `test_mlfq.py`):**
   - **Validación de entradas:** `quantum <= 0`, `bool` como entero, `tick < 0`, `pid` duplicado, `remaining_burst == 0` al encolar, objetos que no cumplen `SchedulableProcess`.
   - **Cola vacía:** `next()`, `peek()`, `remove()` devolviendo `None`, `len == 0`, `is_empty() == True`.
   - **Round Robin:** rotación FIFO exacta, expiración exacta del `quantum`, reencolado al final, `remove(pid)` y `clear()` limpiando estado.
   - **Prioridad:** orden correcto no apropiativo, desalojo inmediato en modo apropiativo, desempate determinista, efecto de *aging* rescatando procesos de baja prioridad (*starvation*).
   - **MLFQ:** ingreso por `Q0`, descenso `Q0 -> Q1 -> Q2` al agotar quantum, desalojo cuando llega proceso a cola superior, y *boost* periódico devolviendo procesos a `Q0`.
2. **Casos de referencia resueltos a mano (`@pytest.mark.reference`):**
   - Trazas tick a tick calculadas a mano para `RoundRobinScheduler`, `PriorityScheduler` (con *aging*) y `MLFQScheduler`, verificando `waiting_time`, `turnaround_time`, `response_time` y `timeline` usando `Clock` y `MetricsCollector`.
3. **Coordinación de escenarios:**
   - Alinear con **E4-B** los parámetros esperados para escenarios `rr_quantum` y `starvation`, y con **E5-B** la secuencia exacta de llamadas (`on_tick` -> `should_preempt` -> `add`/`next`).

---

## 5. Estándares de calidad obligatorios

- **Python 3.12** con tipado estricto (`mypy` con `strict = true`, sin `Any` injustificado).
- **Estilo y lint:**
  - `ruff format src/os_process_engine/scheduling/priority.py src/os_process_engine/scheduling/round_robin.py src/os_process_engine/scheduling/mlfq.py src/os_process_engine/scheduling/__init__.py tests/scheduling/`
  - `ruff check .`
- **Pruebas:** `pytest` completo en verde y cobertura >= 80 % en tus módulos.
- **Documentación en código:** docstrings en español usando vocabulario de SO (PCB, ráfaga, quantum, *aging*, *preemption*, *starvation*, *context switch*).
- **Logging:** usar `logging.getLogger(__name__)`; prohibido usar `print` dentro de `src/os_process_engine/scheduling/`.
- **Commits:** formato Conventional Commits, por ejemplo:
  - `feat(scheduling): implementar RoundRobinScheduler con quantum configurable`
  - `feat(scheduling): implementar PriorityScheduler con aging`
  - `feat(scheduling): implementar MLFQScheduler de 3 colas con boost`
  - `test(scheduling): agregar pruebas unitarias y casos de referencia E2-B`

---

## 6. Documentación y preparación para la defensa

Al cerrar tu entrega, deja documentado (en docstrings y en la descripción del PR):
1. **Guía de integración para E5-B:** firma del constructor de cada planificador, orden esperado de llamadas por tick (`on_tick` y `should_preempt`), y qué debe hacer el motor cuando `should_preempt` retorna `True`.
2. **Preguntas clave de auditoría que debes saber responder:**
   - ¿Cómo evita `PriorityScheduler` y `MLFQScheduler` que un proceso caiga en inanición (*starvation*)?
   - ¿Qué impacto tiene elegir un `quantum` muy pequeño vs. muy grande en Round Robin respecto al *overhead* del *context switch* y al *response time*?
   - ¿Cómo garantizan tus planificadores determinismo ante empates de prioridad o llegada?

---

## 7. Checklist de ejecución paso a paso

- [ ] Confirmar/reservar la issue de **E2-B** con el coordinador.
- [ ] Verificar entorno local (`pytest`, `mypy`, `ruff check .` en verde antes de empezar).
- [ ] Implementar y probar `round_robin.py` + `test_round_robin.py`.
- [ ] Implementar y probar `priority.py` + `test_priority.py`.
- [ ] Implementar y probar `mlfq.py` + `test_mlfq.py`.
- [ ] Exportar las 3 clases en `scheduling/__init__.py` y agregar casos `@pytest.mark.reference`.
- [ ] Ejecutar validación completa: `ruff format <tus-archivos>`, `ruff check .`, `mypy`, `pytest`.
- [ ] Hacer commits limpios en `feat/e2-b-schedulers`, `git push -u origin feat/e2-b-schedulers` y abrir **Pull Request a `main`** pidiendo revisión a alguien de otra escuadra.

