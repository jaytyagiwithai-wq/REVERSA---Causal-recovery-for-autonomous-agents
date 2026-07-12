# Benchmark methodology

Reversa ships deterministic engineering benchmarks. They use no language model,
network service, or generated test data. Their purpose is to make recovery
claims reproducible.

## Selective recovery

`benchmarks/selective_recovery.py` builds synthetic effect graphs. Each seeded
case contains one branch derived from an input that will be invalidated and one
independent branch derived from a trusted input.

For each case, the benchmark creates:

- Between two and six affected effects.
- Between one and five independent effects.
- Idempotent compensation functions for every effect.

It then invalidates the first input and verifies that every dependent effect is
compensated while every independent effect stays committed.

The preservation ratio is:

```text
preserved committed effects / total committed effects
```

The full-restart baseline has a preservation ratio of zero because it discards
the entire run.

## Lost MCP response

`benchmarks/mcp_recovery.py` starts the real Reversa stdio proxy and the example
filesystem MCP server. In every case:

1. The server writes new file content.
2. The server returns `isError: true`, simulating a lost success response.
3. Reversa records the failed node and the returned recovery data.
4. Recovery invokes the configured `restore_text` compensation tool.
5. The benchmark verifies the original bytes are present again.

The process-restart baseline has a recovery rate of zero because restarting the
proxy does not reverse filesystem effects that have already happened.

## Reproduce the committed result

```bash
python benchmarks/run_all.py --cases 100 --output benchmarks/results.json
python benchmarks/render_chart.py benchmarks/results.json docs/assets/benchmark.svg
```

`results.json` includes the Python version, platform, timestamp, raw counts, and
latency summary.

## What this does not measure

The benchmarks do not establish production safety. They do not cover remote
API semantics, concurrent writers, adversarial MCP servers, authorization,
distributed transactions, model accuracy, or inferred causal attribution.

Future work should add real sandbox integrations, compensation conflicts,
process termination during commit, and concurrent session tests.
