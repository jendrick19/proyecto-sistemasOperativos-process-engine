
# OS-ProcessEngine

Motor de abstracción, planificación de CPU y rendimiento de procesos.

**Proyecto Integrador de la Unidad I — Sistemas Operativos**

## 1. Descripción

OS-ProcessEngine es un simulador modular del subsistema de gestión de procesos de un sistema operativo.

Permite estudiar el ciclo de vida de los procesos, comparar algoritmos de planificación, analizar métricas de rendimiento, representar cambios de contexto y demostrar mecanismos reales de comunicación interprocesos.

El proyecto combina una simulación determinista basada en ticks con una demostración multiproceso que utiliza recursos del sistema operativo anfitrión.

## 2. Características principales

- Bloques de Control de Proceso (PCB).
- Tabla de procesos y relaciones padre-hijo.
- Estados y transiciones inspirados en POSIX.
- Modos de ejecución USER y KERNEL.
- Simulación de llamadas al sistema.
- Seis algoritmos de planificación de CPU.
- Planificación a mediano plazo.
- Medición del costo de cambio de contexto.
- Generación reproducible de cargas CPU-bound e I/O-bound.
- Comunicación IPC mediante pipes y memoria compartida.
- Sincronización mediante mutex y semáforos.
- Dashboard interactivo de terminal.
- Interfaz gráfica de escritorio con PySide6.
- Simulación visual, Gantt dinámico y monitor PCB.
- Comparación gráfica de los seis algoritmos.
- Demostración IPC y exportaciones desde la GUI.
- Reportes de rendimiento, CSV y gráficas PNG.
- Pruebas automatizadas e integración continua.

## 3. Arquitectura

```mermaid
flowchart TD
    CLI[CLI y Dashboard - E5] --> ENGINE[SimulationEngine - E5]
    GUI[Interfaz grafica - PySide6] --> ENGINE
    GUI --> IPC
    GUI --> REPORT
    WORKLOAD[Cargas y escenarios - E4] --> ENGINE
    ENGINE --> CORE[PCB, estados y tabla - E1]
    ENGINE --> SYSCALL[CPUContext y SyscallHandler - E1]
    SYSCALL --> CORE
    ENGINE --> SCHED[Planificadores - E2]
    ENGINE --> DISP[Dispatcher - E2]
    ENGINE --> MEDIUM[Planificador mediano plazo - E2]
    ENGINE --> METRICS[MetricsCollector - E4]
    METRICS --> REPORT[Reportes, CSV y graficas - E4]
    CLI --> IPC[Demostracion IPC real - E3]
    IPC --> PIPE[PipeChannel]
    IPC --> BUFFER[SharedBuffer]
    BUFFER --> SYNC[Mutex y semaforos]
```

### Organización de módulos

| Módulo | Escuadra | Responsabilidad |
|---|---|---|
| core/ | E1 | PCB, estados, tabla de procesos, modos y syscalls |
| scheduling/ | E2 | Planificación, dispatcher y suspensión |
| ipc/ | E3 | Pipes, memoria compartida y sincronización |
| workloads/ | E4 | Generadores de procesos y escenarios |
| metrics/ | E4 | Métricas, reportes y gráficas |
| engine.py | E5 | Orquestación de la simulación |
| cli/ | E5 | Interfaz de terminal y dashboard |
| gui/ | E5 | Interfaz gráfica, comparación, IPC y exportaciones |
| tests/ | Todas | Pruebas automatizadas |

## 4. Tecnologías

- Python 3.12.
- Typer: interfaz de línea de comandos.
- Rich: tablas y dashboard en tiempo real.
- PySide6: interfaz gráfica de escritorio.
- Matplotlib: gráficas de rendimiento.
- Multiprocessing: procesos reales, pipes y memoria compartida.
- Pytest e Hypothesis: pruebas automatizadas.
- Ruff y Mypy: calidad de código y tipado.
- GitHub Actions: integración continua.

## 5. Instalación

### Requisitos

- Python 3.12.
- Git.
- Windows o Linux.

### Windows

```powershell
git clone https://github.com/jendrick19/proyecto-sistemasOperativos-process-engine.git
cd proyecto-sistemasOperativos-process-engine
py -3.12 -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -e ".[dev,gui]"
pre-commit install
```

### Linux

```bash
git clone https://github.com/jendrick19/proyecto-sistemasOperativos-process-engine.git
cd proyecto-sistemasOperativos-process-engine
python3.12 -m venv .venv
source .venv/bin/activate
python -m pip install -e ".[dev,gui]"
pre-commit install
```

### Verificar la instalación

```bash
osengine version
osengine --help
```

### Ejecutar la interfaz gráfica

```bash
python -m os_process_engine.gui.main
```

La aplicación dispone de tres secciones:

- Simulación: planificación, PCB, métricas y Gantt dinámico.
- Comparación: evaluación gráfica de los seis algoritmos.
- IPC: demostraciones reales de comunicación interprocesos.

Las tres secciones permiten exportar sus resultados.

La interfaz gráfica es opcional. Para utilizar únicamente
la terminal se puede instalar el proyecto mediante:

```bash
python -m pip install -e .
```

Consulta la [guía completa de la interfaz gráfica](docs/GUI.md).

## 6. Algoritmos de planificación

| Algoritmo | Identificador | Funcionamiento |
|---|---|---|
| First Come First Served | fcfs | Orden de llegada |
| Shortest Job First | sjf | Menor ráfaga de CPU |
| Shortest Remaining Time First | srtf | Menor tiempo restante |
| Round Robin | rr | Turnos mediante quantum |
| Priority | priority | Prioridad y aging configurable |
| Multilevel Feedback Queue | mlfq | Colas multinivel con realimentación |

## 7. Escenarios disponibles

| Escenario | Propósito |
|---|---|
| convoy | Evaluar el efecto convoy |
| rr_quantum | Analizar quantum y cambios de contexto |
| starvation | Demostrar la gestión de inanición |
| stress | Evaluar cargas masivas |

También se pueden cargar escenarios personalizados mediante archivos TOML.

## 8. Ejecución y demostraciones

### Efecto convoy

```bash
osengine run --algo fcfs --scenario convoy
osengine run --algo sjf --scenario convoy
```

### Comparación de algoritmos

```bash
osengine compare --scenario convoy
```

### Round Robin

```bash
osengine run --algo rr --scenario rr_quantum --quantum 1
osengine run --algo rr --scenario rr_quantum --quantum 4
osengine run --algo rr --scenario rr_quantum --quantum 8
```

### Dashboard en vivo

```bash
osengine run --algo fcfs --scenario convoy --live --delay 0.5
```

El dashboard muestra:

- Tick actual.
- Algoritmo de planificación.
- Proceso en ejecución.
- CPU ociosa y cambios de contexto.
- Cola READY.
- Procesos bloqueados y suspendidos.
- Estados de los procesos.
- Ráfagas de CPU y E/S pendientes.
- Tiempo de espera acumulado.
- Modo actual de CPU.
- Última transición USER/KERNEL.

### Costo del cambio de contexto

```bash
osengine run --algo fcfs --scenario convoy --cs-cost 2
```

### Gestión de inanición

```bash
osengine run --algo priority --scenario starvation --aging 1 --preemptive
```

### Estado D y watchdog

```bash
osengine run --algo rr --scenario rr_quantum --quantum 4 --uninterruptible 2 --d-alert 3 --live --delay 0.5
```

Los procesos en estado UNINTERRUPTIBLE_SLEEP permanecen bloqueados hasta completar su E/S.

El watchdog detecta esperas prolongadas y registra alertas sin desbloquear artificialmente el proceso.

### Planificación a mediano plazo

```bash
osengine run --algo fcfs --scenario convoy --max-ready 1 --live --delay 0.5
```

El planificador suspende procesos READY cuando se supera el límite configurado y los reanuda cuando existe espacio disponible.

### Llamadas al sistema

```bash
osengine run --algo rr --scenario rr_quantum --quantum 4 --show-syscalls
```

El motor ejecuta READ y EXIT, registrando las transiciones entre los modos USER y KERNEL.

El módulo SyscallHandler también implementa FORK, EXEC, WAIT, KILL y WRITE, disponibles para pruebas y demostraciones independientes.

### Comunicación interprocesos

```bash
osengine ipc-demo --producers 3 --consumers 2 --items 1000 --capacity 8
```

La demostración utiliza procesos reales del sistema operativo, memoria compartida, pipes, mutex y semáforos.

El reporte comprueba mensajes enviados, recibidos, duplicados, perdidos, confirmaciones e integridad de los datos.

### Pruebas de estrés

```bash
osengine stress --count 1000 --kind mixed --algo rr --seed 42
```

Tipos de carga disponibles:

- cpu_bound
- io_bound
- mixed

## 9. Métricas de rendimiento

| Métrica | Definición |
|---|---|
| Turnaround | Finalización menos llegada |
| Response Time | Primera ejecución menos llegada |
| Waiting Time | Espera en READY, incluyendo el costo de despacho del proceso entrante |
| CPU Utilization | CPU útil / tiempo total × 100 |
| Throughput | Procesos finalizados / tiempo total |
| Overhead | Ticks de cambio de contexto / tiempo total × 100 |

La relación temporal de cada proceso es:

Retorno = CPU + E/S + Espera + Suspensión

El motor distingue el tiempo de CPU útil, CPU ociosa y cambio de contexto.

El costo real del cambio de contexto se mide en nanosegundos y se presenta independientemente de su costo simulado en ticks.

## 10. Exportación de resultados

### Reportes CSV y diagrama de Gantt

```bash
osengine run --algo rr --scenario rr_quantum --quantum 4 --export-dir outputs/rr
```

Archivos generados:

- processes.csv
- system.csv
- gantt.png

### Gráfica comparativa

```bash
osengine compare --scenario convoy --export-png outputs/comparison.png
```

## 11. Casos de referencia

### Efecto convoy sin costo de contexto

Tres procesos llegan en el tick 0 con ráfagas de CPU de 10, 2 y 2 ticks.

| Indicador | FCFS | SJF |
|---|---:|---:|
| Tiempo total | 14 | 14 |
| Espera promedio | 7.33 | 2.00 |
| Retorno promedio | 12.00 | 6.67 |
| Utilización CPU | 100 % | 100 % |

### FCFS con costo de contexto de 2 ticks

| Indicador | Resultado |
|---|---:|
| Tiempo total | 18 ticks |
| CPU útil | 14 ticks |
| Cambios de contexto | 2 |
| Ticks de sobrecarga | 4 |
| Utilización CPU | 77.78 % |
| Overhead | 22.22 % |

## 12. Calidad y pruebas

```bash
ruff check .
ruff format --check .
mypy
pytest
pre-commit run --all-files
```

La suite incluye pruebas unitarias, integración, casos de referencia, validación de entradas, concurrencia, integridad IPC y limpieza de recursos.

Validación local registrada en Windows tras completar la interfaz gráfica:

- 508 pruebas aprobadas.
- 36 pruebas de interfaz gráfica.
- 97 % de cobertura general.
- 100 % de cobertura del motor.
- 100 % de cobertura de CPUContext.
- 98 % de cobertura del dashboard.

GitHub Actions verifica automáticamente el proyecto en Windows y Ubuntu.

## 13. Alcance y limitaciones

OS-ProcessEngine es una herramienta educativa, no un kernel real.

- Las ráfagas de CPU y E/S se representan mediante ticks simulados.
- Las transiciones USER/KERNEL son abstracciones de software, no cambios físicos del nivel de privilegio del procesador.
- READ y EXIT se integran automáticamente en el ciclo del motor.
- Las demás syscalls se implementan en el módulo especializado.
- Las syscalls no agregan ticks adicionales al modelo.
- La planificación a mediano plazo representa suspensión lógica de procesos READY, no intercambio físico de memoria.
- La demostración IPC utiliza procesos y mecanismos reales del sistema operativo, de forma independiente del planificador simulado.
- El proyecto dispone de una interfaz de terminal y una interfaz gráfica opcional.
- La GUI está orientada a escenarios pequeños; las cargas masivas pueden ejecutarse desde la terminal.
- Las pruebas de concurrencia y recursos aportan evidencia de estabilidad dentro de las condiciones evaluadas.

## 14. Documentación técnica

- [Plan del proyecto](docs/PLAN_PROYECTO.md)
- [Guía de integración del motor](docs/INTEGRACION_E5_B.md)
- [Guía de la interfaz gráfica](docs/GUI.md)
- [Normas de contribución](CONTRIBUTING.md)

## 15. Desarrollo colaborativo

El proyecto se organiza en cinco escuadras especializadas: núcleo, planificación, IPC, métricas e integración.

Las modificaciones se gestionan mediante ramas independientes, commits convencionales, Pull Requests y verificaciones automatizadas de calidad.

Proyecto académico — Sistemas Operativos, Unidad I.
