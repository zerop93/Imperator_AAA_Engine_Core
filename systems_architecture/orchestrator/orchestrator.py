from __future__ import annotations

import json
import os
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from systems_architecture.orchestrator.config.contract import TaskContract, TaskStatus


class IdempotencyStore:
    def __init__(self, root: Path):
        self.root = root
        self.root.mkdir(parents=True, exist_ok=True)

    def claim(self, idempotency_key: str, contract_id: str) -> bool:
        marker = self.root / f"{idempotency_key}.claim"
        try:
            fd = os.open(str(marker), os.O_CREAT | os.O_EXCL | os.O_WRONLY)
            with os.fdopen(fd, "w") as file:
                file.write(contract_id)
            return True
        except FileExistsError:
            return marker.read_text(encoding="utf-8").strip() == contract_id

    def release(self, idempotency_key: str, contract_id: str) -> None:
        marker = self.root / f"{idempotency_key}.claim"
        if marker.exists() and marker.read_text(encoding="utf-8").strip() == contract_id:
            marker.unlink()

    def existing_result(self, idempotency_key: str) -> dict[str, Any] | None:
        result_file = self.root / f"{idempotency_key}.result"
        if result_file.exists():
            return json.loads(result_file.read_text(encoding="utf-8"))
        return None

    def store_result(self, idempotency_key: str, artifacts: dict[str, Any]) -> None:
        result_file = self.root / f"{idempotency_key}.result"
        result_file.write_text(json.dumps(artifacts, indent=2), encoding="utf-8")


class ProjectRegistry:
    def __init__(self, root: Path):
        self.root = root
        self.root.mkdir(parents=True, exist_ok=True)

    def _path(self, project: str) -> Path:
        safe_project = project.replace("/", "_").replace("\\", "_").replace(":", "_")
        return self.root / f"{safe_project}.json"

    def get_state(self, project: str, default: str = "ingested") -> str:
        path = self._path(project)
        if not path.exists():
            return default
        return str(json.loads(path.read_text(encoding="utf-8"))["lifecycle_state"])

    def advance(self, project: str, new_state: str) -> None:
        path = self._path(project)
        history: list[dict[str, str]] = []
        if path.exists():
            history = json.loads(path.read_text(encoding="utf-8")).get("history", [])
        history.append({"state": new_state, "at": datetime.now(timezone.utc).isoformat()})
        path.write_text(
            json.dumps({"lifecycle_state": new_state, "history": history}, indent=2),
            encoding="utf-8",
        )


class Orchestrator:
    def __init__(self, base_dir: str):
        self.base = Path(base_dir)
        self.queue_dir = self.base / "task_queue"
        self.processing_dir = self.base / "processing"
        self.verifying_dir = self.base / "verifying"
        self.completed_dir = self.base / "completed"
        self.failed_dir = self.base / "failed"
        self.logs_dir = self.base / "logs"

        for directory in (
            self.queue_dir,
            self.processing_dir,
            self.verifying_dir,
            self.completed_dir,
            self.failed_dir,
            self.logs_dir,
        ):
            directory.mkdir(parents=True, exist_ok=True)

        self.idempotency = IdempotencyStore(self.base / "config" / "idempotency_store")
        self.projects = ProjectRegistry(self.base / "config" / "projects")

    def submit(self, contract: TaskContract) -> TaskContract:
        cached = self.idempotency.existing_result(contract.idempotency_key)
        if cached is not None:
            contract.status = TaskStatus.COMPLETED
            contract.artifacts = cached
            contract.log_event("duplicate_short_circuit", idempotency_key=contract.idempotency_key)
            self._write(contract, self.completed_dir)
            return contract

        contract.log_event("submitted")
        self._write(contract, self.queue_dir)
        return contract

    def claim_next(self, target_agent: str) -> TaskContract | None:
        for path in sorted(self.queue_dir.glob("*.json")):
            contract = self._read(path)

            if contract.target_agent != target_agent:
                continue

            if not self._dependencies_met(contract):
                continue

            destination = self.processing_dir / path.name
            try:
                os.rename(path, destination)
            except FileNotFoundError:
                continue

            if not self.idempotency.claim(
                contract.idempotency_key,
                str(contract.contract_id),
            ):
                cached = self.idempotency.existing_result(contract.idempotency_key)
                contract.status = TaskStatus.COMPLETED
                contract.artifacts = cached or {}
                self._write(contract, self.completed_dir, remove_from=destination)
                continue

            contract.status = TaskStatus.PROCESSING
            contract.heartbeat_at = datetime.now(timezone.utc)
            contract.log_event("claimed", agent=target_agent)
            self._write(contract, self.processing_dir)
            return contract

        return None

    def _dependencies_met(self, contract: TaskContract) -> bool:
        if not contract.depends_on:
            return True

        completed_ids = {path.stem for path in self.completed_dir.glob("*.json")}
        return all(str(dependency) in completed_ids for dependency in contract.depends_on)

    def sweep_blocked_tasks(self) -> dict[str, int]:
        blocked = 0
        unblocked = 0

        for path in sorted(self.queue_dir.glob("*.json")):
            contract = self._read(path)
            dependencies_met = self._dependencies_met(contract)

            if not dependencies_met and contract.status != TaskStatus.BLOCKED:
                contract.status = TaskStatus.BLOCKED
                contract.log_event("blocked", depends_on=[str(item) for item in contract.depends_on])
                self._write(contract, self.queue_dir)
                blocked += 1

            elif dependencies_met and contract.status == TaskStatus.BLOCKED:
                contract.status = TaskStatus.PENDING
                contract.log_event("unblocked")
                self._write(contract, self.queue_dir)
                unblocked += 1

        return {"blocked": blocked, "unblocked": unblocked}

    def heartbeat(self, contract: TaskContract) -> None:
        contract.heartbeat_at = datetime.now(timezone.utc)
        self._write(contract, self.processing_dir)

    def complete(self, contract: TaskContract, artifacts: dict[str, Any]) -> None:
        contract.artifacts = artifacts
        source = self.processing_dir / f"{contract.contract_id}.json"

        needs_simulation = (
            contract.simulation_required
            and contract.simulation_runs_completed < contract.simulation_runs_required
        )

        if needs_simulation:
            contract.status = TaskStatus.VERIFYING
            contract.log_event(
                "awaiting_simulation",
                runs_completed=contract.simulation_runs_completed,
                runs_required=contract.simulation_runs_required,
            )
            self._write(contract, self.verifying_dir, remove_from=source)
            return

        self._finalize_completion(contract, source)

    def record_simulation_batch(
        self,
        contract: TaskContract,
        passed_runs: int,
        failed_runs: int = 0,
        **detail: Any,
    ) -> None:
        source = self.verifying_dir / f"{contract.contract_id}.json"

        if failed_runs > 0:
            contract.log_event(
                "simulation_batch_failed",
                passed_runs=passed_runs,
                failed_runs=failed_runs,
                **detail,
            )
            self.fail(contract, reason="simulation_failed", src_dir=self.verifying_dir)
            return

        contract.simulation_runs_completed += passed_runs
        contract.log_event(
            "simulation_batch_passed",
            passed_runs=passed_runs,
            runs_completed=contract.simulation_runs_completed,
            runs_required=contract.simulation_runs_required,
            **detail,
        )

        if contract.simulation_runs_completed >= contract.simulation_runs_required:
            self._finalize_completion(contract, source)
        else:
            self._write(contract, self.verifying_dir)

    def _finalize_completion(self, contract: TaskContract, source: Path) -> None:
        contract.status = TaskStatus.COMPLETED
        contract.log_event("completed")
        self.idempotency.store_result(contract.idempotency_key, contract.artifacts)
        contract.lifecycle_state = contract.lifecycle_state.__class__(self.projects.get_state(contract.project, default="verified"))
        self._write(contract, self.completed_dir, remove_from=source)

    def fail(self, contract: TaskContract, reason: str, src_dir: Path | None = None) -> None:
        contract.retry_count += 1
        contract.log_event("validation_failed", reason=reason, retry_count=contract.retry_count)

        source = (src_dir or self.processing_dir) / f"{contract.contract_id}.json"

        if contract.can_retry():
            contract.status = TaskStatus.PENDING
            self._write(contract, self.queue_dir, remove_from=source)
        else:
            contract.status = TaskStatus.ESCALATED
            contract.log_event("escalated_to_review", reason="max_retries_exceeded")
            self.idempotency.release(contract.idempotency_key, str(contract.contract_id))
            self._write(contract, self.failed_dir, remove_from=source)

    def sweep_hung_tasks(self) -> int:
        requeued = 0

        for path in sorted(self.processing_dir.glob("*.json")):
            contract = self._read(path)
            if contract.is_hung():
                contract.log_event("hang_detected", timeout_secs=contract.timeout_secs)
                self.fail(contract, reason="agent_heartbeat_timeout")
                requeued += 1

        return requeued

    def _write(
        self,
        contract: TaskContract,
        destination_directory: Path,
        remove_from: Path | None = None,
    ) -> None:
        destination = destination_directory / f"{contract.contract_id}.json"
        destination.write_text(contract.model_dump_json(indent=2), encoding="utf-8")

        if remove_from and remove_from.exists() and remove_from != destination:
            remove_from.unlink()

    def _read(self, path: Path) -> TaskContract:
        return TaskContract.model_validate_json(path.read_text(encoding="utf-8"))
