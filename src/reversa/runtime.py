"""Transaction runtime and selective recovery engine."""

from __future__ import annotations

from collections.abc import Iterable
from typing import Any
from uuid import uuid4

from .adapters import EffectAdapter
from .exceptions import EffectAppliedError, EffectExecutionError, ReversaError, VerificationError
from .models import EffectRef, Node, NodeKind, NodeStatus, RecoveryReport
from .store import SQLiteLedger


def _ids(refs: Iterable[EffectRef]) -> list[str]:
    return [ref.id for ref in refs]


class Reversa:
    """Owns the ledger and registered effect adapters."""

    def __init__(self, ledger: SQLiteLedger | None = None) -> None:
        self.ledger = ledger or SQLiteLedger()
        self._adapters: dict[str, EffectAdapter] = {}

    def register(self, adapter: EffectAdapter) -> Reversa:
        if adapter.name in self._adapters:
            raise ValueError(f"adapter {adapter.name!r} is already registered")
        self._adapters[adapter.name] = adapter
        return self

    def adapter(self, name: str) -> EffectAdapter:
        try:
            return self._adapters[name]
        except KeyError as exc:
            raise KeyError(f"adapter {name!r} is not registered") from exc

    def transaction(
        self,
        label: str,
        *,
        transaction_id: str | None = None,
        metadata: dict[str, Any] | None = None,
    ) -> Transaction:
        tx_id = transaction_id or f"{label}-{uuid4().hex[:12]}"
        self.ledger.append_event(tx_id, None, "transaction.opened", metadata or {"label": label})
        return Transaction(self, tx_id, label)


class Transaction:
    """Records explicit data dependencies between observations and effects."""

    def __init__(self, runtime: Reversa, transaction_id: str, label: str) -> None:
        self.runtime = runtime
        self.id = transaction_id
        self.label = label

    def observe(
        self,
        name: str,
        value: Any,
        *,
        depends_on: Iterable[EffectRef] = (),
    ) -> EffectRef:
        parent_ids = self._dependency_ids(depends_on)
        node = Node(
            id=uuid4().hex,
            transaction_id=self.id,
            kind=NodeKind.OBSERVATION,
            name=name,
            status=NodeStatus.RECORDED,
            payload=value,
        )
        self.runtime.ledger.create_node(node, parent_ids)
        return node.ref

    async def run(
        self,
        adapter: str | EffectAdapter,
        payload: Any,
        *,
        depends_on: Iterable[EffectRef] = (),
        idempotency_key: str | None = None,
    ) -> EffectRef:
        selected = self.runtime.adapter(adapter) if isinstance(adapter, str) else adapter
        parent_ids = self._dependency_ids(depends_on)
        if selected.name not in self.runtime._adapters:
            self.runtime.register(selected)

        if idempotency_key:
            existing = self.runtime.ledger.get_by_idempotency_key(self.id, idempotency_key)
            if existing is not None:
                if existing.status is NodeStatus.COMMITTED:
                    self.runtime.ledger.append_event(
                        self.id,
                        existing.id,
                        "effect.deduplicated",
                        {"idempotency_key": idempotency_key},
                    )
                    return existing.ref
                raise ReversaError(
                    f"idempotency key {idempotency_key!r} belongs to a "
                    f"{existing.status.value} effect"
                )

        node = Node(
            id=uuid4().hex,
            transaction_id=self.id,
            kind=NodeKind.EFFECT,
            name=selected.name,
            status=NodeStatus.PENDING,
            payload=payload,
            idempotency_key=idempotency_key,
            adapter_name=selected.name,
        )
        self.runtime.ledger.create_node(node, parent_ids)

        result: Any = None
        try:
            result = await selected.execute(payload)
            if not await selected.verify(payload, result):
                raise VerificationError(f"postcondition failed for {selected.name!r}")
        except Exception as exc:
            if isinstance(exc, EffectAppliedError):
                result = exc.result
            self.runtime.ledger.update_node(
                node.id,
                status=NodeStatus.FAILED,
                result=result,
                set_result=True,
                error=f"{type(exc).__name__}: {exc}",
            )
            self.runtime.ledger.append_event(
                self.id,
                node.id,
                "effect.failed",
                {"error": f"{type(exc).__name__}: {exc}"},
            )
            raise EffectExecutionError(node.id, selected.name, exc) from exc

        self.runtime.ledger.update_node(
            node.id, status=NodeStatus.COMMITTED, result=result, set_result=True
        )
        self.runtime.ledger.append_event(self.id, node.id, "effect.committed", {})
        return node.ref

    def result(self, ref: EffectRef) -> Any:
        return self.runtime.ledger.get_node(ref.id).result

    async def recover_from(
        self,
        root: EffectRef,
        *,
        reason: str,
    ) -> RecoveryReport:
        """Compensate the root's committed causal descendants, deepest first."""
        root_node = self.runtime.ledger.get_node(root.id)
        if root_node.transaction_id != self.id:
            raise ValueError("the recovery root belongs to a different transaction")

        depths = self.runtime.ledger.descendants_with_depth(root.id)
        nodes = [self.runtime.ledger.get_node(node_id) for node_id in depths]
        nodes.sort(key=lambda node: (depths[node.id], node.created_at), reverse=True)
        report = RecoveryReport(
            transaction_id=self.id,
            root_id=root.id,
            reason=reason,
            affected=[node.id for node in nodes],
        )

        self.runtime.ledger.append_event(
            self.id,
            root.id,
            "recovery.started",
            {"reason": reason, "affected": report.affected},
        )

        for node in nodes:
            if node.kind is NodeKind.OBSERVATION:
                self.runtime.ledger.update_node(
                    node.id, status=NodeStatus.INVALIDATED, error=reason
                )
                continue
            if node.status not in {NodeStatus.COMMITTED, NodeStatus.FAILED}:
                continue

            try:
                adapter = self.runtime.adapter(node.adapter_name or node.name)
                await adapter.compensate(node.payload, node.result)
            except Exception as exc:
                message = f"{type(exc).__name__}: {exc}"
                report.failed[node.id] = message
                self.runtime.ledger.update_node(
                    node.id, status=NodeStatus.COMPENSATION_FAILED, error=message
                )
                self.runtime.ledger.append_event(
                    self.id, node.id, "effect.compensation_failed", {"error": message}
                )
            else:
                report.compensated.append(node.id)
                self.runtime.ledger.update_node(node.id, status=NodeStatus.COMPENSATED)
                self.runtime.ledger.append_event(
                    self.id, node.id, "effect.compensated", {"recovery_root": root.id}
                )

        affected = set(report.affected)
        report.preserved = [
            node.id
            for node in self.runtime.ledger.list_nodes(self.id)
            if node.id not in affected and node.status is NodeStatus.COMMITTED
        ]
        self.runtime.ledger.append_event(
            self.id,
            root.id,
            "recovery.completed" if report.ok else "recovery.incomplete",
            {
                "compensated": report.compensated,
                "preserved": report.preserved,
                "failed": report.failed,
            },
        )
        return report

    def nodes(self) -> list[Node]:
        return self.runtime.ledger.list_nodes(self.id)

    def _dependency_ids(self, refs: Iterable[EffectRef]) -> list[str]:
        parent_ids = _ids(refs)
        for parent_id in parent_ids:
            parent = self.runtime.ledger.get_node(parent_id)
            if parent.transaction_id != self.id:
                raise ValueError("dependencies cannot cross transaction boundaries")
        return parent_ids
