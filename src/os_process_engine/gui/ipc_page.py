"""Interfaz gráfica de la demostración IPC."""

from __future__ import annotations

from dataclasses import dataclass
from typing import override

from PySide6.QtCore import QThread
from PySide6.QtWidgets import (
    QFrame,
    QGridLayout,
    QLabel,
    QPushButton,
    QScrollArea,
    QSpinBox,
    QVBoxLayout,
    QWidget,
)

from os_process_engine.gui.window import MetricCard
from os_process_engine.ipc import IPCDemoResult, run_ipc_demo


@dataclass(frozen=True, slots=True)
class IPCOptions:
    """Configuración de una demostración IPC."""

    producers: int = 3
    consumers: int = 2
    items: int = 1000
    capacity: int = 8
    timeout: int = 20


class IPCWorker(QThread):
    """Ejecuta el coordinador IPC fuera del hilo gráfico."""

    def __init__(
        self,
        options: IPCOptions,
        parent: QWidget,
    ) -> None:
        super().__init__(parent)

        self.options = options
        self.result: IPCDemoResult | None = None
        self.error: str | None = None

    @override
    def run(self) -> None:
        """Ejecuta la demostración real de productores y consumidores."""
        try:
            self.result = run_ipc_demo(
                producers=self.options.producers,
                consumers=self.options.consumers,
                items_per_producer=self.options.items,
                capacity=self.options.capacity,
                timeout=float(self.options.timeout),
            )

        except Exception as exc:
            self.error = f"{type(exc).__name__}: {exc}"


class IPCPage(QWidget):
    """Página de comunicación interprocesos."""

    def __init__(self) -> None:
        super().__init__()

        self._worker: IPCWorker | None = None
        self.result: IPCDemoResult | None = None

        self.producers = self._spinbox(1, 8, 3)
        self.consumers = self._spinbox(1, 8, 2)
        self.items = self._spinbox(1, 20000, 1000)
        self.capacity = self._spinbox(1, 1024, 8)
        self.timeout = self._spinbox(1, 120, 20)

        self.expected = QLabel()
        self.expected.setObjectName("subtitle")

        self.run_button = QPushButton("Ejecutar demostración IPC")
        self.run_button.setMinimumHeight(38)

        self.status = QLabel("Configure los parámetros para comenzar.")
        self.status.setObjectName("status")
        self.status.setWordWrap(True)

        self.sent_card = MetricCard("Mensajes enviados")
        self.received_card = MetricCard("Mensajes recibidos")
        self.duplicates_card = MetricCard("Duplicados")
        self.missing_card = MetricCard("Perdidos")
        self.acks_card = MetricCard("Confirmaciones por Pipe")
        self.integrity_card = MetricCard("Integridad")

        self.details = QLabel()
        self.details.setWordWrap(True)

        self._build_layout()
        self._connect_signals()
        self._configuration_changed()

    @property
    def is_busy(self) -> bool:
        """Indica si existe una ejecución IPC pendiente de finalizar."""
        return self._worker is not None

    @staticmethod
    def _spinbox(
        minimum: int,
        maximum: int,
        default: int,
    ) -> QSpinBox:
        """Construye un control numérico editable."""
        control = QSpinBox()

        control.setRange(minimum, maximum)
        control.setValue(default)
        control.setKeyboardTracking(False)
        control.setMinimumHeight(34)

        return control

    def _controls(self) -> tuple[QSpinBox, ...]:
        """Devuelve los controles de configuración."""
        return (
            self.producers,
            self.consumers,
            self.items,
            self.capacity,
            self.timeout,
        )

    def _cards(self) -> tuple[MetricCard, ...]:
        """Devuelve las tarjetas de resultados."""
        return (
            self.sent_card,
            self.received_card,
            self.duplicates_card,
            self.missing_card,
            self.acks_card,
            self.integrity_card,
        )

    def _build_layout(self) -> None:
        """Organiza la página principal de IPC."""
        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)

        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.Shape.NoFrame)

        content = QWidget()

        layout = QVBoxLayout(content)
        layout.setContentsMargins(16, 12, 16, 16)
        layout.setSpacing(10)

        title = QLabel("Comunicación interprocesos")
        title.setObjectName("comparisonTitle")

        subtitle = QLabel(
            "Demostración real de productores, consumidores y mecanismos de sincronización."
        )
        subtitle.setObjectName("subtitle")
        subtitle.setWordWrap(True)

        layout.addWidget(title)
        layout.addWidget(subtitle)
        layout.addWidget(self._build_configuration())
        layout.addWidget(self._build_architecture())
        layout.addWidget(self.run_button)
        layout.addWidget(self.status)
        layout.addWidget(self._build_results())
        layout.addStretch()

        scroll.setWidget(content)
        outer.addWidget(scroll)

    def _build_configuration(self) -> QFrame:
        """Construye el panel de configuración."""
        panel = QFrame()
        panel.setObjectName("panel")

        layout = QGridLayout(panel)
        layout.setContentsMargins(14, 12, 14, 12)
        layout.setHorizontalSpacing(12)
        layout.setVerticalSpacing(6)

        title = QLabel("Configuración de la demostración")
        title.setObjectName("panelTitle")

        layout.addWidget(title, 0, 0, 1, 3)

        captions = (
            "Productores",
            "Consumidores",
            "Mensajes por productor",
            "Capacidad del búfer",
            "Timeout (segundos)",
        )

        for index, (caption, control) in enumerate(zip(captions, self._controls(), strict=True)):
            row = 1 + (index // 3) * 2
            column = index % 3

            label = QLabel(caption)
            label.setBuddy(control)
            label.setWordWrap(True)

            layout.addWidget(label, row, column)
            layout.addWidget(control, row + 1, column)

        for column in range(3):
            layout.setColumnStretch(column, 1)

        layout.addWidget(self.expected, 5, 0, 1, 3)

        return panel

    @staticmethod
    def _build_architecture() -> QFrame:
        """Representa la arquitectura conceptual de IPC."""
        panel = QFrame()
        panel.setObjectName("panel")

        layout = QVBoxLayout(panel)
        layout.setContentsMargins(14, 12, 14, 12)
        layout.setSpacing(8)

        title = QLabel("Arquitectura de comunicación")
        title.setObjectName("panelTitle")

        flow = QLabel("PRODUCTORES  →  SHARED BUFFER  →  CONSUMIDORES")
        flow.setWordWrap(True)

        flow.setStyleSheet(
            """
            QLabel {
                background-color: #111827;
                color: #93c5fd;
                padding: 16px;
                border-radius: 8px;
                font-weight: bold;
            }
            """
        )

        explanation = QLabel(
            "SharedMemory almacena los mensajes. "
            "Mutex y semáforos protegen el acceso concurrente. "
            "Los pipes permiten reportar los resultados "
            "al proceso coordinador."
        )

        explanation.setObjectName("subtitle")
        explanation.setWordWrap(True)

        layout.addWidget(title)
        layout.addWidget(flow)
        layout.addWidget(explanation)

        return panel

    def _build_results(self) -> QFrame:
        """Construye el panel de resultados verificables."""
        panel = QFrame()
        panel.setObjectName("panel")

        layout = QVBoxLayout(panel)
        layout.setContentsMargins(14, 12, 14, 12)
        layout.setSpacing(10)

        title = QLabel("Resultados de la demostración")
        title.setObjectName("panelTitle")

        layout.addWidget(title)

        grid = QGridLayout()
        grid.setSpacing(10)

        for index, card in enumerate(self._cards()):
            grid.addWidget(
                card,
                index // 3,
                index % 3,
            )

        for column in range(3):
            grid.setColumnStretch(column, 1)

        layout.addLayout(grid)
        layout.addWidget(self.details)

        return panel

    def _connect_signals(self) -> None:
        """Conecta los controles con sus acciones."""
        for control in self._controls():
            control.valueChanged.connect(self._configuration_changed)

        self.run_button.clicked.connect(self._start)

    def _clear_results(self) -> None:
        """Elimina los resultados de una ejecución anterior."""
        self.result = None

        for card in self._cards():
            card.set_value("—")

        self.integrity_card.value.setStyleSheet("")

        self.details.setText("Los resultados aparecerán al finalizar la demostración.")

    def _configuration_changed(self) -> None:
        """Actualiza la cantidad esperada de mensajes."""
        if self.is_busy:
            return

        total = self.producers.value() * self.items.value()
        workers = self.producers.value() + self.consumers.value()

        self.expected.setText(f"Mensajes esperados: {total:,}  |  Procesos trabajadores: {workers}")

        self._clear_results()

        self.status.setText("Configuración preparada.")

    def _set_busy(self, busy: bool) -> None:
        """Controla la disponibilidad de los campos."""
        for control in self._controls():
            control.setEnabled(not busy)

        self.run_button.setEnabled(not busy)

        self.run_button.setText(
            "Ejecutando comunicación IPC..." if busy else "Ejecutar demostración IPC"
        )

    def _start(self) -> None:
        """Inicia una ejecución real de IPC."""
        if self.is_busy:
            return

        self._clear_results()

        options = IPCOptions(
            producers=self.producers.value(),
            consumers=self.consumers.value(),
            items=self.items.value(),
            capacity=self.capacity.value(),
            timeout=self.timeout.value(),
        )

        self._worker = IPCWorker(options, self)

        self._worker.finished.connect(self._finish)

        self._set_busy(True)

        self.status.setText(
            "IPC en ejecución. Esperando resultados de los procesos trabajadores..."
        )

        self._worker.start()

    def _finish(self) -> None:
        """Recibe los resultados una vez terminado el trabajador."""
        worker = self._worker

        if worker is None:
            return

        try:
            if worker.error is not None:
                self.status.setText(f"Error IPC: {worker.error}")
                self.details.setText("La demostración no pudo completarse.")
                return

            if worker.result is None:
                self.status.setText("Error IPC: no se recibió ningún resultado.")
                return

            self.result = worker.result
            self._show_results(worker.result)

        finally:
            self._worker = None
            self._set_busy(False)
            worker.deleteLater()

    def _show_results(
        self,
        result: IPCDemoResult,
    ) -> None:
        """Presenta los resultados reales del subsistema IPC."""
        self.sent_card.set_value(str(result.total_sent))
        self.received_card.set_value(str(result.total_received))
        self.duplicates_card.set_value(str(result.duplicates))
        self.missing_card.set_value(str(result.missing))
        self.acks_card.set_value(str(result.pipe_acks))

        self.integrity_card.set_value("OK" if result.integrity_ok else "FALLO")

        color = "#4ade80" if result.integrity_ok else "#f87171"

        self.integrity_card.value.setStyleSheet(f"color: {color};")

        self.details.setText(
            f"Productores: {result.producers}  |  "
            f"Consumidores: {result.consumers}\n"
            f"Mensajes únicos: {result.unique_items:,}\n"
            f"Huérfanos terminados: {result.orphans_terminated}\n"
            f"Duración real: {result.elapsed_ms:.2f} ms"
        )

        self.status.setText(
            "Demostración finalizada · Integridad verificada"
            if result.integrity_ok
            else "Demostración finalizada · Error de integridad"
        )
