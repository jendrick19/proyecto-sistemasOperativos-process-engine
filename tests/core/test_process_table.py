"""Pruebas unitarias para la tabla de procesos y ciclo de vida (E1-B)."""

from __future__ import annotations

import pytest

from os_process_engine.core.pcb import PCB
from os_process_engine.core.process_table import (
    DuplicatePIDError,
    ProcessLifecycleError,
    ProcessNotFoundError,
    ProcessTable,
    ProcessTableError,
)
from os_process_engine.core.states import InvalidTransitionError, ProcessState


def test_alta_consulta_y_unicidad_de_pid() -> None:
    tabla = ProcessTable()
    p1 = PCB(pid=1, name="init", state=ProcessState.READY)
    p2 = PCB(pid=2, ppid=1, name="worker", state=ProcessState.NEW)

    assert tabla.add(p1) is p1
    assert tabla.add(p2, require_parent=True) is p2
    assert len(tabla) == 2
    assert 1 in tabla
    assert 99 not in tabla
    assert tabla.get(1) is p1
    assert tabla.find(2) is p2
    assert tabla.find(99) is None
    assert tabla.all_processes() == [p1, p2]

    with pytest.raises(DuplicatePIDError):
        tabla.add(PCB(pid=1))


def test_errores_de_busqueda_y_tipos_invalidos() -> None:
    tabla = ProcessTable()
    assert issubclass(DuplicatePIDError, ProcessTableError)
    assert issubclass(ProcessNotFoundError, ProcessTableError)
    assert issubclass(ProcessLifecycleError, ProcessTableError)

    with pytest.raises(ProcessNotFoundError):
        tabla.get(10)

    with pytest.raises(ProcessNotFoundError):
        tabla.add(PCB(pid=5, ppid=99), require_parent=True)

    with pytest.raises(TypeError):
        tabla.add("no-es-pcb")  # type: ignore[arg-type]

    with pytest.raises(TypeError):
        tabla.get(True)

    with pytest.raises(ValueError):
        tabla.get(-1)


def test_relaciones_padre_hijo_y_filtros_por_estado() -> None:
    tabla = ProcessTable()
    padre = tabla.add(PCB(pid=1, state=ProcessState.RUNNING))
    hijo1 = tabla.add(PCB(pid=2, ppid=1, state=ProcessState.READY))
    hijo2 = tabla.add(PCB(pid=3, ppid=1, state=ProcessState.WAITING))

    assert tabla.get_parent(2) is padre
    assert tabla.get_parent(1) is None
    assert tabla.get_children(1) == [hijo1, hijo2]
    assert tabla.list_by_state(ProcessState.READY) == [hijo1]
    assert tabla.active_processes() == [padre, hijo1, hijo2]


def test_ciclo_de_vida_zombie_y_reap() -> None:
    tabla = ProcessTable()
    padre = tabla.add(PCB(pid=1, state=ProcessState.RUNNING))
    hijo = tabla.add(
        PCB(pid=2, ppid=1, arrival_tick=0, remaining_burst=4, state=ProcessState.READY)
    )
    hijo.record_start(1)
    hijo.state = ProcessState.RUNNING

    with pytest.raises(ProcessLifecycleError):
        tabla.reap(2)

    huerfanos = tabla.terminate(2, tick=5)
    assert huerfanos == []
    assert hijo.state is ProcessState.TERMINATED
    assert hijo.finish_tick == 5
    assert tabla.is_zombie(2) is True
    assert tabla.list_zombies(ppid=1) == [hijo]
    assert tabla.active_processes() == [padre]
    assert tabla.get_children(1, include_zombies=False) == []

    recolectado = tabla.reap(2)
    assert recolectado is hijo
    assert 2 not in tabla
    assert tabla.list_zombies() == []


def test_huerfanos_son_adoptados_al_terminar_padre() -> None:
    tabla = ProcessTable(init_pid=1)
    init = tabla.add(PCB(pid=1, state=ProcessState.READY))
    padre = tabla.add(PCB(pid=10, ppid=1, state=ProcessState.RUNNING))
    hijo_a = tabla.add(PCB(pid=11, ppid=10, state=ProcessState.READY))
    hijo_b = tabla.add(PCB(pid=12, ppid=10, state=ProcessState.WAITING))

    huerfanos = tabla.terminate(10)
    assert huerfanos == [hijo_a, hijo_b]
    assert hijo_a.ppid == init.pid
    assert hijo_b.ppid == init.pid
    assert tabla.get_children(1) == [padre, hijo_a, hijo_b]

    tabla.reap(10)
    assert 10 not in tabla


def test_estado_d_no_puede_terminarse_directamente() -> None:
    tabla = ProcessTable()
    pcb = tabla.add(PCB(pid=7, state=ProcessState.UNINTERRUPTIBLE_SLEEP))

    with pytest.raises(InvalidTransitionError, match="estado D"):
        tabla.terminate(7)

    assert pcb.state is ProcessState.UNINTERRUPTIBLE_SLEEP
    assert tabla.is_zombie(7) is False


def test_iteracion_init_pid_e_is_zombie_en_proceso_activo() -> None:
    tabla = ProcessTable(init_pid=1)
    p1 = tabla.add(PCB(pid=1, state=ProcessState.READY))
    p2 = tabla.add(PCB(pid=2, ppid=1, state=ProcessState.RUNNING))

    assert tabla.init_pid == 1
    assert tabla.is_zombie(2) is False
    assert list(tabla) == [p1, p2]


def test_remove_reap_zombies_y_clear() -> None:
    tabla = ProcessTable()
    padre = tabla.add(PCB(pid=1, state=ProcessState.RUNNING))
    hijo1 = tabla.add(
        PCB(pid=2, ppid=1, arrival_tick=0, remaining_burst=2, state=ProcessState.READY)
    )
    hijo2 = tabla.add(
        PCB(pid=3, ppid=1, arrival_tick=0, remaining_burst=2, state=ProcessState.READY)
    )
    hijo1.record_start(0)
    hijo2.record_start(0)

    tabla.terminate(2, tick=2)
    tabla.terminate(3, tick=3)

    recolectados = tabla.reap_zombies(ppid=1)
    assert recolectados == [hijo1, hijo2]
    assert 2 not in tabla
    assert 3 not in tabla

    nieto = tabla.add(PCB(pid=4, ppid=1, state=ProcessState.READY))
    eliminado = tabla.remove(padre.pid)
    assert eliminado is padre
    assert nieto.ppid is None

    tabla.clear()
    assert len(tabla) == 0
    assert tabla.all_processes() == []


def test_errores_de_ciclo_de_vida_en_terminate_y_reap() -> None:
    tabla = ProcessTable()
    with pytest.raises(ProcessNotFoundError):
        tabla.terminate(999)

    with pytest.raises(ProcessNotFoundError):
        tabla.reap(999)

    pcb = tabla.add(PCB(pid=1, arrival_tick=0, remaining_burst=2, state=ProcessState.READY))
    pcb.record_start(0)
    tabla.terminate(1, tick=2)

    with pytest.raises(ProcessLifecycleError):
        tabla.terminate(1, tick=3)

    tabla.reap(1)
    with pytest.raises(ProcessNotFoundError):
        tabla.reap(1)


def test_huerfanos_cuando_init_pid_no_esta_en_tabla_o_coincide_con_hijo() -> None:
    tabla = ProcessTable(init_pid=2)
    padre = tabla.add(PCB(pid=1, state=ProcessState.RUNNING))
    hijo_init = tabla.add(PCB(pid=2, ppid=1, state=ProcessState.READY))
    tabla_sin_init = ProcessTable(init_pid=50)
    p10 = tabla_sin_init.add(PCB(pid=10, state=ProcessState.RUNNING))
    p11 = tabla_sin_init.add(PCB(pid=11, ppid=10, state=ProcessState.READY))

    huerfanos_1 = tabla.terminate(1)
    assert huerfanos_1 == [hijo_init]
    assert padre.pid in tabla
    assert hijo_init.ppid is None

    huerfanos_2 = tabla_sin_init.terminate(p10.pid)
    assert huerfanos_2 == [p11]
    assert p11.ppid is None


def test_validate_pid_negativo_cubre_linea_74() -> None:
    with pytest.raises(ValueError, match="no puede ser negativo"):
        ProcessTable(init_pid=-1)


def test_contains_con_tipo_no_entero_devuelve_false() -> None:
    tabla = ProcessTable()
    tabla.add(PCB(pid=1))

    assert ("1" in tabla) is False
    assert (None in tabla) is False
