"""Data structures shared by the runtime and storage layer."""

from __future__ import annotations

from dataclasses import dataclass, field
from enum import Enum
from typing import Any


class NodeKind(str, Enum):
    OBSERVATION = "observation"
    EFFECT = "effect"


class NodeStatus(str, Enum):
    RECORDED = "recorded"
    PENDING = "pending"
    STAGED = "staged"
    COMMITTED = "committed"
    FAILED = "failed"
    INVALIDATED = "invalidated"
    DISCARDED = "discarded"
    COMPENSATED = "compensated"
    COMPENSATION_FAILED = "compensation_failed"


@dataclass(frozen=True, slots=True)
class EffectRef:
    """A stable reference used to declare causal dependencies."""

    id: str


@dataclass(slots=True)
class Node:
    id: str
    transaction_id: str
    kind: NodeKind
    name: str
    status: NodeStatus
    payload: Any = None
    result: Any = None
    error: str | None = None
    idempotency_key: str | None = None
    adapter_name: str | None = None
    created_at: str = ""
    updated_at: str = ""

    @property
    def ref(self) -> EffectRef:
        return EffectRef(self.id)


@dataclass(slots=True)
class RecoveryReport:
    transaction_id: str
    root_id: str
    reason: str
    affected: list[str] = field(default_factory=list)
    compensated: list[str] = field(default_factory=list)
    preserved: list[str] = field(default_factory=list)
    failed: dict[str, str] = field(default_factory=dict)

    @property
    def ok(self) -> bool:
        return not self.failed
