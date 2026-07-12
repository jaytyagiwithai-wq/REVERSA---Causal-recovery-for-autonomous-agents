# Reversa

**Recovery for MCP agents when tool calls change the outside world.**

[![CI](https://github.com/jaytyagiwithai-wq/REVERSA---Causal-recovery-for-autonomous-agents/actions/workflows/ci.yml/badge.svg)](https://github.com/jaytyagiwithai-wq/REVERSA---Causal-recovery-for-autonomous-agents/actions/workflows/ci.yml)
[![Python 3.10+](https://img.shields.io/badge/python-3.10%2B-2563eb)](pyproject.toml)
[![Apache-2.0](https://img.shields.io/badge/license-Apache--2.0-0f766e)](LICENSE)

An MCP tool can succeed and still look like it failed. For example:

1. An agent asks a tool to update a record.
2. The server updates the record.
3. The response is lost or times out.
4. The agent retries because it does not know the update already happened.

Reversa runs between the MCP client and a local stdio server. It records what
happened, deduplicates retries, stages risky calls, and can run compensating
tools to restore external state.

Reversa is useful when:

- a tool changes files, databases, tickets, deployments, or other external state;
- the tool has a safe inverse operation, such as `create` / `delete` or
  `update` / `restore_previous`;
- restarting the whole agent would throw away unrelated successful work.

It is framework-neutral and has no runtime dependencies.

## Try it in 60 seconds

From this repository:

```bash
python -m pip install -e .
python examples/mcp/demo_client.py
```

The demo starts a real MCP server and edits a real temporary file. No model,
API key, or network connection is required.

```text
REVERSA MCP RECOVERY DEMO
=========================
1. Original file                     plan=free
2. Staged write (not executed)       plan=free
3. Committed write                   plan=enterprise
4. Recovery restored original        plan=free
5. Write succeeded, response lost    plan=unknown
6. Lost-response recovery restored   plan=free

Recovery checks
  committed write compensated        yes
  lost-response write compensated    yes
```

The important parts are steps 5 and 6: the file changed even though the call
reported an error, and Reversa still had enough information to restore it.

## Put it in front of an MCP server

Keep the existing server command after `--`:

```bash
reversa mcp proxy \
  --ledger reversa.db \
  --policy reversa-policy.json \
  -- python path/to/server.py
```

On Windows PowerShell, put the same arguments on one line.

Most MCP client configurations use a command and argument list. Replace the
server command with the proxy and leave the original command at the end:

```json
{
  "mcpServers": {
    "protected-server": {
      "command": "reversa",
      "args": [
        "mcp", "proxy",
        "--ledger", "reversa.db",
        "--policy", "reversa-policy.json",
        "--",
        "python", "path/to/server.py"
      ]
    }
  }
}
```

The proxy forwards ordinary MCP traffic unchanged. It only intercepts
`tools/list` and `tools/call` to apply the local policy and record effects.

## Write a recovery policy

Policies use tool names, so the same proxy works with different MCP servers.
This example records reads, stages record creation, and blocks deletion:

```json
{
  "default_mode": "record",
  "dependency_mode": "sequential",
  "trust_tool_annotations": false,
  "tools": {
    "read_*": {
      "mode": "record",
      "read_only": true
    },
    "create_ticket": {
      "mode": "stage",
      "compensation": {
        "tool": "close_ticket",
        "arguments": {
          "ticket_id": "$result.structuredContent.id"
        }
      }
    },
    "delete_*": {
      "mode": "block"
    }
  }
}
```

Change `create_ticket`, `close_ticket`, and the result path to match the tools
provided by your server. Rules accept exact names and shell-style patterns.

| Mode | What happens |
| --- | --- |
| `record` | Run the tool now and store its arguments, result, and dependencies. |
| `stage` | Store the request but wait for an explicit commit before running it. |
| `block` | Return an MCP tool error without calling the server. |

Compensation arguments can read values from `$request`, `$result`, and `$node`.
See [the complete policy reference](docs/mcp-proxy.md) for every option.

## Control tools

The connected client receives four additional tools:

| Tool | Purpose |
| --- | --- |
| `reversa__status` | Show recorded observations, effects, and their states. |
| `reversa__commit` | Execute one staged request. |
| `reversa__discard` | Remove one staged request without executing it. |
| `reversa__recover` | Recover the branch caused by a selected node. |

Use `--hide-control-tools` if the client should not see these tools. Production
deployments should place commit and recovery behind a human approval boundary.

## Selective recovery

Reversa records causal branches instead of treating an agent run as one large
transaction:

```text
bad observation  ->  effect A  ->  effect B     recover B, then A

other observation  ->  effect C                 keep C
```

In the default sequential mode, each call depends on the call before it. A
client with better provenance can provide exact parents:

```json
{
  "name": "create_ticket",
  "arguments": {"title": "Service unavailable"},
  "_meta": {
    "reversa": {
      "dependsOn": ["node-a", "node-b"],
      "idempotencyKey": "ticket:incident-1842"
    }
  }
}
```

Recovery walks descendants deepest-first. Staged requests are discarded,
committed effects run their compensation tool, and nodes outside the branch are
left alone.

## Use the Python runtime directly

MCP is optional. The lower-level API wraps regular or async Python functions:

```python
from reversa import FunctionAdapter, Reversa, SQLiteLedger

runtime = Reversa(SQLiteLedger("reversa.db"))
runtime.register(
    FunctionAdapter("upgrade_plan", upgrade, compensate=restore_plan)
)

tx = runtime.transaction("account-upgrade")
request = tx.observe("upgrade_request", {"plan": "pro"})
effect = await tx.run(
    "upgrade_plan",
    {"plan": "pro"},
    depends_on=[request],
    idempotency_key="account-42:upgrade:pro",
)

report = await tx.recover_from(request, reason="request was withdrawn")
```

## Evidence

The repository includes deterministic fault injection and two synthetic
benchmarks. The raw results and scripts are committed; the numbers are not
production claims.

![Synthetic selective-recovery benchmark](docs/assets/benchmark.svg)

```bash
python -W error -m unittest discover -s tests -v
python benchmarks/run_all.py --cases 100 --output benchmarks/results.json
```

The committed run restored 100 of 100 simulated lost-response filesystem
writes. In the selective-recovery scenario, it preserved 42.5% of otherwise
valid effects on average, compared with 0% for the full-restart baseline. Read
[the methodology](docs/benchmark.md) before interpreting the results.

## Compatibility and limits

- Current transport: local MCP servers using newline-delimited stdio JSON-RPC.
- Current storage: a local SQLite ledger using WAL mode.
- Reversa cannot unsend an email or undo an action already observed by an
  external party. Stage irreversible actions before releasing them.
- A compensation is another tool call, not a database rollback. It must be
  idempotent and safe when state has changed concurrently.
- Sequential dependency inference is conservative. Use explicit `dependsOn`
  metadata for precise recovery.
- The proxy serializes requests and performs recovery in one process.
- The policy layer is not an authentication system or security sandbox.

## Project map

| Path | Contents |
| --- | --- |
| [`src/reversa/`](src/reversa/) | Runtime, SQLite ledger, policy engine, MCP proxy, and CLI. |
| [`examples/mcp/`](examples/mcp/) | Complete filesystem server, policy, and recovery demo. |
| [`tests/`](tests/) | Runtime, policy, and end-to-end stdio proxy tests. |
| [`benchmarks/`](benchmarks/) | Reproducible runners, raw results, and chart renderer. |
| [`docs/`](docs/) | Architecture, safety, adapter, policy, and benchmark notes. |

## Background

The design follows current work on semantic transactions, causal failure
analysis, and execution-time agent infrastructure:

- [Cordon: Semantic Transactions for Tool-Using LLM Agents](https://arxiv.org/abs/2606.17573)
- [Causal Agent Replay](https://arxiv.org/abs/2606.08275)
- [AI Runtime Infrastructure](https://arxiv.org/abs/2603.00495)
- [MCP tools specification](https://modelcontextprotocol.io/specification/2025-06-18/server/tools)

Reversa is an independent implementation and is not affiliated with those
projects.

## Contributing and license

Focused issues and pull requests are welcome. Read [CONTRIBUTING.md](CONTRIBUTING.md)
and [SECURITY.md](SECURITY.md). Reversa is licensed under Apache-2.0.
