"""End-to-end benchmark for recovery after a lost MCP tool response."""

from __future__ import annotations

import json
import subprocess
import sys
import tempfile
import time
from pathlib import Path
from statistics import mean
from typing import Any


class MCPClient:
    def __init__(self, process: subprocess.Popen[str]) -> None:
        self.process = process
        self.request_id = 0

    def request(self, method: str, params: dict[str, Any]) -> dict[str, Any]:
        self.request_id += 1
        message = {
            "jsonrpc": "2.0",
            "id": self.request_id,
            "method": method,
            "params": params,
        }
        assert self.process.stdin and self.process.stdout
        self.process.stdin.write(json.dumps(message, separators=(",", ":")) + "\n")
        self.process.stdin.flush()
        response = self.process.stdout.readline()
        if not response:
            raise RuntimeError("proxy closed before returning a response")
        return json.loads(response)

    def tool(
        self,
        name: str,
        arguments: dict[str, Any],
        *,
        depends_on: list[str] | None = None,
    ) -> dict[str, Any]:
        params: dict[str, Any] = {"name": name, "arguments": arguments}
        if depends_on:
            params["_meta"] = {"reversa": {"dependsOn": depends_on}}
        return self.request("tools/call", params)["result"]


def percentile(values: list[float], probability: float) -> float:
    ordered = sorted(values)
    index = min(len(ordered) - 1, int((len(ordered) - 1) * probability))
    return ordered[index]


def benchmark(cases: int = 50) -> dict[str, Any]:
    if cases < 1:
        raise ValueError("cases must be positive")
    repository = Path(__file__).resolve().parents[1]
    fixture = repository / "examples" / "mcp"
    with tempfile.TemporaryDirectory(prefix="reversa-bench-") as directory:
        workspace = Path(directory)
        root = workspace / "files"
        root.mkdir()
        source_policy = json.loads((fixture / "policy.json").read_text(encoding="utf-8"))
        source_policy["dependency_mode"] = "explicit"
        policy = workspace / "policy.json"
        policy.write_text(json.dumps(source_policy), encoding="utf-8")

        process = subprocess.Popen(
            [
                sys.executable,
                "-m",
                "reversa",
                "mcp",
                "proxy",
                "--ledger",
                str(workspace / "ledger.db"),
                "--policy",
                str(policy),
                "--transaction",
                "mcp-benchmark",
                "--",
                sys.executable,
                str(fixture / "file_server.py"),
                str(root),
            ],
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
            encoding="utf-8",
            bufsize=1,
        )
        client = MCPClient(process)
        durations: list[float] = []
        restored = 0
        try:
            client.request(
                "initialize",
                {
                    "protocolVersion": "2025-06-18",
                    "capabilities": {},
                    "clientInfo": {"name": "benchmark", "version": "1"},
                },
            )
            client.request("tools/list", {})
            for index in range(cases):
                relative = f"case-{index}.txt"
                target = root / relative
                original = f"original-{index}"
                target.write_text(original, encoding="utf-8")
                observed = client.tool("read_text", {"path": relative})
                root_id = observed["_meta"]["reversa"]["node_id"]

                started = time.perf_counter()
                failed = client.tool(
                    "fail_after_write",
                    {"path": relative, "content": f"changed-{index}"},
                    depends_on=[root_id],
                )
                failed_id = failed["_meta"]["reversa"]["node_id"]
                if target.read_text(encoding="utf-8") == original:
                    raise AssertionError("fault injection did not externalize the write")
                client.tool(
                    "reversa__recover",
                    {"root_id": failed_id, "reason": "lost success response"},
                )
                durations.append((time.perf_counter() - started) * 1000)
                if target.read_text(encoding="utf-8") == original:
                    restored += 1
        finally:
            if process.stdin:
                process.stdin.close()
            process.wait(timeout=10)
            stderr = process.stderr.read() if process.stderr else ""
            if process.stdout:
                process.stdout.close()
            if process.stderr:
                process.stderr.close()
            if process.returncode:
                raise RuntimeError(f"proxy exited with {process.returncode}: {stderr}")

    return {
        "cases": cases,
        "restored": restored,
        "recovery_success_rate": round(restored / cases, 4),
        "mean_recovery_ms": round(mean(durations), 3),
        "p95_recovery_ms": round(percentile(durations, 0.95), 3),
        "baseline": {
            "restart_recovery_success_rate": 0.0,
            "description": (
                "Restarting the process does not compensate filesystem effects "
                "already externalized by this benchmark."
            ),
        },
    }


if __name__ == "__main__":
    print(json.dumps(benchmark(), indent=2, sort_keys=True))
