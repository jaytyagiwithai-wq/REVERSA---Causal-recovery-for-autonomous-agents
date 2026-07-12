"""Deterministic microbenchmark for recovery minimality.

This is an engineering benchmark, not a model-quality benchmark. It measures
how much committed work an explicit causal graph can preserve after one input
is invalidated.
"""

from __future__ import annotations

import argparse
import asyncio
import json
import random
from statistics import mean

from reversa import FunctionAdapter, Reversa, SQLiteLedger


async def run_case(seed: int) -> dict[str, float | int]:
    randomizer = random.Random(seed)
    state: set[str] = set()

    def apply(payload: dict[str, str]) -> dict[str, str]:
        state.add(payload["key"])
        return {"key": payload["key"]}

    def compensate(_payload: object, result: dict[str, str]) -> None:
        state.discard(result["key"])

    runtime = Reversa(SQLiteLedger(":memory:"))
    runtime.register(FunctionAdapter("write", apply, compensate=compensate))
    tx = runtime.transaction("benchmark", transaction_id=f"case-{seed}")
    suspect = tx.observe("suspect_input", {"seed": seed})
    trusted = tx.observe("trusted_input", {"seed": seed})

    affected_count = randomizer.randint(2, 6)
    safe_count = randomizer.randint(1, 5)
    parent = suspect
    for index in range(affected_count):
        parent = await tx.run(
            "write", {"key": f"affected-{index}"}, depends_on=[parent]
        )
    for index in range(safe_count):
        await tx.run("write", {"key": f"safe-{index}"}, depends_on=[trusted])

    total = affected_count + safe_count
    report = await tx.recover_from(suspect, reason="benchmark fault")
    expected_state = {f"safe-{index}" for index in range(safe_count)}
    assert state == expected_state

    return {
        "total_effects": total,
        "affected_effects": affected_count,
        "preserved_effects": len(report.preserved),
        "preservation_ratio": len(report.preserved) / total,
        "compensation_failures": len(report.failed),
    }


async def benchmark(cases: int) -> dict[str, object]:
    results = [await run_case(seed) for seed in range(cases)]
    return {
        "cases": cases,
        "total_effects": sum(int(result["total_effects"]) for result in results),
        "compensation_failures": sum(
            int(result["compensation_failures"]) for result in results
        ),
        "mean_preservation_ratio": round(
            mean(float(result["preservation_ratio"]) for result in results), 4
        ),
        "baseline": {
            "full_restart_preservation_ratio": 0.0,
            "description": "Full restart discards all completed effects in this benchmark.",
        },
    }


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--cases", type=int, default=50)
    args = parser.parse_args()
    if args.cases < 1:
        raise SystemExit("--cases must be positive")
    print(json.dumps(asyncio.run(benchmark(args.cases)), indent=2, sort_keys=True))


if __name__ == "__main__":
    main()
