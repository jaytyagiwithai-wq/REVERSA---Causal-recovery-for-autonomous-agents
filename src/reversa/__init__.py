"""Public API for Reversa."""

from .adapters import EffectAdapter, FunctionAdapter
from .exceptions import (
    CompensationError,
    EffectExecutionError,
    IrreversibleEffectError,
    ReversaError,
    VerificationError,
)
from .models import EffectRef, Node, NodeKind, NodeStatus, RecoveryReport
from .runtime import Reversa, Transaction
from .store import SQLiteLedger

__all__ = [
    "CompensationError",
    "EffectAdapter",
    "EffectExecutionError",
    "EffectRef",
    "FunctionAdapter",
    "IrreversibleEffectError",
    "Node",
    "NodeKind",
    "NodeStatus",
    "RecoveryReport",
    "Reversa",
    "ReversaError",
    "SQLiteLedger",
    "Transaction",
    "VerificationError",
]

__version__ = "0.1.0"
