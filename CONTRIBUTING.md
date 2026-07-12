# Contributing

Thank you for considering a contribution.

## Setup

```bash
python -m pip install -e .
python -m unittest discover -s tests -v
```

The package supports Python 3.10 and newer and has no runtime dependencies.

## Pull requests

Keep changes focused. New behavior should include a test and, when it changes a
public contract, a short documentation update. Avoid adding framework-specific
dependencies to the core package; integrations should be optional adapters.

Run these checks before opening a pull request:

```bash
python -m unittest discover -s tests -v
python examples/mcp/demo_client.py
python benchmarks/run_all.py --cases 20
python -m compileall -q src examples benchmarks tests
```

## Adapter contributions

An adapter must document its idempotency and compensation behavior. Tests should
cover a timeout after the remote effect succeeds and a compensation retry.

## Reporting problems

Use a GitHub issue for reproducible bugs and design discussions. Send security
reports privately as described in [SECURITY.md](SECURITY.md).
