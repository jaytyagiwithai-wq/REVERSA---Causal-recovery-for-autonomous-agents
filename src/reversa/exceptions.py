"""Exceptions raised by the runtime."""

from __future__ import annotations


class ReversaError(Exception):
    """Base class for runtime errors."""


class VerificationError(ReversaError):
    """An effect ran but did not satisfy its postcondition."""


class IrreversibleEffectError(ReversaError):
    """An effect has no compensation function."""


class CompensationError(ReversaError):
    """One or more effects could not be compensated."""


class EffectExecutionError(ReversaError):
    """Wraps an exception raised while executing an effect."""

    def __init__(self, node_id: str, effect_name: str, cause: BaseException) -> None:
        self.node_id = node_id
        self.effect_name = effect_name
        self.cause = cause
        super().__init__(f"effect {effect_name!r} failed at node {node_id}: {cause}")


class EffectAppliedError(ReversaError):
    """The external effect succeeded, but the operation later failed."""

    def __init__(self, result: object, message: str) -> None:
        self.result = result
        super().__init__(message)
