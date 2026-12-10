"""Controles avanzados de configuración de la simulación."""

from __future__ import annotations

from PySide6.QtCore import Signal
from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QGridLayout,
    QLabel,
    QSpinBox,
    QWidget,
)

from os_process_engine.gui.simulation import SimulationOptions


class AdvancedSettings(QWidget):
    """Panel reutilizable de configuración avanzada."""

    changed = Signal()

    def __init__(self) -> None:
        super().__init__()

        self.context_cost = self._create_spinbox(
            minimum=-1,
            maximum=100,
            default=-1,
            tooltip=(
                "Costo de cada cambio de contexto. "
                "-1 utiliza el valor del escenario; "
                "0 elimina el costo simulado."
            ),
        )

        self.aging = self._create_spinbox(
            minimum=-1,
            maximum=1000,
            default=-1,
            tooltip=(
                "-1 utiliza el valor del escenario; "
                "0 desactiva aging; "
                "un valor positivo establece su intervalo."
            ),
        )

        self.max_ready = self._create_spinbox(
            minimum=0,
            maximum=1000,
            default=0,
            tooltip=("Cantidad máxima de procesos READY. 0 desactiva el límite."),
        )

        self.d_pid = QComboBox()
        self.d_pid.addItem("Ninguno")
        self.d_pid.setMinimumHeight(36)
        self.d_pid.setToolTip("Proceso cuya E/S se realizará en estado ininterrumpible.")

        self.d_alert = self._create_spinbox(
            minimum=0,
            maximum=1000,
            default=3,
            tooltip=("Ticks de bloqueo antes de generar una alerta. 0 desactiva el watchdog."),
        )

        self.d_alert.setEnabled(False)

        self.preemptive = QCheckBox("Priority apropiativo")
        self.preemptive.setChecked(False)
        self.preemptive.setToolTip(
            "Permite desalojar un proceso si aparece otro con mayor prioridad."
        )

        self.preemptive.setStyleSheet(
            """
            QCheckBox {
                background-color: transparent;
                spacing: 8px;
                padding: 6px;
                color: #e2e8f0;
            }

            QCheckBox::indicator {
                width: 17px;
                height: 17px;
                border: 1px solid #64748b;
                border-radius: 4px;
                background-color: #111827;
            }

            QCheckBox::indicator:checked {
                background-color: #2563eb;
                border: 3px solid #93c5fd;
            }

            QCheckBox:disabled {
                color: #64748b;
            }

            QCheckBox::indicator:disabled {
                background-color: #1e293b;
                border-color: #334155;
            }
            """
        )

        self._build_layout()
        self._connect_signals()

    @staticmethod
    def _create_spinbox(
        *,
        minimum: int,
        maximum: int,
        default: int,
        tooltip: str,
    ) -> QSpinBox:
        """Construye un campo numérico editable."""
        control = QSpinBox()

        control.setRange(minimum, maximum)
        control.setValue(default)
        control.setSingleStep(1)
        control.setReadOnly(False)
        control.setKeyboardTracking(False)
        control.setMinimumHeight(36)
        control.setToolTip(tooltip)

        return control

    def _build_layout(self) -> None:
        """Distribuye los controles en una cuadrícula compacta."""
        layout = QGridLayout(self)

        layout.setContentsMargins(0, 8, 0, 0)
        layout.setHorizontalSpacing(12)
        layout.setVerticalSpacing(8)

        fields = (
            (
                "Costo de contexto (-1 = escenario)",
                self.context_cost,
            ),
            (
                "Aging (-1 = escenario, 0 = desactivado)",
                self.aging,
            ),
            (
                "Límite READY (0 = sin límite)",
                self.max_ready,
            ),
            (
                "PID con E/S en estado D",
                self.d_pid,
            ),
            (
                "Umbral watchdog (0 = desactivado)",
                self.d_alert,
            ),
        )

        for index, (caption, control) in enumerate(fields):
            row = (index // 3) * 2
            column = index % 3

            label = QLabel(caption)
            label.setBuddy(control)
            label.setWordWrap(True)

            layout.addWidget(label, row, column)
            layout.addWidget(control, row + 1, column)

        layout.addWidget(self.preemptive, 3, 2)

        for column in range(3):
            layout.setColumnStretch(column, 1)

    def _connect_signals(self) -> None:
        """Notifica cambios de configuración."""
        for control in (
            self.context_cost,
            self.aging,
            self.max_ready,
            self.d_alert,
        ):
            control.valueChanged.connect(self._notify_change)

        self.d_pid.currentTextChanged.connect(self._notify_change)

        self.preemptive.toggled.connect(self._notify_change)

    def _notify_change(self) -> None:
        """Actualiza el watchdog y notifica el cambio."""
        self.d_alert.setEnabled(self.d_pid.currentText() != "Ninguno")

        self.changed.emit()

    def set_pids(self, pids: tuple[int, ...]) -> None:
        """Actualiza los PID disponibles según el escenario."""
        previous = self.d_pid.currentText()
        blocked = self.d_pid.blockSignals(True)

        try:
            self.d_pid.clear()
            self.d_pid.addItem("Ninguno")

            self.d_pid.addItems([str(pid) for pid in pids])

            if self.d_pid.findText(previous) >= 0:
                self.d_pid.setCurrentText(previous)
            else:
                self.d_pid.setCurrentIndex(0)

        finally:
            self.d_pid.blockSignals(blocked)

        self.d_alert.setEnabled(self.d_pid.currentText() != "Ninguno")

    def set_priority_enabled(self, enabled: bool) -> None:
        """Controla las opciones exclusivas de Priority."""
        self.aging.setEnabled(enabled)
        self.preemptive.setEnabled(enabled)

    def options(self) -> SimulationOptions:
        """Construye las opciones avanzadas para el motor."""
        cost = self.context_cost.value()
        aging = self.aging.value()
        max_ready = self.max_ready.value()
        alert = self.d_alert.value()

        pid_text = self.d_pid.currentText()

        pid = None if pid_text == "Ninguno" else int(pid_text)

        return SimulationOptions(
            context_switch_ticks=(None if cost == -1 else cost),
            aging_interval=(None if aging == -1 else aging),
            preemptive=self.preemptive.isChecked(),
            max_ready=max_ready or None,
            uninterruptible_pid=pid,
            d_state_alert_ticks=(alert if pid is not None and alert > 0 else None),
        )
