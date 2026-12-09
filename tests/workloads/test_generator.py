"""Pruebas del generador de cargas de procesos."""

from __future__ import annotations

import random
from pathlib import Path

import pytest
from pydantic import ValidationError

from os_process_engine.workloads.generator import (
    BUILTIN_SCENARIOS,
    GenerationSpec,
    ProcessSpec,
    Scenario,
    WorkloadError,
    WorkloadKind,
    generate_workload,
    load_builtin_scenario,
    load_scenario,
)


def test_proceso_cpu_bound() -> None:
    process = ProcessSpec(
        pid=1,
        arrival_tick=0,
        priority=2,
        cpu_bursts=(20,),
    )

    assert process.pid == 1
    assert process.arrival_tick == 0
    assert process.priority == 2
    assert process.cpu_bursts == (20,)
    assert process.io_bursts == ()


def test_proceso_io_bound() -> None:
    process = ProcessSpec(
        pid=2,
        arrival_tick=3,
        priority=1,
        cpu_bursts=(2, 3, 1),
        io_bursts=(5, 8),
    )

    assert process.cpu_bursts == (2, 3, 1)
    assert process.io_bursts == (5, 8)
    assert sum(process.cpu_bursts) == 6
    assert sum(process.io_bursts) == 13


@pytest.mark.parametrize(
    ("field", "value"),
    [
        ("pid", 0),
        ("arrival_tick", -1),
        ("priority", -1),
        ("cpu_bursts", ()),
        ("cpu_bursts", (0,)),
    ],
)
def test_rechaza_proceso_invalido(field: str, value: object) -> None:
    data: dict[str, object] = {
        "pid": 1,
        "arrival_tick": 0,
        "priority": 0,
        "cpu_bursts": (10,),
    }

    data[field] = value

    with pytest.raises(ValidationError):
        ProcessSpec.model_validate(data)


def test_rechaza_rafagas_desbalanceadas() -> None:
    with pytest.raises(ValidationError):
        ProcessSpec(
            pid=1,
            arrival_tick=0,
            cpu_bursts=(2, 3),
            io_bursts=(),
        )


def test_configuracion_generador() -> None:
    config = GenerationSpec(
        count=100,
        kind="mixed",
    )

    assert config.count == 100
    assert config.kind == "mixed"
    assert config.seed == 42
    assert config.arrival_window == 0


@pytest.mark.parametrize(
    ("field", "value"),
    [
        ("count", 0),
        ("count", 100_001),
        ("kind", "unknown"),
        ("seed", -1),
        ("arrival_window", -1),
    ],
)
def test_rechaza_configuracion_invalida(field: str, value: object) -> None:
    data: dict[str, object] = {
        "count": 100,
        "kind": "mixed",
        "seed": 42,
        "arrival_window": 10,
    }

    data[field] = value

    with pytest.raises(ValidationError):
        GenerationSpec.model_validate(data)


@pytest.mark.parametrize("kind", ["cpu_bound", "io_bound", "mixed"])
def test_generacion_reproducible(kind: WorkloadKind) -> None:
    config = GenerationSpec(
        count=20,
        kind=kind,
        seed=42,
        arrival_window=10,
    )

    processes = generate_workload(config)

    assert processes == generate_workload(config)
    assert len(processes) == 20
    assert {p.pid for p in processes} == set(range(1, 21))
    assert all(0 <= p.arrival_tick <= 10 for p in processes)
    assert all(0 <= p.priority <= 9 for p in processes)

    assert list(processes) == sorted(
        processes,
        key=lambda p: (p.arrival_tick, p.pid),
    )


def test_semillas_diferentes() -> None:
    first = generate_workload(GenerationSpec(count=10, kind="mixed", seed=1))

    second = generate_workload(GenerationSpec(count=10, kind="mixed", seed=2))

    assert first != second


def test_generacion_cpu_bound() -> None:
    processes = generate_workload(GenerationSpec(count=10, kind="cpu_bound"))

    for process in processes:
        assert len(process.cpu_bursts) == 1
        assert 12 <= process.cpu_bursts[0] <= 30
        assert process.io_bursts == ()


def test_generacion_io_bound() -> None:
    processes = generate_workload(GenerationSpec(count=10, kind="io_bound"))

    for process in processes:
        assert 2 <= len(process.cpu_bursts) <= 4
        assert len(process.io_bursts) == len(process.cpu_bursts) - 1
        assert all(1 <= tick <= 3 for tick in process.cpu_bursts)
        assert all(4 <= tick <= 10 for tick in process.io_bursts)


@pytest.mark.parametrize(
    ("count", "expected_io"),
    [(10, 5), (11, 5)],
)
def test_generacion_mixta(count: int, expected_io: int) -> None:
    processes = generate_workload(GenerationSpec(count=count, kind="mixed"))

    assert len(processes) == count
    assert sum(bool(p.io_bursts) for p in processes) == expected_io
    assert all(p.arrival_tick == 0 for p in processes)


def test_generador_no_modifica_aleatoriedad_global() -> None:
    previous_state = random.getstate()

    generate_workload(GenerationSpec(count=10, kind="mixed"))

    assert random.getstate() == previous_state


def test_generacion_masiva() -> None:
    processes = generate_workload(
        GenerationSpec(
            count=1000,
            kind="mixed",
            arrival_window=100,
        )
    )

    assert len(processes) == 1000
    assert len({p.pid for p in processes}) == 1000
    assert sum(bool(p.io_bursts) for p in processes) == 500


@pytest.mark.parametrize("source", ["empty", "both", "duplicate"])
def test_fuente_invalida(source: str) -> None:
    process = ProcessSpec(
        pid=1,
        arrival_tick=0,
        cpu_bursts=(2,),
    )

    spec = GenerationSpec(count=2, kind="mixed")

    with pytest.raises(ValidationError):
        if source == "empty":
            Scenario(name="invalid")
        elif source == "both":
            Scenario(
                name="invalid",
                processes=(process,),
                generation=spec,
            )
        else:
            Scenario(
                name="invalid",
                processes=(process, process),
            )


@pytest.mark.parametrize(
    ("field", "value"),
    [
        ("name", ""),
        ("context_switch_ticks", -1),
        ("quantum_options", [0]),
        ("aging_interval", 0),
    ],
)
def test_parametros_escenario_invalidos(field: str, value: object) -> None:
    data: dict[str, object] = {
        "name": "valid",
        "generation": {
            "count": 2,
            "kind": "mixed",
        },
    }

    data[field] = value

    with pytest.raises(ValidationError):
        Scenario.model_validate(data)


def test_cargar_procesos_explicitos(tmp_path: Path) -> None:
    path = tmp_path / "explicit.toml"

    path.write_text(
        'name = "explicit"\n'
        "context_switch_ticks = 1\n"
        "quantum_options = [2, 4]\n"
        "aging_interval = 3\n"
        "[[processes]]\n"
        "pid = 3\n"
        "arrival_tick = 5\n"
        "cpu_bursts = [2, 1]\n"
        "io_bursts = [3]\n"
        "[[processes]]\n"
        "pid = 2\n"
        "arrival_tick = 0\n"
        "cpu_bursts = [4]\n"
        "[[processes]]\n"
        "pid = 1\n"
        "arrival_tick = 0\n"
        "cpu_bursts = [5]\n",
        encoding="utf-8",
    )

    scenario = load_scenario(path)
    processes = scenario.build_processes()

    assert scenario.name == "explicit"
    assert scenario.context_switch_ticks == 1
    assert scenario.quantum_options == (2, 4)
    assert scenario.aging_interval == 3
    assert [p.pid for p in processes] == [1, 2, 3]
    assert processes[2].io_bursts == (3,)


def test_cargar_generacion(tmp_path: Path) -> None:
    path = tmp_path / "generated.toml"

    path.write_text(
        'name = "generated"\n'
        "[generation]\n"
        "count = 6\n"
        'kind = "mixed"\n'
        "seed = 42\n"
        "arrival_window = 10\n",
        encoding="utf-8",
    )

    scenario = load_scenario(str(path))

    expected = generate_workload(
        GenerationSpec(
            count=6,
            kind="mixed",
            seed=42,
            arrival_window=10,
        )
    )

    assert scenario.build_processes() == expected
    assert scenario.build_processes() == expected


@pytest.mark.parametrize(
    "content",
    [
        "[invalid",
        'name = "empty"',
        'name = "invalid"\n[generation]\ncount = 0\nkind = "mixed"',
    ],
)
def test_toml_invalido(tmp_path: Path, content: str) -> None:
    path = tmp_path / "invalid.toml"
    path.write_text(content, encoding="utf-8")

    with pytest.raises(WorkloadError):
        load_scenario(path)


def test_archivo_ausente(tmp_path: Path) -> None:
    with pytest.raises(WorkloadError):
        load_scenario(tmp_path / "missing.toml")


def test_archivo_no_utf8(tmp_path: Path) -> None:
    path = tmp_path / "invalid.toml"
    path.write_bytes(b"\xff")

    with pytest.raises(WorkloadError):
        load_scenario(path)


def test_escenario_convoy() -> None:
    scenario = load_builtin_scenario("convoy")
    processes = scenario.build_processes()

    assert scenario.name == "convoy"
    assert scenario.context_switch_ticks == 0
    assert len(processes) == 3
    assert [p.pid for p in processes] == [1, 2, 3]
    assert [p.cpu_bursts for p in processes] == [
        (10,),
        (2,),
        (2,),
    ]
    assert all(p.arrival_tick == 0 for p in processes)
    assert all(not p.io_bursts for p in processes)


def test_escenario_round_robin() -> None:
    scenario = load_builtin_scenario("rr_quantum")
    processes = scenario.build_processes()

    assert scenario.name == "rr_quantum"
    assert scenario.quantum_options == (1, 2, 4, 8)
    assert scenario.context_switch_ticks == 1
    assert len(processes) == 3
    assert sum(bool(p.io_bursts) for p in processes) == 2


def test_escenario_starvation() -> None:
    scenario = load_builtin_scenario("starvation")
    processes = scenario.build_processes()

    assert scenario.name == "starvation"
    assert scenario.aging_interval == 1
    assert len(processes) == 6

    assert processes[0].priority == 9
    assert all(p.priority == 1 for p in processes[1:])

    assert [p.arrival_tick for p in processes] == [0, 0, 2, 4, 6, 8]


def test_escenario_stress() -> None:
    scenario = load_builtin_scenario("stress")
    processes = scenario.build_processes()

    assert scenario.name == "stress"
    assert scenario.context_switch_ticks == 1
    assert scenario.quantum_options == (2, 4, 8)
    assert len(processes) == 1000
    assert len({p.pid for p in processes}) == 1000
    assert sum(bool(p.io_bursts) for p in processes) == 500
    assert all(0 <= p.arrival_tick <= 100 for p in processes)
    assert processes == scenario.build_processes()


@pytest.mark.parametrize(
    "name",
    ["unknown", "../convoy", "convoy.toml"],
)
def test_escenario_preconfigurado_invalido(name: str) -> None:
    with pytest.raises(WorkloadError):
        load_builtin_scenario(name)


def test_escenarios_desde_otro_directorio(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.chdir(tmp_path)

    for name in BUILTIN_SCENARIOS:
        scenario = load_builtin_scenario(name)

        assert scenario.name == name
        assert scenario.build_processes()
