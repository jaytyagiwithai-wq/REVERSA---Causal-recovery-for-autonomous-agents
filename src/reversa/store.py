"""Durable SQLite ledger for actions and causal edges."""

from __future__ import annotations

import json
import sqlite3
import threading
from collections import deque
from collections.abc import Iterable
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from .models import Node, NodeKind, NodeStatus


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


def _encode(value: Any) -> str:
    return json.dumps(value, default=str, separators=(",", ":"), sort_keys=True)


def _decode(value: str | None) -> Any:
    return None if value is None else json.loads(value)


class SQLiteLedger:
    """Append-oriented storage used by the recovery engine.

    A file path provides crash-safe persistence. ``:memory:`` is useful for
    tests and short-lived jobs.
    """

    def __init__(self, path: str | Path = "reversa.db") -> None:
        self.path = str(path)
        self._lock = threading.RLock()
        self._connection = sqlite3.connect(self.path, check_same_thread=False)
        self._connection.row_factory = sqlite3.Row
        self._connection.execute("PRAGMA foreign_keys = ON")
        if self.path != ":memory:":
            self._connection.execute("PRAGMA journal_mode = WAL")
        self._create_schema()

    def _create_schema(self) -> None:
        with self._lock, self._connection:
            self._connection.executescript(
                """
                CREATE TABLE IF NOT EXISTS nodes (
                    id TEXT PRIMARY KEY,
                    transaction_id TEXT NOT NULL,
                    kind TEXT NOT NULL,
                    name TEXT NOT NULL,
                    status TEXT NOT NULL,
                    payload TEXT,
                    result TEXT,
                    error TEXT,
                    idempotency_key TEXT,
                    adapter_name TEXT,
                    created_at TEXT NOT NULL,
                    updated_at TEXT NOT NULL
                );

                CREATE INDEX IF NOT EXISTS nodes_transaction_idx
                    ON nodes(transaction_id, created_at);

                CREATE UNIQUE INDEX IF NOT EXISTS nodes_idempotency_idx
                    ON nodes(transaction_id, idempotency_key)
                    WHERE idempotency_key IS NOT NULL;

                CREATE TABLE IF NOT EXISTS edges (
                    parent_id TEXT NOT NULL REFERENCES nodes(id),
                    child_id TEXT NOT NULL REFERENCES nodes(id),
                    PRIMARY KEY(parent_id, child_id)
                );

                CREATE TABLE IF NOT EXISTS events (
                    sequence INTEGER PRIMARY KEY AUTOINCREMENT,
                    transaction_id TEXT NOT NULL,
                    node_id TEXT,
                    event_type TEXT NOT NULL,
                    data TEXT,
                    created_at TEXT NOT NULL
                );
                """
            )

    def close(self) -> None:
        with self._lock:
            self._connection.close()

    def __enter__(self) -> SQLiteLedger:
        return self

    def __exit__(self, *_: object) -> None:
        self.close()

    def create_node(self, node: Node, parents: Iterable[str] = ()) -> None:
        now = _now()
        node.created_at = node.created_at or now
        node.updated_at = node.updated_at or now
        with self._lock, self._connection:
            self._connection.execute(
                """
                INSERT INTO nodes (
                    id, transaction_id, kind, name, status, payload, result,
                    error, idempotency_key, adapter_name, created_at, updated_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    node.id,
                    node.transaction_id,
                    node.kind.value,
                    node.name,
                    node.status.value,
                    _encode(node.payload),
                    _encode(node.result),
                    node.error,
                    node.idempotency_key,
                    node.adapter_name,
                    node.created_at,
                    node.updated_at,
                ),
            )
            self._connection.executemany(
                "INSERT INTO edges(parent_id, child_id) VALUES (?, ?)",
                [(parent, node.id) for parent in parents],
            )
            self._append_event_unlocked(node.transaction_id, node.id, "node.created", {})

    def update_node(
        self,
        node_id: str,
        *,
        status: NodeStatus | None = None,
        result: Any = None,
        error: str | None = None,
        set_result: bool = False,
    ) -> None:
        assignments = ["updated_at = ?"]
        values: list[Any] = [_now()]
        if status is not None:
            assignments.append("status = ?")
            values.append(status.value)
        if set_result:
            assignments.append("result = ?")
            values.append(_encode(result))
        if error is not None:
            assignments.append("error = ?")
            values.append(error)
        values.append(node_id)
        with self._lock, self._connection:
            self._connection.execute(
                f"UPDATE nodes SET {', '.join(assignments)} WHERE id = ?", values
            )

    def append_event(
        self,
        transaction_id: str,
        node_id: str | None,
        event_type: str,
        data: Any = None,
    ) -> None:
        with self._lock, self._connection:
            self._append_event_unlocked(transaction_id, node_id, event_type, data)

    def _append_event_unlocked(
        self, transaction_id: str, node_id: str | None, event_type: str, data: Any
    ) -> None:
        self._connection.execute(
            """
            INSERT INTO events(transaction_id, node_id, event_type, data, created_at)
            VALUES (?, ?, ?, ?, ?)
            """,
            (transaction_id, node_id, event_type, _encode(data), _now()),
        )

    def get_node(self, node_id: str) -> Node:
        with self._lock:
            row = self._connection.execute(
                "SELECT * FROM nodes WHERE id = ?", (node_id,)
            ).fetchone()
        if row is None:
            raise KeyError(node_id)
        return self._node_from_row(row)

    def get_by_idempotency_key(self, transaction_id: str, key: str) -> Node | None:
        with self._lock:
            row = self._connection.execute(
                "SELECT * FROM nodes WHERE transaction_id = ? AND idempotency_key = ?",
                (transaction_id, key),
            ).fetchone()
        return None if row is None else self._node_from_row(row)

    def list_nodes(self, transaction_id: str) -> list[Node]:
        with self._lock:
            rows = self._connection.execute(
                "SELECT * FROM nodes WHERE transaction_id = ? ORDER BY created_at, rowid",
                (transaction_id,),
            ).fetchall()
        return [self._node_from_row(row) for row in rows]

    def list_transactions(self) -> list[str]:
        with self._lock:
            rows = self._connection.execute(
                "SELECT DISTINCT transaction_id FROM nodes ORDER BY created_at DESC"
            ).fetchall()
        return [str(row[0]) for row in rows]

    def parents(self, node_id: str) -> list[str]:
        with self._lock:
            rows = self._connection.execute(
                "SELECT parent_id FROM edges WHERE child_id = ?", (node_id,)
            ).fetchall()
        return [str(row[0]) for row in rows]

    def children(self, node_id: str) -> list[str]:
        with self._lock:
            rows = self._connection.execute(
                "SELECT child_id FROM edges WHERE parent_id = ?", (node_id,)
            ).fetchall()
        return [str(row[0]) for row in rows]

    def descendants_with_depth(self, root_id: str) -> dict[str, int]:
        """Return the root and every reachable child with maximum depth."""
        depths = {root_id: 0}
        queue: deque[tuple[str, int]] = deque([(root_id, 0)])
        while queue:
            current, depth = queue.popleft()
            for child in self.children(current):
                candidate = depth + 1
                if candidate > depths.get(child, -1):
                    depths[child] = candidate
                    queue.append((child, candidate))
        return depths

    def edges(self, transaction_id: str) -> list[tuple[str, str]]:
        with self._lock:
            rows = self._connection.execute(
                """
                SELECT e.parent_id, e.child_id
                FROM edges e
                JOIN nodes n ON n.id = e.child_id
                WHERE n.transaction_id = ?
                ORDER BY n.created_at
                """,
                (transaction_id,),
            ).fetchall()
        return [(str(row[0]), str(row[1])) for row in rows]

    @staticmethod
    def _node_from_row(row: sqlite3.Row) -> Node:
        return Node(
            id=row["id"],
            transaction_id=row["transaction_id"],
            kind=NodeKind(row["kind"]),
            name=row["name"],
            status=NodeStatus(row["status"]),
            payload=_decode(row["payload"]),
            result=_decode(row["result"]),
            error=row["error"],
            idempotency_key=row["idempotency_key"],
            adapter_name=row["adapter_name"],
            created_at=row["created_at"],
            updated_at=row["updated_at"],
        )
