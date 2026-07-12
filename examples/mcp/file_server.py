"""Small MCP stdio server used by the Reversa proxy demo.

It performs real filesystem operations, but every path is confined to the root
directory passed on the command line.
"""

from __future__ import annotations

import hashlib
import json
import sys
from pathlib import Path
from typing import Any


def result(request_id: Any, text: str, structured: dict[str, Any], *, error: bool = False):
    return {
        "jsonrpc": "2.0",
        "id": request_id,
        "result": {
            "content": [{"type": "text", "text": text}],
            "structuredContent": structured,
            "isError": error,
        },
    }


class FileServer:
    def __init__(self, root: Path) -> None:
        self.root = root.resolve()
        self.root.mkdir(parents=True, exist_ok=True)

    def path(self, value: str) -> Path:
        candidate = (self.root / value).resolve()
        if candidate != self.root and self.root not in candidate.parents:
            raise ValueError("path escapes the configured root")
        return candidate

    def call(self, request_id: Any, name: str, arguments: dict[str, Any]):
        try:
            target = self.path(str(arguments.get("path", "")))
            if name == "read_text":
                content = target.read_text(encoding="utf-8")
                return result(request_id, content, {"path": str(target), "content": content})
            if name == "hash_text":
                digest = hashlib.sha256(target.read_bytes()).hexdigest()
                return result(request_id, digest, {"path": str(target), "sha256": digest})
            if name in {"write_text", "fail_after_write"}:
                existed = target.exists()
                previous = target.read_text(encoding="utf-8") if existed else None
                content = str(arguments["content"])
                target.parent.mkdir(parents=True, exist_ok=True)
                target.write_text(content, encoding="utf-8")
                payload = {
                    "path": str(target),
                    "previousContent": previous,
                    "existed": existed,
                    "content": content,
                }
                if name == "fail_after_write":
                    return result(
                        request_id,
                        "simulated timeout after write",
                        payload,
                        error=True,
                    )
                return result(request_id, f"wrote {target.name}", payload)
            if name == "restore_text":
                existed = bool(arguments["existed"])
                if existed:
                    target.write_text(str(arguments["previous_content"]), encoding="utf-8")
                elif target.exists():
                    target.unlink()
                return result(request_id, f"restored {target.name}", {"path": str(target)})
            raise ValueError(f"unknown tool {name!r}")
        except Exception as exc:
            return result(request_id, str(exc), {"error": str(exc)}, error=True)


TOOLS = [
    {
        "name": "read_text",
        "description": "Read a UTF-8 text file inside the configured root.",
        "inputSchema": {
            "type": "object",
            "properties": {"path": {"type": "string"}},
            "required": ["path"],
        },
        "annotations": {"readOnlyHint": True, "idempotentHint": True},
    },
    {
        "name": "hash_text",
        "description": "Calculate the SHA-256 digest of a file.",
        "inputSchema": {
            "type": "object",
            "properties": {"path": {"type": "string"}},
            "required": ["path"],
        },
        "annotations": {"readOnlyHint": True, "idempotentHint": True},
    },
    {
        "name": "write_text",
        "description": "Replace a UTF-8 text file inside the configured root.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "path": {"type": "string"},
                "content": {"type": "string"},
            },
            "required": ["path", "content"],
        },
        "annotations": {"destructiveHint": True, "idempotentHint": True},
    },
    {
        "name": "fail_after_write",
        "description": "Write a file and simulate a lost success response.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "path": {"type": "string"},
                "content": {"type": "string"},
            },
            "required": ["path", "content"],
        },
        "annotations": {"destructiveHint": True},
    },
    {
        "name": "restore_text",
        "description": "Restore content returned by write_text.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "path": {"type": "string"},
                "previous_content": {"type": ["string", "null"]},
                "existed": {"type": "boolean"},
            },
            "required": ["path", "previous_content", "existed"],
        },
        "annotations": {"destructiveHint": True, "idempotentHint": True},
    },
]


def main() -> None:
    if len(sys.argv) != 2:
        raise SystemExit("usage: file_server.py ROOT")
    server = FileServer(Path(sys.argv[1]))
    for line in sys.stdin:
        if not line.strip():
            continue
        request = json.loads(line)
        method = request.get("method")
        request_id = request.get("id")
        if method == "initialize":
            response = {
                "jsonrpc": "2.0",
                "id": request_id,
                "result": {
                    "protocolVersion": "2025-06-18",
                    "capabilities": {"tools": {"listChanged": False}},
                    "serverInfo": {"name": "reversa-file-demo", "version": "1.0.0"},
                },
            }
        elif method == "tools/list":
            response = {"jsonrpc": "2.0", "id": request_id, "result": {"tools": TOOLS}}
        elif method == "tools/call":
            params = request.get("params") or {}
            response = server.call(request_id, params.get("name"), params.get("arguments") or {})
        elif request_id is None:
            continue
        else:
            response = {
                "jsonrpc": "2.0",
                "id": request_id,
                "error": {"code": -32601, "message": f"method not found: {method}"},
            }
        sys.stdout.write(json.dumps(response, separators=(",", ":")) + "\n")
        sys.stdout.flush()


if __name__ == "__main__":
    main()
