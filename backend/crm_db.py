from __future__ import annotations

import os
import sqlite3
from dataclasses import dataclass
from datetime import datetime
from typing import Any, Optional

from backend.crm_models import (
    ClientCreate,
    ClientOut,
    ClientStatus,
    ClientUpdate,
    DealCreate,
    DealOut,
    DealStatus,
    DealUpdate,
    TaskCreate,
    TaskOut,
    TaskStatus,
    TaskUpdate,
)


def _utc_now_iso() -> str:
    return datetime.utcnow().replace(microsecond=0).isoformat() + "Z"


def _to_iso_or_none(dt: Optional[datetime]) -> Optional[str]:
    if dt is None:
        return None
    return dt.replace(microsecond=0).isoformat() + "Z"


def _parse_iso_or_none(value: Any) -> Optional[datetime]:
    if value is None:
        return None
    if isinstance(value, datetime):
        return value
    s = str(value).strip()
    if not s:
        return None
    s = s.removesuffix("Z")
    return datetime.fromisoformat(s)


@dataclass(frozen=True)
class MiniCRMSettings:
    db_path: str = os.getenv("CRM_DB_PATH", "minicrm.sqlite3")


class MiniCRMDatabase:
    """
    SQLite3 репозиторий (CRUD + поиск) для miniCRM.

    - При создании автоматически создает таблицы (если их нет)
    - Все методы используют НОВОЕ соединение (без shared state), чтобы было безопаснее для API
    """

    def __init__(self, db_path: str) -> None:
        self._db_path = db_path
        self._init_db()

    def _connect(self) -> sqlite3.Connection:
        con = sqlite3.connect(self._db_path)
        con.row_factory = sqlite3.Row
        con.execute("PRAGMA foreign_keys = ON")
        return con

    def _init_db(self) -> None:
        with self._connect() as con:
            con.executescript(
                """
                CREATE TABLE IF NOT EXISTS clients (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    name TEXT NOT NULL,
                    email TEXT,
                    phone TEXT,
                    note TEXT,
                    status TEXT NOT NULL DEFAULT 'active',
                    created_at TEXT NOT NULL,
                    updated_at TEXT NOT NULL
                );
                CREATE INDEX IF NOT EXISTS idx_clients_status ON clients(status);
                CREATE INDEX IF NOT EXISTS idx_clients_name ON clients(name);
                CREATE INDEX IF NOT EXISTS idx_clients_email ON clients(email);
                CREATE INDEX IF NOT EXISTS idx_clients_phone ON clients(phone);

                CREATE TABLE IF NOT EXISTS deals (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    title TEXT NOT NULL,
                    description TEXT,
                    amount REAL,
                    currency TEXT NOT NULL DEFAULT 'RUB',
                    status TEXT NOT NULL DEFAULT 'new',
                    client_id INTEGER NULL,
                    created_at TEXT NOT NULL,
                    updated_at TEXT NOT NULL,
                    FOREIGN KEY(client_id) REFERENCES clients(id) ON DELETE SET NULL
                );
                CREATE INDEX IF NOT EXISTS idx_deals_status ON deals(status);
                CREATE INDEX IF NOT EXISTS idx_deals_title ON deals(title);
                CREATE INDEX IF NOT EXISTS idx_deals_client_id ON deals(client_id);

                CREATE TABLE IF NOT EXISTS tasks (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    title TEXT NOT NULL,
                    description TEXT,
                    status TEXT NOT NULL DEFAULT 'open',
                    due_at TEXT NULL,
                    client_id INTEGER NULL,
                    deal_id INTEGER NULL,
                    created_at TEXT NOT NULL,
                    updated_at TEXT NOT NULL,
                    FOREIGN KEY(client_id) REFERENCES clients(id) ON DELETE SET NULL,
                    FOREIGN KEY(deal_id) REFERENCES deals(id) ON DELETE SET NULL
                );
                CREATE INDEX IF NOT EXISTS idx_tasks_status ON tasks(status);
                CREATE INDEX IF NOT EXISTS idx_tasks_due_at ON tasks(due_at);
                CREATE INDEX IF NOT EXISTS idx_tasks_client_id ON tasks(client_id);
                CREATE INDEX IF NOT EXISTS idx_tasks_deal_id ON tasks(deal_id);
                """
            )

    # -----------------------
    # helpers
    # -----------------------
    @staticmethod
    def _row_to_dict(row: sqlite3.Row) -> dict[str, Any]:
        return {k: row[k] for k in row.keys()}

    def _get_one(self, con: sqlite3.Connection, sql: str, params: tuple[Any, ...]) -> Optional[sqlite3.Row]:
        cur = con.execute(sql, params)
        return cur.fetchone()

    # -----------------------
    # Clients CRUD
    # -----------------------
    def create_client(self, data: ClientCreate) -> ClientOut:
        now = _utc_now_iso()
        with self._connect() as con:
            cur = con.execute(
                """
                INSERT INTO clients(name, email, phone, note, status, created_at, updated_at)
                VALUES(?, ?, ?, ?, ?, ?, ?)
                """,
                (data.name, data.email, data.phone, data.note, data.status.value, now, now),
            )
            client_id = int(cur.lastrowid)
            row = self._get_one(con, "SELECT * FROM clients WHERE id = ?", (client_id,))
            assert row is not None
            return ClientOut(**self._row_to_dict(row))

    def get_client(self, client_id: int) -> Optional[ClientOut]:
        with self._connect() as con:
            row = self._get_one(con, "SELECT * FROM clients WHERE id = ?", (client_id,))
            return ClientOut(**self._row_to_dict(row)) if row else None

    def list_clients(self, *, status: Optional[ClientStatus] = None, limit: int = 50, offset: int = 0) -> list[ClientOut]:
        q = "SELECT * FROM clients"
        params: list[Any] = []
        if status:
            q += " WHERE status = ?"
            params.append(status.value)
        q += " ORDER BY id DESC LIMIT ? OFFSET ?"
        params.extend([limit, offset])
        with self._connect() as con:
            rows = con.execute(q, tuple(params)).fetchall()
            return [ClientOut(**self._row_to_dict(r)) for r in rows]

    def update_client(self, client_id: int, data: ClientUpdate) -> Optional[ClientOut]:
        now = _utc_now_iso()
        fields: list[str] = []
        params: list[Any] = []
        for col, val in (
            ("name", data.name),
            ("email", data.email),
            ("phone", data.phone),
            ("note", data.note),
            ("status", data.status.value if data.status else None),
        ):
            if val is not None:
                fields.append(f"{col} = ?")
                params.append(val)
        if not fields:
            return self.get_client(client_id)
        fields.append("updated_at = ?")
        params.append(now)
        params.append(client_id)
        with self._connect() as con:
            cur = con.execute(f"UPDATE clients SET {', '.join(fields)} WHERE id = ?", tuple(params))
            if cur.rowcount == 0:
                return None
            row = self._get_one(con, "SELECT * FROM clients WHERE id = ?", (client_id,))
            assert row is not None
            return ClientOut(**self._row_to_dict(row))

    def archive_client(self, client_id: int) -> Optional[ClientOut]:
        return self.update_client(client_id, ClientUpdate(status=ClientStatus.archived))

    def delete_client(self, client_id: int) -> bool:
        with self._connect() as con:
            cur = con.execute("DELETE FROM clients WHERE id = ?", (client_id,))
            return cur.rowcount > 0

    def search_clients(self, q: str, *, limit: int = 50, offset: int = 0) -> list[ClientOut]:
        needle = f"%{q.strip()}%"
        with self._connect() as con:
            rows = con.execute(
                """
                SELECT * FROM clients
                WHERE
                    LOWER(name) LIKE LOWER(?)
                    OR LOWER(COALESCE(email, '')) LIKE LOWER(?)
                    OR LOWER(COALESCE(phone, '')) LIKE LOWER(?)
                    OR LOWER(COALESCE(note, '')) LIKE LOWER(?)
                ORDER BY id DESC
                LIMIT ? OFFSET ?
                """,
                (needle, needle, needle, needle, limit, offset),
            ).fetchall()
            return [ClientOut(**self._row_to_dict(r)) for r in rows]

    # -----------------------
    # Deals CRUD
    # -----------------------
    def create_deal(self, data: DealCreate) -> DealOut:
        now = _utc_now_iso()
        with self._connect() as con:
            cur = con.execute(
                """
                INSERT INTO deals(title, description, amount, currency, status, client_id, created_at, updated_at)
                VALUES(?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    data.title,
                    data.description,
                    data.amount,
                    data.currency,
                    data.status.value,
                    data.client_id,
                    now,
                    now,
                ),
            )
            deal_id = int(cur.lastrowid)
            row = self._get_one(con, "SELECT * FROM deals WHERE id = ?", (deal_id,))
            assert row is not None
            return DealOut(**self._row_to_dict(row))

    def get_deal(self, deal_id: int) -> Optional[DealOut]:
        with self._connect() as con:
            row = self._get_one(con, "SELECT * FROM deals WHERE id = ?", (deal_id,))
            return DealOut(**self._row_to_dict(row)) if row else None

    def list_deals(
        self,
        *,
        status: Optional[DealStatus] = None,
        client_id: Optional[int] = None,
        limit: int = 50,
        offset: int = 0,
    ) -> list[DealOut]:
        q = "SELECT * FROM deals"
        params: list[Any] = []
        where: list[str] = []
        if status:
            where.append("status = ?")
            params.append(status.value)
        if client_id is not None:
            where.append("client_id = ?")
            params.append(client_id)
        if where:
            q += " WHERE " + " AND ".join(where)
        q += " ORDER BY id DESC LIMIT ? OFFSET ?"
        params.extend([limit, offset])
        with self._connect() as con:
            rows = con.execute(q, tuple(params)).fetchall()
            return [DealOut(**self._row_to_dict(r)) for r in rows]

    def update_deal(self, deal_id: int, data: DealUpdate) -> Optional[DealOut]:
        now = _utc_now_iso()
        fields: list[str] = []
        params: list[Any] = []
        for col, val in (
            ("title", data.title),
            ("description", data.description),
            ("amount", data.amount),
            ("currency", data.currency),
            ("status", data.status.value if data.status else None),
            ("client_id", data.client_id),
        ):
            if val is not None:
                fields.append(f"{col} = ?")
                params.append(val)
        if not fields:
            return self.get_deal(deal_id)
        fields.append("updated_at = ?")
        params.append(now)
        params.append(deal_id)
        with self._connect() as con:
            cur = con.execute(f"UPDATE deals SET {', '.join(fields)} WHERE id = ?", tuple(params))
            if cur.rowcount == 0:
                return None
            row = self._get_one(con, "SELECT * FROM deals WHERE id = ?", (deal_id,))
            assert row is not None
            return DealOut(**self._row_to_dict(row))

    def delete_deal(self, deal_id: int) -> bool:
        with self._connect() as con:
            cur = con.execute("DELETE FROM deals WHERE id = ?", (deal_id,))
            return cur.rowcount > 0

    def search_deals(self, q: str, *, limit: int = 50, offset: int = 0) -> list[DealOut]:
        needle = f"%{q.strip()}%"
        with self._connect() as con:
            rows = con.execute(
                """
                SELECT * FROM deals
                WHERE
                    LOWER(title) LIKE LOWER(?)
                    OR LOWER(COALESCE(description, '')) LIKE LOWER(?)
                ORDER BY id DESC
                LIMIT ? OFFSET ?
                """,
                (needle, needle, limit, offset),
            ).fetchall()
            return [DealOut(**self._row_to_dict(r)) for r in rows]

    # -----------------------
    # Tasks CRUD
    # -----------------------
    def create_task(self, data: TaskCreate) -> TaskOut:
        if data.client_id is None and data.deal_id is None:
            raise ValueError("Задача должна быть привязана к client_id или deal_id (можно к обоим).")
        now = _utc_now_iso()
        due = _to_iso_or_none(data.due_at)
        with self._connect() as con:
            cur = con.execute(
                """
                INSERT INTO tasks(title, description, status, due_at, client_id, deal_id, created_at, updated_at)
                VALUES(?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    data.title,
                    data.description,
                    data.status.value,
                    due,
                    data.client_id,
                    data.deal_id,
                    now,
                    now,
                ),
            )
            task_id = int(cur.lastrowid)
            row = self._get_one(con, "SELECT * FROM tasks WHERE id = ?", (task_id,))
            assert row is not None
            return TaskOut(**self._row_to_dict(row))

    def get_task(self, task_id: int) -> Optional[TaskOut]:
        with self._connect() as con:
            row = self._get_one(con, "SELECT * FROM tasks WHERE id = ?", (task_id,))
            return TaskOut(**self._row_to_dict(row)) if row else None

    def list_tasks(
        self,
        *,
        status: Optional[TaskStatus] = None,
        client_id: Optional[int] = None,
        deal_id: Optional[int] = None,
        limit: int = 50,
        offset: int = 0,
    ) -> list[TaskOut]:
        q = "SELECT * FROM tasks"
        params: list[Any] = []
        where: list[str] = []
        if status:
            where.append("status = ?")
            params.append(status.value)
        if client_id is not None:
            where.append("client_id = ?")
            params.append(client_id)
        if deal_id is not None:
            where.append("deal_id = ?")
            params.append(deal_id)
        if where:
            q += " WHERE " + " AND ".join(where)
        q += " ORDER BY id DESC LIMIT ? OFFSET ?"
        params.extend([limit, offset])
        with self._connect() as con:
            rows = con.execute(q, tuple(params)).fetchall()
            return [TaskOut(**self._row_to_dict(r)) for r in rows]

    def update_task(self, task_id: int, data: TaskUpdate) -> Optional[TaskOut]:
        now = _utc_now_iso()
        fields: list[str] = []
        params: list[Any] = []

        due_at = _to_iso_or_none(data.due_at) if data.due_at is not None else None

        for col, val in (
            ("title", data.title),
            ("description", data.description),
            ("status", data.status.value if data.status else None),
            ("due_at", due_at),
            ("client_id", data.client_id),
            ("deal_id", data.deal_id),
        ):
            if val is not None:
                fields.append(f"{col} = ?")
                params.append(val)

        if not fields:
            return self.get_task(task_id)

        # если меняли привязки — проверим инвариант
        if data.client_id is not None or data.deal_id is not None:
            current = self.get_task(task_id)
            if current is None:
                return None
            new_client_id = data.client_id if data.client_id is not None else current.client_id
            new_deal_id = data.deal_id if data.deal_id is not None else current.deal_id
            if new_client_id is None and new_deal_id is None:
                raise ValueError("Задача должна быть привязана к client_id или deal_id (можно к обоим).")

        fields.append("updated_at = ?")
        params.append(now)
        params.append(task_id)

        with self._connect() as con:
            cur = con.execute(f"UPDATE tasks SET {', '.join(fields)} WHERE id = ?", tuple(params))
            if cur.rowcount == 0:
                return None
            row = self._get_one(con, "SELECT * FROM tasks WHERE id = ?", (task_id,))
            assert row is not None
            return TaskOut(**self._row_to_dict(row))

    def mark_task_done(self, task_id: int, done: bool) -> Optional[TaskOut]:
        return self.update_task(task_id, TaskUpdate(status=TaskStatus.done if done else TaskStatus.open))

    def delete_task(self, task_id: int) -> bool:
        with self._connect() as con:
            cur = con.execute("DELETE FROM tasks WHERE id = ?", (task_id,))
            return cur.rowcount > 0

