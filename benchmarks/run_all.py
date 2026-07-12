"""Run every deterministic benchmark and optionally save the result."""

from __future__ import annotations

import argparse
import asyncio
import json
import platform
import sys
from datetime import datetime, timezone
from pathlib import Path

from mcp_recovery import benchmark as mcp_benchmark
from selective_recovery import benchmark as selective_benchmark

from reversa import __version__


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--cases", type=int, default=100)
    parser.add_argument("--output", type=Path)
    args = parser.parse_args()
    result = {
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "environment": {
            "python": platform.python_version(),
            "platform": platform.platform(),
            "reversa": __version__,
        },
        "selective_recovery": asyncio.run(selective_benchmark(args.cases)),
        "mcp_lost_response": mcp_benchmark(args.cases),
    }
    rendered = json.dumps(result, indent=2, sort_keys=True) + "\n"
    if args.output:
        args.output.parent.mkdir(parents=True, exist_ok=True)
        args.output.write_text(rendered, encoding="utf-8")
    sys.stdout.write(rendered)


if __name__ == "__main__":
    main()
