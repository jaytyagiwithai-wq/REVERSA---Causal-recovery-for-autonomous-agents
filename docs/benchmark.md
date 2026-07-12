# Benchmark methodology

`benchmarks/selective_recovery.py` measures recovery minimality over synthetic
effect graphs. It is deliberately deterministic and uses no language model.

For each seeded case, the benchmark creates:

- One branch derived from an input that will later be invalidated.
- One independent branch derived from a trusted input.
- Between two and six affected effects.
- Between one and five independent effects.

It then invalidates the first input and checks that:

1. Every dependent effect is compensated.
2. Every independent effect remains committed.
3. No compensation fails.

The reported preservation ratio is:

```text
preserved committed effects / total committed effects
```

The full-restart baseline has a preservation ratio of zero by definition. This
benchmark does not measure root-cause discovery, remote-service behavior,
concurrency, or model accuracy.

Future benchmark work should add injected timeouts, stale reads, partial remote
responses, concurrent writers, and compensation conflicts.
