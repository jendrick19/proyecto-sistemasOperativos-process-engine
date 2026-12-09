"""Pruebas unitarias y multiproceso para el canal IPC basado en tuberías."""

from __future__ import annotations

import os
from multiprocessing import Process, get_context

import pytest

from os_process_engine.ipc.pipe_channel import (
    PipeChannel,
    PipeClosedError,
    PipeEndpoint,
    PipeMessage,
    PipeTimeoutError,
)


def _worker_echo(endpoint: PipeEndpoint) -> None:
    """Proceso hijo que confirma su inicio y responde con ACK."""
    with endpoint:
        endpoint.send("READY")

        incoming = endpoint.receive(timeout=5.0)

        assert isinstance(incoming, PipeMessage)
        assert isinstance(incoming.payload, str)

        reply = PipeMessage(
            sender_pid=os.getpid(),
            kind="ACK",
            payload=f"recibido:{incoming.payload}",
        )

        endpoint.send(reply)


def _worker_send_and_exit(endpoint: PipeEndpoint, text: str) -> None:
    """Proceso hijo que envía un dato y cierra su extremo inmediatamente."""
    with endpoint:
        endpoint.send(text)


@pytest.mark.timeout(30)
def test_pipe_channel_ipc_real_entre_procesos() -> None:
    """Verifica el intercambio real bajo spawn, separando arranque y respuesta."""
    with PipeChannel(duplex=True) as channel:
        assert channel.duplex is True
        assert channel.parent.name == "parent"
        assert channel.child.name == "child"

        ctx = get_context("spawn")
        proc = ctx.Process(
            target=_worker_echo,
            args=(channel.child,),
        )
        proc.start()

        try:
            channel.child.close()

            assert channel.parent.receive(timeout=10.0) == "READY"

            msg = PipeMessage(
                sender_pid=os.getpid(),
                kind="DATA",
                payload="hola_kernel",
            )

            channel.parent.send(msg)

            assert channel.parent.has_data(timeout=5.0) is True

            response = channel.parent.receive(timeout=2.0)

            proc.join(timeout=3.0)

            assert proc.exitcode == 0
            assert isinstance(response, PipeMessage)
            assert response.kind == "ACK"
            assert response.payload == "recibido:hola_kernel"

        finally:
            if proc.is_alive():
                proc.terminate()
                proc.join(timeout=2.0)

            if proc.is_alive():
                proc.kill()
                proc.join(timeout=2.0)

            if not proc.is_alive():
                proc.close()


@pytest.mark.timeout(5)
def test_pipe_channel_eof_al_cerrar_extremo_remoto() -> None:
    """Verifica que leer tras el cierre del proceso emisor lance PipeClosedError (EOF)."""
    with PipeChannel(duplex=False) as channel:
        assert channel.duplex is False
        proc = Process(target=_worker_send_and_exit, args=(channel.child, "ultimo_dato"))
        proc.start()
        channel.child.close()

        assert channel.parent.receive(timeout=2.0) == "ultimo_dato"
        proc.join(timeout=2.0)
        assert proc.exitcode == 0

        with pytest.raises(PipeClosedError):
            channel.parent.receive(timeout=0.5)


def test_pipe_channel_timeout_sin_datos() -> None:
    """Verifica que receive() lance PipeTimeoutError si no llegan datos a tiempo."""
    with PipeChannel(duplex=True) as channel:
        assert channel.parent.has_data(timeout=0.0) is False
        with pytest.raises(PipeTimeoutError):
            channel.parent.receive(timeout=0.05)


def test_pipe_channel_validaciones_y_cierre() -> None:
    """Verifica validación de timeout negativo y operaciones sobre canal cerrado."""
    channel = PipeChannel(duplex=True)
    with pytest.raises(ValueError, match="negativo"):
        channel.parent.receive(timeout=-1.0)
    with pytest.raises(ValueError, match="negativo"):
        channel.parent.has_data(timeout=-0.5)

    # Enviar al cerrar el extremo receptor provoca BrokenPipeError -> PipeClosedError
    channel.child.close()
    with pytest.raises(PipeClosedError):
        channel.parent.send("sin_receptor")

    # Cierre idempotente (llamar close dos veces no falla)
    channel.close()
    channel.close()
    assert channel.parent.closed is True
    assert channel.child.closed is True

    with pytest.raises(PipeClosedError):
        channel.parent.send("fallo")
    with pytest.raises(PipeClosedError):
        channel.parent.receive(timeout=0.1)
    with pytest.raises(PipeClosedError):
        channel.parent.has_data()
