"""Framework-neutral effect adapters."""

from __future__ import annotations

import inspect
from abc import ABC, abstractmethod
from collections.abc import Awaitable, Callable
from typing import Any, TypeVar, cast

from .exceptions import IrreversibleEffectError

T = TypeVar("T")
MaybeAsync = T | Awaitable[T]


async def _resolve(value: MaybeAsync[T]) -> T:
    if inspect.isawaitable(value):
        return await cast(Awaitable[T], value)
    return cast(T, value)


class EffectAdapter(ABC):
    """Maps a tool call to execute, verify, and compensate operations."""

    name: str

    @abstractmethod
    async def execute(self, payload: Any) -> Any:
        """Apply the external effect and return recovery data."""

    async def verify(self, payload: Any, result: Any) -> bool:
        """Check the postcondition after execution."""
        return True

    async def compensate(self, payload: Any, result: Any) -> Any:
        """Semantically undo an executed effect."""
        raise IrreversibleEffectError(f"{self.name!r} does not define compensation")

    @property
    def is_compensatable(self) -> bool:
        return self.__class__.compensate is not EffectAdapter.compensate


class FunctionAdapter(EffectAdapter):
    """Build an adapter from regular or async callables."""

    def __init__(
        self,
        name: str,
        execute: Callable[[Any], MaybeAsync[Any]],
        *,
        verify: Callable[[Any, Any], MaybeAsync[bool]] | None = None,
        compensate: Callable[[Any, Any], MaybeAsync[Any]] | None = None,
    ) -> None:
        self.name = name
        self._execute = execute
        self._verify = verify
        self._compensate = compensate

    async def execute(self, payload: Any) -> Any:
        return await _resolve(self._execute(payload))

    async def verify(self, payload: Any, result: Any) -> bool:
        if self._verify is None:
            return True
        return await _resolve(self._verify(payload, result))

    async def compensate(self, payload: Any, result: Any) -> Any:
        if self._compensate is None:
            raise IrreversibleEffectError(f"{self.name!r} does not define compensation")
        return await _resolve(self._compensate(payload, result))

    @property
    def is_compensatable(self) -> bool:
        return self._compensate is not None
