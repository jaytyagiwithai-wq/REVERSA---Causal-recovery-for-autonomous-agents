# Adapter contract

An adapter is the boundary between Reversa and an external system. Most of the
correctness burden lives here.

## Execute

`execute(payload)` should return enough data to identify and compensate the
specific change. For an update, return the previous value and remote version.
For a created resource, return its identifier.

Use an idempotency key at both layers when the remote API supports one. The key
passed to `Transaction.run` is scoped to the current transaction and protects
the local ledger; it cannot prevent a duplicate created outside Reversa.

## Verify

`verify(payload, result)` checks the postcondition after execution. Good checks
read state back from the system rather than trusting an HTTP status alone.

## Compensate

Compensation must be safe to retry. Before changing remote state, confirm that:

1. The target still exists.
2. It still represents the version created by the original effect.
3. A later valid action has not superseded it.

If any condition is uncertain, fail explicitly and leave the effect in
`compensation_failed` for operator review.

Some actions cannot be reversed. Prefer staging patterns:

- Draft an email, then release it at commit.
- Authorize a payment, then capture it at commit.
- Write to a shadow table, then publish it at commit.

## Framework integration

Register existing tool functions through `FunctionAdapter`. Both regular and
async callables are accepted. Keep Reversa references in agent state so later
tool calls can declare `depends_on` edges.
