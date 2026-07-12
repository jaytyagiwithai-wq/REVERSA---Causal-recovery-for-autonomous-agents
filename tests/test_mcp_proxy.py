from __future__ import annotations

import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from typing import Any


class MCPProxyTests(unittest.TestCase):
    def test_stage_commit_and_recover_over_stdio(self) -> None:
        repository = Path(__file__).resolve().parents[1]
        fixture = repository / "examples" / "mcp"
        with tempfile.TemporaryDirectory() as directory:
            workspace = Path(directory)
            root = workspace / "files"
            root.mkdir()
            document = root / "record.txt"
            document.write_text("original", encoding="utf-8")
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
                    str(fixture / "policy.json"),
                    "--transaction",
                    "proxy-test",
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

            def request(request_id: int, method: str, params: dict[str, Any]):
                assert process.stdin and process.stdout
                process.stdin.write(
                    json.dumps(
                        {"jsonrpc": "2.0", "id": request_id, "method": method, "params": params}
                    )
                    + "\n"
                )
                process.stdin.flush()
                return json.loads(process.stdout.readline())

            try:
                request(
                    1,
                    "initialize",
                    {
                        "protocolVersion": "2025-06-18",
                        "capabilities": {},
                        "clientInfo": {"name": "test", "version": "1"},
                    },
                )
                tools = request(2, "tools/list", {})["result"]["tools"]
                self.assertIn("reversa__recover", {tool["name"] for tool in tools})

                blocked = request(
                    20,
                    "tools/call",
                    {"name": "blocked_operation", "arguments": {}},
                )["result"]
                self.assertTrue(blocked["isError"])

                read_result = request(
                    3,
                    "tools/call",
                    {"name": "read_text", "arguments": {"path": "record.txt"}},
                )["result"]
                root_id = read_result["_meta"]["reversa"]["node_id"]

                stage_result = request(
                    4,
                    "tools/call",
                    {
                        "name": "write_text",
                        "arguments": {"path": "record.txt", "content": "changed"},
                        "_meta": {"reversa": {"idempotencyKey": "write:record"}},
                    },
                )["result"]
                staged_id = stage_result["structuredContent"]["nodeId"]
                self.assertEqual(document.read_text(encoding="utf-8"), "original")

                duplicate = request(
                    40,
                    "tools/call",
                    {
                        "name": "write_text",
                        "arguments": {"path": "record.txt", "content": "changed"},
                        "_meta": {"reversa": {"idempotencyKey": "write:record"}},
                    },
                )["result"]
                self.assertEqual(duplicate["structuredContent"]["nodeId"], staged_id)

                request(
                    5,
                    "tools/call",
                    {"name": "reversa__commit", "arguments": {"node_id": staged_id}},
                )
                self.assertEqual(document.read_text(encoding="utf-8"), "changed")

                recovered = request(
                    6,
                    "tools/call",
                    {
                        "name": "reversa__recover",
                        "arguments": {"root_id": root_id, "reason": "test invalidation"},
                    },
                )["result"]
                self.assertFalse(recovered["isError"])
                self.assertEqual(document.read_text(encoding="utf-8"), "original")

                reused_key = request(
                    60,
                    "tools/call",
                    {
                        "name": "write_text",
                        "arguments": {"path": "record.txt", "content": "changed"},
                        "_meta": {"reversa": {"idempotencyKey": "write:record"}},
                    },
                )["result"]
                self.assertTrue(reused_key["isError"])
                self.assertEqual(
                    reused_key["structuredContent"]["error"],
                    "idempotency_key_not_reusable",
                )

                discard_stage = request(
                    61,
                    "tools/call",
                    {
                        "name": "write_text",
                        "arguments": {"path": "record.txt", "content": "discard me"},
                        "_meta": {"reversa": {"idempotencyKey": "write:discard"}},
                    },
                )["result"]
                discard_id = discard_stage["structuredContent"]["nodeId"]
                discarded = request(
                    62,
                    "tools/call",
                    {"name": "reversa__discard", "arguments": {"node_id": discard_id}},
                )["result"]
                self.assertFalse(discarded["isError"])
                self.assertEqual(document.read_text(encoding="utf-8"), "original")

                failed = request(
                    7,
                    "tools/call",
                    {
                        "name": "fail_after_write",
                        "arguments": {"path": "record.txt", "content": "uncertain"},
                    },
                )["result"]
                self.assertTrue(failed["isError"])
                failed_id = failed["_meta"]["reversa"]["node_id"]
                self.assertEqual(document.read_text(encoding="utf-8"), "uncertain")

                timeout_recovery = request(
                    8,
                    "tools/call",
                    {
                        "name": "reversa__recover",
                        "arguments": {"root_id": failed_id, "reason": "lost response"},
                    },
                )["result"]
                self.assertFalse(timeout_recovery["isError"])
                self.assertEqual(document.read_text(encoding="utf-8"), "original")
            finally:
                if process.stdin:
                    process.stdin.close()
                process.wait(timeout=10)
                if process.returncode:
                    stderr = process.stderr.read() if process.stderr else ""
                    self.fail(f"proxy exited with {process.returncode}: {stderr}")
                if process.stdout:
                    process.stdout.close()
                if process.stderr:
                    process.stderr.close()


if __name__ == "__main__":
    unittest.main()
