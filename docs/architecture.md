# Architecture

Reversa sits between an agent loop and effectful tools. It does not inspect
model reasoning and it does not require a particular orchestration framework.

## Data model

A transaction contains two node types:

- An **observation** records information consumed by later work.
- An **effect** records a tool invocation, its result, and the adapter capable
  of compensating it.

Directed edges mean "the child used the parent." The graph must remain acyclic.
The current runtime relies on callers to declare these dependencies.

## Execution path

1. Create a pending effect node and its dependency edges.
2. Execute the adapter.
3. Verify its postcondition.
4. Persist the result and mark the node committed.
5. Return a stable reference that later effects can depend on.

The node is written before execution. This is intentional: a process may lose
the remote response after the service has already applied the action.

## Recovery path

1. Mark the selected observation or effect as invalid.
2. Traverse outgoing edges to calculate its causal descendants.
3. Sort affected effects from deepest to shallowest.
4. Run their compensation functions in that order.
5. Record each successful or failed compensation.
6. Report committed effects outside the causal slice as preserved.

This is selective rollback over explicit provenance. It is not yet
counterfactual inference: the runtime does not guess missing edges or infer a
cause from an unstructured trace.

## Persistence

`SQLiteLedger` stores nodes, edges, and lifecycle events. WAL mode is enabled
for file-backed ledgers. The schema is intentionally narrow so another storage
backend can implement the same operations later.

## Failure model

An adapter may fail before an effect, after an effect, or while returning its
response. Reversa therefore treats compensation as an idempotent operation that
may be attempted for a failed node. An adapter should verify remote state before
changing it during compensation.
