"""Dependency-free MCP stdio proxy with staging and selective recovery."""

from __future__ import annotations

import asyncio
import json
import sys
from collections.abc import Iterable
from datetime import datetime, timezone
from typing import Any
from uuid import uuid4

from .models import Node, NodeKind, NodeStatus
from .policy import ProxyPolicy, render_template
from .store import SQLiteLedger

CONTROL_TOOLS = [
    {
        "name": "reversa__status",
        "description": "List actions recorded in the current Reversa session.",
        "inputSchema": {"type": "object", "properties": {}},
        "annotations": {"readOnlyHint": True, "idempotentHint": True},
    },
    {
        "name": "reversa__commit",
        "description": "Release one action that was staged by local Reversa policy.",
        "inputSchema": {
            "type": "object",
            "properties": {"node_id": {"type": "string"}},
            "required": ["node_id"],
        },
        "annotations": {"readOnlyHint": False, "destructiveHint": True},
    },
    {
        "name": "reversa__discard",
        "description": "Discard one staged action without executing it.",
        "inputSchema": {
            "type": "object",
            "properties": {"node_id": {"type": "string"}},
            "required": ["node_id"],
        },
        "annotations": {"readOnlyHint": False, "idempotentHint": True},
    },
    {
        "name": "reversa__recover",
        "description": "Compensate actions causally downstream from a recorded node.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "root_id": {"type": "string"},
                "reason": {"type": "string"},
            },
            "required": ["root_id", "reason"],
        },
        "annotations": {"readOnlyHint": False, "destructiveHint": True},
    },
]


def _utc_stamp() -> str:
    return datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")


def _tool_result(
    request_id: Any,
    text: str,
    structured: dict[str, Any],
    *,
    is_error: bool = False,
    metadata: dict[str, Any] | None = None,
) -> dict[str, Any]:
    result: dict[str, Any] = {
        "content": [{"type": "text", "text": text}],
        "structuredContent": structured,
        "isError": is_error,
    }
    if metadata:
        result["_meta"] = {"reversa": metadata}
    return {"jsonrpc": "2.0", "id": request_id, "result": result}


class MCPStdioProxy:
    """Serial, transparent JSON-RPC proxy for a child MCP stdio server."""

    def __init__(
        self,
        command: list[str],
        *,
        ledger: SQLiteLedger,
        policy: ProxyPolicy,
        transaction_id: str | None = None,
        timeout: float = 30.0,
        expose_control_tools: bool = True,
    ) -> None:
        if not command:
            raise ValueError("an upstream MCP command is required")
        if timeout <= 0:
            raise ValueError("timeout must be positive")
        self.command = command
        self.ledger = ledger
        self.policy = policy
        self.transaction_id = transaction_id or f"mcp-{_utc_stamp()}-{uuid4().hex[:8]}"
        self.timeout = timeout
        self.expose_control_tools = expose_control_tools
        self.child: asyncio.subprocess.Process | None = None
        self._pending: dict[Any, asyncio.Future[dict[str, Any]]] = {}
        self._write_lock = asyncio.Lock()
        self._child_write_lock = asyncio.Lock()
        self._tool_definitions: dict[str, dict[str, Any]] = {}
        self._last_node_id: str | None = None

    async def run(self) -> int:
        self.ledger.append_event(
            self.transaction_id,
            None,
            "mcp.proxy_started",
            {"command": self.command, "dependency_mode": self.policy.dependency_mode},
        )
        self.child = await asyncio.create_subprocess_exec(
            *self.command,
            stdin=asyncio.subprocess.PIPE,
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.PIPE,
        )
        reader = asyncio.create_task(self._read_upstream())
        stderr_reader = asyncio.create_task(self._read_upstream_stderr())
        try:
            while True:
                raw = await asyncio.to_thread(sys.stdin.buffer.readline)
                if not raw:
                    break
                if not raw.strip():
                    continue
                try:
                    message = json.loads(raw)
                    if not isinstance(message, dict):
                        raise ValueError("message is not an object")
                except Exception as exc:
                    await self._write_client(
                        {
                            "jsonrpc": "2.0",
                            "id": None,
                            "error": {"code": -32700, "message": f"parse error: {exc}"},
                        }
                    )
                    continue
                await self._handle_client_message(message)
        finally:
            if self.child.stdin:
                self.child.stdin.close()
                await self.child.stdin.wait_closed()
            try:
                await asyncio.wait_for(self.child.wait(), timeout=3.0)
            except TimeoutError:
                self.child.terminate()
                await self.child.wait()
            await reader
            await stderr_reader
            self.ledger.append_event(
                self.transaction_id,
                None,
                "mcp.proxy_stopped",
                {"return_code": self.child.returncode},
            )
        return int(self.child.returncode or 0)

    async def _read_upstream(self) -> None:
        assert self.child and self.child.stdout
        while line := await self.child.stdout.readline():
            if not line.strip():
                continue
            try:
                message = json.loads(line)
            except json.JSONDecodeError:
                sys.stderr.write(f"reversa: ignored non-JSON upstream output: {line!r}\n")
                sys.stderr.flush()
                continue
            request_id = message.get("id")
            if request_id in self._pending and "method" not in message:
                future = self._pending.pop(request_id)
                if not future.done():
                    future.set_result(message)
            else:
                await self._write_client(message)
        error = RuntimeError("upstream MCP server closed its stdout")
        for future in self._pending.values():
            if not future.done():
                future.set_exception(error)
        self._pending.clear()

    async def _read_upstream_stderr(self) -> None:
        assert self.child and self.child.stderr
        while line := await self.child.stderr.readline():
            sys.stderr.buffer.write(line)
            sys.stderr.buffer.flush()

    async def _handle_client_message(self, message: dict[str, Any]) -> None:
        method = message.get("method")
        if method == "tools/call":
            await self._handle_tool_call(message)
            return

        if method is None:
            await self._write_upstream(message)
            return

        response = await self._send_upstream(message)
        if response is None:
            return
        if method == "tools/list" and "error" not in response:
            self._capture_and_extend_tools(message, response)
        await self._write_client(response)

    async def _handle_tool_call(self, message: dict[str, Any]) -> None:
        request_id = message.get("id")
        params = message.get("params") or {}
        name = params.get("name")
        arguments = params.get("arguments") or {}
        if not isinstance(name, str) or not isinstance(arguments, dict):
            await self._write_client(
                _tool_result(request_id, "Invalid tools/call parameters.", {}, is_error=True)
            )
            return

        if name.startswith("reversa__"):
            await self._handle_control_tool(request_id, name, arguments)
            return

        definition = self._tool_definitions.get(name, {})
        annotations = definition.get("annotations")
        rule = self.policy.rule_for(name, annotations if isinstance(annotations, dict) else None)
        try:
            parent_ids = self._dependency_ids(params)
        except ValueError as exc:
            await self._write_client(
                _tool_result(request_id, str(exc), {"error": str(exc)}, is_error=True)
            )
            return
        idempotency_key = self._idempotency_key(params)

        if idempotency_key:
            existing = self.ledger.get_by_idempotency_key(self.transaction_id, idempotency_key)
            if existing and existing.status in {NodeStatus.COMMITTED, NodeStatus.RECORDED}:
                response = {
                    "jsonrpc": "2.0",
                    "id": request_id,
                    "result": existing.result,
                }
                self._attach_metadata(
                    response,
                    {"node_id": existing.id, "status": existing.status.value, "deduplicated": True},
                )
                await self._write_client(response)
                return
            if existing and existing.status is NodeStatus.STAGED:
                await self._write_client(
                    _tool_result(
                        request_id,
                        f"Reversa already staged {name} as node {existing.id}.",
                        {"staged": True, "nodeId": existing.id, "tool": name},
                        metadata={
                            "node_id": existing.id,
                            "status": NodeStatus.STAGED.value,
                            "deduplicated": True,
                        },
                    )
                )
                return
            if existing:
                await self._write_client(
                    _tool_result(
                        request_id,
                        (
                            f"Idempotency key {idempotency_key!r} belongs to a "
                            f"{existing.status.value} node. Use a new key to retry."
                        ),
                        {
                            "nodeId": existing.id,
                            "status": existing.status.value,
                            "error": "idempotency_key_not_reusable",
                        },
                        is_error=True,
                        metadata={
                            "node_id": existing.id,
                            "status": existing.status.value,
                        },
                    )
                )
                return

        kind = NodeKind.OBSERVATION if rule.read_only else NodeKind.EFFECT
        status = NodeStatus.STAGED if rule.mode == "stage" else NodeStatus.PENDING
        node = Node(
            id=uuid4().hex,
            transaction_id=self.transaction_id,
            kind=kind,
            name=name,
            status=status,
            payload={"name": name, "arguments": arguments},
            idempotency_key=idempotency_key,
            adapter_name=f"mcp:{name}",
        )
        self.ledger.create_node(node, parent_ids)
        self._last_node_id = node.id

        if rule.mode == "block":
            self.ledger.update_node(node.id, status=NodeStatus.FAILED, error="blocked by policy")
            self.ledger.append_event(
                self.transaction_id, node.id, "mcp.tool_blocked", {"tool": name}
            )
            await self._write_client(
                _tool_result(
                    request_id,
                    f"Reversa policy blocked {name}.",
                    {"blocked": True, "nodeId": node.id},
                    is_error=True,
                    metadata={"node_id": node.id, "status": NodeStatus.FAILED.value},
                )
            )
            return

        if rule.mode == "stage":
            self.ledger.append_event(
                self.transaction_id, node.id, "mcp.tool_staged", {"tool": name}
            )
            await self._write_client(
                _tool_result(
                    request_id,
                    f"Reversa staged {name}. Commit node {node.id} to execute it.",
                    {"staged": True, "nodeId": node.id, "tool": name},
                    metadata={"node_id": node.id, "status": NodeStatus.STAGED.value},
                )
            )
            return

        response = await self._send_upstream(message)
        assert response is not None
        self._record_upstream_result(node, response)
        self._attach_metadata(
            response,
            {"node_id": node.id, "status": self.ledger.get_node(node.id).status.value},
        )
        await self._write_client(response)

    def _capture_and_extend_tools(self, request: dict[str, Any], response: dict[str, Any]) -> None:
        result = response.get("result")
        if not isinstance(result, dict):
            return
        tools = result.get("tools")
        if not isinstance(tools, list):
            return
        for tool in tools:
            if isinstance(tool, dict) and isinstance(tool.get("name"), str):
                self._tool_definitions[tool["name"]] = tool
        cursor = (request.get("params") or {}).get("cursor")
        if self.expose_control_tools and not cursor:
            existing = {tool.get("name") for tool in tools if isinstance(tool, dict)}
            tools.extend(tool for tool in CONTROL_TOOLS if tool["name"] not in existing)

    async def _handle_control_tool(
        self, request_id: Any, name: str, arguments: dict[str, Any]
    ) -> None:
        try:
            if name == "reversa__status":
                nodes = [
                    self._node_summary(node) for node in self.ledger.list_nodes(self.transaction_id)
                ]
                response = _tool_result(
                    request_id,
                    f"Reversa recorded {len(nodes)} nodes.",
                    {"transactionId": self.transaction_id, "nodes": nodes},
                )
            elif name == "reversa__commit":
                response = await self._commit_staged(request_id, str(arguments["node_id"]))
            elif name == "reversa__discard":
                node_id = str(arguments["node_id"])
                node = self._session_node(node_id)
                if node.status is not NodeStatus.STAGED:
                    raise ValueError(f"node {node_id} is not staged")
                self.ledger.update_node(node_id, status=NodeStatus.DISCARDED)
                self.ledger.append_event(self.transaction_id, node_id, "mcp.stage_discarded", {})
                response = _tool_result(
                    request_id,
                    f"Discarded staged node {node_id}.",
                    {"nodeId": node_id, "status": NodeStatus.DISCARDED.value},
                )
            elif name == "reversa__recover":
                report = await self._recover(str(arguments["root_id"]), str(arguments["reason"]))
                response = _tool_result(
                    request_id,
                    f"Recovery finished with {len(report['failed'])} failures.",
                    report,
                    is_error=bool(report["failed"]),
                )
            else:
                raise ValueError(f"unknown Reversa control tool {name!r}")
        except (KeyError, ValueError) as exc:
            response = _tool_result(request_id, str(exc), {"error": str(exc)}, is_error=True)
        await self._write_client(response)

    async def _commit_staged(self, request_id: Any, node_id: str) -> dict[str, Any]:
        node = self._session_node(node_id)
        if node.status is not NodeStatus.STAGED:
            raise ValueError(f"node {node_id} is not staged")
        payload = node.payload or {}
        upstream = await self._upstream_tool_call(payload["name"], payload.get("arguments", {}))
        self._record_upstream_result(node, upstream)
        upstream["id"] = request_id
        self._attach_metadata(
            upstream,
            {"node_id": node.id, "status": self.ledger.get_node(node.id).status.value},
        )
        return upstream

    async def _recover(self, root_id: str, reason: str) -> dict[str, Any]:
        root = self._session_node(root_id)
        depths = self.ledger.descendants_with_depth(root.id)
        nodes = [self.ledger.get_node(node_id) for node_id in depths]
        nodes.sort(key=lambda item: (depths[item.id], item.created_at), reverse=True)
        compensated: list[str] = []
        discarded: list[str] = []
        failed: dict[str, str] = {}

        for node in nodes:
            if node.status is NodeStatus.STAGED:
                self.ledger.update_node(node.id, status=NodeStatus.DISCARDED)
                discarded.append(node.id)
                self.ledger.append_event(
                    self.transaction_id, node.id, "mcp.stage_discarded", {"recovery_root": root.id}
                )
                continue
            if node.kind is NodeKind.OBSERVATION:
                self.ledger.update_node(node.id, status=NodeStatus.INVALIDATED, error=reason)
                continue
            if node.status not in {NodeStatus.COMMITTED, NodeStatus.FAILED}:
                continue

            rule = self.policy.rule_for(node.name)
            if not rule.compensation:
                message = f"no compensation configured for {node.name}"
                failed[node.id] = message
                self.ledger.update_node(
                    node.id, status=NodeStatus.COMPENSATION_FAILED, error=message
                )
                self.ledger.append_event(
                    self.transaction_id,
                    node.id,
                    "mcp.compensation_failed",
                    {"error": message},
                )
                continue
            try:
                compensation = rule.compensation
                arguments = render_template(
                    compensation.get("arguments", {}),
                    request=(node.payload or {}).get("arguments", {}),
                    result=node.result or {},
                    node=node,
                )
                response = await self._upstream_tool_call(compensation["tool"], arguments)
                if self._is_error_response(response):
                    raise RuntimeError(self._error_text(response))
            except Exception as exc:
                message = f"{type(exc).__name__}: {exc}"
                failed[node.id] = message
                self.ledger.update_node(
                    node.id, status=NodeStatus.COMPENSATION_FAILED, error=message
                )
                self.ledger.append_event(
                    self.transaction_id,
                    node.id,
                    "mcp.compensation_failed",
                    {"error": message},
                )
            else:
                compensated.append(node.id)
                self.ledger.update_node(node.id, status=NodeStatus.COMPENSATED)
                self.ledger.append_event(
                    self.transaction_id,
                    node.id,
                    "mcp.compensation_completed",
                    {"recovery_root": root.id},
                )

        affected = set(depths)
        preserved = [
            node.id
            for node in self.ledger.list_nodes(self.transaction_id)
            if node.id not in affected
            and node.status in {NodeStatus.COMMITTED, NodeStatus.RECORDED}
        ]
        report = {
            "transactionId": self.transaction_id,
            "rootId": root.id,
            "reason": reason,
            "affected": list(depths),
            "compensated": compensated,
            "discarded": discarded,
            "preserved": preserved,
            "failed": failed,
        }
        self.ledger.append_event(
            self.transaction_id,
            root.id,
            "mcp.recovery_completed" if not failed else "mcp.recovery_incomplete",
            report,
        )
        return report

    def _record_upstream_result(self, node: Node, response: dict[str, Any]) -> None:
        result = response.get("result")
        is_error = self._is_error_response(response)
        if is_error:
            status = NodeStatus.FAILED
            error = self._error_text(response)
        else:
            status = (
                NodeStatus.RECORDED if node.kind is NodeKind.OBSERVATION else NodeStatus.COMMITTED
            )
            error = None
        self.ledger.update_node(node.id, status=status, result=result, set_result=True, error=error)
        self.ledger.append_event(
            self.transaction_id,
            node.id,
            "mcp.tool_failed" if is_error else "mcp.tool_completed",
            {"tool": node.name},
        )

    def _dependency_ids(self, params: dict[str, Any]) -> list[str]:
        metadata = params.get("_meta")
        reversa_meta = metadata.get("reversa", {}) if isinstance(metadata, dict) else {}
        explicit = reversa_meta.get("dependsOn", []) if isinstance(reversa_meta, dict) else []
        if not isinstance(explicit, list) or not all(isinstance(item, str) for item in explicit):
            raise ValueError("_meta.reversa.dependsOn must be a list of node IDs")
        parent_ids = list(dict.fromkeys(explicit))
        if self.policy.dependency_mode == "sequential" and self._last_node_id:
            if self._last_node_id not in parent_ids:
                parent_ids.append(self._last_node_id)
        for parent_id in parent_ids:
            self._session_node(parent_id)
        return parent_ids

    @staticmethod
    def _idempotency_key(params: dict[str, Any]) -> str | None:
        metadata = params.get("_meta")
        reversa_meta = metadata.get("reversa", {}) if isinstance(metadata, dict) else {}
        key = reversa_meta.get("idempotencyKey") if isinstance(reversa_meta, dict) else None
        return str(key) if key is not None else None

    def _session_node(self, node_id: str) -> Node:
        node = self.ledger.get_node(node_id)
        if node.transaction_id != self.transaction_id:
            raise ValueError(f"node {node_id} belongs to another session")
        return node

    @staticmethod
    def _node_summary(node: Node) -> dict[str, Any]:
        return {
            "id": node.id,
            "name": node.name,
            "kind": node.kind.value,
            "status": node.status.value,
            "createdAt": node.created_at,
        }

    async def _upstream_tool_call(self, name: str, arguments: dict[str, Any]) -> dict[str, Any]:
        request = {
            "jsonrpc": "2.0",
            "id": f"reversa:{uuid4().hex}",
            "method": "tools/call",
            "params": {"name": name, "arguments": arguments},
        }
        response = await self._send_upstream(request)
        assert response is not None
        return response

    async def _send_upstream(self, message: dict[str, Any]) -> dict[str, Any] | None:
        if "method" not in message or "id" not in message:
            await self._write_upstream(message)
            return None
        request_id = message["id"]
        loop = asyncio.get_running_loop()
        future: asyncio.Future[dict[str, Any]] = loop.create_future()
        self._pending[request_id] = future
        await self._write_upstream(message)
        try:
            return await asyncio.wait_for(future, timeout=self.timeout)
        except Exception:
            self._pending.pop(request_id, None)
            raise

    async def _write_upstream(self, message: dict[str, Any]) -> None:
        assert self.child and self.child.stdin
        data = json.dumps(message, separators=(",", ":"), ensure_ascii=False).encode() + b"\n"
        async with self._child_write_lock:
            self.child.stdin.write(data)
            await self.child.stdin.drain()

    async def _write_client(self, message: dict[str, Any]) -> None:
        data = json.dumps(message, separators=(",", ":"), ensure_ascii=False).encode() + b"\n"
        async with self._write_lock:
            sys.stdout.buffer.write(data)
            sys.stdout.buffer.flush()

    @staticmethod
    def _is_error_response(response: dict[str, Any]) -> bool:
        if "error" in response:
            return True
        result = response.get("result")
        return isinstance(result, dict) and bool(result.get("isError", False))

    @staticmethod
    def _error_text(response: dict[str, Any]) -> str:
        if "error" in response:
            return json.dumps(response["error"], sort_keys=True)
        result = response.get("result")
        if isinstance(result, dict):
            for block in result.get("content", []):
                if isinstance(block, dict) and block.get("type") == "text":
                    return str(block.get("text", "tool error"))
        return "tool error"

    @staticmethod
    def _attach_metadata(response: dict[str, Any], metadata: dict[str, Any]) -> None:
        result = response.get("result")
        if not isinstance(result, dict):
            return
        container = result.get("_meta")
        if not isinstance(container, dict):
            container = {}
            result["_meta"] = container
        container["reversa"] = metadata


def run_proxy(
    command: Iterable[str],
    *,
    ledger_path: str,
    policy_path: str | None,
    transaction_id: str | None,
    timeout: float,
    expose_control_tools: bool,
) -> int:
    selected = list(command)
    if selected and selected[0] == "--":
        selected = selected[1:]
    ledger = SQLiteLedger(ledger_path)
    try:
        proxy = MCPStdioProxy(
            selected,
            ledger=ledger,
            policy=ProxyPolicy.load(policy_path),
            transaction_id=transaction_id,
            timeout=timeout,
            expose_control_tools=expose_control_tools,
        )
        return asyncio.run(proxy.run())
    finally:
        ledger.close()
