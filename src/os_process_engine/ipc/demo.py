"""Demostración y orquestación IPC con múltiples procesos reales (E3-C).

Orquesta ``N`` productores y ``M`` consumidores reales mediante ``multiprocessing``
(compatible con ``spawn`` en Windows), combinando:
    - ``SharedBuffer`` (E3-B) para el intercambio sincronizado de mensajes binarios.
    - ``PipeChannel`` (E3-A) para el reporte estructurado de resultados al coordinador.
"""

from __future__ import annotations

import logging
import multiprocessing
import os
import struct
import time
from contextlib import suppress
from dataclasses import dataclass
from multiprocessing.process import BaseProcess

from os_process_engine.ipc.pipe_channel import (
    PipeChannel,
    PipeChannelError,
    PipeEndpoint,
    PipeMessage,
)
from os_process_engine.ipc.shared_buffer import (
    BufferEmptyError,
    SharedBuffer,
    SharedBufferDescriptor,
)
from os_process_engine.ipc.sync import IPCError, validate_positive_int, validate_timeout

log = logging.getLogger(__name__)

_ITEM_STRUCT = struct.Struct("<II")
_DEFAULT_SLOT_SIZE = 32
_DEFAULT_TIMEOUT = 10.0


class IPCDemoError(IPCError):
    """Error durante la ejecución de la demostración IPC multi-proceso."""


@dataclass(frozen=True, slots=True, kw_only=True)
class IPCDemoResult:
    """Resumen verificable de una ejecución de ``run_ipc_demo``."""

    producers: int
    consumers: int
    items_per_producer: int
    total_sent: int
    total_received: int
    unique_items: int
    duplicates: int
    missing: int
    pipe_acks: int
    orphans_terminated: int
    elapsed_ms: float
    integrity_ok: bool


def _encode_item(producer_id: int, seq: int) -> bytes:
    """Codifica un par ``(producer_id, seq)`` en binario de 8 bytes."""
    return _ITEM_STRUCT.pack(producer_id, seq)


def _decode_item(payload: bytes) -> tuple[int, int]:
    """Decodifica un elemento recibido del ``SharedBuffer``."""
    if len(payload) != _ITEM_STRUCT.size:
        raise IPCDemoError(f"Tamaño de mensaje inesperado en demo IPC: {len(payload)} bytes")
    producer_id, seq = _ITEM_STRUCT.unpack(payload)
    return int(producer_id), int(seq)


def _producer_worker(
    producer_id: int,
    items_count: int,
    descriptor: SharedBufferDescriptor,
    pipe_end: PipeEndpoint,
    timeout: float,
) -> None:
    """Proceso hijo productor: escribe ``items_count`` mensajes y reporta por pipe."""
    sent = 0
    with pipe_end, SharedBuffer.attach(descriptor) as buffer:
        for seq in range(items_count):
            buffer.put(_encode_item(producer_id, seq), timeout=timeout)
            sent += 1
        pipe_end.send(
            PipeMessage(
                sender_pid=os.getpid(),
                kind="PRODUCER_DONE",
                payload={"producer_id": producer_id, "sent": sent},
            )
        )


def _consumer_worker(
    consumer_id: int,
    expected_count: int,
    descriptor: SharedBufferDescriptor,
    pipe_end: PipeEndpoint,
    timeout: float,
) -> None:
    """Proceso hijo consumidor: extrae ``expected_count`` mensajes y los reporta por pipe."""
    received: list[tuple[int, int]] = []
    with pipe_end, SharedBuffer.attach(descriptor) as buffer:
        for _ in range(expected_count):
            try:
                raw = buffer.get(timeout=timeout)
            except BufferEmptyError as exc:
                pipe_end.send(
                    PipeMessage(
                        sender_pid=os.getpid(),
                        kind="CONSUMER_ERROR",
                        payload=str(exc),
                    )
                )
                raise
            received.append(_decode_item(raw))

        pipe_end.send(
            PipeMessage(
                sender_pid=os.getpid(),
                kind="CONSUMER_DONE",
                payload={"consumer_id": consumer_id, "items": list(received)},
            )
        )


def _distribute_counts(total: int, workers: int) -> list[int]:
    """Reparte ``total`` elementos de forma balanceada entre ``workers`` consumidores."""
    base, extra = divmod(total, workers)
    return [base + (1 if idx < extra else 0) for idx in range(workers)]


def _cleanup_processes(processes: list[BaseProcess]) -> int:
    """Garantiza terminación de procesos hijos rezagados o huérfanos."""
    terminated = 0
    for proc in processes:
        if proc.is_alive():
            proc.terminate()
            proc.join(timeout=2.0)
            if proc.is_alive():
                with suppress(AttributeError):
                    proc.kill()
                proc.join(timeout=1.0)
            terminated += 1
        elif proc.exitcode is None:
            proc.join(timeout=1.0)
    return terminated


def _validate_slot_and_timeout(slot_size: int, timeout: float) -> tuple[int, float]:
    slot = validate_positive_int(slot_size, "slot_size")
    if slot < _ITEM_STRUCT.size:
        raise ValueError(f"slot_size debe ser >= {_ITEM_STRUCT.size} bytes (se recibió {slot})")
    wait = validate_timeout(timeout)
    if wait is None or wait <= 0:
        raise ValueError("timeout debe ser un número positivo")
    return slot, wait


def _collect_pipe_results(
    channels: list[PipeChannel],
    deadline: float,
) -> tuple[int, list[tuple[int, int]], int]:
    """Recoge los resultados IPC utilizando un plazo de espera compartido."""
    sent_total = 0
    received_items: list[tuple[int, int]] = []
    pipe_acks = 0

    for chan in channels:
        remaining = max(0.0, deadline - time.monotonic())

        try:
            msg = chan.parent.receive(timeout=remaining)
        except PipeChannelError as exc:
            raise IPCDemoError(f"No se pudo recibir un resultado IPC: {exc}") from exc

        if not isinstance(msg, PipeMessage) or not isinstance(msg.payload, dict):
            raise IPCDemoError(f"Mensaje inesperado por pipe: {msg!r}")

        pipe_acks += 1

        if msg.kind == "PRODUCER_DONE":
            sent_raw = msg.payload.get("sent", 0)

            if not isinstance(sent_raw, int):
                raise IPCDemoError(f"Conteo inválido en PRODUCER_DONE: {sent_raw!r}")

            sent_total += sent_raw

        elif msg.kind == "CONSUMER_DONE":
            items_raw = msg.payload.get("items", [])

            if not isinstance(items_raw, list):
                raise IPCDemoError(f"Lista inválida en CONSUMER_DONE: {items_raw!r}")

            for item in items_raw:
                if not isinstance(item, tuple) or len(item) != 2:
                    raise IPCDemoError(f"Elemento inválido en CONSUMER_DONE: {item!r}")

                received_items.append((int(item[0]), int(item[1])))

        else:
            raise IPCDemoError(f"Tipo de mensaje desconocido: {msg.kind}")

    return sent_total, received_items, pipe_acks


def run_ipc_demo(  # noqa: PLR0913 - parámetros de configuración de la demo
    *,
    producers: int = 2,
    consumers: int = 2,
    items_per_producer: int = 20,
    capacity: int = 8,
    slot_size: int = _DEFAULT_SLOT_SIZE,
    timeout: float = _DEFAULT_TIMEOUT,
) -> IPCDemoResult:
    """Ejecuta una demostración productor-consumidor con procesos reales del SO.

    Args:
        producers: Cantidad de procesos productores (>= 1).
        consumers: Cantidad de procesos consumidores (>= 1).
        items_per_producer: Mensajes producidos por cada productor (>= 1).
        capacity: Capacidad en ranuras del ``SharedBuffer`` (>= 1).
        slot_size: Tamaño máximo por ranura en bytes (>= 8).
        timeout: Tiempo máximo de espera por operación/join en segundos (> 0).

    Raises:
        TypeError, ValueError: si algún parámetro es inválido.
        IPCDemoError: si algún proceso hijo falla o vence el tiempo de espera.
    """
    n_prod = validate_positive_int(producers, "producers")
    n_cons = validate_positive_int(consumers, "consumers")
    n_items = validate_positive_int(items_per_producer, "items_per_producer")
    cap = validate_positive_int(capacity, "capacity")
    slot, wait = _validate_slot_and_timeout(slot_size, timeout)
    ctx = multiprocessing.get_context("spawn")
    total_expected = n_prod * n_items
    consumer_quotas = _distribute_counts(total_expected, n_cons)
    channels: list[PipeChannel] = []
    processes: list[BaseProcess] = []
    orphans = 0
    start_ns = time.perf_counter_ns()

    try:
        with SharedBuffer(cap, slot, mp_context=ctx) as buffer:
            descriptor = buffer.descriptor
            for pid_idx in range(n_prod):
                chan = PipeChannel(duplex=False)
                channels.append(chan)
                proc: BaseProcess = ctx.Process(
                    target=_producer_worker,
                    args=(pid_idx, n_items, descriptor, chan.child, wait),
                    name=f"ipc-producer-{pid_idx}",
                )
                processes.append(proc)

            for cid_idx, quota in enumerate(consumer_quotas):
                chan = PipeChannel(duplex=False)
                channels.append(chan)
                cproc: BaseProcess = ctx.Process(
                    target=_consumer_worker,
                    args=(cid_idx, quota, descriptor, chan.child, wait),
                    name=f"ipc-consumer-{cid_idx}",
                )
                processes.append(cproc)

            for proc in processes:
                proc.start()
            for chan in channels:
                chan.child.close()

            deadline = time.monotonic() + wait + 5.0

            # Leer los pipes antes de join para que los hijos puedan terminar.
            sent_total, received_items, pipe_acks = _collect_pipe_results(
                channels,
                deadline,
            )

            for proc in processes:
                proc.join(timeout=max(0.0, deadline - time.monotonic()))

            failed = [
                f"{proc.name}(exitcode={proc.exitcode})"
                for proc in processes
                if proc.is_alive() or proc.exitcode != 0
            ]

            if failed:
                raise IPCDemoError(f"Fallo o timeout en procesos IPC: {', '.join(failed)}")

    finally:
        orphans = _cleanup_processes(processes)
        for chan in channels:
            chan.close()

    elapsed_ms = (time.perf_counter_ns() - start_ns) / 1_000_000
    expected_set = {(p, s) for p in range(n_prod) for s in range(n_items)}
    received_set = set(received_items)
    duplicates = len(received_items) - len(received_set)
    missing = len(expected_set - received_set)
    integrity_ok = (
        sent_total == total_expected
        and len(received_items) == total_expected
        and duplicates == 0
        and missing == 0
        and orphans == 0
    )

    log.info(
        "Demo IPC completada: productores=%d, consumidores=%d, enviados=%d, recibidos=%d, ok=%s",
        n_prod,
        n_cons,
        sent_total,
        len(received_items),
        integrity_ok,
    )

    return IPCDemoResult(
        producers=n_prod,
        consumers=n_cons,
        items_per_producer=n_items,
        total_sent=sent_total,
        total_received=len(received_items),
        unique_items=len(received_set),
        duplicates=duplicates,
        missing=missing,
        pipe_acks=pipe_acks,
        orphans_terminated=orphans,
        elapsed_ms=elapsed_ms,
        integrity_ok=integrity_ok,
    )
