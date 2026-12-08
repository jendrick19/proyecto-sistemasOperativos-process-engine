"""Pruebas unitarias para CPUContext, CPUMode y PrivilegeError."""

from __future__ import annotations

import pytest

from os_process_engine.core.cpu_mode import CPUContext, CPUMode, PrivilegeError


def test_initial_state_is_user_mode() -> None:
    ctx = CPUContext()
    assert ctx.mode is CPUMode.USER
    assert ctx.is_user is True
    assert ctx.is_kernel is False
    assert ctx.mode_switches == 0
    assert ctx.history == []


def test_enter_and_exit_kernel_mode_records_history() -> None:
    ctx = CPUContext()
    assert ctx.enter_kernel("syscall:fork", pid=1, tick=10) is CPUMode.KERNEL
    assert ctx.is_kernel is True
    assert ctx.is_user is False
    assert ctx.mode_switches == 1

    assert ctx.exit_to_user("return:fork", pid=1, tick=11) is CPUMode.USER
    assert ctx.is_user is True
    assert ctx.mode_switches == 2
    assert len(ctx.history) == 2
    assert ctx.history[0].from_mode is CPUMode.USER
    assert ctx.history[0].to_mode is CPUMode.KERNEL
    assert ctx.history[1].from_mode is CPUMode.KERNEL
    assert ctx.history[1].to_mode is CPUMode.USER


def test_duplicate_mode_calls_do_not_increment_switches() -> None:
    ctx = CPUContext()
    assert ctx.exit_to_user("already_user") is CPUMode.USER
    assert ctx.mode_switches == 0
    assert ctx.history == []

    ctx.enter_kernel("trap")
    assert ctx.enter_kernel("nested_trap") is CPUMode.KERNEL
    assert ctx.mode_switches == 1
    assert len(ctx.history) == 1


def test_require_kernel_raises_in_user_mode_and_passes_in_kernel() -> None:
    ctx = CPUContext()
    with pytest.raises(PrivilegeError):
        ctx.require_kernel("acceso a tabla de procesos")

    ctx.enter_kernel("syscall:kill")
    ctx.require_kernel("acceso a tabla de procesos")
