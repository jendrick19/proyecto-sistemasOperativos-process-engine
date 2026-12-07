"""Comunicación interprocesos real del SO: pipes y memoria compartida.

Dueño: E3 IPC.
"""

from __future__ import annotations

from os_process_engine.ipc.shared_buffer import (
    HEADER_SIZE,
    SLOT_HEADER_SIZE,
    BufferClosedError,
    BufferEmptyError,
    BufferFullError,
    BufferState,
    InvalidMessageError,
    SharedBuffer,
    SharedBufferDescriptor,
)
from os_process_engine.ipc.sync import IPCError, ProducerConsumerSync, SyncTimeoutError

__all__ = [
    "HEADER_SIZE",
    "SLOT_HEADER_SIZE",
    "BufferClosedError",
    "BufferEmptyError",
    "BufferFullError",
    "BufferState",
    "IPCError",
    "InvalidMessageError",
    "ProducerConsumerSync",
    "SharedBuffer",
    "SharedBufferDescriptor",
    "SyncTimeoutError",
]
