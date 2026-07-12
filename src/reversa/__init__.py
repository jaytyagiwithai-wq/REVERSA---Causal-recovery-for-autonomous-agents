"""Public API for Reversa."""

from .adapters import EffectAdapter, FunctionAdapter
from .exceptions import (
    CompensationError,
    EffectAppliedError,
    EffectExecutionError,
    IrreversibleEffectError,
    ReversaError,
    VerificationError,
)
from .faults import FaultInjectingAdapter, FaultPoint
from .models import EffectRef, Node, NodeKind, NodeStatus, RecoveryReport
from .policy import ProxyPolicy, ToolRule
from .runtime import Reversa, Transaction
from .store import SQLiteLedger

__all__ = [
    "CompensationError",
    "EffectAdapter",
    "EffectAppliedError",
    "EffectExecutionError",
    "EffectRef",
    "FaultInjectingAdapter",
    "FaultPoint",
    "FunctionAdapter",
    "IrreversibleEffectError",
    "Node",
    "NodeKind",
    "NodeStatus",
    "ProxyPolicy",
    "RecoveryReport",
    "Reversa",
    "ReversaError",
    "SQLiteLedger",
    "Transaction",
    "ToolRule",
    "VerificationError",
]

__version__ = "0.2.0"
