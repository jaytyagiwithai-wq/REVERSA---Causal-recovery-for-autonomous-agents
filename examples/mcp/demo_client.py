"""Drive the file-server demo through the Reversa MCP proxy."""

from __future__ import annotations

import argparse
import json
import subprocess
import sys
import tempfile
from pathlib import Path
from typing import Any


class Client:
    def __init__(self, process: subprocess.Popen[str]) -> None:
        self.process = process
        self.request_id = 0

    def request(self, method: str, params: dict[str, Any] | None = None) -> dict[str, Any]:
        self.request_id += 1
        message: dict[str, Any] = {
            "jsonrpc": "2.0",
            "id": self.request_id,
            "method": method,
        }
        if params is not None:
            message["params"] = params
        assert self.process.stdin and self.process.stdout
        self.process.stdin.write(json.dumps(message, separators=(",", ":")) + "\n")
        self.process.stdin.flush()
        line = self.process.stdout.readline()
        if not line:
            stderr = self.process.stderr.read() if self.process.stderr else ""
            raise RuntimeError(f"proxy stopped before responding: {stderr}")
        return json.loads(line)

    def tool(
        self,
        name: str,
        arguments: dict[str, Any],
        *,
        metadata: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        params: dict[str, Any] = {"name": name, "arguments": arguments}
        if metadata:
            params["_meta"] = {"reversa": metadata}
        return self.request("tools/call", params)["result"]


def run_demo(workspace: Path) -> None:
    here = Path(__file__).resolve().parent
    root = workspace / "files"
    root.mkdir(parents=True, exist_ok=True)
    document = root / "account.txt"
    document.write_text("plan=free\n", encoding="utf-8")
    ledger = workspace / "reversa.db"

    command = [
        sys.executable,
        "-m",
        "reversa",
        "mcp",
        "proxy",
        "--ledger",
        str(ledger),
        "--policy",
        str(here / "policy.json"),
        "--transaction",
        "mcp-demo",
        "--",
        sys.executable,
        str(here / "file_server.py"),
        str(root),
    ]
    process = subprocess.Popen(
        command,
        stdin=subprocess.PIPE,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
        encoding="utf-8",
        bufsize=1,
    )
    client = Client(process)
    try:
        client.request(
            "initialize",
            {
                "protocolVersion": "2025-06-18",
                "capabilities": {},
                "clientInfo": {"name": "reversa-demo", "version": "1.0.0"},
            },
        )
        available_tools = client.request("tools/list", {})["result"]["tools"]
        tool_names = {tool["name"] for tool in available_tools}
        assert {"read_text", "write_text", "reversa__recover"}.issubset(tool_names)

        original_state = document.read_text(encoding="utf-8").strip()
        observed = client.tool("read_text", {"path": "account.txt"})
        observation_id = observed["_meta"]["reversa"]["node_id"]

        staged = client.tool(
            "write_text",
            {"path": "account.txt", "content": "plan=enterprise\n"},
            metadata={"idempotencyKey": "account-42:upgrade"},
        )
        staged_id = staged["structuredContent"]["nodeId"]
        before_commit = document.read_text(encoding="utf-8").strip()

        client.tool("reversa__commit", {"node_id": staged_id})
        after_commit = document.read_text(encoding="utf-8").strip()

        recovered = client.tool(
            "reversa__recover",
            {
                "root_id": observation_id,
                "reason": "the source observation failed verification",
            },
        )
        after_recovery = document.read_text(encoding="utf-8").strip()

        failed = client.tool(
            "fail_after_write",
            {"path": "account.txt", "content": "plan=unknown\n"},
        )
        failed_id = failed["_meta"]["reversa"]["node_id"]
        after_timeout = document.read_text(encoding="utf-8").strip()
        timeout_recovery = client.tool(
            "reversa__recover",
            {"root_id": failed_id, "reason": "timeout after a possible write"},
        )
        after_timeout_recovery = document.read_text(encoding="utf-8").strip()

        status = client.tool("reversa__status", {})["structuredContent"]

        committed_recovered = bool(recovered["structuredContent"]["compensated"])
        timeout_recovered = bool(timeout_recovery["structuredContent"]["compensated"])

        print("REVERSA MCP RECOVERY DEMO")
        print("=========================")
        print(f"1. Original file                     {original_state}")
        print(f"2. Staged write (not executed)       {before_commit}")
        print(f"3. Committed write                   {after_commit}")
        print(f"4. Recovery restored original        {after_recovery}")
        print(f"5. Write succeeded, response lost    {after_timeout}")
        print(f"6. Lost-response recovery restored   {after_timeout_recovery}")
        print()
        print("Recovery checks")
        print(f"  committed write compensated        {'yes' if committed_recovered else 'no'}")
        print(f"  lost-response write compensated    {'yes' if timeout_recovered else 'no'}")
        print(f"  recorded causal nodes              {len(status['nodes'])}")
        print(f"  ledger                             {ledger}")

        assert original_state == "plan=free"
        assert before_commit == "plan=free"
        assert after_commit == "plan=enterprise"
        assert after_recovery == "plan=free"
        assert after_timeout == "plan=unknown"
        assert after_timeout_recovery == "plan=free"
    finally:
        if process.stdin:
            process.stdin.close()
        process.wait(timeout=10)
        if process.returncode:
            stderr = process.stderr.read() if process.stderr else ""
            raise RuntimeError(f"proxy exited with {process.returncode}: {stderr}")
        if process.stdout:
            process.stdout.close()
        if process.stderr:
            process.stderr.close()


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--workspace", type=Path)
    args = parser.parse_args()
    if args.workspace:
        args.workspace.mkdir(parents=True, exist_ok=True)
        run_demo(args.workspace.resolve())
    else:
        with tempfile.TemporaryDirectory(prefix="reversa-demo-") as directory:
            run_demo(Path(directory))


if __name__ == "__main__":
    main()
