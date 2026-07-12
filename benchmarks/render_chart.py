"""Render committed benchmark results as a dependency-free SVG chart."""

# ruff: noqa: E501

from __future__ import annotations

import argparse
import html
import json
from pathlib import Path


def bar(y: int, label: str, value: float, color: str) -> str:
    width = round(value * 4.6, 1)
    return "\n".join(
        [
            f'<text x="250" y="{y + 16}" class="label">{html.escape(label)}</text>',
            f'<rect x="430" y="{y}" width="460" height="24" rx="4" fill="#e2e8f0"/>',
            f'<rect x="430" y="{y}" width="{width}" height="24" rx="4" fill="{color}"/>',
            f'<text x="905" y="{y + 17}" class="value">{value:.1f}%</text>',
        ]
    )


def render(results: dict) -> str:
    selective = results["selective_recovery"]
    mcp = results["mcp_lost_response"]
    preservation = float(selective["mean_preservation_ratio"]) * 100
    recovery = float(mcp["recovery_success_rate"]) * 100
    cases = int(selective["cases"])
    generated = str(results["generated_at"])[:10]
    rows = [
        bar(145, "Reversa", preservation, "#2563eb"),
        bar(181, "Full restart", 0.0, "#94a3b8"),
        bar(285, "Reversa", recovery, "#0f766e"),
        bar(321, "Process restart", 0.0, "#94a3b8"),
    ]
    return f"""<svg xmlns="http://www.w3.org/2000/svg" width="1000" height="430" viewBox="0 0 1000 430" role="img" aria-labelledby="title desc">
<title id="title">Reversa deterministic benchmark results</title>
<desc id="desc">Selective work preservation and lost-response recovery compared with restart baselines.</desc>
<style>
  .title {{ font: 700 28px ui-sans-serif, system-ui; fill: #0f172a; }}
  .subtitle {{ font: 400 14px ui-sans-serif, system-ui; fill: #475569; }}
  .section {{ font: 650 16px ui-sans-serif, system-ui; fill: #0f172a; }}
  .label {{ font: 500 14px ui-sans-serif, system-ui; fill: #334155; text-anchor: end; }}
  .value {{ font: 650 14px ui-monospace, monospace; fill: #0f172a; }}
  .note {{ font: 400 12px ui-sans-serif, system-ui; fill: #64748b; }}
</style>
<rect width="1000" height="430" rx="18" fill="#f8fafc"/>
<text x="48" y="55" class="title">Recovery minimality</text>
<text x="48" y="81" class="subtitle">Deterministic local benchmark · {cases} cases per scenario · {generated}</text>
<text x="48" y="124" class="section">Valid committed work preserved after one branch is invalidated</text>
{rows[0]}
{rows[1]}
<text x="48" y="264" class="section">Externalized writes restored after a lost success response</text>
{rows[2]}
{rows[3]}
<text x="48" y="397" class="note">Synthetic benchmark. Full methodology and raw results are committed in benchmarks/.</text>
</svg>
"""


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("results", type=Path)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    results = json.loads(args.results.read_text(encoding="utf-8"))
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(render(results), encoding="utf-8")


if __name__ == "__main__":
    main()
