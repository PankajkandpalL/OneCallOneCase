from contextlib import closing, contextmanager
from pathlib import Path
import sqlite3
from uuid import UUID

from .domain import Draft, ISSUES


class Store:
    def __init__(self, path: Path):
        self.path = path

    @contextmanager
    def connection(self):
        with closing(sqlite3.connect(self.path, autocommit=False)) as db, db:
            db.row_factory = sqlite3.Row
            yield db

    def initialize(self):
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with self.connection() as db:
            db.executescript("""
                CREATE TABLE IF NOT EXISTS cases (
                    id TEXT PRIMARY KEY,
                    gate INTEGER NOT NULL CHECK (gate IN (2, 3)),
                    created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
                );
                CREATE TABLE IF NOT EXISTS orders (
                    id INTEGER PRIMARY KEY,
                    case_id TEXT NOT NULL REFERENCES cases(id),
                    issue TEXT NOT NULL CHECK (issue IN ('garbage', 'drain', 'streetlight')),
                    status TEXT NOT NULL DEFAULT 'Reported'
                        CHECK (status IN ('Reported', 'In progress', 'Resolved')),
                    updated_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
                    UNIQUE (case_id, issue)
                );
            """)

    def save(self, case_id: UUID, draft: Draft):
        key = str(case_id)
        wanted = list(dict.fromkeys(draft.issues))
        with self.connection() as db:
            inserted = db.execute(
                "INSERT INTO cases (id, gate) VALUES (?, ?) ON CONFLICT(id) DO NOTHING",
                (key, draft.gate),
            )
            if inserted.rowcount:
                db.executemany(
                    "INSERT INTO orders (case_id, issue) VALUES (?, ?)",
                    [(key, issue) for issue in wanted],
                )
            case = self._case(db, key)
            if case["gate"] != draft.gate or {order["issue"] for order in case["orders"]} != set(wanted):
                raise ValueError("This report ID is already associated with a different draft.")
            return case

    def case(self, case_id: UUID):
        with self.connection() as db:
            return self._case(db, str(case_id))

    def _case(self, db, key):
        report = db.execute("SELECT * FROM cases WHERE id = ?", (key,)).fetchone()
        if report is None:
            return None
        orders = db.execute("SELECT * FROM orders WHERE case_id = ? ORDER BY id", (key,))
        return {**dict(report), "orders": [serialize_order(row) for row in orders]}

    def orders(self):
        with self.connection() as db:
            rows = db.execute("""
                SELECT orders.*, cases.gate FROM orders
                JOIN cases ON cases.id = orders.case_id
                ORDER BY orders.id DESC
            """)
            return [serialize_order(row) for row in rows]

    def update(self, order_id: int, status: str):
        with self.connection() as db:
            row = db.execute("""
                UPDATE orders SET status = ?, updated_at = CURRENT_TIMESTAMP
                WHERE id = ? RETURNING *
            """, (status, order_id)).fetchone()
            return serialize_order(row) if row else None


def serialize_order(row):
    order = dict(row)
    order["label"], order["team"], _ = ISSUES[order["issue"]]
    return order
