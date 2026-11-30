from contextlib import closing, contextmanager
import json
from pathlib import Path
import sqlite3
from uuid import UUID

from .catalog import CATEGORIES
from .domain import Details, Location


class Store:
    def __init__(self, path: Path):
        self.path = path

    @contextmanager
    def connection(self):
        with closing(sqlite3.connect(self.path, autocommit=True)) as db:
            db.execute("PRAGMA foreign_keys = ON")
            db.autocommit = False
            db.row_factory = sqlite3.Row
            with db:
                yield db

    def initialize(self):
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with self.connection() as db:
            old = db.execute("SELECT 1 FROM sqlite_master WHERE name = 'cases'").fetchone()
            if old and not any(row["name"] == "profile" for row in db.execute("PRAGMA table_info(cases)")):
                db.execute("ALTER TABLE orders RENAME TO legacy_orders")
                db.execute("ALTER TABLE cases RENAME TO legacy_cases")
                self._schema(db)
                db.execute("""
                    INSERT INTO cases (id, gate, created_at, profile)
                    SELECT id, gate, created_at, ? FROM legacy_cases
                """, (json.dumps({"location": {"landmark": "Shiv Public School"}}),))
                db.execute("""
                    INSERT INTO orders (id, case_id, issue, status, updated_at)
                    SELECT id, case_id, issue, status, updated_at FROM legacy_orders
                """)
                db.execute("DROP TABLE legacy_orders")
                db.execute("DROP TABLE legacy_cases")
            else:
                self._schema(db)

    def _schema(self, db):
        db.execute("""
            CREATE TABLE IF NOT EXISTS cases (
                id TEXT PRIMARY KEY,
                gate INTEGER CHECK (gate BETWEEN 1 AND 999),
                created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
                profile TEXT NOT NULL
            )
        """)
        db.execute("""
            CREATE TABLE IF NOT EXISTS orders (
                id INTEGER PRIMARY KEY,
                case_id TEXT NOT NULL REFERENCES cases(id),
                issue TEXT NOT NULL,
                status TEXT NOT NULL DEFAULT 'Reported'
                    CHECK (status IN ('Reported', 'In progress', 'Resolved')),
                updated_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
                details TEXT NOT NULL DEFAULT '{}',
                UNIQUE (case_id, issue)
            )
        """)
        db.execute("""
            CREATE TABLE IF NOT EXISTS evidence (
                id INTEGER PRIMARY KEY,
                case_id TEXT NOT NULL REFERENCES cases(id),
                name TEXT NOT NULL,
                media_type TEXT NOT NULL,
                payload BLOB NOT NULL
            )
        """)

    def save(self, request, evidence):
        key = str(request.id)
        profile = request.model_dump(include={"location", "complainant", "declaration"})
        wanted = {
            issue: {
                **request.details.get(issue, Details()).model_dump(),
                "title": request.details.get(issue, Details()).title or CATEGORIES[issue].name,
            }
            for issue in request.issues
        }
        with self.connection() as db:
            inserted = db.execute(
                "INSERT INTO cases (id, gate, profile) VALUES (?, ?, ?) ON CONFLICT(id) DO NOTHING",
                (key, request.gate, json.dumps(profile, ensure_ascii=False)),
            )
            if inserted.rowcount:
                db.executemany(
                    "INSERT INTO orders (case_id, issue, details) VALUES (?, ?, ?)",
                    [(key, issue, json.dumps(details, ensure_ascii=False)) for issue, details in wanted.items()],
                )
                db.executemany(
                    "INSERT INTO evidence (case_id, name, media_type, payload) VALUES (?, ?, ?, ?)",
                    [(key, name, media_type, data) for name, media_type, data in evidence],
                )
            case = self._case(db, key)
            if not inserted.rowcount:
                old = db.execute(
                    "SELECT name, media_type, payload FROM evidence WHERE case_id = ? ORDER BY id", (key,)
                ).fetchall()
                case["location"] = Location.model_validate(case.get("location", {})).model_dump()
                if (case["gate"] != request.gate
                    or any(case.get(field) != value for field, value in profile.items())
                    or {order["issue"]: order["details"] for order in case["orders"]} != wanted
                    or [tuple(row) for row in old] != evidence):
                    raise ValueError("This case ID is already associated with a different report.")
            return case

    def case(self, case_id: UUID):
        with self.connection() as db:
            return self._case(db, str(case_id))

    def _case(self, db, key):
        report = db.execute("SELECT * FROM cases WHERE id = ?", (key,)).fetchone()
        if report is None:
            return None
        payload = dict(report)
        payload.update(json.loads(payload.pop("profile")))
        orders = db.execute("SELECT * FROM orders WHERE case_id = ? ORDER BY id", (key,))
        evidence = db.execute(
            "SELECT id, name, media_type FROM evidence WHERE case_id = ? ORDER BY id", (key,)
        )
        return {
            **payload, "orders": [serialize_order(row) for row in orders],
            "evidence": [dict(row) for row in evidence],
        }

    def evidence(self, case_id: UUID, attachment_id: int):
        with self.connection() as db:
            row = db.execute(
                "SELECT name, media_type, payload FROM evidence WHERE case_id = ? AND id = ?",
                (str(case_id), attachment_id),
            ).fetchone()
            return dict(row) if row else None

    def orders(self):
        with self.connection() as db:
            rows = db.execute("""
                SELECT orders.*, cases.gate, cases.profile FROM orders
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
    if profile := order.pop("profile", None):
        order["location"] = json.loads(profile).get("location", {})
    category = CATEGORIES[order["issue"]]
    details = Details.model_validate_json(order["details"]).model_dump()
    details["title"] = details["title"] or category.name
    return {**order, "label": category.name, "team": category.team,
            "categoryId": category.id, "details": details}
