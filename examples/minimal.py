"""Smallest useful Reversa integration."""

import asyncio

from reversa import FunctionAdapter, Reversa, SQLiteLedger


async def main() -> None:
    account = {"plan": "free"}

    def upgrade(payload: dict[str, str]) -> dict[str, str]:
        previous = account["plan"]
        account["plan"] = payload["plan"]
        return {"previous": previous}

    def restore(_payload: object, result: dict[str, str]) -> None:
        account["plan"] = result["previous"]

    runtime = Reversa(SQLiteLedger(":memory:"))
    runtime.register(FunctionAdapter("upgrade_plan", upgrade, compensate=restore))

    tx = runtime.transaction("account-upgrade")
    request = tx.observe("upgrade_request", {"plan": "pro"})
    await tx.run(
        "upgrade_plan",
        {"plan": "pro"},
        depends_on=[request],
        idempotency_key="account-42:upgrade:pro",
    )

    report = await tx.recover_from(request, reason="request was withdrawn")
    print(account)  # {'plan': 'free'}
    print(report.ok)  # True


if __name__ == "__main__":
    asyncio.run(main())
