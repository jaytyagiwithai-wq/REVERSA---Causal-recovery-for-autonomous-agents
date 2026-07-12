# Reversa

**An undo button for MCP agents.**

[![CI](https://github.com/jaytyagiwithai-wq/REVERSA---Causal-recovery-for-autonomous-agents/actions/workflows/ci.yml/badge.svg)](https://github.com/jaytyagiwithai-wq/REVERSA---Causal-recovery-for-autonomous-agents/actions/workflows/ci.yml)
[![Python 3.10+](https://img.shields.io/badge/python-3.10%2B-2563eb)](pyproject.toml)
[![Apache-2.0](https://img.shields.io/badge/license-Apache--2.0-0f766e)](LICENSE)

Reversa sits between an MCP client and a local MCP server. It records tool
effects, stages risky calls, deduplicates retries, and compensates only the
actions downstream from a bad observation.

![Reversa selectively recovers external MCP tool effects](docs/assets/demo.gif)

It is framework-neutral, dependency-free at runtime, and uses the standard MCP
stdio transport. The current release is experimental and intended for local
development and evaluation.

![Reversa deterministic benchmark results](docs/assets/benchmark.svg)

Raw results and the scripts that produced this chart are committed under
[`benchmarks/`](benchmarks/). These are synthetic local tests, not production
claims.

## See it work

```bash
python -m pip install -e .
python examples/mcp/demo_client.py
```

The demo runs a real filesystem MCP server through Reversa. It:

1. Reads a file and records the observation.
2. Stages a destructive write without executing it.
3. Commits the staged write.
4. Invalidates the source observation and restores the file.
5. Simulates a timeout after another write has already happened.
6. Restores that externalized write from the recorded recovery data.

Typical output:

```text
REVERSA MCP RECOVERY DEMO
=========================
before staged commit   plan=free
after staged commit    plan=enterprise
after causal recovery  plan=free
after timeout          plan=unknown
after timeout recovery plan=free
```

## Wrap an MCP server

```bash
reversa mcp proxy \
  --ledger reversa.db \
  --policy reversa-policy.json \
  -- python path/to/server.py
```

On Windows PowerShell, use the same arguments on one line.

The proxy forwards initialization, notifications, resources, prompts, and
ordinary JSON-RPC messages unchanged. It intercepts `tools/list` and
`tools/call`, then adds four local control tools:

| Tool | Purpose |
| --- | --- |
| `reversa__status` | Inspect nodes recorded in the current session. |
| `reversa__commit` | Release one staged action. |
| `reversa__discard` | Drop a staged action without executing it. |
| `reversa__recover` | Compensate a causal branch from a selected root. |

## Policy

Policies are local JSON files. They do not trust server-provided tool
annotations unless explicitly configured to do so.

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
    "write_text": {
      "mode": "stage",
      "compensation": {
        "tool": "restore_text",
        "arguments": {
          "path": "$request.path",
          "previous_content": "$result.structuredContent.previousContent",
          "existed": "$result.structuredContent.existed"
        }
      }
    },
    "delete_*": {
      "mode": "block"
    }
  }
}
```

Rules support exact names and shell-style patterns. Modes are `record`, `stage`,
and `block`. Compensation arguments can reference values under `$request`,
`$result`, and `$node`.

See [MCP proxy configuration](docs/mcp-proxy.md) for the complete contract.

## How recovery works

```mermaid
flowchart LR
    Client[MCP client] --> Proxy[Reversa proxy]
    Proxy --> Server[MCP server]
    Proxy --> Ledger[(Effect ledger)]

    O[Observation] --> A[CRM update]
    A --> B[Subscription change]
    B --> C[Refund]
    D[Independent analytics]:::kept

    classDef kept fill:#d9f99d,stroke:#3f6212,color:#1a2e05
```

Each tool call becomes an observation or effect node. In sequential mode,
Reversa links calls automatically. Clients that already track provenance can
provide exact parents in `_meta.reversa.dependsOn`.

When a root is invalidated, Reversa walks its descendants deepest-first:

- Staged actions are discarded.
- Committed actions run their configured compensation tool.
- Read-only observations are invalidated.
- Nodes outside the affected branch remain committed.
- Failed compensations remain visible for operator review.

## Python runtime

The lower-level API can wrap tools without MCP:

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

`FunctionAdapter` accepts regular and async callables. Reversa also includes a
deterministic `FaultInjectingAdapter` for failures before execution, after an
effect, during verification, and during compensation.

## Benchmarks

```bash
python benchmarks/run_all.py --cases 100 --output benchmarks/results.json
python benchmarks/render_chart.py benchmarks/results.json docs/assets/benchmark.svg
```

The committed run contains two scenarios:

- Selective recovery across randomly sized independent and affected branches.
- End-to-end MCP recovery after a filesystem write succeeds but reports an
  error, simulating a lost success response.

Read [the methodology](docs/benchmark.md) before interpreting the results.

## Repository layout

```text
src/reversa/           runtime, policy engine, MCP proxy, ledger, and CLI
examples/mcp/          real stdio server, policy, and recovery demonstration
examples/              direct Python runtime examples
tests/                 unit and end-to-end protocol tests
benchmarks/            raw results, runners, and chart renderer
docs/                  design, safety, and integration notes
```

## Limits

- Reversa cannot unsend an email or erase an action already observed by an
  external party. Stage irreversible effects before releasing them.
- Compensation definitions are trusted local code and policy. They must be
  tested against concurrent changes and remote API behavior.
- Sequential dependency inference is conservative. Exact causal recovery
  requires explicit dependency metadata.
- The stdio proxy serializes requests and runs recovery in one process.
- The ledger is not yet encrypted or remotely coordinated.
- Control tools are available to the connected client. Production deployments
  need an external approval boundary before commit and recovery operations.

## Background

The design follows current work on semantic transactions, causal failure
analysis, and execution-time agent infrastructure:

- [Cordon: Semantic Transactions for Tool-Using LLM Agents](https://arxiv.org/abs/2606.17573)
- [Causal Agent Replay](https://arxiv.org/abs/2606.08275)
- [AI Runtime Infrastructure](https://arxiv.org/abs/2603.00495)
- [MCP tools specification](https://modelcontextprotocol.io/specification/2025-06-18/server/tools)

Reversa is an independent implementation and is not affiliated with those
projects.

## Contributing

Focused issues and pull requests are welcome. Start with
[CONTRIBUTING.md](CONTRIBUTING.md). Security reports should follow
[SECURITY.md](SECURITY.md).

## License

Apache-2.0
