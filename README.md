# Reversa

Selective recovery for tool-using agents.

Reversa records the causal relationship between observations, decisions, and
external effects. If an input is later found to be wrong or untrusted, the
runtime compensates only the work that depended on it. Independent work stays
committed.

The project is experimental. The storage format and public API may change
before version 1.0.

## Why this exists

Long-running agents rarely fail cleanly. A retry can duplicate a payment, a
checkpoint can replay a different tool call, and a full restart can discard
work that was already correct. Ordinary tracing explains the sequence of
events but does not provide a recovery boundary.

Reversa uses three small primitives:

- **Effect ledger** — an append-oriented record of tool calls and results.
- **Causal edges** — explicit dependencies between inputs and effects.
- **Compensation** — application code that semantically reverses an effect.

```mermaid
flowchart LR
    A[Trusted observation] --> B[Analytics write]
    C[Invalid observation] --> D[CRM update]
    D --> E[Subscription change]
    E --> F[Refund]
    F --> G[Email draft]

    classDef kept fill:#d9f99d,stroke:#3f6212,color:#1a2e05
    classDef reverted fill:#fecaca,stroke:#991b1b,color:#450a0a
    class B kept
    class C,D,E,F,G reverted
```

Invalidating `C` compensates `D` through `G`. `B` is not touched.

## Install

Reversa has no runtime dependencies and supports Python 3.10 or newer.

```bash
python -m pip install -e .
```

## Basic use

```python
import asyncio

from reversa import FunctionAdapter, Reversa, SQLiteLedger

account = {"plan": "free"}


def upgrade(payload):
    previous = account["plan"]
    account["plan"] = payload["plan"]
    return {"previous": previous}


def restore(_payload, result):
    account["plan"] = result["previous"]


async def main():
    runtime = Reversa(SQLiteLedger("reversa.db"))
    runtime.register(
        FunctionAdapter("upgrade_plan", upgrade, compensate=restore)
    )

    tx = runtime.transaction("account-upgrade")
    request = tx.observe("upgrade_request", {"plan": "pro"})

    await tx.run(
        "upgrade_plan",
        {"plan": "pro"},
        depends_on=[request],
        idempotency_key="account-42:upgrade:pro",
    )

    await tx.recover_from(request, reason="request was withdrawn")


asyncio.run(main())
```

Adapters accept synchronous or asynchronous callables, so the runtime can wrap
tools from an existing agent framework without owning the agent loop.

## Run the example

```bash
python examples/refund_recovery.py --ledger demo.db
reversa inspect demo.db
reversa graph demo.db --output recovery.dot
```

The example creates two branches. It invalidates a customer ticket and reverses
the dependent CRM, subscription, refund, and draft-email effects while
preserving an unrelated analytics write.

## Adapter contract

An effect adapter has up to three operations:

| Operation | Purpose |
| --- | --- |
| `execute(payload)` | Apply the effect and return the data needed for recovery. |
| `verify(payload, result)` | Check the postcondition. Defaults to `True`. |
| `compensate(payload, result)` | Semantically undo the effect. |

Compensation must be idempotent. It may run after an execution timeout when the
runtime cannot know whether the remote service applied the original request.
See [the adapter contract](docs/adapter-contract.md) before connecting a real
service.

## Repository layout

```text
src/reversa/       runtime, ledger, adapters, and CLI
examples/          complete and minimal integrations
tests/             behavioral tests
benchmarks/        deterministic recovery-minimality benchmark
docs/              design and integration notes
```

## Benchmark

The included benchmark measures how much valid work selective recovery keeps
compared with discarding an entire run. It does not evaluate model quality.

```bash
python benchmarks/selective_recovery.py --cases 100
```

The methodology is documented in [docs/benchmark.md](docs/benchmark.md).

## Limits

- Reversa cannot unsend an email or erase an action already observed by an
  external party. Stage irreversible effects when possible.
- Causal edges are explicit. Missing dependencies can produce an incomplete
  recovery set.
- Compensation code is business logic and must be tested like any other
  production integration.
- The current release runs recovery in one process. Distributed coordination is
  planned but not implemented.

## Background

The design follows recent work on task-scoped agent transactions and causal
failure analysis:

- [Cordon: Semantic Transactions for Tool-Using LLM Agents](https://arxiv.org/abs/2606.17573)
- [Causal Agent Replay: Counterfactual Attribution for LLM-Agent Failures](https://arxiv.org/abs/2606.08275)
- [AgentRx: Systematic debugging for AI agents](https://www.microsoft.com/en-us/research/blog/systematic-debugging-for-ai-agents-introducing-the-agentrx-framework/)

Reversa is an independent implementation and is not affiliated with the
authors of those projects.

## Contributing

Issues and focused pull requests are welcome. Start with
[CONTRIBUTING.md](CONTRIBUTING.md).

## License

Apache-2.0
