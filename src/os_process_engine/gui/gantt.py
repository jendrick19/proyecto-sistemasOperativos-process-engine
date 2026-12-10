"""Diagrama de Gantt en tiempo real para la interfaz gráfica."""

from __future__ import annotations

from typing import override

from PySide6.QtCore import QRect, Qt
from PySide6.QtGui import QColor, QPainter, QPaintEvent
from PySide6.QtWidgets import QWidget

from os_process_engine.gui.styles import ThemeName
from os_process_engine.metrics.timeline import (
    ExecutionInterval,
    ExecutionKind,
)

_PROCESS_COLORS = (
    "#2563eb",
    "#16a34a",
    "#9333ea",
    "#0891b2",
    "#db2777",
    "#4f46e5",
)

_CONTEXT_COLOR = "#d97706"
_IDLE_COLOR = "#64748b"


class GanttWidget(QWidget):
    """Representa gráficamente la actividad de una CPU simulada."""

    def __init__(self) -> None:
        super().__init__()

        self.timeline: tuple[ExecutionInterval, ...] = ()
        self._theme: ThemeName = "dark"

        self.setMinimumWidth(260)
        self.setFixedHeight(120)

    def set_theme(self, theme: ThemeName) -> None:
        """Actualiza los colores de fondo y ejes según el tema."""
        self._theme = theme
        self.update()

    def set_timeline(
        self,
        timeline: tuple[ExecutionInterval, ...],
    ) -> None:
        """Actualiza la traza y solicita un nuevo dibujo."""
        self.timeline = timeline
        self.update()

    @staticmethod
    def _interval_style(
        interval: ExecutionInterval,
    ) -> tuple[str, str]:
        """Determina el color y la etiqueta de cada intervalo."""
        if interval.kind is ExecutionKind.CONTEXT_SWITCH:
            return _CONTEXT_COLOR, "CS"

        if interval.kind is ExecutionKind.IDLE:
            return _IDLE_COLOR, "IDLE"

        assert interval.pid is not None

        index = (interval.pid - 1) % len(_PROCESS_COLORS)

        return _PROCESS_COLORS[index], f"P{interval.pid}"

    def _draw_intervals(
        self,
        painter: QPainter,
        left: int,
        width: int,
        elapsed: int,
    ) -> None:
        """Dibuja los intervalos en proporción a su duración."""
        for interval in self.timeline:
            start = left + round(interval.start_tick / elapsed * width)

            end = left + round(interval.end_tick / elapsed * width)

            block_width = end - start

            if block_width <= 0:
                continue

            color, label = self._interval_style(interval)

            rect = QRect(
                start,
                22,
                block_width,
                48,
            )

            painter.fillRect(rect, QColor(color))

            if block_width >= 30:
                painter.setPen(QColor("#ffffff"))

                painter.drawText(
                    rect,
                    Qt.AlignmentFlag.AlignCenter.value,
                    label,
                )

    @staticmethod
    def _draw_axis(
        painter: QPainter,
        left: int,
        width: int,
        elapsed: int,
        axis_color: str = "#94a3b8",
    ) -> None:
        """Dibuja una escala temporal con marcas enteras."""
        painter.setPen(QColor(axis_color))

        painter.drawLine(
            left,
            77,
            left + width,
            77,
        )

        step = max(1, (elapsed + 5) // 6)

        ticks = [
            tick
            for tick in range(0, elapsed, step)
            if tick == 0 or (elapsed - tick) / elapsed * width >= 40
        ]

        ticks.append(elapsed)

        for tick in ticks:
            x = left + round(tick / elapsed * width)

            painter.drawLine(x, 77, x, 83)

            label_rect = QRect(
                x - 25,
                84,
                50,
                25,
            )

            painter.drawText(
                label_rect,
                Qt.AlignmentFlag.AlignCenter.value,
                str(tick),
            )

    @override
    def paintEvent(self, event: QPaintEvent) -> None:
        """Redibuja el gráfico al cambiar la simulación o la ventana."""
        painter = QPainter(self)

        bg_color = "#ffffff" if self._theme == "light" else "#111827"
        axis_color = "#475569" if self._theme == "light" else "#94a3b8"

        try:
            painter.fillRect(
                self.rect(),
                QColor(bg_color),
            )

            if not self.timeline:
                painter.setPen(QColor(axis_color))

                painter.drawText(
                    self.rect(),
                    Qt.AlignmentFlag.AlignCenter.value,
                    "Inicie la simulación para visualizar el Gantt.",
                )

                return

            elapsed = self.timeline[-1].end_tick

            left = 30
            width = max(1, self.width() - 60)

            self._draw_intervals(
                painter,
                left,
                width,
                elapsed,
            )

            self._draw_axis(
                painter,
                left,
                width,
                elapsed,
                axis_color,
            )

        finally:
            painter.end()
