# MCP proxy

Reversa implements a transparent proxy for local MCP servers that use stdio.
Messages remain newline-delimited UTF-8 JSON-RPC. The upstream process receives
the same request IDs and payloads except for calls handled locally by Reversa.

## Start the proxy

```bash
reversa mcp proxy \
  --ledger reversa.db \
  --policy policy.json \
  --transaction support-session-42 \
  -- python server.py
```

Options:

- `--ledger` selects the SQLite effect ledger.
- `--policy` selects a local JSON policy. Without one, calls are recorded.
- `--transaction` provides a stable session identifier.
- `--timeout` limits how long the proxy waits for an upstream response.
- `--hide-control-tools` prevents Reversa control tools from being added to
  `tools/list`.

Everything after `--` is the upstream server command.

## Tool modes

### Record

The call is forwarded immediately. Its arguments, result, status, dependencies,
and optional idempotency key are stored.

### Stage

The call is stored but not sent upstream. The client receives a successful MCP
result containing the staged node ID. `reversa__commit` releases it;
`reversa__discard` removes it from the pending branch.

### Block

The call is not sent upstream. The client receives a tool result with
`isError: true` so the model can observe and correct the failure.

## Metadata

Clients can add exact recovery metadata to a tool call:

```json
{
  "method": "tools/call",
  "params": {
    "name": "issue_refund",
    "arguments": {"amount": 89},
    "_meta": {
      "reversa": {
        "dependsOn": ["node-a", "node-b"],
        "idempotencyKey": "refund:case-1842"
      }
    }
  }
}
```

Reversa adds the node ID and status to `result._meta.reversa`. MCP `_meta` is
intended for client applications and is not included in ordinary model-visible
tool content by compliant clients.

## Compensation

Compensation is a new MCP tool call, not a database rollback. A policy maps the
original tool to a compensation tool and its arguments.

Template roots:

- `$request` — original tool arguments.
- `$result` — complete upstream MCP tool result.
- `$node` — recorded ledger node.

Compensations should be idempotent and should verify that a later valid action
has not superseded the state being restored.

## Trust boundary

MCP tool annotations are hints and may be supplied by an untrusted server.
Reversa ignores them for read/write classification unless
`trust_tool_annotations` is enabled. Local rules always take precedence.

The proxy does not authenticate control-tool calls. Use
`--hide-control-tools` unless the connected client provides an appropriate
human approval surface.
