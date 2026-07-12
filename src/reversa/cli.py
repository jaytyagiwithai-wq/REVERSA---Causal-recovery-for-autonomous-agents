"""Command-line inspection tools."""

from __future__ import annotations

import argparse
import json
from pathlib import Path
from typing import Any

from .mcp_proxy import run_proxy
from .store import SQLiteLedger


def _node_dict(node: Any) -> dict[str, Any]:
    return {
        "id": node.id,
        "transaction_id": node.transaction_id,
        "kind": node.kind.value,
        "name": node.name,
        "status": node.status.value,
        "payload": node.payload,
        "result": node.result,
        "error": node.error,
        "idempotency_key": node.idempotency_key,
        "adapter_name": node.adapter_name,
        "created_at": node.created_at,
    }


def _select_transaction(ledger: SQLiteLedger, requested: str | None) -> str:
    if requested:
        return requested
    transactions = ledger.list_transactions()
    if not transactions:
        raise SystemExit("ledger contains no transactions")
    if len(transactions) > 1:
        available = "\n  ".join(transactions)
        raise SystemExit(f"choose --transaction; available transactions:\n  {available}")
    return transactions[0]


def inspect_command(args: argparse.Namespace) -> int:
    with SQLiteLedger(args.ledger) as ledger:
        transaction_id = _select_transaction(ledger, args.transaction)
        nodes = [_node_dict(node) for node in ledger.list_nodes(transaction_id)]
        output = {"transaction_id": transaction_id, "nodes": nodes}
        print(json.dumps(output, indent=2, sort_keys=True))
    return 0


def graph_command(args: argparse.Namespace) -> int:
    with SQLiteLedger(args.ledger) as ledger:
        transaction_id = _select_transaction(ledger, args.transaction)
        nodes = ledger.list_nodes(transaction_id)
        edges = ledger.edges(transaction_id)

    lines = ["digraph reversa {", "  rankdir=LR;", '  node [shape=box, fontname="Arial"];']
    for node in nodes:
        label = f"{node.name}\\n{node.status.value}"
        lines.append(f'  "{node.id}" [label="{label}"];')
    for parent, child in edges:
        lines.append(f'  "{parent}" -> "{child}";')
    lines.append("}")
    rendered = "\n".join(lines)
    if args.output:
        Path(args.output).write_text(rendered + "\n", encoding="utf-8")
    else:
        print(rendered)
    return 0


def mcp_proxy_command(args: argparse.Namespace) -> int:
    if not args.upstream or args.upstream == ["--"]:
        raise SystemExit("provide an upstream MCP command after --")
    return run_proxy(
        args.upstream,
        ledger_path=args.ledger,
        policy_path=args.policy,
        transaction_id=args.transaction,
        timeout=args.timeout,
        expose_control_tools=not args.hide_control_tools,
    )


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="reversa", description="Inspect Reversa recovery ledgers")
    subparsers = parser.add_subparsers(dest="command", required=True)

    inspect_parser = subparsers.add_parser("inspect", help="print a transaction as JSON")
    inspect_parser.add_argument("ledger", help="path to a Reversa SQLite ledger")
    inspect_parser.add_argument("--transaction", "-t")
    inspect_parser.set_defaults(func=inspect_command)

    graph_parser = subparsers.add_parser("graph", help="export a transaction as Graphviz DOT")
    graph_parser.add_argument("ledger", help="path to a Reversa SQLite ledger")
    graph_parser.add_argument("--transaction", "-t")
    graph_parser.add_argument("--output", "-o")
    graph_parser.set_defaults(func=graph_command)

    mcp_parser = subparsers.add_parser("mcp", help="MCP transport tools")
    mcp_subparsers = mcp_parser.add_subparsers(dest="mcp_command", required=True)
    proxy_parser = mcp_subparsers.add_parser("proxy", help="wrap a local MCP stdio server")
    proxy_parser.add_argument("--ledger", default="reversa-mcp.db")
    proxy_parser.add_argument("--policy")
    proxy_parser.add_argument("--transaction")
    proxy_parser.add_argument("--timeout", type=float, default=30.0)
    proxy_parser.add_argument("--hide-control-tools", action="store_true")
    proxy_parser.add_argument(
        "upstream",
        nargs=argparse.REMAINDER,
        help="upstream command after --",
    )
    proxy_parser.set_defaults(func=mcp_proxy_command)
    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    return int(args.func(args))


if __name__ == "__main__":
    raise SystemExit(main())
