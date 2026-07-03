from pathlib import Path

from systems_architecture.orchestrator.config.contract import (
    TaskClass,
    TaskContract,
    TaskStatus,
)
from systems_architecture.orchestrator.orchestrator import Orchestrator


def test_submit_and_claim_operation(tmp_path: Path) -> None:
    orchestrator = Orchestrator(str(tmp_path))

    contract = TaskContract(
        idempotency_key="op-001",
        project="Project_Gladiator",
        target_agent="programmer",
        task_type="code_review",
        task_class=TaskClass.OPERATION,
    )

    orchestrator.submit(contract)
    claimed = orchestrator.claim_next("programmer")

    assert claimed is not None
    assert claimed.status == TaskStatus.PROCESSING


def test_complete_operation(tmp_path: Path) -> None:
    orchestrator = Orchestrator(str(tmp_path))

    contract = TaskContract(
        idempotency_key="op-002",
        project="Project_Gladiator",
        target_agent="security",
        task_type="scan",
        task_class=TaskClass.OPERATION,
    )

    orchestrator.submit(contract)
    claimed = orchestrator.claim_next("security")
    assert claimed is not None

    orchestrator.complete(claimed, {"result": "clean"})

    assert len(list((tmp_path / "completed").glob("*.json"))) == 1


def test_development_waits_for_simulation_batch(tmp_path: Path) -> None:
    orchestrator = Orchestrator(str(tmp_path))

    contract = TaskContract(
        idempotency_key="dev-001",
        project="Project_Gladiator",
        target_agent="blender",
        task_type="mesh_blockout",
        task_class=TaskClass.DEVELOPMENT,
        simulation_required=True,
        simulation_runs_required=100_000,
    )

    orchestrator.submit(contract)
    claimed = orchestrator.claim_next("blender")
    assert claimed is not None

    orchestrator.complete(claimed, {"mesh": "helmet.fbx"})

    verifying = list((tmp_path / "verifying").glob("*.json"))
    assert len(verifying) == 1

    waiting = orchestrator._read(verifying[0])
    orchestrator.record_simulation_batch(waiting, passed_runs=100_000)

    assert len(list((tmp_path / "completed").glob("*.json"))) == 1
