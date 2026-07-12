from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

from reversa import (
    EffectExecutionError,
    FaultInjectingAdapter,
    FaultPoint,
    FunctionAdapter,
    NodeStatus,
    Reversa,
    SQLiteLedger,
)


class RuntimeTests(unittest.IsolatedAsyncioTestCase):
    async def test_selective_recovery_preserves_independent_branch(self) -> None:
        state: list[str] = []

        def apply(payload: dict[str, str]) -> dict[str, str]:
            state.append(payload["value"])
            return {"value": payload["value"]}

        def compensate(_payload: object, result: dict[str, str]) -> None:
            state.remove(result["value"])

        runtime = Reversa(SQLiteLedger(":memory:"))
        runtime.register(FunctionAdapter("append", apply, compensate=compensate))
        tx = runtime.transaction("selective", transaction_id="tx-selective")

        safe_input = tx.observe("safe_input", {"source": "trusted"})
        suspect_input = tx.observe("suspect_input", {"source": "untrusted"})
        safe = await tx.run("append", {"value": "safe"}, depends_on=[safe_input])
        first = await tx.run("append", {"value": "first"}, depends_on=[suspect_input])
        second = await tx.run("append", {"value": "second"}, depends_on=[first])

        report = await tx.recover_from(suspect_input, reason="source was revoked")

        self.assertTrue(report.ok)
        self.assertEqual(state, ["safe"])
        self.assertEqual(set(report.compensated), {first.id, second.id})
        self.assertEqual(report.preserved, [safe.id])
        self.assertEqual(runtime.ledger.get_node(first.id).status, NodeStatus.COMPENSATED)

    async def test_idempotency_key_deduplicates_committed_effect(self) -> None:
        calls = 0

        def apply(_payload: object) -> dict[str, int]:
            nonlocal calls
            calls += 1
            return {"calls": calls}

        runtime = Reversa(SQLiteLedger(":memory:"))
        runtime.register(FunctionAdapter("count", apply, compensate=lambda _p, _r: None))
        tx = runtime.transaction("idempotency")

        first = await tx.run("count", {}, idempotency_key="stable-key")
        second = await tx.run("count", {}, idempotency_key="stable-key")

        self.assertEqual(first, second)
        self.assertEqual(calls, 1)

    async def test_failed_verification_can_be_compensated(self) -> None:
        state: list[str] = []

        def apply(_payload: object) -> dict[str, str]:
            state.append("changed")
            return {"value": "changed"}

        def undo(_payload: object, result: dict[str, str]) -> None:
            state.remove(result["value"])

        runtime = Reversa(SQLiteLedger(":memory:"))
        runtime.register(
            FunctionAdapter("unverified", apply, verify=lambda _p, _r: False, compensate=undo)
        )
        tx = runtime.transaction("verification")

        with self.assertRaises(EffectExecutionError) as caught:
            await tx.run("unverified", {})

        failed_ref = runtime.ledger.get_node(caught.exception.node_id).ref
        report = await tx.recover_from(failed_ref, reason="postcondition failed")
        self.assertTrue(report.ok)
        self.assertEqual(state, [])
        self.assertIn(failed_ref.id, report.compensated)

    async def test_fault_after_effect_retains_recovery_result(self) -> None:
        state: list[str] = []

        def apply(payload: dict[str, str]) -> dict[str, str]:
            state.append(payload["value"])
            return {"value": payload["value"]}

        def undo(_payload: object, result: dict[str, str]) -> None:
            state.remove(result["value"])

        base = FunctionAdapter("append", apply, compensate=undo)
        injected = FaultInjectingAdapter(base, FaultPoint.AFTER_EXECUTE)
        runtime = Reversa(SQLiteLedger(":memory:"))
        runtime.register(injected)
        tx = runtime.transaction("after-effect")

        with self.assertRaises(EffectExecutionError) as caught:
            await tx.run("append", {"value": "written"})

        failed_ref = runtime.ledger.get_node(caught.exception.node_id).ref
        report = await tx.recover_from(failed_ref, reason="lost response")
        self.assertTrue(report.ok)
        self.assertEqual(state, [])

    async def test_compensation_failure_is_reported(self) -> None:
        def fail_compensation(_payload: object, _result: object) -> None:
            raise RuntimeError("service unavailable")

        runtime = Reversa(SQLiteLedger(":memory:"))
        runtime.register(
            FunctionAdapter("fragile", lambda _p: {"done": True}, compensate=fail_compensation)
        )
        tx = runtime.transaction("failed-compensation")
        root = tx.observe("input", {})
        effect = await tx.run("fragile", {}, depends_on=[root])

        report = await tx.recover_from(root, reason="test")

        self.assertFalse(report.ok)
        self.assertIn(effect.id, report.failed)
        self.assertEqual(runtime.ledger.get_node(effect.id).status, NodeStatus.COMPENSATION_FAILED)

    async def test_recovery_root_must_belong_to_transaction(self) -> None:
        runtime = Reversa(SQLiteLedger(":memory:"))
        first = runtime.transaction("first")
        second = runtime.transaction("second")
        root = first.observe("input", {})

        with self.assertRaises(ValueError):
            await second.recover_from(root, reason="wrong transaction")

        with self.assertRaises(ValueError):
            second.observe("derived", {}, depends_on=[root])

    async def test_file_ledger_can_be_reopened(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "ledger.db"
            ledger = SQLiteLedger(path)
            runtime = Reversa(ledger)
            tx = runtime.transaction("persistent", transaction_id="tx-persistent")
            root = tx.observe("input", {"value": 7})
            ledger.close()

            reopened = SQLiteLedger(path)
            node = reopened.get_node(root.id)
            self.assertEqual(node.payload, {"value": 7})
            self.assertEqual(reopened.list_transactions(), ["tx-persistent"])
            reopened.close()


if __name__ == "__main__":
    unittest.main()
