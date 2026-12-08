"""Pruebas unitarias para SyscallHandler sobre PCB, ProcessTable y CPUContext."""

from __future__ import annotations

import pytest

from os_process_engine.core.cpu_mode import CPUContext, CPUMode
from os_process_engine.core.pcb import PCB
from os_process_engine.core.process_table import ProcessTable
from os_process_engine.core.state_machine import StateMachine
from os_process_engine.core.states import ProcessState
from os_process_engine.core.syscalls import (
    SyscallHandler,
    SyscallName,
    SyscallRequest,
)


def _make_handler() -> tuple[SyscallHandler, ProcessTable, CPUContext]:
    cpu = CPUContext()
    sm = StateMachine()
    table = ProcessTable(state_machine=sm, init_pid=1)
    init_pcb = PCB(pid=1, name="init", state=ProcessState.RUNNING, priority=5)
    table.add(init_pcb)
    handler = SyscallHandler(cpu=cpu, process_table=table, state_machine=sm, next_pid=2)
    return handler, table, cpu


def test_fork_creates_ready_child_and_returns_to_user_mode() -> None:
    handler, table, cpu = _make_handler()
    res = handler.invoke(SyscallRequest(syscall=SyscallName.FORK, caller_pid=1, tick=3))

    assert isinstance(res.return_value, int)
    child_pid = res.return_value
    assert child_pid >= 2
    child = table.get(child_pid)
    assert child.ppid == 1
    assert child.state is ProcessState.READY
    assert cpu.mode is CPUMode.USER


def test_exec_resets_pc_and_updates_program_name() -> None:
    handler, table, _ = _make_handler()
    parent = table.get(1)
    parent.pc = 42
    parent.registers = {"rax": 99}

    res = handler.invoke(
        SyscallRequest(
            syscall="exec",
            caller_pid=1,
            program_name="worker.bin",
            remaining_burst=12,
            tick=5,
        )
    )

    assert res.return_value == 0
    assert parent.name == "worker.bin"
    assert parent.pc == 0
    assert parent.registers == {}
    assert parent.remaining_burst == 12


def test_exit_and_wait_reap_zombie_process() -> None:
    handler, table, _ = _make_handler()
    fork_res = handler.invoke(SyscallRequest(syscall=SyscallName.FORK, caller_pid=1, tick=1))
    assert isinstance(fork_res.return_value, int)
    child_pid = fork_res.return_value

    child = table.get(child_pid)
    handler.state_machine.transition(child, ProcessState.RUNNING, tick=2)

    exit_res = handler.invoke(
        SyscallRequest(syscall=SyscallName.EXIT, caller_pid=child_pid, exit_code=7, tick=3)
    )
    assert exit_res.return_value == 7
    assert table.is_zombie(child_pid) is True
    assert child.registers["exit_code"] == 7

    wait_res = handler.invoke(
        SyscallRequest(syscall=SyscallName.WAIT, caller_pid=1, target_pid=child_pid, tick=4)
    )
    assert wait_res.reaped_pid == child_pid
    assert child_pid not in table


def test_wait_without_zombie_blocks_running_caller() -> None:
    handler, table, _ = _make_handler()
    res = handler.invoke(SyscallRequest(syscall=SyscallName.WAIT, caller_pid=1, io_ticks=2, tick=6))

    assert res.blocked is True
    assert table.get(1).state is ProcessState.WAITING


def test_kill_defers_signal_in_uninterruptible_sleep() -> None:
    handler, table, _ = _make_handler()
    fork_res = handler.invoke(SyscallRequest(syscall=SyscallName.FORK, caller_pid=1, tick=1))
    assert isinstance(fork_res.return_value, int)
    child_pid = fork_res.return_value

    child = table.get(child_pid)
    handler.state_machine.transition(child, ProcessState.RUNNING, tick=2)
    handler.state_machine.transition(child, ProcessState.UNINTERRUPTIBLE_SLEEP, tick=3)

    kill_res = handler.invoke(
        SyscallRequest(
            syscall=SyscallName.KILL,
            caller_pid=1,
            target_pid=child_pid,
            signal="SIGKILL",
            tick=4,
        )
    )

    assert kill_res.pending_signal == "SIGKILL"
    assert handler.pending_signals[child_pid] == ["SIGKILL"]
    assert child.state is ProcessState.UNINTERRUPTIBLE_SLEEP


def test_read_and_write_log_io_and_block_caller() -> None:
    handler, table, _ = _make_handler()
    read_res = handler.invoke(
        SyscallRequest(syscall=SyscallName.READ, caller_pid=1, io_ticks=1, tick=2)
    )
    assert read_res.blocked is True
    assert table.get(1).state is ProcessState.WAITING
    assert ("read", "ticks=1") in [(op, info) for _, op, info in handler.io_log]

    handler, table, _ = _make_handler()
    write_res = handler.invoke(
        SyscallRequest(syscall=SyscallName.WRITE, caller_pid=1, data="hola", io_ticks=0, tick=5)
    )
    assert write_res.return_value == 4
    assert ("write", "hola") in [(op, info) for _, op, info in handler.io_log]


def test_unsupported_syscall_raises_and_returns_to_user_mode() -> None:
    handler, _, cpu = _make_handler()

    with pytest.raises(ValueError):
        handler.invoke(SyscallRequest(syscall="invalid_op", caller_pid=1))

    assert cpu.mode is CPUMode.USER
