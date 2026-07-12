"""Local policy for MCP tool interception."""

from __future__ import annotations

import fnmatch
import json
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

VALID_MODES = {"record", "stage", "block"}


@dataclass(frozen=True, slots=True)
class ToolRule:
    pattern: str
    mode: str = "record"
    read_only: bool = False
    compensation: dict[str, Any] | None = None

    @classmethod
    def from_dict(cls, pattern: str, data: dict[str, Any]) -> ToolRule:
        if not isinstance(data, dict):
            raise ValueError(f"rule for {pattern!r} must be a JSON object")
        mode = str(data.get("mode", "record"))
        if mode not in VALID_MODES:
            raise ValueError(f"invalid mode {mode!r} for tool pattern {pattern!r}")
        compensation = data.get("compensation")
        if compensation is not None:
            if not isinstance(compensation, dict) or not compensation.get("tool"):
                raise ValueError(f"compensation for {pattern!r} must define a tool")
        return cls(
            pattern=pattern,
            mode=mode,
            read_only=bool(data.get("read_only", False)),
            compensation=compensation,
        )


@dataclass(slots=True)
class ProxyPolicy:
    default_mode: str = "record"
    dependency_mode: str = "sequential"
    trust_tool_annotations: bool = False
    rules: list[ToolRule] = field(default_factory=list)

    @classmethod
    def load(cls, path: str | Path | None) -> ProxyPolicy:
        if path is None:
            return cls()
        raw = json.loads(Path(path).read_text(encoding="utf-8"))
        if not isinstance(raw, dict):
            raise ValueError("policy root must be a JSON object")
        default_mode = str(raw.get("default_mode", "record"))
        if default_mode not in VALID_MODES:
            raise ValueError(f"invalid default_mode {default_mode!r}")
        dependency_mode = str(raw.get("dependency_mode", "sequential"))
        if dependency_mode not in {"sequential", "explicit"}:
            raise ValueError("dependency_mode must be 'sequential' or 'explicit'")
        tools = raw.get("tools", {})
        if not isinstance(tools, dict):
            raise ValueError("policy tools must be a JSON object")
        return cls(
            default_mode=default_mode,
            dependency_mode=dependency_mode,
            trust_tool_annotations=bool(raw.get("trust_tool_annotations", False)),
            rules=[ToolRule.from_dict(pattern, data) for pattern, data in tools.items()],
        )

    def rule_for(self, tool_name: str, annotations: dict[str, Any] | None = None) -> ToolRule:
        for rule in self.rules:
            if fnmatch.fnmatchcase(tool_name, rule.pattern):
                return rule
        read_only = False
        if self.trust_tool_annotations and annotations:
            read_only = bool(annotations.get("readOnlyHint", False))
        return ToolRule(pattern=tool_name, mode=self.default_mode, read_only=read_only)


def render_template(value: Any, *, request: Any, result: Any, node: Any) -> Any:
    """Resolve ``$request.*``, ``$result.*``, and ``$node.*`` references."""
    if isinstance(value, str) and value.startswith("$"):
        root_name, _, path = value[1:].partition(".")
        roots = {"request": request, "result": result, "node": node}
        if root_name not in roots:
            raise ValueError(f"unknown template root {root_name!r}")
        current = roots[root_name]
        if path:
            for part in path.split("."):
                if isinstance(current, dict):
                    current = current[part]
                else:
                    current = getattr(current, part)
        return current
    if isinstance(value, list):
        return [render_template(item, request=request, result=result, node=node) for item in value]
    if isinstance(value, dict):
        return {
            key: render_template(item, request=request, result=result, node=node)
            for key, item in value.items()
        }
    return value
