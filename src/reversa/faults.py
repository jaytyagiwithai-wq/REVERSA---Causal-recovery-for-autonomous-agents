"""Deterministic fault injection for adapter and recovery tests."""

from __future__ import annotations

from enum import Enum
from typing import Any

from .adapters import EffectAdapter
from .exceptions import EffectAppliedError


class FaultPoint(str, Enum):
    BEFORE_EXECUTE = "before_execute"
    AFTER_EXECUTE = "after_execute"
    VERIFY = "verify"
    COMPENSATE = "compensate"


class FaultInjectingAdapter(EffectAdapter):
    """Wrap an adapter and fail once at a selected lifecycle point."""

    def __init__(
        self,
        adapter: EffectAdapter,
        point: FaultPoint,
        *,
        occurrence: int = 1,
        message: str = "injected fault",
    ) -> None:
        if occurrence < 1:
            raise ValueError("occurrence must be positive")
        self.adapter = adapter
        self.name = adapter.name
        self.point = point
        self.occurrence = occurrence
        self.message = message
        self._counts = {selected: 0 for selected in FaultPoint}

    def _trigger(self, point: FaultPoint) -> None:
        self._counts[point] += 1
        if self.point is point and self._counts[point] == self.occurrence:
            raise RuntimeError(self.message)

    async def execute(self, payload: Any) -> Any:
        self._trigger(FaultPoint.BEFORE_EXECUTE)
        result = await self.adapter.execute(payload)
        try:
            self._trigger(FaultPoint.AFTER_EXECUTE)
        except RuntimeError as exc:
            raise EffectAppliedError(result, str(exc)) from exc
        return result

    async def verify(self, payload: Any, result: Any) -> bool:
        self._trigger(FaultPoint.VERIFY)
        return await self.adapter.verify(payload, result)

    async def compensate(self, payload: Any, result: Any) -> Any:
        self._trigger(FaultPoint.COMPENSATE)
        return await self.adapter.compensate(payload, result)

    @property
    def is_compensatable(self) -> bool:
        return self.adapter.is_compensatable
