"""Ventana de simulación de OS-ProcessEngine."""

from __future__ import annotations

from typing import override

from PySide6.QtCore import Qt, QTimer
from PySide6.QtGui import QBrush, QCloseEvent, QColor
from PySide6.QtWidgets import (
    QAbstractItemView,
    QComboBox,
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QLayout,
    QPushButton,
    QScrollArea,
    QSpinBox,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)

from os_process_engine.gui.advanced import AdvancedSettings
from os_process_engine.gui.gantt import GanttWidget
from os_process_engine.gui.simulation import (
    ALGORITHMS,
    SCENARIOS,
    create_engine,
)
from os_process_engine.gui.styles import ThemeName, get_app_styles
from os_process_engine.workloads.generator import (
    load_builtin_scenario,
)

_STATE_COLORS_DARK = {
    "NEW": "#94a3b8",
    "READY": "#60a5fa",
    "RUNNING": "#4ade80",
    "WAITING": "#fbbf24",
    "UNINTERRUPTIBLE_SLEEP": "#f87171",
    "SUSPENDED_READY": "#c084fc",
    "SUSPENDED_BLOCKED": "#c084fc",
    "TERMINATED": "#94a3b8",
}

_STATE_COLORS_LIGHT = {
    "NEW": "#475569",
    "READY": "#2563eb",
    "RUNNING": "#16a34a",
    "WAITING": "#d97706",
    "UNINTERRUPTIBLE_SLEEP": "#dc2626",
    "SUSPENDED_READY": "#9333ea",
    "SUSPENDED_BLOCKED": "#9333ea",
    "TERMINATED": "#64748b",
}


class MetricCard(QFrame):
    """Tarjeta reutilizable para mostrar un indicador."""

    def __init__(self, title: str) -> None:
        super().__init__()

        self.setObjectName("card")
        self.setMinimumHeight(64)

        caption = QLabel(title)
        caption.setObjectName("metricLabel")

        self.value = QLabel("0")
        self.value.setObjectName("metricValue")

        layout = QVBoxLayout(self)
        layout.setContentsMargins(12, 7, 12, 7)
        layout.setSpacing(2)

        layout.addWidget(caption)
        layout.addWidget(self.value)

    def set_value(self, value: str) -> None:
        """Actualiza el indicador."""
        self.value.setText(value)


class MainWindow(QWidget):
    """Página principal del simulador."""

    def __init__(self) -> None:
        super().__init__()

        self.setWindowTitle("OS-ProcessEngine")
        self.resize(1100, 660)
        self.setMinimumSize(640, 420)
        self.setStyleSheet(get_app_styles("dark"))

        self.algorithm = QComboBox()
        self.algorithm.addItems(list(ALGORITHMS))

        self.scenario = QComboBox()
        self.scenario.addItems(list(SCENARIOS))

        self.quantum = QSpinBox()
        self.quantum.setRange(1, 100)
        self.quantum.setValue(4)
        self.quantum.setKeyboardTracking(False)
        self.quantum.setToolTip("Solo configurable para Round Robin.")

        self.advanced = AdvancedSettings()

        self._create_controls()

        self.tick_card = MetricCard("Tick actual")
        self.cpu_card = MetricCard("Actividad de CPU")
        self.mode_card = MetricCard("Modo CPU")
        self.switch_card = MetricCard("Cambios de modo")
        self.ready_card = MetricCard("Procesos READY")
        self.blocked_card = MetricCard("Procesos bloqueados")

        self.utilization_card = MetricCard("Utilización CPU")
        self.overhead_card = MetricCard("Overhead")
        self.throughput_card = MetricCard("Throughput")
        self.completed_card = MetricCard("Finalizados")

        self.performance_summary = QLabel()
        self.performance_summary.setWordWrap(True)

        self.gantt = GanttWidget()

        self.queue_status = QLabel()
        self.queue_status.setWordWrap(True)

        self.status = QLabel()
        self.status.setObjectName("status")
        self.status.setWordWrap(True)

        self._pids = self._scenario_pids()
        self.advanced.set_pids(self._pids)

        self._engine = create_engine(
            self.algorithm.currentText(),
            self.scenario.currentText(),
            quantum=self.quantum.value(),
            options=self.advanced.options(),
        )

        self.process_table = self._create_process_table()

        self.scroll_area = QScrollArea()
        self.scroll_area.setWidgetResizable(True)

        self.scroll_area.setFrameShape(QFrame.Shape.NoFrame)
        self._theme: ThemeName = "dark"

        self._build_layout()
        self._connect_signals()
        self._refresh()

    def _create_controls(self) -> None:
        """Prepara los controles de reproducción."""
        self.run_button = QPushButton("Ejecutar")
        self.pause_button = QPushButton("Pausar")
        self.step_button = QPushButton("Avanzar un tick")
        self.reset_button = QPushButton("Reiniciar")

        for button in (
            self.pause_button,
            self.step_button,
            self.reset_button,
        ):
            button.setObjectName("secondary")

        self.speed = QSpinBox()
        self.speed.setRange(50, 2000)
        self.speed.setSingleStep(50)
        self.speed.setValue(350)
        self.speed.setSuffix(" ms/tick")
        self.speed.setKeyboardTracking(False)

        self.speed.setToolTip("Menos milisegundos significa una ejecución visual más rápida.")

        self.speed.setMinimumHeight(32)

        self.timer = QTimer(self)
        self.timer.setInterval(self.speed.value())

    def _scenario_pids(self) -> tuple[int, ...]:
        """Obtiene los PID del escenario seleccionado."""
        scenario = load_builtin_scenario(self.scenario.currentText())

        return tuple(sorted(spec.pid for spec in scenario.build_processes()))

    @staticmethod
    def _create_process_table() -> QTableWidget:
        """Construye una tabla de consulta del PCB."""
        table = QTableWidget(0, 8)

        table.setHorizontalHeaderLabels(
            [
                "PID",
                "Estado",
                "Prioridad",
                "CPU rest.",
                "E/S pend.",
                "Espera",
                "Inicio",
                "Fin",
            ]
        )

        table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)

        table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)

        table.setAlternatingRowColors(True)

        table.verticalHeader().setVisible(False)
        table.verticalHeader().setDefaultSectionSize(28)

        header = table.horizontalHeader()

        header.setStretchLastSection(False)
        header.setMinimumSectionSize(60)

        header.setSectionResizeMode(QHeaderView.ResizeMode.Stretch)

        header.setSectionResizeMode(
            0,
            QHeaderView.ResizeMode.ResizeToContents,
        )

        header.setSectionResizeMode(
            1,
            QHeaderView.ResizeMode.ResizeToContents,
        )

        return table

    def _build_layout(self) -> None:
        """Organiza los componentes en un área desplazable."""
        root = QVBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)

        root.addWidget(self.scroll_area)

        content = QWidget()
        content.setObjectName("page")

        layout = QVBoxLayout(content)

        layout.setContentsMargins(16, 10, 16, 14)
        layout.setSpacing(8)

        layout.setSizeConstraint(QLayout.SizeConstraint.SetMinimumSize)

        title = QLabel("Simulación de procesos")
        title.setObjectName("title")

        layout.addWidget(title)
        layout.addWidget(self._build_configuration())
        layout.addLayout(self._build_playback_controls())
        layout.addWidget(self.status)
        layout.addLayout(self._build_metrics())
        layout.addWidget(self._build_performance_panel())
        layout.addWidget(self._build_process_panel())
        layout.addWidget(self._build_queue_panel())

        layout.addStretch()

        self.scroll_area.setWidget(content)

    def _build_playback_controls(self) -> QHBoxLayout:
        """Agrupa reproducción y velocidad en una sola fila."""
        controls = QHBoxLayout()
        controls.setSpacing(6)

        controls.addWidget(self.run_button)
        controls.addWidget(self.pause_button)
        controls.addWidget(self.step_button)
        controls.addWidget(self.reset_button)

        controls.addStretch()

        speed_label = QLabel("Intervalo visual:")
        speed_label.setBuddy(self.speed)

        controls.addWidget(speed_label)
        controls.addWidget(self.speed)

        return controls

    def _build_configuration(self) -> QFrame:
        """Construye la configuración básica y avanzada."""
        panel = QFrame()
        panel.setObjectName("panel")

        layout = QVBoxLayout(panel)

        layout.setContentsMargins(12, 9, 12, 9)
        layout.setSpacing(6)

        heading = QLabel("Configuración de la simulación")
        heading.setObjectName("panelTitle")

        layout.addWidget(heading)

        grid = QGridLayout()
        grid.setHorizontalSpacing(10)
        grid.setVerticalSpacing(4)

        fields = (
            ("Algoritmo", self.algorithm),
            ("Escenario", self.scenario),
            ("Quantum (ticks)", self.quantum),
        )

        for column, (caption, control) in enumerate(fields):
            label = QLabel(caption)
            label.setBuddy(control)

            control.setMinimumHeight(32)

            grid.addWidget(label, 0, column)
            grid.addWidget(control, 1, column)

            grid.setColumnStretch(
                column,
                2 if column < 2 else 1,
            )

        layout.addLayout(grid)

        advanced_button = QPushButton("Configuración avanzada")

        advanced_button.setObjectName("secondary")
        advanced_button.setCheckable(True)
        advanced_button.setChecked(False)

        advanced_button.toggled.connect(self.advanced.setVisible)

        layout.addWidget(advanced_button)
        layout.addWidget(self.advanced)

        self.advanced.hide()

        return panel

    def _build_metrics(self) -> QGridLayout:
        """Distribuye los seis indicadores del estado actual."""
        grid = QGridLayout()
        grid.setSpacing(6)

        cards = (
            self.tick_card,
            self.cpu_card,
            self.mode_card,
            self.switch_card,
            self.ready_card,
            self.blocked_card,
        )

        for index, card in enumerate(cards):
            grid.addWidget(
                card,
                index // 3,
                index % 3,
            )

        for column in range(3):
            grid.setColumnStretch(column, 1)

        return grid

    def _build_performance_panel(self) -> QFrame:
        """Construye los indicadores de rendimiento y el Gantt."""
        panel = QFrame()
        panel.setObjectName("panel")

        layout = QVBoxLayout(panel)

        layout.setContentsMargins(12, 9, 12, 9)
        layout.setSpacing(6)

        heading = QLabel("Rendimiento de la simulación")
        heading.setObjectName("panelTitle")

        layout.addWidget(heading)

        metrics = QGridLayout()
        metrics.setSpacing(6)

        cards = (
            self.utilization_card,
            self.overhead_card,
            self.throughput_card,
            self.completed_card,
        )

        for column, card in enumerate(cards):
            metrics.addWidget(card, 0, column)
            metrics.setColumnStretch(column, 1)

        layout.addLayout(metrics)
        layout.addWidget(self.performance_summary)

        gantt_title = QLabel("Diagrama de Gantt en tiempo real")
        gantt_title.setObjectName("panelTitle")

        layout.addWidget(gantt_title)
        layout.addWidget(self.gantt)

        legend = QLabel(
            "Naranja: cambio de contexto (CS)  |  Gris: CPU ociosa  |  Otros colores: procesos"
        )

        legend.setObjectName("subtitle")
        legend.setWordWrap(True)

        layout.addWidget(legend)

        return panel

    def _build_process_panel(self) -> QFrame:
        """Construye el panel de procesos."""
        panel = QFrame()
        panel.setObjectName("panel")

        layout = QVBoxLayout(panel)

        layout.setContentsMargins(12, 9, 12, 9)
        layout.setSpacing(6)

        heading = QLabel("Monitor de procesos · PCB")
        heading.setObjectName("panelTitle")

        layout.addWidget(heading)
        layout.addWidget(self.process_table)

        return panel

    def _build_queue_panel(self) -> QFrame:
        """Construye el panel de colas y transiciones."""
        panel = QFrame()
        panel.setObjectName("panel")

        layout = QVBoxLayout(panel)

        layout.setContentsMargins(12, 9, 12, 9)
        layout.setSpacing(5)

        heading = QLabel("Colas y estados del sistema")
        heading.setObjectName("panelTitle")

        layout.addWidget(heading)
        layout.addWidget(self.queue_status)

        return panel

    def _connect_signals(self) -> None:
        """Conecta los controles con las acciones."""
        self.run_button.clicked.connect(self._start)
        self.pause_button.clicked.connect(self._pause)

        self.timer.timeout.connect(self._advance)

        self.speed.valueChanged.connect(self.timer.setInterval)

        self.step_button.clicked.connect(self._advance)
        self.reset_button.clicked.connect(self._reset)

        self.algorithm.currentTextChanged.connect(self._reset)

        self.scenario.currentTextChanged.connect(self._reset)

        self.quantum.valueChanged.connect(self._reset)

        self.advanced.changed.connect(self._reset)

    def _start(self) -> None:
        """Inicia o continúa la reproducción automática."""
        if not self._engine.finished:
            self.timer.start()
            self._refresh()

    def _pause(self) -> None:
        """Detiene la reproducción conservando el estado."""
        self.timer.stop()

        self._refresh()

        if not self._engine.finished and self._engine.now > 0:
            self.status.setText("Simulación pausada")

    def _advance(self) -> None:
        """Avanza exactamente un tick."""
        if not self._engine.finished:
            self._engine.step()

        if self._engine.finished:
            self.timer.stop()

        self._refresh()

    def _reset(self) -> None:
        """Reinicia la simulación con la configuración actual."""
        self.timer.stop()

        self._pids = self._scenario_pids()
        self.advanced.set_pids(self._pids)

        self._engine = create_engine(
            self.algorithm.currentText(),
            self.scenario.currentText(),
            quantum=self.quantum.value(),
            options=self.advanced.options(),
        )

        self._refresh()

    @staticmethod
    def _format_pids(pids: tuple[int, ...]) -> str:
        """Representa una cola mediante sus PID."""
        return ", ".join(f"P{pid}" for pid in pids) or "Vacía"

    def _refresh_process_table(self) -> None:
        """Actualiza los PCB y las métricas de espera."""
        table = self.process_table

        if table.rowCount() != len(self._pids):
            table.setRowCount(len(self._pids))

            table.setFixedHeight(44 + min(len(self._pids), 6) * 28)

        for row, pid in enumerate(self._pids):
            pcb = self._engine.process(pid)

            values = (
                str(pid),
                pcb.state.value,
                str(pcb.priority),
                str(pcb.remaining_burst),
                str(pcb.pending_io_ticks),
                str(self._engine.waiting_ticks_for(pid)),
                "-" if pcb.start_tick is None else str(pcb.start_tick),
                "-" if pcb.finish_tick is None else str(pcb.finish_tick),
            )

            for column, value in enumerate(values):
                item = table.item(row, column)

                if item is None:
                    item = QTableWidgetItem()
                    table.setItem(row, column, item)

                item.setText(value)

                if column == 1:
                    palette = _STATE_COLORS_LIGHT if self._theme == "light" else _STATE_COLORS_DARK
                    default_color = "#0f172a" if self._theme == "light" else "#e2e8f0"
                    color = palette.get(
                        value,
                        default_color,
                    )

                    item.setForeground(QBrush(QColor(color)))

                else:
                    item.setTextAlignment(Qt.AlignmentFlag.AlignCenter)

    def set_theme(self, theme: ThemeName) -> None:
        """Actualiza la hoja de estilos, Gantt y tabla de procesos según el tema."""
        self._theme = theme
        self.setStyleSheet(get_app_styles(theme))
        self.gantt.set_theme(theme)
        self._refresh_process_table()

    def _refresh_performance(self) -> None:
        """Consulta las métricas y la traza del motor."""
        timeline, metrics = self._engine.live_snapshot()

        self.utilization_card.set_value(f"{metrics.cpu_utilization:.2f} %")

        self.overhead_card.set_value(f"{metrics.context_switch_overhead:.2f} %")

        self.throughput_card.set_value(f"{metrics.throughput:.4f}")

        self.completed_card.set_value(f"{metrics.completed_processes} / {len(self._pids)}")

        self.performance_summary.setText(
            f"CPU útil: {metrics.cpu_execution_ticks} ticks"
            f"  |  Contexto: {metrics.context_switch_ticks} ticks"
            f"  |  CPU ociosa: {metrics.idle_ticks} ticks"
        )

        self.gantt.set_timeline(timeline)

    def _refresh(self) -> None:
        """Actualiza la interfaz consultando el motor real."""
        engine = self._engine

        self.tick_card.set_value(str(engine.now))

        if engine.running_pid is not None:
            cpu = f"P{engine.running_pid}"

        elif engine.incoming_pid is not None:
            cpu = f"CS → P{engine.incoming_pid}"

        else:
            cpu = "IDLE"

        self.cpu_card.set_value(cpu)

        self.mode_card.set_value(engine.cpu_mode.value)

        self.switch_card.set_value(str(engine.mode_switches))

        self.ready_card.set_value(str(len(engine.ready_pids)))

        self.blocked_card.set_value(str(len(engine.blocked_pids)))

        last = engine.last_mode_transition

        transition = (
            "Ninguna"
            if last is None
            else (
                f"{last.from_mode.value} → "
                f"{last.to_mode.value}"
                f" | {last.reason}"
                f" | P{last.pid}"
                f" | Tick {last.tick}"
            )
        )

        self.queue_status.setText(
            f"Cola READY: {self._format_pids(engine.ready_pids)}\n"
            f"Bloqueados: {self._format_pids(engine.blocked_pids)}\n"
            f"Suspendidos: {self._format_pids(engine.suspended_pids)}\n"
            f"Última transición: {transition}\n"
            f"Alertas watchdog: {self._format_pids(engine.d_state_alerts)}"
        )

        self._refresh_process_table()
        self._refresh_performance()
        self._refresh_controls()

    def _refresh_controls(self) -> None:
        """Sincroniza los controles con la ejecución."""
        engine = self._engine

        playing = self.timer.isActive()

        self.algorithm.setEnabled(not playing)
        self.scenario.setEnabled(not playing)

        self.advanced.setEnabled(not playing)

        self.advanced.set_priority_enabled(self.algorithm.currentText() == "Priority")

        self.quantum.setEnabled(not playing and self.algorithm.currentText() == "Round Robin")

        self.run_button.setEnabled(not playing and not engine.finished)

        self.run_button.setText(
            "Continuar" if engine.now > 0 and not engine.finished else "Ejecutar"
        )

        self.pause_button.setEnabled(playing)

        self.step_button.setEnabled(not playing and not engine.finished)

        if engine.finished:
            self.status.setText("Simulación finalizada")

        elif playing:
            self.status.setText("Simulación en ejecución automática")

        elif engine.now == 0:
            self.status.setText("Configuración preparada · Tick 0")

        else:
            self.status.setText("Simulación en curso")

    @override
    def closeEvent(self, event: QCloseEvent) -> None:
        """Detiene el reloj al cerrar la ventana."""
        self.timer.stop()

        super().closeEvent(event)
