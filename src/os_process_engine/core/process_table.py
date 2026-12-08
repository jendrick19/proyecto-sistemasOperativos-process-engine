"""Tabla de procesos y gestión del ciclo de vida en el kernel simulado."""

from __future__ import annotations

import logging
from collections.abc import Iterator

from os_process_engine.core.pcb import PCB
from os_process_engine.core.state_machine import StateMachine
from os_process_engine.core.states import ProcessState

log = logging.getLogger(__name__)


class ProcessTableError(Exception):
    """Excepción base para errores de la tabla de procesos."""


class DuplicatePIDError(ProcessTableError, ValueError):
    """Se lanza al intentar registrar un PCB con un PID ya existente."""


class ProcessNotFoundError(ProcessTableError, KeyError):
    """Se lanza al consultar o manipular un PID que no está en la tabla."""


class ProcessLifecycleError(ProcessTableError, RuntimeError):
    """Se lanza ante operaciones inválidas del ciclo de vida (p. ej. reap de proceso activo)."""


def _validate_pid(pid: object, name: str = "pid") -> int:
    """Valida que el identificador sea un entero no negativo (excluyendo booleanos)."""
    if isinstance(pid, bool) or not isinstance(pid, int):
        raise TypeError(f"{name} debe ser un entero, se recibió {type(pid).__name__}")
    if pid < 0:
        raise ValueError(f"{name} no puede ser negativo (se recibió {pid})")
    return pid


class ProcessTable:
    """Tabla de procesos del kernel simulado (PCB registry y ciclo de vida).

    Mantiene la unicidad de PID, las relaciones padre-hijo, el seguimiento de
    procesos terminados pendientes de recolección (zombies) y la adopción de
    procesos huérfanos cuando un padre finaliza antes que sus hijos.
    """

    def __init__(
        self,
        *,
        state_machine: StateMachine | None = None,
        init_pid: int | None = None,
    ) -> None:
        """Inicializa una tabla de procesos vacía.

        Args:
            state_machine: Máquina de estados para aplicar transiciones de ciclo de vida.
            init_pid: PID del proceso adoptante (init/systemd) para procesos huérfanos.
                Si es ``None``, los huérfanos pasan a tener ``ppid = None``.
        """
        if init_pid is not None:
            _validate_pid(init_pid, "init_pid")
        self._processes: dict[int, PCB] = {}
        self._state_machine = state_machine if state_machine is not None else StateMachine()
        self._init_pid = init_pid

    def __len__(self) -> int:
        """Devuelve la cantidad total de PCBs actualmente registrados en la tabla."""
        return len(self._processes)

    def __contains__(self, pid: object) -> bool:
        """Permite verificar ``pid in table`` sin lanzar excepciones."""
        if isinstance(pid, bool) or not isinstance(pid, int):
            return False
        return pid in self._processes

    def __iter__(self) -> Iterator[PCB]:
        """Itera sobre los PCBs registrados en orden de inserción."""
        return iter(self._processes.values())

    @property
    def init_pid(self) -> int | None:
        """PID configurado como adoptante de procesos huérfanos."""
        return self._init_pid

    def add(self, pcb: PCB, *, require_parent: bool = False) -> PCB:
        """Registra un nuevo ``PCB`` en la tabla verificando unicidad de PID.

        Args:
            pcb: Bloque de Control de Proceso a registrar.
            require_parent: Si es ``True`` y ``pcb.ppid`` no es ``None``, exige que
                el proceso padre exista previamente en la tabla.

        Returns:
            El mismo ``PCB`` registrado.

        Raises:
            TypeError: Si ``pcb`` no es una instancia de ``PCB``.
            DuplicatePIDError: Si ya existe un proceso con ``pcb.pid``.
            ProcessNotFoundError: Si ``require_parent=True`` y ``pcb.ppid`` no existe.
        """
        if not isinstance(pcb, PCB):
            raise TypeError(f"Se esperaba una instancia de PCB, se recibió {type(pcb).__name__}")
        if pcb.pid in self._processes:
            raise DuplicatePIDError(f"Ya existe un proceso registrado con PID {pcb.pid}")
        if require_parent and pcb.ppid is not None and pcb.ppid not in self._processes:
            raise ProcessNotFoundError(
                f"No se puede registrar PID {pcb.pid}: proceso padre PPID {pcb.ppid} no existe"
            )

        self._processes[pcb.pid] = pcb
        log.info("Proceso registrado en tabla: PID=%d, PPID=%s", pcb.pid, pcb.ppid)
        return pcb

    def get(self, pid: int) -> PCB:
        """Obtiene el ``PCB`` asociado a ``pid``.

        Raises:
            ProcessNotFoundError: Si no existe ningún proceso con ese ``pid``.
        """
        validated_pid = _validate_pid(pid)
        try:
            return self._processes[validated_pid]
        except KeyError as exc:
            raise ProcessNotFoundError(f"No existe ningún proceso con PID {validated_pid}") from exc

    def find(self, pid: int) -> PCB | None:
        """Busca un ``PCB`` por ``pid`` y devuelve ``None`` si no está registrado."""
        validated_pid = _validate_pid(pid)
        return self._processes.get(validated_pid)

    def remove(self, pid: int) -> PCB:
        """Elimina y devuelve directamente una entrada de la tabla sin validar estado.

        Útil para limpieza administrativa o cancelación antes de ejecución. Para
        recolección normal de procesos terminados, preferir :meth:`reap`.
        """
        validated_pid = _validate_pid(pid)
        pcb = self.get(validated_pid)
        self._adopt_living_children(validated_pid)
        del self._processes[validated_pid]
        log.info("Proceso eliminado de tabla: PID=%d", validated_pid)
        return pcb

    def all_processes(self) -> list[PCB]:
        """Devuelve una lista con todos los PCBs presentes en la tabla."""
        return list(self._processes.values())

    def active_processes(self) -> list[PCB]:
        """Devuelve los procesos que aún no están en estado ``TERMINATED``."""
        return [pcb for pcb in self._processes.values() if pcb.state is not ProcessState.TERMINATED]

    def list_by_state(self, state: ProcessState | str) -> list[PCB]:
        """Filtra y devuelve los PCBs que se encuentran en ``state``."""
        target = ProcessState(state)
        return [pcb for pcb in self._processes.values() if pcb.state is target]

    def get_parent(self, pid: int) -> PCB | None:
        """Devuelve el ``PCB`` del padre de ``pid``, o ``None`` si es raíz o no está."""
        pcb = self.get(pid)
        if pcb.ppid is None:
            return None
        return self._processes.get(pcb.ppid)

    def get_children(self, pid: int, *, include_zombies: bool = True) -> list[PCB]:
        """Devuelve los hijos directos cuyo ``ppid`` coincide con ``pid``."""
        validated_pid = _validate_pid(pid)
        self.get(validated_pid)
        children = [
            proc
            for proc in self._processes.values()
            if proc.ppid == validated_pid
            and (include_zombies or proc.state is not ProcessState.TERMINATED)
        ]
        return children

    def is_zombie(self, pid: int) -> bool:
        """Indica si el proceso está en estado ``TERMINATED`` aún sin recolectar."""
        pcb = self.get(pid)
        return pcb.state is ProcessState.TERMINATED

    def list_zombies(self, *, ppid: int | None = None) -> list[PCB]:
        """Lista los procesos terminados (zombies) pendientes de ``reap``.

        Args:
            ppid: Si se indica, filtra únicamente los zombies hijos de ese padre.
        """
        if ppid is not None:
            _validate_pid(ppid, "ppid")
        return [
            pcb
            for pcb in self._processes.values()
            if pcb.state is ProcessState.TERMINATED and (ppid is None or pcb.ppid == ppid)
        ]

    def terminate(self, pid: int, *, tick: int | None = None) -> list[PCB]:
        """Marca un proceso como ``TERMINATED`` y adopta a sus hijos vivos (huérfanos).

        El proceso permanece en la tabla en estado zombie hasta que se invoque
        :meth:`reap` sobre él.

        Args:
            pid: Identificador del proceso a terminar.
            tick: Tick actual del reloj para registrar ``finish_tick`` si aplica.

        Returns:
            Lista de PCBs hijos que quedaron huérfanos y fueron reasignados.

        Raises:
            ProcessNotFoundError: Si ``pid`` no existe.
            ProcessLifecycleError: Si el proceso ya estaba ``TERMINATED``.
            InvalidTransitionError: Si la máquina de estados impide la transición
                (p. ej. si está en ``UNINTERRUPTIBLE_SLEEP``).
        """
        pcb = self.get(pid)
        if pcb.state is ProcessState.TERMINATED:
            raise ProcessLifecycleError(f"PID {pid} ya se encuentra en estado TERMINATED")

        self._state_machine.transition(pcb, ProcessState.TERMINATED, tick=tick)
        orphans = self._adopt_living_children(pcb.pid)
        log.info(
            "PID %d finalizado (estado zombie); %d hijo(s) huérfano(s) reasignado(s)",
            pcb.pid,
            len(orphans),
        )
        return orphans

    def reap(self, pid: int) -> PCB:
        """Recolecta (libera) un proceso zombie de la tabla de procesos.

        Equivale a la limpieza tras ``wait()`` en POSIX: solo puede ejecutarse
        sobre procesos que ya alcanzaron el estado ``TERMINATED``.

        Raises:
            ProcessNotFoundError: Si ``pid`` no existe en la tabla.
            ProcessLifecycleError: Si el proceso aún no está en ``TERMINATED``.
        """
        pcb = self.get(pid)
        if pcb.state is not ProcessState.TERMINATED:
            raise ProcessLifecycleError(
                f"No se puede recolectar PID {pid} en estado {pcb.state.value}; "
                "debe estar TERMINATED"
            )
        del self._processes[pcb.pid]
        log.info("Proceso zombie recolectado y eliminado de tabla: PID=%d", pcb.pid)
        return pcb

    def reap_zombies(self, *, ppid: int | None = None) -> list[PCB]:
        """Recolecta y elimina todos los procesos zombies (opcionalmente de un padre)."""
        zombies = self.list_zombies(ppid=ppid)
        for zombie in zombies:
            del self._processes[zombie.pid]
        if zombies:
            log.info("Recolectados %d proceso(s) zombie(s)", len(zombies))
        return zombies

    def clear(self) -> None:
        """Vacía completamente la tabla de procesos."""
        self._processes.clear()
        log.debug("Tabla de procesos vaciada")

    def _adopt_living_children(self, parent_pid: int) -> list[PCB]:
        """Reasigna el ``ppid`` de los hijos cuando su padre termina o es removido."""
        new_ppid = (
            self._init_pid
            if (self._init_pid is not None and self._init_pid in self._processes)
            else None
        )
        adopted: list[PCB] = []
        for child in self._processes.values():
            if child.ppid == parent_pid:
                if new_ppid == child.pid:
                    child.ppid = None
                else:
                    child.ppid = new_ppid
                adopted.append(child)
                log.debug(
                    "Proceso huérfano PID=%d reasignado de PPID=%d a PPID=%s",
                    child.pid,
                    parent_pid,
                    child.ppid,
                )
        return adopted
