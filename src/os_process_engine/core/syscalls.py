"""Simulación de llamadas al sistema (syscalls) sobre PCB, ProcessTable y CPUContext."""

from __future__ import annotations

import logging
from collections.abc import Callable
from dataclasses import dataclass, field
from enum import StrEnum

from os_process_engine.core.cpu_mode import CPUContext
from os_process_engine.core.pcb import PCB
from os_process_engine.core.process_table import ProcessTable
from os_process_engine.core.state_machine import StateMachine
from os_process_engine.core.states import ProcessState

log = logging.getLogger(__name__)


class SyscallName(StrEnum):
    """Llamadas al sistema soportadas por el módulo E1-C."""

    FORK = "fork"
    EXEC = "exec"
    WAIT = "wait"
    EXIT = "exit"
    KILL = "kill"
    READ = "read"
    WRITE = "write"


class SyscallError(RuntimeError):
    """Error base para fallos durante la ejecución de una syscall."""


def _validate_ticks(value: int, field_name: str) -> None:
    """Rechaza tiempos negativos o que no sean enteros."""
    if isinstance(value, bool) or not isinstance(value, int) or value < 0:
        raise SyscallError(f"{field_name} debe ser un entero no negativo")


@dataclass(slots=True)
class SyscallRequest:
    """Parámetros de entrada para invocar una llamada al sistema."""

    syscall: SyscallName | str
    caller_pid: int
    tick: int | None = None
    target_pid: int | None = None
    program_name: str | None = None
    remaining_burst: int | None = None
    exit_code: int = 0
    signal: str = "SIGTERM"
    io_ticks: int = 1
    data: str = ""
    uninterruptible_io: bool = False
    """Indica si READ debe bloquear el proceso en estado D."""


@dataclass(slots=True)
class SyscallResult:
    """Resultado estructurado de una llamada al sistema."""

    syscall: SyscallName
    caller_pid: int
    return_value: int | str | None = None
    blocked: bool = False
    reaped_pid: int | None = None
    pending_signal: str | None = None
    detail: str = ""


@dataclass
class SyscallHandler:
    """Ejecuta syscalls realizando la transición User -> Kernel -> User."""

    cpu: CPUContext
    process_table: ProcessTable
    state_machine: StateMachine = field(default_factory=StateMachine)
    next_pid: int = 1
    pending_signals: dict[int, list[str]] = field(default_factory=dict)
    io_log: list[tuple[int, str, str]] = field(default_factory=list)

    def _allocate_pid(self) -> int:
        existing_pids = {pcb.pid for pcb in self.process_table.all_processes()}
        while self.next_pid in existing_pids or self.next_pid <= 0:
            self.next_pid += 1
        pid = self.next_pid
        self.next_pid += 1
        return pid

    def invoke(self, request: SyscallRequest) -> SyscallResult:
        """Punto único de entrada: entra a KERNEL, despacha la syscall y vuelve a USER."""
        name = SyscallName(request.syscall)
        caller = self.process_table.get(request.caller_pid)

        self.cpu.enter_kernel(f"syscall:{name.value}", pid=request.caller_pid, tick=request.tick)
        self.cpu.require_kernel(f"syscall {name.value}")

        handlers: dict[SyscallName, Callable[[PCB, SyscallRequest], SyscallResult]] = {
            SyscallName.FORK: self._sys_fork,
            SyscallName.EXEC: self._sys_exec,
            SyscallName.WAIT: self._sys_wait,
            SyscallName.EXIT: self._sys_exit,
            SyscallName.KILL: self._sys_kill,
            SyscallName.READ: self._sys_read,
            SyscallName.WRITE: self._sys_write,
        }
        handler = handlers.get(name)
        if handler is None:
            self.cpu.exit_to_user(f"return:{name.value}", pid=request.caller_pid, tick=request.tick)
            raise SyscallError(f"Syscall no soportada: {name}")

        try:
            return handler(caller, request)
        finally:
            self.cpu.exit_to_user(f"return:{name.value}", pid=request.caller_pid, tick=request.tick)

    def _sys_fork(self, parent: PCB, req: SyscallRequest) -> SyscallResult:
        child_pid = self._allocate_pid()
        pc, regs = parent.restore_context()
        child = PCB(
            pid=child_pid,
            ppid=parent.pid,
            state=ProcessState.NEW,
            priority=parent.priority,
            pc=pc,
            registers=regs,
            remaining_burst=parent.remaining_burst,
            arrival_tick=req.tick if req.tick is not None else parent.arrival_tick,
            name=f"{parent.name}_child_{child_pid}" if parent.name else f"child_{child_pid}",
        )
        self.process_table.add(child, require_parent=True)
        self.state_machine.transition(child, ProcessState.READY, tick=req.tick)
        return SyscallResult(
            syscall=SyscallName.FORK,
            caller_pid=parent.pid,
            return_value=child.pid,
            detail=f"Hijo PID={child.pid} creado y en estado {child.state}",
        )

    def _sys_exec(self, pcb: PCB, req: SyscallRequest) -> SyscallResult:
        if req.remaining_burst is not None:
            _validate_ticks(req.remaining_burst, "remaining_burst")

        program_name = req.program_name or pcb.name or f"proc_{pcb.pid}"
        pcb.name = program_name
        pcb.pc = 0
        pcb.registers = {}

        if req.remaining_burst is not None:
            pcb.remaining_burst = req.remaining_burst

        log.debug("exec: PID=%d cargó %r en tick=%s", pcb.pid, program_name, req.tick)

        return SyscallResult(
            syscall=SyscallName.EXEC,
            caller_pid=pcb.pid,
            return_value=0,
            detail=f"Ejecutando {program_name}",
        )

    def _sys_wait(self, caller: PCB, req: SyscallRequest) -> SyscallResult:
        _validate_ticks(req.io_ticks, "io_ticks")

        result: SyscallResult | None = None

        if req.target_pid is not None:
            target = self.process_table.get(req.target_pid)

            if target.ppid != caller.pid:
                raise SyscallError(f"PID={target.pid} no es hijo de PID={caller.pid}")

            if target.state is ProcessState.TERMINATED:
                self.process_table.reap(target.pid)

                result = SyscallResult(
                    syscall=SyscallName.WAIT,
                    caller_pid=caller.pid,
                    return_value=target.pid,
                    reaped_pid=target.pid,
                    detail=f"Hijo zombie PID={target.pid} recolectado",
                )
        else:
            if not self.process_table.get_children(caller.pid):
                raise SyscallError(f"PID={caller.pid} no tiene hijos para esperar")

            zombies = self.process_table.list_zombies(ppid=caller.pid)

            if zombies:
                zombie = zombies[0]
                self.process_table.reap(zombie.pid)

                result = SyscallResult(
                    syscall=SyscallName.WAIT,
                    caller_pid=caller.pid,
                    return_value=zombie.pid,
                    reaped_pid=zombie.pid,
                    detail=f"Hijo zombie PID={zombie.pid} recolectado",
                )

        if result is None:
            if req.io_ticks > 0:
                caller.schedule_io(req.io_ticks)

            if caller.state is ProcessState.RUNNING:
                self.state_machine.transition(caller, ProcessState.WAITING, tick=req.tick)

            result = SyscallResult(
                syscall=SyscallName.WAIT,
                caller_pid=caller.pid,
                return_value=req.target_pid if req.target_pid is not None else 0,
                blocked=caller.state is ProcessState.WAITING,
                detail=f"PID={caller.pid} esperando (estado {caller.state})",
            )

        return result

    def _sys_exit(self, pcb: PCB, req: SyscallRequest) -> SyscallResult:
        pcb.registers["exit_code"] = req.exit_code
        if pcb.state is not ProcessState.TERMINATED:
            self.process_table.terminate(pcb.pid, tick=req.tick)
        return SyscallResult(
            syscall=SyscallName.EXIT,
            caller_pid=pcb.pid,
            return_value=req.exit_code,
            detail=f"PID={pcb.pid} terminado con código {req.exit_code}",
        )

    def _sys_kill(self, caller: PCB, req: SyscallRequest) -> SyscallResult:
        pid_to_kill = req.target_pid if req.target_pid is not None else req.caller_pid
        target_pcb = self.process_table.get(pid_to_kill)

        if target_pcb.state is ProcessState.UNINTERRUPTIBLE_SLEEP:
            self.pending_signals.setdefault(target_pcb.pid, []).append(req.signal)
            return SyscallResult(
                syscall=SyscallName.KILL,
                caller_pid=caller.pid,
                return_value=0,
                pending_signal=req.signal,
                detail=(
                    f"PID={target_pcb.pid} en UNINTERRUPTIBLE_SLEEP; "
                    f"señal {req.signal} diferida hasta salir de estado D"
                ),
            )

        if target_pcb.state is not ProcessState.TERMINATED:
            self.process_table.terminate(target_pcb.pid, tick=req.tick)
        return SyscallResult(
            syscall=SyscallName.KILL,
            caller_pid=caller.pid,
            return_value=0,
            detail=f"PID={target_pcb.pid} terminado por señal {req.signal} de PID={caller.pid}",
        )

    def _sys_read(self, pcb: PCB, req: SyscallRequest) -> SyscallResult:
        _validate_ticks(req.io_ticks, "io_ticks")

        if req.io_ticks > 0:
            pcb.schedule_io(req.io_ticks)

            if pcb.state is ProcessState.RUNNING:
                target = (
                    ProcessState.UNINTERRUPTIBLE_SLEEP
                    if req.uninterruptible_io
                    else ProcessState.WAITING
                )

                self.state_machine.transition(pcb, target, tick=req.tick)

        self.io_log.append((pcb.pid, "read", f"ticks={req.io_ticks}"))

        return SyscallResult(
            syscall=SyscallName.READ,
            caller_pid=pcb.pid,
            return_value=0,
            blocked=pcb.state
            in (
                ProcessState.WAITING,
                ProcessState.UNINTERRUPTIBLE_SLEEP,
            ),
            detail=f"read solicitado por PID={pcb.pid} (io_ticks={req.io_ticks})",
        )

    def _sys_write(self, pcb: PCB, req: SyscallRequest) -> SyscallResult:
        _validate_ticks(req.io_ticks, "io_ticks")

        if req.io_ticks > 0:
            pcb.schedule_io(req.io_ticks)

            if pcb.state is ProcessState.RUNNING:
                self.state_machine.transition(pcb, ProcessState.WAITING, tick=req.tick)

        self.io_log.append((pcb.pid, "write", req.data))

        return SyscallResult(
            syscall=SyscallName.WRITE,
            caller_pid=pcb.pid,
            return_value=len(req.data),
            blocked=pcb.state is ProcessState.WAITING,
            detail=f"write ({len(req.data)} bytes) solicitado por PID={pcb.pid}",
        )
