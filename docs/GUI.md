
# OS-ProcessEngine — Interfaz gráfica de escritorio

La interfaz gráfica de OS-ProcessEngine permite ejecutar,
visualizar y comparar simulaciones de planificación de procesos,
así como realizar demostraciones reales de comunicación
interprocesos.

La aplicación está desarrollada con Python y PySide6 y reutiliza
los módulos existentes del motor de simulación.

## 1. Requisitos

- Python 3.12.
- Git.
- Windows o Linux con entorno gráfico.
- Dependencias especificadas en pyproject.toml.

## 2. Instalación

Clonar el repositorio:

    git clone https://github.com/jendrick19/proyecto-sistemasOperativos-process-engine.git

    cd proyecto-sistemasOperativos-process-engine

### Windows (PowerShell)

Crear y activar el entorno virtual:

    python -m venv .venv
    .\.venv\Scripts\Activate.ps1

Instalar las dependencias:

    python -m pip install -e ".[gui]"

### Linux

Crear y activar el entorno virtual:

    python3.12 -m venv .venv
    source .venv/bin/activate

Instalar las dependencias:

    python -m pip install -e ".[gui]"

Para desarrollo y ejecución de pruebas, utilizar:

    python -m pip install -e ".[dev,gui]"

## 3. Ejecutar la aplicación gráfica

Desde la raíz del repositorio y con el entorno virtual activo:

    python -m os_process_engine.gui.main

La aplicación dispone de tres secciones principales:

- Simulación.
- Comparación.
- IPC.

La interfaz de terminal sigue disponible mediante:

    osengine --help

## 4. Simulación de procesos

Permite configurar y ejecutar los siguientes algoritmos:

- FCFS.
- SJF.
- SRTF.
- Priority.
- Round Robin.
- MLFQ.

Escenarios disponibles desde la interfaz:

- convoy: permite analizar el efecto convoy.
- rr_quantum: permite estudiar el quantum y el costo de contexto.
- starvation: permite estudiar la inanición y el aging.

### Controles de ejecución

- Ejecutar: inicia o continúa la simulación automática.
- Pausar: detiene temporalmente la ejecución.
- Avanzar un tick: ejecuta un paso del reloj simulado.
- Reiniciar: restaura la simulación con la configuración actual.
- Intervalo visual: controla la velocidad de reproducción.

El intervalo visual no modifica las métricas del motor ni el
tiempo simulado.

### Configuración avanzada

- Costo de contexto:
  - -1: utiliza el valor del escenario.
  - 0: elimina el costo simulado.
  - Valor positivo: establece los ticks de cada cambio.

- Aging:
  - -1: utiliza el valor del escenario.
  - 0: desactiva el envejecimiento.
  - Valor positivo: establece su intervalo.
  - Disponible para Priority.

- Límite READY:
  - 0: desactiva el límite.
  - Valor positivo: habilita la suspensión lógica de procesos
    cuando se supera la capacidad de READY.

- PID con E/S en estado D:
  - Permite seleccionar un proceso para realizar su E/S
    en estado UNINTERRUPTIBLE_SLEEP.

- Umbral watchdog:
  - 0: desactiva las alertas.
  - Valor positivo: establece el umbral de bloqueo.

- Priority apropiativo:
  - Permite el desalojo por prioridad.

El quantum configurable está disponible para Round Robin.
MLFQ utiliza sus propios quantums por nivel.

### Indicadores y visualizaciones

La sección muestra:

- Reloj simulado.
- Actividad de CPU.
- Modo USER o KERNEL.
- Cambios de modo.
- Procesos READY, bloqueados y suspendidos.
- Monitor PCB.
- Utilización de CPU.
- Throughput.
- Overhead de cambios de contexto.
- Procesos finalizados.
- Diagrama de Gantt dinámico.
- Última transición de modo.
- Alertas del watchdog.

Los indicadores se obtienen directamente del motor.

## 5. Comparación de algoritmos

Esta sección ejecuta los seis algoritmos utilizando una misma
carga de procesos y un mismo costo de contexto.

Permite configurar:

- Escenario.
- Quantum de Round Robin.
- Costo de cambio de contexto.

Los resultados incluyen:

- Tiempo total.
- Espera promedio.
- Retorno promedio.
- Respuesta promedio.
- Utilización de CPU.
- Throughput.
- Overhead.
- Cantidad de cambios de contexto.

También se generan seis gráficas comparativas utilizando
el módulo de visualización existente.

No existe un algoritmo universalmente superior. Los resultados
dependen de la carga y del indicador seleccionado.

## 6. Comunicación interprocesos (IPC)

Esta sección ejecuta una demostración real de productores
y consumidores mediante multiprocessing.

Utiliza:

- Procesos independientes del sistema operativo.
- Memoria compartida.
- Pipes.
- Mutex.
- Semáforos.

Parámetros configurables:

- Cantidad de productores.
- Cantidad de consumidores.
- Mensajes por productor.
- Capacidad del búfer.
- Timeout.

Los resultados permiten verificar:

- Mensajes enviados y recibidos.
- Mensajes únicos.
- Duplicados.
- Mensajes perdidos.
- Confirmaciones mediante pipes.
- Procesos huérfanos terminados.
- Duración real.
- Integridad de la comunicación.

El coordinador se ejecuta en un hilo de Qt para mantener
la interfaz disponible mientras trabajan los procesos.

La aplicación impide el cierre normal de la ventana mientras
la demostración IPC está en ejecución.

## 7. Exportación de resultados

El botón Exportar resultados guarda los resultados de la
sección activa una vez finalizada su ejecución.

### Simulación

- processes.csv
- system.csv
- gantt.png
- syscalls.csv
- suspension.csv

### Comparación

- comparison.csv
- comparison.png

### IPC

- ipc.csv

Cada exportación genera una carpeta independiente con
un identificador único dentro de la ubicación seleccionada.

## 8. Demostraciones recomendadas

### Efecto convoy

- Algoritmo: FCFS.
- Escenario: convoy.
- Costo de contexto: 0.
- Límite READY: 0.

Resultado de referencia:

- Tiempo total: 14 ticks.
- Espera promedio: 7.33 ticks.

Comparar con SJF:

- Tiempo total: 14 ticks.
- Espera promedio: 2 ticks.

### Round Robin

- Escenario: rr_quantum.
- Quantum: 4.
- Costo de contexto: 1.
- Límite READY: 0.

Resultado de referencia:

- Tiempo total: 31 ticks.
- CPU útil: 24 ticks.
- Costo acumulado de contexto: 7 ticks.
- Utilización: 77.42 %.
- Overhead: 22.58 %.

### Planificación a mediano plazo

- Algoritmo: FCFS.
- Escenario: convoy.
- Costo de contexto: 0.
- Límite READY: 1.

Avanzar un tick y observar el proceso P3 en
SUSPENDED_READY.

### Estado D y watchdog

- Algoritmo: Round Robin.
- Escenario: rr_quantum.
- Quantum: 4.
- Costo de contexto: 1.
- Límite READY: 0.
- PID con E/S en estado D: 2.
- Umbral watchdog: 3.

Observar el bloqueo ininterrumpible y la alerta generada
sin desbloquear artificialmente el proceso.

### Comunicación IPC

- Productores: 4.
- Consumidores: 4.
- Mensajes por productor: 5000.
- Capacidad del búfer: 4.
- Timeout: 20 segundos.

Resultado esperado:

- Mensajes enviados: 20000.
- Mensajes recibidos: 20000.
- Duplicados: 0.
- Perdidos: 0.
- Confirmaciones por Pipe: 8.
- Integridad: OK.

La duración real depende del equipo y de la carga del sistema.

## 9. Arquitectura gráfica

    gui/
        __init__.py
        advanced.py
        comparison.py
        exports.py
        gantt.py
        ipc_page.py
        main.py
        simulation.py
        styles.py
        window.py

La interfaz gráfica constituye una capa de presentación.

No reemplaza los algoritmos de planificación, la máquina de
estados, las métricas ni los mecanismos IPC.

## 10. Validación

Instalar las dependencias de desarrollo y GUI:

    python -m pip install -e ".[dev,gui]"

Ejecutar las verificaciones:

    python -m ruff check .
    python -m ruff format --check .
    python -m mypy
    python -m pytest

Para ejecutar únicamente las pruebas gráficas:

    python -m pytest tests/gui -v

## 11. Alcance y limitaciones

- La planificación utiliza una CPU simulada y un reloj discreto.
- IPC utiliza procesos reales independientes del motor simulado.
- READ y EXIT están integradas automáticamente en el motor.
- Las demás syscalls están implementadas y probadas de manera
  independiente.
- La planificación a mediano plazo modela suspensión lógica,
  no intercambio físico de memoria hacia disco.
- Las transiciones USER/KERNEL son eventos instantáneos del
  modelo y no agregan ticks de ejecución.
- El panel IPC muestra resultados finales, no el contenido
  instantáneo de la memoria compartida.
- Las comparaciones gráficas están orientadas a los escenarios
  pequeños disponibles desde la interfaz.
- Las cargas masivas del motor también pueden ejecutarse
  mediante la interfaz de terminal.
