"""Métricas de rendimiento de los procesos del simulador."""

from __future__ import annotations

from dataclasses import dataclass
from statistics import fmean


class MetricsValueError(ValueError):
    """Indica un valor inválido en las métricas."""


class MetricsTypeError(TypeError):
    """Indica un tipo de dato inválido en las métricas."""


@dataclass(frozen=True, slots=True, kw_only=True)
class ProcessMetrics:
    """Datos temporales de un proceso finalizado, expresados en ticks."""

    arrival_tick: int
    first_run_tick: int
    finish_tick: int
    waiting_ticks: int

    def __post_init__(self) -> None:
        """Valida los tiempos recibidos antes de calcular las métricas."""
        for value in (
            self.arrival_tick,
            self.first_run_tick,
            self.finish_tick,
            self.waiting_ticks,
        ):
            if isinstance(value, bool) or not isinstance(value, int):
                raise TypeError("Los tiempos deben ser enteros")

            if value < 0:
                raise ValueError("Los tiempos no pueden ser negativos")

        if not self.arrival_tick <= self.first_run_tick <= self.finish_tick:
            raise ValueError("El orden de los tiempos del proceso es inválido")

        if self.waiting_ticks > self.turnaround_time:
            raise ValueError("La espera no puede superar el tiempo de retorno")

    @property
    def turnaround_time(self) -> int:
        """Tiempo desde la llegada hasta la finalización."""
        return self.finish_tick - self.arrival_tick

    @property
    def response_time(self) -> int:
        """Tiempo desde la llegada hasta la primera ejecución en CPU."""
        return self.first_run_tick - self.arrival_tick

    @property
    def waiting_time(self) -> int:
        """Tiempo acumulado en READY, sin incluir bloqueos por E/S."""
        return self.waiting_ticks


@dataclass(frozen=True, slots=True, kw_only=True)
class SystemMetrics:
    """Métricas globales de rendimiento de la simulación."""

    elapsed_ticks: int
    cpu_execution_ticks: int
    context_switch_ticks: int
    completed_processes: int

    def __post_init__(self) -> None:
        """Valida los datos globales de la simulación."""
        for value in (
            self.elapsed_ticks,
            self.cpu_execution_ticks,
            self.context_switch_ticks,
            self.completed_processes,
        ):
            if isinstance(value, bool) or not isinstance(value, int):
                raise TypeError("Los valores deben ser enteros")

            if value < 0:
                raise ValueError("Los valores no pueden ser negativos")

        if self.cpu_execution_ticks + self.context_switch_ticks > self.elapsed_ticks:
            raise ValueError("La ejecución y los cambios de contexto superan el tiempo total")

    @property
    def cpu_utilization(self) -> float:
        """Porcentaje de tiempo dedicado a la ejecución útil."""
        if self.elapsed_ticks == 0:
            return 0.0

        return self.cpu_execution_ticks / self.elapsed_ticks * 100

    @property
    def throughput(self) -> float:
        """Cantidad de procesos finalizados por tick."""
        if self.elapsed_ticks == 0:
            return 0.0

        return self.completed_processes / self.elapsed_ticks

    @property
    def context_switch_overhead(self) -> float:
        """Porcentaje de tiempo consumido por cambios de contexto."""
        if self.elapsed_ticks == 0:
            return 0.0

        return self.context_switch_ticks / self.elapsed_ticks * 100

    @property
    def idle_ticks(self) -> int:
        """Tiempo durante el cual la CPU permanece desocupada."""
        return self.elapsed_ticks - self.cpu_execution_ticks - self.context_switch_ticks


class MetricsCollector:
    """Recolecta métricas de una simulación de una sola CPU."""

    def __init__(self) -> None:
        self._processes: dict[int, ProcessMetrics] = {}
        self._cpu_execution_ticks = 0
        self._context_switch_ticks = 0

    def record_process(self, pid: int, metrics: ProcessMetrics) -> None:
        """Registra una sola vez las métricas de un proceso finalizado."""
        self._validate_nonnegative(pid, "PID")

        if pid in self._processes:
            raise ValueError(f"El proceso {pid} ya fue registrado")

        self._processes[pid] = metrics

    def record_cpu_execution(self, ticks: int) -> None:
        """Acumula ticks de ejecución útil de la CPU."""
        self._validate_nonnegative(ticks, "ticks")
        self._cpu_execution_ticks += ticks

    def record_context_switch(self, ticks: int) -> None:
        """Acumula ticks consumidos en cambios de contexto."""
        self._validate_nonnegative(ticks, "ticks")
        self._context_switch_ticks += ticks

    @property
    def process_metrics(self) -> dict[int, ProcessMetrics]:
        """Devuelve una copia de las métricas registradas por PID."""
        return self._processes.copy()

    @property
    def average_waiting_time(self) -> float:
        """Tiempo promedio en la cola de listos."""
        if not self._processes:
            return 0.0

        return fmean(p.waiting_time for p in self._processes.values())

    @property
    def average_turnaround_time(self) -> float:
        """Tiempo promedio de retorno."""
        if not self._processes:
            return 0.0

        return fmean(p.turnaround_time for p in self._processes.values())

    @property
    def average_response_time(self) -> float:
        """Tiempo promedio hasta la primera ejecución."""
        if not self._processes:
            return 0.0

        return fmean(p.response_time for p in self._processes.values())

    def system_metrics(self, elapsed_ticks: int) -> SystemMetrics:
        """Calcula las métricas globales con el tiempo del reloj externo."""
        metrics = SystemMetrics(
            elapsed_ticks=elapsed_ticks,
            cpu_execution_ticks=self._cpu_execution_ticks,
            context_switch_ticks=self._context_switch_ticks,
            completed_processes=len(self._processes),
        )

        if any(p.finish_tick > elapsed_ticks for p in self._processes.values()):
            raise ValueError("Hay procesos finalizados después del tiempo consultado")

        return metrics

    @staticmethod
    def _validate_nonnegative(value: int, name: str) -> None:
        """Rechaza valores que no sean enteros no negativos."""
        if isinstance(value, bool) or not isinstance(value, int):
            raise TypeError(f"{name} debe ser un entero")

        if value < 0:
            raise ValueError(f"{name} no puede ser negativo")
