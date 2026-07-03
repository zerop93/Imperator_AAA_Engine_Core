from __future__ import annotations

import uuid
from datetime import datetime, timezone
from enum import Enum
from typing import Any

from pydantic import BaseModel, Field


class TaskStatus(str, Enum):
    PENDING = "pending"
    PROCESSING = "processing"
    VERIFYING = "verifying"
    COMPLETED = "completed"
    FAILED = "failed"
    BLOCKED = "blocked"
    ESCALATED = "escalated"


class TaskClass(str, Enum):
    OPERATION = "operation"
    DEVELOPMENT = "development"


class LifecycleState(str, Enum):
    IDEA = "idea"
    INGESTED = "ingested"
    DEVELOPING = "developing"
    SIMULATING = "simulating"
    VERIFIED = "verified"
    PROVEN = "proven"
    READY_FOR_RELEASE = "ready_for_release"
    RELEASED = "released"
    ARCHIVED = "archived"


class ReceiptEvent(BaseModel):
    timestamp: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))
    event_type: str
    detail: dict[str, Any] = Field(default_factory=dict)


class TaskContract(BaseModel):
    contract_id: uuid.UUID = Field(default_factory=uuid.uuid4)
    idempotency_key: str

    project: str
    target_agent: str
    task_type: str
    task_class: TaskClass
    lifecycle_state: LifecycleState = LifecycleState.INGESTED

    payload: dict[str, Any] = Field(default_factory=dict)

    status: TaskStatus = TaskStatus.PENDING
    retry_count: int = 0
    max_retries: int = 3

    heartbeat_at: datetime | None = None
    timeout_secs: int = 120

    depends_on: list[uuid.UUID] = Field(default_factory=list)

    simulation_required: bool = False
    simulation_runs_required: int = 0
    simulation_runs_completed: int = 0

    execution_log: list[ReceiptEvent] = Field(default_factory=list)
    artifacts: dict[str, Any] = Field(default_factory=dict)

    def log_event(self, event_type: str, **detail: Any) -> None:
        self.execution_log.append(ReceiptEvent(event_type=event_type, detail=detail))

    def is_hung(self) -> bool:
        if self.status != TaskStatus.PROCESSING or self.heartbeat_at is None:
            return False

        elapsed = (datetime.now(timezone.utc) - self.heartbeat_at).total_seconds()
        return elapsed > self.timeout_secs

    def can_retry(self) -> bool:
        return self.retry_count < self.max_retries
