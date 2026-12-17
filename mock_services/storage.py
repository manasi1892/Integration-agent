import json
import sqlite3
from datetime import UTC, datetime
from pathlib import Path
from typing import Any


class SQLiteStore:
    def __init__(self, path: str | Path) -> None:
        self.path = str(path)
        self.initialize()

    def connect(self) -> sqlite3.Connection:
        connection = sqlite3.connect(self.path)
        connection.row_factory = sqlite3.Row
        return connection

    def initialize(self) -> None:
        with self.connect() as connection:
            connection.executescript(
                """
                CREATE TABLE IF NOT EXISTS billing_orders (
                    order_id TEXT PRIMARY KEY,
                    event_id TEXT NOT NULL,
                    customer_id TEXT NOT NULL,
                    amount_cents INTEGER NOT NULL,
                    accepted_at TEXT NOT NULL
                );
                CREATE TABLE IF NOT EXISTS delivery_attempts (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    event_id TEXT NOT NULL,
                    order_id TEXT NOT NULL,
                    attempt INTEGER NOT NULL,
                    status_code INTEGER NOT NULL,
                    outcome TEXT NOT NULL,
                    payload_json TEXT NOT NULL,
                    created_at TEXT NOT NULL
                );
                """
            )

    def accept_order(self, payload: dict[str, Any]) -> tuple[bool, str]:
        accepted_at = datetime.now(UTC).isoformat()
        with self.connect() as connection:
            existing = connection.execute(
                "SELECT order_id FROM billing_orders WHERE order_id = ?",
                (payload["order_id"],),
            ).fetchone()
            if existing is not None:
                return False, "duplicate order; existing order retained"

            connection.execute(
                """INSERT INTO billing_orders
                   (order_id, event_id, customer_id, amount_cents, accepted_at)
                   VALUES (?, ?, ?, ?, ?)""",
                (
                    payload["order_id"],
                    payload["event_id"],
                    payload["customer_id"],
                    payload["amount_cents"],
                    accepted_at,
                ),
            )
        return True, "order accepted"

    def record_attempt(
        self,
        payload: dict[str, Any],
        attempt: int,
        status_code: int,
        outcome: str,
    ) -> dict[str, Any]:
        created_at = datetime.now(UTC).isoformat()
        with self.connect() as connection:
            cursor = connection.execute(
                """INSERT INTO delivery_attempts
                   (event_id, order_id, attempt, status_code, outcome, payload_json, created_at)
                   VALUES (?, ?, ?, ?, ?, ?, ?)""",
                (
                    payload["event_id"],
                    payload["order_id"],
                    attempt,
                    status_code,
                    outcome,
                    json.dumps(payload, sort_keys=True),
                    created_at,
                ),
            )
            row_id = cursor.lastrowid
        return {
            "id": row_id,
            "event_id": payload["event_id"],
            "order_id": payload["order_id"],
            "attempt": attempt,
            "status_code": status_code,
            "outcome": outcome,
            "payload": payload,
            "created_at": created_at,
        }

    def list_attempts(self, order_id: str | None = None) -> list[dict[str, Any]]:
        query = """SELECT id, event_id, order_id, attempt, status_code, outcome,
                          payload_json, created_at
                   FROM delivery_attempts"""
        parameters: tuple[str, ...] = ()
        if order_id is not None:
            query += " WHERE order_id = ?"
            parameters = (order_id,)
        query += " ORDER BY id"
        with self.connect() as connection:
            rows = connection.execute(query, parameters).fetchall()
        return [
            {
                "id": row["id"],
                "event_id": row["event_id"],
                "order_id": row["order_id"],
                "attempt": row["attempt"],
                "status_code": row["status_code"],
                "outcome": row["outcome"],
                "payload": json.loads(row["payload_json"]),
                "created_at": row["created_at"],
            }
            for row in rows
        ]

    def list_failed_attempts(self, limit: int = 20) -> list[dict[str, Any]]:
        with self.connect() as connection:
            rows = connection.execute(
                """SELECT event_id, order_id, attempt, status_code, outcome, created_at
                   FROM delivery_attempts
                   WHERE status_code >= 400
                   ORDER BY id DESC
                   LIMIT ?""",
                (limit,),
            ).fetchall()
        return [dict(row) for row in rows]

    def get_payload(self, event_id: str) -> dict[str, Any] | None:
        with self.connect() as connection:
            row = connection.execute(
                """SELECT payload_json FROM delivery_attempts
                   WHERE event_id = ? ORDER BY id DESC LIMIT 1""",
                (event_id,),
            ).fetchone()
        return json.loads(row["payload_json"]) if row is not None else None

    def list_orders(self) -> list[dict[str, Any]]:
        with self.connect() as connection:
            rows = connection.execute(
                """SELECT order_id, event_id, customer_id, amount_cents, accepted_at
                   FROM billing_orders ORDER BY accepted_at, order_id"""
            ).fetchall()
        return [dict(row) for row in rows]
