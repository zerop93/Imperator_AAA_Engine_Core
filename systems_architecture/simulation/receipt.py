from __future__ import annotations

from dataclasses import asdict, dataclass, field
from datetime import datetime
from pathlib import Path
import json
from typing import Any


@dataclass
class TaskReceipt:
    task_id: str
    project: str
    agent: str
    goal: str
    input_parameters: dict[str, Any]
    simulation_runs_required: int = 1000
    simulation_runs_completed: int = 0
    best_result: dict[str, Any] = field(default_factory=dict)
    ranked_results: list[dict[str, Any]] = field(default_factory=list)
    risk_score: float = 1.0
    orchestrator_screening: str = "pending"
    user_decision: str = "pending"
    files_changed: list[str] = field(default_factory=list)
    rollback_plan: list[str] = field(default_factory=list)
    created_at: str = field(default_factory=lambda: datetime.now().isoformat(timespec="seconds"))

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)

    def save(self, path: Path) -> None:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(self.to_dict(), indent=2), encoding="utf-8")
