"""Comparación gráfica de algoritmos de planificación."""

from __future__ import annotations

from io import BytesIO
from typing import override

from matplotlib.figure import Figure
from PySide6.QtCore import Qt
from PySide6.QtGui import QPixmap, QResizeEvent
from PySide6.QtWidgets import (
    QComboBox,
    QFrame,
    QGridLayout,
    QHeaderView,
    QLabel,
    QPushButton,
    QScrollArea,
    QSizePolicy,
    QSpinBox,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)

from os_process_engine.engine import (
    SimulationError,
    SimulationResult,
)
from os_process_engine.gui.simulation import (
    ALGORITHMS,
    SCENARIOS,
    SimulationOptions,
    create_engine,
)
from os_process_engine.gui.styles import ThemeName
from os_process_engine.metrics.charts import build_comparison_chart
from os_process_engine.scheduling import SchedulerError


def compare_algorithms(
    scenario: str,
    *,
    quantum: int = 4,
    context_switch_ticks: int | None = None,
) -> dict[str, SimulationResult]:
    """Ejecuta los seis algoritmos bajo las mismas condiciones."""
    results: dict[str, SimulationResult] = {}

    options = SimulationOptions(
        context_switch_ticks=context_switch_ticks,
    )

    for algorithm in ALGORITHMS:
        engine = create_engine(
            algorithm,
            scenario,
            quantum=quantum,
            options=options,
        )

        label = f"RR(q={quantum})" if algorithm == "Round Robin" else algorithm

        results[label] = engine.run()

    return results


class ChartPreview(QLabel):
    """Vista adaptable de una gráfica sin recortar su contenido."""

    def __init__(self) -> None:
        super().__init__()

        self._source: QPixmap | None = None

        self.setAlignment(Qt.AlignmentFlag.AlignCenter)

        self.setSizePolicy(
            QSizePolicy.Policy.Ignored,
            QSizePolicy.Policy.Fixed,
        )

        self.setMinimumWidth(0)
        self.setWordWrap(True)
        self.setStyleSheet("background-color: #111827;")

        self.clear_chart()

    def clear_chart(self) -> None:
        """Limpia la gráfica y restaura el mensaje inicial."""
        self._source = None

        self.clear()
        self.setFixedHeight(120)

        self.setText("Ejecute una comparación para visualizar las gráficas.")

    def set_chart(self, pixmap: QPixmap) -> None:
        """Conserva la imagen original para escalarla correctamente."""
        self._source = pixmap

        self.setFixedHeight(540)

        self._fit_chart()

    def _fit_chart(self) -> None:
        """Escala la imagen conservando su relación de aspecto."""
        if self._source is None:
            return

        available = self.contentsRect().size()

        if available.width() <= 0 or available.height() <= 0:
            return

        scaled = self._source.scaled(
            available,
            Qt.AspectRatioMode.KeepAspectRatio,
            Qt.TransformationMode.SmoothTransformation,
        )

        self.setPixmap(scaled)

    @override
    def resizeEvent(self, event: QResizeEvent) -> None:
        """Ajusta la gráfica cuando cambia el tamaño disponible."""
        super().resizeEvent(event)

        self._fit_chart()


class ComparisonPage(QWidget):
    """Página de comparación de algoritmos."""

    def __init__(self) -> None:
        super().__init__()

        self.results: dict[str, SimulationResult] = {}

        self.scenario = QComboBox()
        self.scenario.addItems(list(SCENARIOS))

        self.quantum = QSpinBox()
        self.quantum.setRange(1, 100)
        self.quantum.setValue(4)
        self.quantum.setKeyboardTracking(False)

        self.context_cost = QSpinBox()
        self.context_cost.setRange(-1, 100)
        self.context_cost.setValue(-1)
        self.context_cost.setKeyboardTracking(False)

        self.context_cost.setToolTip(
            "-1 utiliza el costo del escenario. 0 elimina el costo de cambio de contexto."
        )

        self.compare_button = QPushButton("Comparar los seis algoritmos")

        self.compare_button.setMinimumHeight(38)

        self.status = QLabel("Seleccione un escenario para comenzar.")

        self.status.setObjectName("status")
        self.status.setWordWrap(True)

        self.table = self._create_table()

        self.chart = ChartPreview()
        self._theme: ThemeName = "dark"

        self.scroll_area = QScrollArea()
        self.scroll_area.setWidgetResizable(True)

        self.scroll_area.setFrameShape(QFrame.Shape.NoFrame)

        self._build_layout()
        self._connect_signals()

    def _build_layout(self) -> None:
        """Organiza los componentes de la comparación."""
        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)

        content = QWidget()

        layout = QVBoxLayout(content)
        layout.setContentsMargins(16, 12, 16, 16)
        layout.setSpacing(10)

        title = QLabel("Comparación de algoritmos")
        title.setObjectName("comparisonTitle")

        subtitle = QLabel(
            "Compare el rendimiento de los seis planificadores "
            "utilizando una misma carga de procesos."
        )

        subtitle.setObjectName("subtitle")
        subtitle.setWordWrap(True)

        layout.addWidget(title)
        layout.addWidget(subtitle)

        layout.addWidget(self._build_configuration())

        layout.addWidget(self.compare_button)
        layout.addWidget(self.status)
        layout.addWidget(self.table)

        layout.addWidget(self._build_chart_panel())

        layout.addStretch()

        self.scroll_area.setWidget(content)

        outer.addWidget(self.scroll_area)

    def _build_configuration(self) -> QFrame:
        """Construye los controles de comparación."""
        panel = QFrame()
        panel.setObjectName("panel")

        layout = QGridLayout(panel)
        layout.setContentsMargins(14, 10, 14, 10)
        layout.setHorizontalSpacing(12)
        layout.setVerticalSpacing(6)

        fields = (
            (
                "Escenario",
                self.scenario,
            ),
            (
                "Quantum de Round Robin",
                self.quantum,
            ),
            (
                "Costo de contexto (-1 = escenario)",
                self.context_cost,
            ),
        )

        for index, (caption, control) in enumerate(fields):
            label = QLabel(caption)
            label.setWordWrap(True)
            label.setBuddy(control)

            control.setMinimumHeight(34)

            layout.addWidget(label, 0, index)
            layout.addWidget(control, 1, index)

            layout.setColumnStretch(index, 1)

        return panel

    def _build_chart_panel(self) -> QFrame:
        """Construye el panel de gráficas comparativas."""
        panel = QFrame()
        panel.setObjectName("panel")

        layout = QVBoxLayout(panel)
        layout.setContentsMargins(14, 12, 14, 12)
        layout.setSpacing(8)

        title = QLabel("Gráficas de rendimiento")
        title.setObjectName("panelTitle")

        description = QLabel(
            "Menores tiempos de espera, retorno, respuesta y "
            "overhead son preferibles. Una mayor utilización de "
            "CPU y throughput representa mayor rendimiento."
        )

        description.setObjectName("subtitle")
        description.setWordWrap(True)

        layout.addWidget(title)
        layout.addWidget(description)
        layout.addWidget(self.chart)

        return panel

    @staticmethod
    def _create_table() -> QTableWidget:
        """Construye la tabla comparativa."""
        table = QTableWidget()

        headers = (
            "Algoritmo",
            "Ticks",
            "Espera",
            "Retorno",
            "Respuesta",
            "CPU %",
            "Throughput",
            "Overhead %",
            "CS",
        )

        table.setColumnCount(len(headers))
        table.setHorizontalHeaderLabels(list(headers))

        table.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)

        table.setSelectionBehavior(QTableWidget.SelectionBehavior.SelectRows)

        table.setAlternatingRowColors(True)
        table.verticalHeader().setVisible(False)
        table.verticalHeader().setDefaultSectionSize(30)

        table.setMinimumHeight(240)

        header = table.horizontalHeader()

        header.setStretchLastSection(False)
        header.setMinimumSectionSize(65)

        header.setSectionResizeMode(QHeaderView.ResizeMode.Stretch)

        header.setSectionResizeMode(
            0,
            QHeaderView.ResizeMode.ResizeToContents,
        )

        return table

    def _connect_signals(self) -> None:
        """Conecta los controles con sus acciones."""
        self.compare_button.clicked.connect(self._run_comparison)

        self.scenario.currentTextChanged.connect(self._invalidate_results)

        self.quantum.valueChanged.connect(self._invalidate_results)

        self.context_cost.valueChanged.connect(self._invalidate_results)

    def _invalidate_results(self) -> None:
        """Elimina resultados de configuraciones anteriores."""
        self.results = {}

        self.table.setRowCount(0)
        self.chart.clear_chart()

        self.status.setText("Configuración modificada. Ejecute una comparación.")

    def _run_comparison(self) -> None:
        """Ejecuta y presenta los resultados de los planificadores."""
        self._invalidate_results()

        cost = self.context_cost.value()

        try:
            self.results = compare_algorithms(
                self.scenario.currentText(),
                quantum=self.quantum.value(),
                context_switch_ticks=(None if cost == -1 else cost),
            )

            self._populate_table()
            self._render_chart()

        except (
            SimulationError,
            SchedulerError,
            ValueError,
            TypeError,
            OSError,
        ) as exc:
            self._invalidate_results()

            self.status.setText(f"Error: {exc}")

            return

        self.status.setText(
            f"Comparación finalizada correctamente · {len(self.results)} algoritmos evaluados"
        )

    def _populate_table(self) -> None:
        """Presenta los indicadores calculados por el motor."""
        self.table.setRowCount(len(self.results))

        for row, (name, result) in enumerate(self.results.items()):
            collector = result.collector
            system = result.system

            values = (
                name,
                str(result.elapsed_ticks),
                f"{collector.average_waiting_time:.2f}",
                f"{collector.average_turnaround_time:.2f}",
                f"{collector.average_response_time:.2f}",
                f"{system.cpu_utilization:.2f}",
                f"{system.throughput:.4f}",
                f"{system.context_switch_overhead:.2f}",
                str(result.context_switches),
            )

            for column, value in enumerate(values):
                item = QTableWidgetItem(value)

                if column != 0:
                    item.setTextAlignment(Qt.AlignmentFlag.AlignCenter)

                self.table.setItem(
                    row,
                    column,
                    item,
                )

    def set_theme(self, theme: ThemeName) -> None:
        """Adapta el contenedor y las gráficas comparativas al tema activo."""
        self._theme = theme
        bg = "#ffffff" if theme == "light" else "#111827"
        self.chart.setStyleSheet(f"background-color: {bg};")
        if self.results:
            self._render_chart()

    @staticmethod
    def _style_chart(figure: Figure, theme: ThemeName = "dark") -> None:
        """Adapta las gráficas al tema claro u oscuro de la aplicación."""
        if theme == "light":
            bg = "#ffffff"
            title_color = "#0f172a"
            label_color = "#334155"
            tick_color = "#475569"
            grid_color = "#e2e8f0"
            spine_color = "#cbd5e1"
        else:
            bg = "#111827"
            title_color = "#f8fafc"
            label_color = "#cbd5e1"
            tick_color = "#94a3b8"
            grid_color = "#334155"
            spine_color = "#475569"

        figure.set_facecolor(bg)

        for title in figure.texts:
            title.set_color(title_color)

        for axes in figure.axes:
            axes.set_facecolor(bg)

            axes.title.set_color(title_color)
            axes.xaxis.label.set_color(label_color)
            axes.yaxis.label.set_color(label_color)

            axes.tick_params(
                axis="both",
                colors=tick_color,
            )

            axes.grid(
                axis="y",
                color=grid_color,
                alpha=0.7,
            )

            for spine in axes.spines.values():
                spine.set_color(spine_color)

    def _render_chart(self) -> None:
        """Genera la gráfica comparativa sin crear archivos temporales."""
        chart_inputs = {
            name: (
                result.collector,
                result.elapsed_ticks,
            )
            for name, result in self.results.items()
        }

        figure = build_comparison_chart(chart_inputs)

        try:
            self._style_chart(figure, self._theme)

            with BytesIO() as buffer:
                figure.savefig(
                    buffer,
                    format="png",
                    dpi=110,
                    facecolor=figure.get_facecolor(),
                )

                pixmap = QPixmap()

                if not pixmap.loadFromData(buffer.getvalue()):
                    raise ValueError("No se pudo cargar la gráfica.")

                self.chart.set_chart(pixmap)

        finally:
            figure.clear()
