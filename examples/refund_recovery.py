"""A complete selective-recovery scenario using simulated services."""

from __future__ import annotations

import argparse
import asyncio
from typing import Any

from reversa import FunctionAdapter, Reversa, SQLiteLedger


class Services:
    def __init__(self) -> None:
        self.crm = {"customer-42": {"risk": "normal"}}
        self.subscriptions = {"customer-42": "active"}
        self.refunds: dict[str, str] = {}
        self.email_drafts: dict[str, str] = {}
        self.analytics_events = 0


def build_runtime(ledger: SQLiteLedger, services: Services) -> Reversa:
    runtime = Reversa(ledger)

    def update_crm(payload: dict[str, str]) -> dict[str, str]:
        record = services.crm[payload["customer_id"]]
        previous = record["risk"]
        record["risk"] = payload["risk"]
        return {"previous": previous}

    def restore_crm(payload: dict[str, str], result: dict[str, str]) -> None:
        services.crm[payload["customer_id"]]["risk"] = result["previous"]

    def cancel_subscription(payload: dict[str, str]) -> dict[str, str]:
        customer_id = payload["customer_id"]
        previous = services.subscriptions[customer_id]
        services.subscriptions[customer_id] = "cancelled"
        return {"previous": previous}

    def restore_subscription(payload: dict[str, str], result: dict[str, str]) -> None:
        services.subscriptions[payload["customer_id"]] = result["previous"]

    def issue_refund(payload: dict[str, Any]) -> dict[str, str]:
        refund_id = f"refund-{len(services.refunds) + 1}"
        services.refunds[refund_id] = "issued"
        return {"refund_id": refund_id}

    def void_refund(_payload: object, result: dict[str, str]) -> None:
        services.refunds[result["refund_id"]] = "voided"

    def draft_email(payload: dict[str, str]) -> dict[str, str]:
        draft_id = f"draft-{len(services.email_drafts) + 1}"
        services.email_drafts[draft_id] = payload["body"]
        return {"draft_id": draft_id}

    def remove_draft(_payload: object, result: dict[str, str]) -> None:
        services.email_drafts.pop(result["draft_id"], None)

    def record_analytics(_payload: object) -> dict[str, int]:
        services.analytics_events += 1
        return {"count": 1}

    def remove_analytics(_payload: object, result: dict[str, int]) -> None:
        services.analytics_events -= result["count"]

    for adapter in (
        FunctionAdapter("update_crm", update_crm, compensate=restore_crm),
        FunctionAdapter(
            "cancel_subscription", cancel_subscription, compensate=restore_subscription
        ),
        FunctionAdapter("issue_refund", issue_refund, compensate=void_refund),
        FunctionAdapter("draft_email", draft_email, compensate=remove_draft),
        FunctionAdapter("record_analytics", record_analytics, compensate=remove_analytics),
    ):
        runtime.register(adapter)
    return runtime


async def run(ledger_path: str) -> None:
    services = Services()
    ledger = SQLiteLedger(ledger_path)
    runtime = build_runtime(ledger, services)
    tx = runtime.transaction("support-case", transaction_id="support-case-1842")

    ticket = tx.observe(
        "customer_ticket",
        {"customer_id": "customer-42", "request": "cancel and refund"},
    )
    telemetry = tx.observe("daily_telemetry", {"date": "2026-07-12"})

    analytics = await tx.run(
        "record_analytics",
        {"event": "ticket_opened"},
        depends_on=[telemetry],
        idempotency_key="analytics:ticket-1842",
    )
    crm = await tx.run(
        "update_crm",
        {"customer_id": "customer-42", "risk": "churn"},
        depends_on=[ticket],
        idempotency_key="crm:ticket-1842",
    )
    subscription = await tx.run(
        "cancel_subscription",
        {"customer_id": "customer-42"},
        depends_on=[crm],
        idempotency_key="subscription:ticket-1842",
    )
    refund = await tx.run(
        "issue_refund",
        {"customer_id": "customer-42", "amount": 89},
        depends_on=[subscription],
        idempotency_key="refund:ticket-1842",
    )
    await tx.run(
        "draft_email",
        {"customer_id": "customer-42", "body": "Your cancellation is complete."},
        depends_on=[refund],
        idempotency_key="email:ticket-1842",
    )

    print("Before recovery")
    print(f"  subscription: {services.subscriptions['customer-42']}")
    print(f"  refunds:      {services.refunds}")
    print(f"  email drafts: {services.email_drafts}")

    report = await tx.recover_from(
        ticket,
        reason="the ticket content failed an authenticity check",
    )

    print("\nAfter selective recovery")
    print(f"  subscription: {services.subscriptions['customer-42']}")
    print(f"  refunds:      {services.refunds}")
    print(f"  email drafts: {services.email_drafts}")
    print(f"  analytics:    {services.analytics_events} (independent branch preserved)")
    print(f"  compensated:  {len(report.compensated)} effects")
    print(f"  preserved:    {len(report.preserved)} effect")
    assert analytics.id in report.preserved

    print("\nLedger")
    for node in tx.nodes():
        print(f"  {node.kind.value:11} {node.name:22} {node.status.value}")

    ledger.close()


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--ledger", default=":memory:")
    args = parser.parse_args()
    asyncio.run(run(args.ledger))


if __name__ == "__main__":
    main()
