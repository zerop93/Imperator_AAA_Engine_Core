from __future__ import annotations

import json
import shutil
import time
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Any


ROOT = Path(__file__).resolve().parents[2]
ORCH = ROOT / "systems_architecture" / "orchestrator"

TASK_QUEUE = ORCH / "task_queue"
COMPLETED = ORCH / "completed"
FAILED = ORCH / "failed"
LOGS = ORCH / "logs"
AGENT_CONFIG = ORCH / "config" / "agents.json"


@dataclass(frozen=True)
class Task:
    task_id: str
    task_type: str
    agent: str
    payload: dict[str, Any]
    source_file: Path


def log(message: str) -> None:
    LOGS.mkdir(parents=True, exist_ok=True)
    stamp = datetime.now().isoformat(timespec="seconds")
    line = f"[{stamp}] {message}"
    print(line, flush=True)
    with (LOGS / "orchestrator.log").open("a", encoding="utf-8") as file:
        file.write(line + "\n")


def load_json(path: Path) -> dict[str, Any]:
    return json.loads(path.read_text(encoding="utf-8"))


def save_json(path: Path, data: dict[str, Any]) -> None:
    path.write_text(json.dumps(data, indent=2), encoding="utf-8")


def load_agent_registry() -> dict[str, Any]:
    return load_json(AGENT_CONFIG)


def parse_task(path: Path) -> Task:
    data = load_json(path)

    return Task(
        task_id=str(data["task_id"]),
        task_type=str(data["task_type"]),
        agent=str(data["agent"]),
        payload=dict(data.get("payload", {})),
        source_file=path,
    )


def validate_task(task: Task, registry: dict[str, Any]) -> None:
    agents = registry["agents"]

    if task.agent not in agents:
        raise ValueError(f"Unknown agent: {task.agent}")

    agent = agents[task.agent]

    if not agent.get("enabled", False):
        raise ValueError(f"Agent disabled: {task.agent}")

    if task.task_type not in agent["task_types"]:
        raise ValueError(
            f"Task type '{task.task_type}' is not allowed for agent '{task.agent}'"
        )


def execute_task(task: Task) -> dict[str, Any]:
    # Stub executor. Real agents plug in here.
    return {
        "task_id": task.task_id,
        "agent": task.agent,
        "task_type": task.task_type,
        "status": "completed",
        "executed_at": datetime.now().isoformat(timespec="seconds"),
        "payload_received": task.payload,
    }


def move_task(path: Path, destination: Path) -> None:
    destination.mkdir(parents=True, exist_ok=True)
    shutil.move(str(path), str(destination / path.name))


def process_task_file(path: Path) -> None:
    registry = load_agent_registry()
    task = parse_task(path)

    log(f"Queued task: {task.task_id} agent={task.agent} type={task.task_type}")

    try:
        validate_task(task, registry)
        result = execute_task(task)

        result_path = COMPLETED / f"{task.task_id}_result.json"
        COMPLETED.mkdir(parents=True, exist_ok=True)
        save_json(result_path, result)

        move_task(path, COMPLETED)
        log(f"Completed task: {task.task_id}")

    except Exception as exc:
        error = {
            "task_file": str(path),
            "status": "failed",
            "error": repr(exc),
            "failed_at": datetime.now().isoformat(timespec="seconds"),
        }

        FAILED.mkdir(parents=True, exist_ok=True)
        save_json(FAILED / f"{path.stem}_error.json", error)
        move_task(path, FAILED)
        log(f"Failed task: {path.name} error={repr(exc)}")


def scan_once() -> None:
    TASK_QUEUE.mkdir(parents=True, exist_ok=True)

    for path in sorted(TASK_QUEUE.glob("*.json")):
        process_task_file(path)


def run_forever() -> None:
    log("Imperator orchestrator started.")

    while True:
        scan_once()
        time.sleep(5)


if __name__ == "__main__":
    run_forever()
