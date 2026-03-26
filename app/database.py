from __future__ import annotations

import sqlite3
from datetime import datetime
from pathlib import Path
from typing import Any
from zoneinfo import ZoneInfo


class Database:
    def __init__(self, db_path: str, default_monthly_fee: int, timezone: str) -> None:
        self.db_path = db_path
        self.default_monthly_fee = default_monthly_fee
        self.timezone = timezone
        Path(self.db_path).parent.mkdir(parents=True, exist_ok=True)
        self._init_db()

    def _connect(self) -> sqlite3.Connection:
        connection = sqlite3.connect(self.db_path)
        connection.row_factory = sqlite3.Row
        connection.execute("PRAGMA foreign_keys = ON")
        return connection

    def _now(self) -> str:
        return datetime.now(ZoneInfo(self.timezone)).replace(microsecond=0).isoformat()

    def current_period(self) -> str:
        return datetime.now(ZoneInfo(self.timezone)).strftime("%Y-%m")

    def _column_exists(self, connection: sqlite3.Connection, table: str, column: str) -> bool:
        rows = connection.execute(f"PRAGMA table_info({table})").fetchall()
        return any(row["name"] == column for row in rows)

    def _ensure_column(self, connection: sqlite3.Connection, table: str, column: str, definition: str) -> None:
        if not self._column_exists(connection, table, column):
            connection.execute(f"ALTER TABLE {table} ADD COLUMN {column} {definition}")

    def _init_db(self) -> None:
        with self._connect() as connection:
            connection.executescript(
                """
                CREATE TABLE IF NOT EXISTS users (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    tg_id INTEGER NOT NULL UNIQUE,
                    full_name TEXT NOT NULL,
                    username TEXT,
                    role TEXT NOT NULL DEFAULT 'user',
                    monthly_fee_override INTEGER,
                    is_active INTEGER NOT NULL DEFAULT 1,
                    created_at TEXT NOT NULL
                );

                CREATE TABLE IF NOT EXISTS contributions (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    user_id INTEGER NOT NULL,
                    period TEXT NOT NULL,
                    amount INTEGER NOT NULL,
                    status TEXT NOT NULL DEFAULT 'pending',
                    paid_at TEXT,
                    paid_by INTEGER,
                    note TEXT,
                    UNIQUE(user_id, period),
                    FOREIGN KEY (user_id) REFERENCES users(id),
                    FOREIGN KEY (paid_by) REFERENCES users(id)
                );

                CREATE TABLE IF NOT EXISTS purchase_requests (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    user_id INTEGER NOT NULL,
                    title TEXT NOT NULL,
                    description TEXT,
                    estimated_amount INTEGER,
                    category TEXT,
                    priority TEXT NOT NULL DEFAULT 'medium',
                    needed_by TEXT,
                    status TEXT NOT NULL DEFAULT 'pending',
                    created_at TEXT NOT NULL,
                    reviewed_at TEXT,
                    reviewed_by INTEGER,
                    review_note TEXT,
                    FOREIGN KEY (user_id) REFERENCES users(id),
                    FOREIGN KEY (reviewed_by) REFERENCES users(id)
                );

                CREATE TABLE IF NOT EXISTS purchases (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    title TEXT NOT NULL,
                    amount INTEGER NOT NULL,
                    description TEXT,
                    category TEXT,
                    vendor TEXT,
                    purchased_at TEXT NOT NULL,
                    created_by INTEGER NOT NULL,
                    request_id INTEGER,
                    FOREIGN KEY (created_by) REFERENCES users(id),
                    FOREIGN KEY (request_id) REFERENCES purchase_requests(id)
                );

                CREATE TABLE IF NOT EXISTS manual_incomes (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    title TEXT NOT NULL,
                    amount INTEGER NOT NULL,
                    description TEXT,
                    receipt_ref TEXT,
                    received_at TEXT NOT NULL,
                    created_by INTEGER NOT NULL,
                    FOREIGN KEY (created_by) REFERENCES users(id)
                );

                CREATE TABLE IF NOT EXISTS special_collections (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    title TEXT NOT NULL,
                    description TEXT,
                    per_user_amount INTEGER NOT NULL,
                    deadline TEXT,
                    status TEXT NOT NULL DEFAULT 'active',
                    created_at TEXT NOT NULL,
                    created_by INTEGER NOT NULL,
                    FOREIGN KEY (created_by) REFERENCES users(id)
                );

                CREATE TABLE IF NOT EXISTS special_collection_payments (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    collection_id INTEGER NOT NULL,
                    user_id INTEGER NOT NULL,
                    amount INTEGER NOT NULL,
                    status TEXT NOT NULL DEFAULT 'pending',
                    paid_at TEXT,
                    paid_by INTEGER,
                    note TEXT,
                    UNIQUE(collection_id, user_id),
                    FOREIGN KEY (collection_id) REFERENCES special_collections(id),
                    FOREIGN KEY (user_id) REFERENCES users(id),
                    FOREIGN KEY (paid_by) REFERENCES users(id)
                );

                CREATE TABLE IF NOT EXISTS settings (
                    key TEXT PRIMARY KEY,
                    value TEXT NOT NULL
                );

                CREATE TABLE IF NOT EXISTS audit_logs (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    action_type TEXT NOT NULL,
                    entity_type TEXT NOT NULL,
                    entity_id INTEGER,
                    actor_user_id INTEGER,
                    amount INTEGER,
                    details TEXT,
                    created_at TEXT NOT NULL,
                    FOREIGN KEY (actor_user_id) REFERENCES users(id)
                );
                """
            )
            self._ensure_column(connection, "users", "monthly_fee_override", "INTEGER")
            self._ensure_column(connection, "purchase_requests", "category", "TEXT")
            self._ensure_column(connection, "purchase_requests", "priority", "TEXT NOT NULL DEFAULT 'medium'")
            self._ensure_column(connection, "purchase_requests", "needed_by", "TEXT")
            self._ensure_column(connection, "purchases", "category", "TEXT")
            self._ensure_column(connection, "purchases", "vendor", "TEXT")
            self._ensure_column(connection, "purchases", "receipt_ref", "TEXT")
            self._ensure_column(connection, "manual_incomes", "receipt_ref", "TEXT")
            connection.execute(
                """
                UPDATE purchase_requests
                SET priority = 'medium'
                WHERE priority IS NULL OR priority = ''
                """
            )
            connection.execute(
                """
                INSERT OR IGNORE INTO settings (key, value)
                VALUES ('monthly_fee', ?)
                """,
                (str(self.default_monthly_fee),),
            )

    def get_setting(self, key: str, default: str | None = None) -> str | None:
        with self._connect() as connection:
            row = connection.execute(
                "SELECT value FROM settings WHERE key = ?",
                (key,),
            ).fetchone()
        return row["value"] if row else default

    def set_setting(self, key: str, value: str) -> None:
        with self._connect() as connection:
            connection.execute(
                """
                INSERT INTO settings (key, value)
                VALUES (?, ?)
                ON CONFLICT(key) DO UPDATE SET value = excluded.value
                """,
                (key, value),
            )

    def get_monthly_fee(self) -> int:
        return int(self.get_setting("monthly_fee", str(self.default_monthly_fee)) or self.default_monthly_fee)

    def get_low_balance_threshold(self) -> int:
        return int(self.get_setting("low_balance_threshold", "200000") or "200000")

    def set_low_balance_threshold(self, amount: int) -> None:
        self.set_setting("low_balance_threshold", str(amount))

    def get_large_purchase_threshold(self) -> int:
        return int(self.get_setting("large_purchase_threshold", "500000") or "500000")

    def set_large_purchase_threshold(self, amount: int) -> None:
        self.set_setting("large_purchase_threshold", str(amount))

    def _insert_audit_log(
        self,
        connection: sqlite3.Connection,
        action_type: str,
        entity_type: str,
        entity_id: int | None,
        actor_user_id: int | None,
        amount: int | None = None,
        details: str | None = None,
    ) -> None:
        connection.execute(
            """
            INSERT INTO audit_logs (action_type, entity_type, entity_id, actor_user_id, amount, details, created_at)
            VALUES (?, ?, ?, ?, ?, ?, ?)
            """,
            (action_type, entity_type, entity_id, actor_user_id, amount, details, self._now()),
        )

    def log_action(
        self,
        action_type: str,
        entity_type: str,
        actor_user_id: int | None,
        entity_id: int | None = None,
        amount: int | None = None,
        details: str | None = None,
    ) -> None:
        with self._connect() as connection:
            self._insert_audit_log(connection, action_type, entity_type, entity_id, actor_user_id, amount, details)

    def list_audit_logs(
        self,
        limit: int = 20,
        entity_type: str | None = None,
        entity_id: int | None = None,
    ) -> list[sqlite3.Row]:
        query = """
            SELECT
                audit_logs.*,
                users.full_name AS actor_name,
                users.username AS actor_username,
                users.tg_id AS actor_tg_id
            FROM audit_logs
            LEFT JOIN users ON users.id = audit_logs.actor_user_id
        """
        filters: list[str] = []
        params: list[Any] = []
        if entity_type:
            filters.append("audit_logs.entity_type = ?")
            params.append(entity_type)
        if entity_id is not None:
            filters.append("audit_logs.entity_id = ?")
            params.append(entity_id)
        if filters:
            query += " WHERE " + " AND ".join(filters)
        query += " ORDER BY audit_logs.created_at DESC LIMIT ?"
        params.append(limit)
        with self._connect() as connection:
            return connection.execute(query, tuple(params)).fetchall()

    def set_monthly_fee(self, amount: int, apply_current_period: bool = True) -> None:
        self.set_setting("monthly_fee", str(amount))
        if apply_current_period:
            period = self.current_period()
            self.ensure_monthly_contributions(period)
            with self._connect() as connection:
                connection.execute(
                    """
                    UPDATE contributions
                    SET amount = (
                        SELECT COALESCE(users.monthly_fee_override, ?)
                        FROM users
                        WHERE users.id = contributions.user_id
                    )
                    WHERE period = ? AND status = 'pending'
                    """,
                    (amount, period),
                )

    def upsert_user(
        self,
        tg_id: int,
        full_name: str,
        username: str | None,
        role_hint: str | None = None,
    ) -> sqlite3.Row:
        created_at = self._now()
        with self._connect() as connection:
            existing = connection.execute(
                "SELECT * FROM users WHERE tg_id = ?",
                (tg_id,),
            ).fetchone()

            if existing:
                role = role_hint or existing["role"]
                connection.execute(
                    """
                    UPDATE users
                    SET full_name = ?, username = ?, role = ?
                    WHERE tg_id = ?
                    """,
                    (full_name, username, role, tg_id),
                )
            else:
                connection.execute(
                    """
                    INSERT INTO users (tg_id, full_name, username, role, created_at)
                    VALUES (?, ?, ?, ?, ?)
                    """,
                    (tg_id, full_name, username, role_hint or "user", created_at),
                )
        return self.get_user_by_tg_id(tg_id)

    def get_user_by_tg_id(self, tg_id: int) -> sqlite3.Row | None:
        with self._connect() as connection:
            return connection.execute(
                "SELECT * FROM users WHERE tg_id = ?",
                (tg_id,),
            ).fetchone()

    def get_user_by_id(self, user_id: int) -> sqlite3.Row | None:
        with self._connect() as connection:
            return connection.execute(
                "SELECT * FROM users WHERE id = ?",
                (user_id,),
            ).fetchone()

    def list_active_users_with_status(self, period: str) -> list[sqlite3.Row]:
        self.ensure_monthly_contributions(period)
        with self._connect() as connection:
            return connection.execute(
                """
                SELECT
                    users.id,
                    users.tg_id,
                    users.full_name,
                    users.username,
                    users.role,
                    users.monthly_fee_override,
                    users.is_active,
                    contributions.amount,
                    contributions.status
                FROM users
                JOIN contributions ON contributions.user_id = users.id
                WHERE users.is_active = 1 AND contributions.period = ?
                ORDER BY users.full_name COLLATE NOCASE
                """,
                (period,),
            ).fetchall()

    def list_pending_users_with_status(self, period: str) -> list[sqlite3.Row]:
        self.ensure_monthly_contributions(period)
        with self._connect() as connection:
            return connection.execute(
                """
                SELECT
                    users.id,
                    users.tg_id,
                    users.full_name,
                    users.username,
                    users.role,
                    users.monthly_fee_override,
                    users.is_active,
                    contributions.amount,
                    contributions.status
                FROM users
                JOIN contributions ON contributions.user_id = users.id
                WHERE users.is_active = 1
                  AND contributions.period = ?
                  AND contributions.status = 'pending'
                ORDER BY users.full_name COLLATE NOCASE
                """,
                (period,),
            ).fetchall()

    def list_users_with_current_status(self, period: str | None = None, include_inactive: bool = True) -> list[sqlite3.Row]:
        period = period or self.current_period()
        self.ensure_monthly_contributions(period)

        query = """
            SELECT
                users.id,
                users.tg_id,
                users.full_name,
                users.username,
                users.role,
                users.monthly_fee_override,
                users.is_active,
                contributions.amount,
                contributions.status,
                contributions.period
            FROM users
            LEFT JOIN contributions
                ON contributions.user_id = users.id
               AND contributions.period = ?
        """
        params: list[Any] = [period]

        if not include_inactive:
            query += " WHERE users.is_active = 1"

        query += " ORDER BY users.is_active DESC, users.full_name COLLATE NOCASE"

        with self._connect() as connection:
            return connection.execute(query, tuple(params)).fetchall()

    def list_admin_tg_ids(self) -> list[int]:
        with self._connect() as connection:
            rows = connection.execute(
                "SELECT tg_id FROM users WHERE role = 'admin' AND is_active = 1",
            ).fetchall()
        return [row["tg_id"] for row in rows]

    def set_role_by_tg_id(self, tg_id: int, role: str) -> bool:
        with self._connect() as connection:
            cursor = connection.execute(
                "UPDATE users SET role = ? WHERE tg_id = ?",
                (role, tg_id),
            )
        return cursor.rowcount > 0

    def set_user_monthly_fee_by_tg_id(self, tg_id: int, amount: int | None) -> sqlite3.Row | None:
        user = self.get_user_by_tg_id(tg_id)
        if not user:
            return None

        with self._connect() as connection:
            connection.execute(
                "UPDATE users SET monthly_fee_override = ? WHERE tg_id = ?",
                (amount, tg_id),
            )

            period = self.current_period()
            connection.execute(
                """
                UPDATE contributions
                SET amount = COALESCE(?, ?)
                WHERE user_id = ? AND period = ? AND status = 'pending'
                """,
                (amount, self.get_monthly_fee(), user["id"], period),
            )

        return self.get_user_by_tg_id(tg_id)

    def set_user_active_by_tg_id(self, tg_id: int, is_active: bool) -> sqlite3.Row | None:
        user = self.get_user_by_tg_id(tg_id)
        if not user:
            return None

        with self._connect() as connection:
            connection.execute(
                "UPDATE users SET is_active = ? WHERE tg_id = ?",
                (1 if is_active else 0, tg_id),
            )
            if not is_active:
                connection.execute(
                    """
                    DELETE FROM contributions
                    WHERE user_id = ? AND status = 'pending'
                    """,
                    (user["id"],),
                )
                connection.execute(
                    """
                    DELETE FROM special_collection_payments
                    WHERE user_id = ? AND status = 'pending'
                    """,
                    (user["id"],),
                )

        updated = self.get_user_by_tg_id(tg_id)
        if updated and updated["is_active"]:
            self.ensure_monthly_contributions(self.current_period())
            self.ensure_special_collection_targets()
        return self.get_user_by_tg_id(tg_id)

    def ensure_monthly_contributions(self, period: str | None = None) -> None:
        period = period or self.current_period()
        monthly_fee = self.get_monthly_fee()
        with self._connect() as connection:
            connection.execute(
                """
                INSERT INTO contributions (user_id, period, amount, status)
                SELECT users.id, ?, COALESCE(users.monthly_fee_override, ?), 'pending'
                FROM users
                WHERE users.is_active = 1
                  AND NOT EXISTS (
                      SELECT 1
                      FROM contributions
                      WHERE contributions.user_id = users.id
                        AND contributions.period = ?
                  )
                """,
                (period, monthly_fee, period),
            )

    def get_user_contribution(self, user_id: int, period: str | None = None) -> sqlite3.Row | None:
        period = period or self.current_period()
        self.ensure_monthly_contributions(period)
        with self._connect() as connection:
            return connection.execute(
                """
                SELECT contributions.*, users.full_name, users.username, users.tg_id, users.is_active
                FROM contributions
                JOIN users ON users.id = contributions.user_id
                WHERE contributions.user_id = ? AND contributions.period = ?
                """,
                (user_id, period),
            ).fetchone()

    def list_user_contributions(self, user_id: int, limit: int = 12) -> list[sqlite3.Row]:
        with self._connect() as connection:
            return connection.execute(
                """
                SELECT *
                FROM contributions
                WHERE user_id = ?
                ORDER BY period DESC
                LIMIT ?
                """,
                (user_id, limit),
            ).fetchall()

    def mark_contribution_paid(
        self,
        user_id: int,
        period: str,
        paid_by: int,
        note: str | None = None,
    ) -> sqlite3.Row:
        self.ensure_monthly_contributions(period)
        with self._connect() as connection:
            row = connection.execute(
                """
                SELECT * FROM contributions
                WHERE user_id = ? AND period = ?
                """,
                (user_id, period),
            ).fetchone()

            if not row:
                raise ValueError("To'lov yozuvi topilmadi.")

            if row["status"] != "paid":
                connection.execute(
                    """
                    UPDATE contributions
                    SET status = 'paid', paid_at = ?, paid_by = ?, note = ?
                    WHERE user_id = ? AND period = ?
                    """,
                    (self._now(), paid_by, note, user_id, period),
                )
                self._insert_audit_log(
                    connection,
                    "contribution_paid",
                    "contribution",
                    row["id"],
                    paid_by,
                    int(row["amount"]),
                    f"{period} uchun oylik yig'im",
                )

            return connection.execute(
                """
                SELECT contributions.*, users.full_name, users.username, users.tg_id
                FROM contributions
                JOIN users ON users.id = contributions.user_id
                WHERE contributions.user_id = ? AND contributions.period = ?
                """,
                (user_id, period),
            ).fetchone()

    def unmark_contribution_paid(self, user_id: int, period: str, changed_by: int | None = None) -> sqlite3.Row | None:
        self.ensure_monthly_contributions(period)
        with self._connect() as connection:
            current = connection.execute(
                """
                SELECT *
                FROM contributions
                WHERE user_id = ? AND period = ?
                """,
                (user_id, period),
            ).fetchone()
            connection.execute(
                """
                UPDATE contributions
                SET status = 'pending', paid_at = NULL, paid_by = NULL, note = NULL
                WHERE user_id = ? AND period = ? AND status = 'paid'
                """,
                (user_id, period),
            )
            if current and current["status"] == "paid" and changed_by is not None:
                self._insert_audit_log(
                    connection,
                    "contribution_unpaid",
                    "contribution",
                    current["id"],
                    changed_by,
                    int(current["amount"]),
                    f"{period} uchun to'lov pendingga qaytarildi",
                )
            return connection.execute(
                """
                SELECT contributions.*, users.full_name, users.username, users.tg_id
                FROM contributions
                JOIN users ON users.id = contributions.user_id
                WHERE contributions.user_id = ? AND contributions.period = ?
                """,
                (user_id, period),
            ).fetchone()

    def add_manual_income(
        self,
        title: str,
        amount: int,
        description: str,
        receipt_ref: str | None,
        created_by: int,
    ) -> sqlite3.Row:
        received_at = self._now()
        with self._connect() as connection:
            cursor = connection.execute(
                """
                INSERT INTO manual_incomes (title, amount, description, receipt_ref, received_at, created_by)
                VALUES (?, ?, ?, ?, ?, ?)
                """,
                (title, amount, description, receipt_ref, received_at, created_by),
            )
            income_id = cursor.lastrowid
            self._insert_audit_log(
                connection,
                "income_added",
                "income",
                income_id,
                created_by,
                amount,
                f"{title} | receipt: {receipt_ref or '-'}",
            )
            return connection.execute(
                """
                SELECT
                    manual_incomes.*,
                    users.full_name AS creator_name
                FROM manual_incomes
                LEFT JOIN users ON users.id = manual_incomes.created_by
                WHERE manual_incomes.id = ?
                """,
                (income_id,),
            ).fetchone()

    def get_income(self, income_id: int) -> sqlite3.Row | None:
        with self._connect() as connection:
            return connection.execute(
                """
                SELECT
                    manual_incomes.*,
                    users.full_name AS creator_name,
                    users.username AS creator_username,
                    users.tg_id AS creator_tg_id
                FROM manual_incomes
                LEFT JOIN users ON users.id = manual_incomes.created_by
                WHERE manual_incomes.id = ?
                """,
                (income_id,),
            ).fetchone()

    def ensure_special_collection_targets(self) -> None:
        with self._connect() as connection:
            connection.execute(
                """
                INSERT INTO special_collection_payments (collection_id, user_id, amount, status)
                SELECT
                    special_collections.id,
                    users.id,
                    special_collections.per_user_amount,
                    'pending'
                FROM special_collections
                JOIN users ON users.is_active = 1
                WHERE special_collections.status = 'active'
                  AND NOT EXISTS (
                      SELECT 1
                      FROM special_collection_payments
                      WHERE special_collection_payments.collection_id = special_collections.id
                        AND special_collection_payments.user_id = users.id
                  )
                """
            )

    def create_special_collection(
        self,
        title: str,
        description: str,
        per_user_amount: int,
        deadline: str | None,
        created_by: int,
    ) -> sqlite3.Row:
        created_at = self._now()
        with self._connect() as connection:
            cursor = connection.execute(
                """
                INSERT INTO special_collections (title, description, per_user_amount, deadline, status, created_at, created_by)
                VALUES (?, ?, ?, ?, 'active', ?, ?)
                """,
                (title, description, per_user_amount, deadline, created_at, created_by),
            )
            collection_id = cursor.lastrowid
            connection.execute(
                """
                INSERT INTO special_collection_payments (collection_id, user_id, amount, status)
                SELECT ?, users.id, ?, 'pending'
                FROM users
                WHERE users.is_active = 1
                """,
                (collection_id, per_user_amount),
            )
            self._insert_audit_log(
                connection,
                "special_collection_created",
                "special_collection",
                collection_id,
                created_by,
                per_user_amount,
                title,
            )

        return self.get_special_collection(collection_id)

    def list_special_collections(self, status: str | None = None, limit: int = 20) -> list[sqlite3.Row]:
        self.ensure_special_collection_targets()
        query = """
            SELECT
                special_collections.*,
                users.full_name AS creator_name
            FROM special_collections
            LEFT JOIN users ON users.id = special_collections.created_by
        """
        params: list[Any] = []
        if status:
            query += " WHERE special_collections.status = ?"
            params.append(status)
        query += " ORDER BY special_collections.created_at DESC LIMIT ?"
        params.append(limit)

        with self._connect() as connection:
            return connection.execute(query, tuple(params)).fetchall()

    def get_special_collection(self, collection_id: int) -> sqlite3.Row | None:
        self.ensure_special_collection_targets()
        with self._connect() as connection:
            return connection.execute(
                """
                SELECT
                    special_collections.*,
                    users.full_name AS creator_name
                FROM special_collections
                LEFT JOIN users ON users.id = special_collections.created_by
                WHERE special_collections.id = ?
                """,
                (collection_id,),
            ).fetchone()

    def list_special_collections_for_user(self, user_id: int, status: str = "active", limit: int = 20) -> list[sqlite3.Row]:
        self.ensure_special_collection_targets()
        with self._connect() as connection:
            return connection.execute(
                """
                SELECT
                    special_collections.*,
                    special_collection_payments.amount AS user_amount,
                    special_collection_payments.status AS user_status,
                    special_collection_payments.paid_at
                FROM special_collections
                JOIN special_collection_payments ON special_collection_payments.collection_id = special_collections.id
                WHERE special_collection_payments.user_id = ?
                  AND special_collections.status = ?
                ORDER BY special_collections.created_at DESC
                LIMIT ?
                """,
                (user_id, status, limit),
            ).fetchall()

    def list_special_collection_members(self, collection_id: int) -> list[sqlite3.Row]:
        self.ensure_special_collection_targets()
        with self._connect() as connection:
            return connection.execute(
                """
                SELECT
                    special_collection_payments.*,
                    users.full_name,
                    users.username,
                    users.tg_id
                FROM special_collection_payments
                JOIN users ON users.id = special_collection_payments.user_id
                WHERE special_collection_payments.collection_id = ?
                ORDER BY users.full_name COLLATE NOCASE
                """,
                (collection_id,),
            ).fetchall()

    def get_special_collection_payment(self, collection_id: int, user_id: int) -> sqlite3.Row | None:
        self.ensure_special_collection_targets()
        with self._connect() as connection:
            return connection.execute(
                """
                SELECT
                    special_collection_payments.*,
                    users.full_name,
                    users.username,
                    users.tg_id
                FROM special_collection_payments
                JOIN users ON users.id = special_collection_payments.user_id
                WHERE special_collection_payments.collection_id = ? AND special_collection_payments.user_id = ?
                """,
                (collection_id, user_id),
            ).fetchone()

    def mark_special_collection_paid(self, collection_id: int, user_id: int, paid_by: int) -> sqlite3.Row | None:
        self.ensure_special_collection_targets()
        with self._connect() as connection:
            current = connection.execute(
                """
                SELECT *
                FROM special_collection_payments
                WHERE collection_id = ? AND user_id = ?
                """,
                (collection_id, user_id),
            ).fetchone()
            connection.execute(
                """
                UPDATE special_collection_payments
                SET status = 'paid', paid_at = ?, paid_by = ?
                WHERE collection_id = ? AND user_id = ? AND status != 'paid'
                """,
                (self._now(), paid_by, collection_id, user_id),
            )
            if current and current["status"] != "paid":
                self._insert_audit_log(
                    connection,
                    "special_collection_paid",
                    "special_collection",
                    collection_id,
                    paid_by,
                    int(current["amount"]),
                    f"user_id={user_id}",
                )
        return self.get_special_collection_payment(collection_id, user_id)

    def close_special_collection(self, collection_id: int, closed_by: int | None = None) -> sqlite3.Row | None:
        with self._connect() as connection:
            connection.execute(
                """
                UPDATE special_collections
                SET status = 'closed'
                WHERE id = ?
                """,
                (collection_id,),
            )
            if closed_by is not None:
                self._insert_audit_log(
                    connection,
                    "special_collection_closed",
                    "special_collection",
                    collection_id,
                    closed_by,
                    None,
                    "Yig'im yopildi",
                )
        return self.get_special_collection(collection_id)

    def get_special_collection_report(self, collection_id: int) -> dict[str, Any] | None:
        self.ensure_special_collection_targets()
        collection = self.get_special_collection(collection_id)
        if not collection:
            return None

        with self._connect() as connection:
            totals = connection.execute(
                """
                SELECT
                    COUNT(*) AS total_users,
                    COALESCE(SUM(amount), 0) AS expected_amount,
                    COALESCE(SUM(CASE WHEN status = 'paid' THEN amount ELSE 0 END), 0) AS paid_amount,
                    COALESCE(SUM(CASE WHEN status = 'pending' THEN amount ELSE 0 END), 0) AS pending_amount,
                    COALESCE(SUM(CASE WHEN status = 'paid' THEN 1 ELSE 0 END), 0) AS paid_count,
                    COALESCE(SUM(CASE WHEN status = 'pending' THEN 1 ELSE 0 END), 0) AS pending_count
                FROM special_collection_payments
                WHERE collection_id = ?
                """,
                (collection_id,),
            ).fetchone()

            pending_users = connection.execute(
                """
                SELECT users.full_name, users.username, special_collection_payments.amount
                FROM special_collection_payments
                JOIN users ON users.id = special_collection_payments.user_id
                WHERE special_collection_payments.collection_id = ? AND special_collection_payments.status = 'pending'
                ORDER BY users.full_name COLLATE NOCASE
                """,
                (collection_id,),
            ).fetchall()

        return {
            "collection": collection,
            "total_users": totals["total_users"],
            "expected_amount": totals["expected_amount"],
            "paid_amount": totals["paid_amount"],
            "pending_amount": totals["pending_amount"],
            "paid_count": totals["paid_count"],
            "pending_count": totals["pending_count"],
            "pending_users": pending_users,
        }

    def add_purchase(
        self,
        title: str,
        amount: int,
        description: str,
        category: str,
        vendor: str | None,
        receipt_ref: str | None,
        created_by: int,
        request_id: int | None = None,
    ) -> sqlite3.Row:
        purchased_at = self._now()
        with self._connect() as connection:
            cursor = connection.execute(
                """
                INSERT INTO purchases (title, amount, description, category, vendor, receipt_ref, purchased_at, created_by, request_id)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (title, amount, description, category, vendor, receipt_ref, purchased_at, created_by, request_id),
            )
            purchase_id = cursor.lastrowid
            self._insert_audit_log(
                connection,
                "purchase_added",
                "purchase",
                purchase_id,
                created_by,
                amount,
                f"{title} | vendor: {vendor or '-'} | request: {request_id or '-'} | receipt: {receipt_ref or '-'}",
            )

            if request_id is not None:
                connection.execute(
                    """
                    UPDATE purchase_requests
                    SET status = 'completed',
                        reviewed_at = COALESCE(reviewed_at, ?),
                        reviewed_by = COALESCE(reviewed_by, ?),
                        review_note = CASE
                            WHEN review_note IS NULL OR review_note = '' THEN 'Xaridga biriktirildi'
                            ELSE review_note
                        END
                    WHERE id = ? AND status != 'rejected'
                    """,
                    (purchased_at, created_by, request_id),
                )
                self._insert_audit_log(
                    connection,
                    "request_completed",
                    "request",
                    request_id,
                    created_by,
                    amount,
                    f"purchase_id={purchase_id}",
                )

            return connection.execute(
                """
                SELECT
                    purchases.*,
                    users.full_name AS creator_name,
                    purchase_requests.title AS request_title
                FROM purchases
                LEFT JOIN users ON users.id = purchases.created_by
                LEFT JOIN purchase_requests ON purchase_requests.id = purchases.request_id
                WHERE purchases.id = ?
                """,
                (purchase_id,),
            ).fetchone()

    def get_purchase(self, purchase_id: int) -> sqlite3.Row | None:
        with self._connect() as connection:
            return connection.execute(
                """
                SELECT
                    purchases.*,
                    users.full_name AS creator_name,
                    users.username AS creator_username,
                    users.tg_id AS creator_tg_id,
                    purchase_requests.title AS request_title,
                    purchase_requests.estimated_amount AS request_estimated_amount
                FROM purchases
                LEFT JOIN users ON users.id = purchases.created_by
                LEFT JOIN purchase_requests ON purchase_requests.id = purchases.request_id
                WHERE purchases.id = ?
                """,
                (purchase_id,),
            ).fetchone()

    def list_recent_purchases(self, period: str | None = None, limit: int = 10) -> list[sqlite3.Row]:
        query = """
            SELECT
                purchases.*,
                users.full_name AS creator_name,
                purchase_requests.title AS request_title,
                purchase_requests.estimated_amount AS request_estimated_amount
            FROM purchases
            LEFT JOIN users ON users.id = purchases.created_by
            LEFT JOIN purchase_requests ON purchase_requests.id = purchases.request_id
        """
        params: list[Any] = []
        if period:
            query += " WHERE substr(purchases.purchased_at, 1, 7) = ?"
            params.append(period)
        query += " ORDER BY purchases.purchased_at DESC LIMIT ?"
        params.append(limit)

        with self._connect() as connection:
            return connection.execute(query, tuple(params)).fetchall()

    def search_purchases(self, query: str, limit: int = 10) -> list[sqlite3.Row]:
        pattern = f"%{query.lower()}%"
        with self._connect() as connection:
            return connection.execute(
                """
                SELECT
                    purchases.*,
                    users.full_name AS creator_name,
                    purchase_requests.title AS request_title,
                    purchase_requests.estimated_amount AS request_estimated_amount
                FROM purchases
                LEFT JOIN users ON users.id = purchases.created_by
                LEFT JOIN purchase_requests ON purchase_requests.id = purchases.request_id
                WHERE lower(purchases.title) LIKE ?
                   OR lower(COALESCE(purchases.description, '')) LIKE ?
                   OR lower(COALESCE(purchases.vendor, '')) LIKE ?
                   OR lower(COALESCE(purchases.category, '')) LIKE ?
                   OR lower(COALESCE(purchases.receipt_ref, '')) LIKE ?
                ORDER BY purchases.purchased_at DESC
                LIMIT ?
                """,
                (pattern, pattern, pattern, pattern, pattern, limit),
            ).fetchall()

    def list_recent_incomes(self, period: str | None = None, limit: int = 10) -> list[sqlite3.Row]:
        query = """
            SELECT
                manual_incomes.*,
                users.full_name AS creator_name
            FROM manual_incomes
            LEFT JOIN users ON users.id = manual_incomes.created_by
        """
        params: list[Any] = []
        if period:
            query += " WHERE substr(manual_incomes.received_at, 1, 7) = ?"
            params.append(period)
        query += " ORDER BY manual_incomes.received_at DESC LIMIT ?"
        params.append(limit)

        with self._connect() as connection:
            return connection.execute(query, tuple(params)).fetchall()

    def list_purchases_missing_receipt(self, period: str | None = None, limit: int = 20) -> list[sqlite3.Row]:
        query = """
            SELECT
                purchases.*,
                users.full_name AS creator_name,
                purchase_requests.title AS request_title
            FROM purchases
            LEFT JOIN users ON users.id = purchases.created_by
            LEFT JOIN purchase_requests ON purchase_requests.id = purchases.request_id
            WHERE (purchases.receipt_ref IS NULL OR purchases.receipt_ref = '')
        """
        params: list[Any] = []
        if period:
            query += " AND substr(purchases.purchased_at, 1, 7) = ?"
            params.append(period)
        query += " ORDER BY purchases.purchased_at DESC LIMIT ?"
        params.append(limit)
        with self._connect() as connection:
            return connection.execute(query, tuple(params)).fetchall()

    def list_unlinked_purchases(self, period: str | None = None, limit: int = 20) -> list[sqlite3.Row]:
        query = """
            SELECT
                purchases.*,
                users.full_name AS creator_name
            FROM purchases
            LEFT JOIN users ON users.id = purchases.created_by
            WHERE purchases.request_id IS NULL
        """
        params: list[Any] = []
        if period:
            query += " AND substr(purchases.purchased_at, 1, 7) = ?"
            params.append(period)
        query += " ORDER BY purchases.purchased_at DESC LIMIT ?"
        params.append(limit)
        with self._connect() as connection:
            return connection.execute(query, tuple(params)).fetchall()

    def list_flagged_purchases(self, period: str | None = None, limit: int = 20) -> list[sqlite3.Row]:
        threshold = self.get_large_purchase_threshold()
        query = """
            SELECT
                purchases.*,
                users.full_name AS creator_name,
                purchase_requests.title AS request_title,
                purchase_requests.estimated_amount AS request_estimated_amount
            FROM purchases
            LEFT JOIN users ON users.id = purchases.created_by
            LEFT JOIN purchase_requests ON purchase_requests.id = purchases.request_id
            WHERE (
                purchases.request_id IS NULL
                OR purchases.receipt_ref IS NULL
                OR purchases.receipt_ref = ''
        """
        params: list[Any] = []
        if threshold > 0:
            query += " OR purchases.amount >= ?"
            params.append(threshold)
        query += ")"
        if period:
            query += " AND substr(purchases.purchased_at, 1, 7) = ?"
            params.append(period)
        query += " ORDER BY purchases.purchased_at DESC LIMIT ?"
        params.append(limit)
        with self._connect() as connection:
            return connection.execute(query, tuple(params)).fetchall()

    def get_vendor_spending(self, period: str | None = None, limit: int = 10) -> list[sqlite3.Row]:
        query = """
            SELECT
                COALESCE(NULLIF(vendor, ''), 'vendor ko''rsatilmagan') AS vendor_name,
                COUNT(*) AS purchase_count,
                COALESCE(SUM(amount), 0) AS total_amount,
                COALESCE(SUM(CASE WHEN receipt_ref IS NOT NULL AND receipt_ref != '' THEN 1 ELSE 0 END), 0) AS receipt_count
            FROM purchases
        """
        params: list[Any] = []
        if period:
            query += " WHERE substr(purchased_at, 1, 7) = ?"
            params.append(period)
        query += """
            GROUP BY COALESCE(NULLIF(vendor, ''), 'vendor ko''rsatilmagan')
            ORDER BY total_amount DESC, purchase_count DESC
            LIMIT ?
        """
        params.append(limit)
        with self._connect() as connection:
            return connection.execute(query, tuple(params)).fetchall()

    def get_requester_stats(self, period: str | None = None, limit: int = 10) -> list[sqlite3.Row]:
        query = """
            SELECT
                users.id AS user_id,
                users.full_name,
                users.username,
                users.tg_id,
                COUNT(purchase_requests.id) AS request_count,
                COALESCE(SUM(purchase_requests.estimated_amount), 0) AS estimated_total,
                COALESCE(SUM(CASE WHEN purchase_requests.status = 'approved' THEN 1 ELSE 0 END), 0) AS approved_count,
                COALESCE(SUM(CASE WHEN purchase_requests.status = 'completed' THEN 1 ELSE 0 END), 0) AS completed_count
            FROM purchase_requests
            JOIN users ON users.id = purchase_requests.user_id
        """
        params: list[Any] = []
        if period:
            query += " WHERE substr(purchase_requests.created_at, 1, 7) = ?"
            params.append(period)
        query += """
            GROUP BY users.id, users.full_name, users.username, users.tg_id
            ORDER BY request_count DESC, estimated_total DESC
            LIMIT ?
        """
        params.append(limit)
        with self._connect() as connection:
            return connection.execute(query, tuple(params)).fetchall()

    def list_open_requests_by_age(self, limit: int = 20) -> list[sqlite3.Row]:
        with self._connect() as connection:
            return connection.execute(
                """
                SELECT
                    purchase_requests.*,
                    users.full_name,
                    users.username,
                    users.tg_id
                FROM purchase_requests
                JOIN users ON users.id = purchase_requests.user_id
                WHERE purchase_requests.status IN ('pending', 'approved')
                ORDER BY purchase_requests.created_at ASC
                LIMIT ?
                """,
                (limit,),
            ).fetchall()

    def get_transparency_snapshot(self, period: str | None = None) -> dict[str, int]:
        period = period or self.current_period()
        threshold = self.get_large_purchase_threshold()
        with self._connect() as connection:
            purchase_stats = connection.execute(
                """
                SELECT
                    COUNT(*) AS purchase_count,
                    COALESCE(SUM(amount), 0) AS purchase_total,
                    COALESCE(SUM(CASE WHEN receipt_ref IS NOT NULL AND receipt_ref != '' THEN 1 ELSE 0 END), 0) AS purchase_with_receipt,
                    COALESCE(SUM(CASE WHEN request_id IS NOT NULL THEN 1 ELSE 0 END), 0) AS purchase_linked_count
                FROM purchases
                WHERE substr(purchased_at, 1, 7) = ?
                """,
                (period,),
            ).fetchone()
            income_stats = connection.execute(
                """
                SELECT
                    COUNT(*) AS income_count,
                    COALESCE(SUM(amount), 0) AS income_total,
                    COALESCE(SUM(CASE WHEN receipt_ref IS NOT NULL AND receipt_ref != '' THEN 1 ELSE 0 END), 0) AS income_with_receipt
                FROM manual_incomes
                WHERE substr(received_at, 1, 7) = ?
                """,
                (period,),
            ).fetchone()

        missing_receipt_count = int(purchase_stats["purchase_count"]) - int(purchase_stats["purchase_with_receipt"])
        unlinked_count = int(purchase_stats["purchase_count"]) - int(purchase_stats["purchase_linked_count"])
        flagged_count = len(self.list_flagged_purchases(period=period, limit=200))
        large_purchase_count = 0
        if threshold > 0:
            with self._connect() as connection:
                row = connection.execute(
                    """
                    SELECT COUNT(*) AS count
                    FROM purchases
                    WHERE substr(purchased_at, 1, 7) = ? AND amount >= ?
                    """,
                    (period, threshold),
                ).fetchone()
            large_purchase_count = int(row["count"])

        return {
            "period": period,
            "purchase_count": int(purchase_stats["purchase_count"]),
            "purchase_total": int(purchase_stats["purchase_total"]),
            "purchase_with_receipt": int(purchase_stats["purchase_with_receipt"]),
            "missing_receipt_count": missing_receipt_count,
            "purchase_linked_count": int(purchase_stats["purchase_linked_count"]),
            "unlinked_count": unlinked_count,
            "flagged_count": flagged_count,
            "large_purchase_count": large_purchase_count,
            "income_count": int(income_stats["income_count"]),
            "income_total": int(income_stats["income_total"]),
            "income_with_receipt": int(income_stats["income_with_receipt"]),
            "income_missing_receipt_count": int(income_stats["income_count"]) - int(income_stats["income_with_receipt"]),
        }

    def create_request(
        self,
        user_id: int,
        title: str,
        description: str,
        estimated_amount: int,
        category: str,
        priority: str = "medium",
        needed_by: str | None = None,
    ) -> sqlite3.Row:
        created_at = self._now()
        with self._connect() as connection:
            cursor = connection.execute(
                """
                INSERT INTO purchase_requests (
                    user_id, title, description, estimated_amount, category, priority, needed_by, status, created_at
                )
                VALUES (?, ?, ?, ?, ?, ?, ?, 'pending', ?)
                """,
                (user_id, title, description, estimated_amount, category, priority, needed_by, created_at),
            )
            request_id = cursor.lastrowid
            self._insert_audit_log(
                connection,
                "request_created",
                "request",
                request_id,
                user_id,
                estimated_amount,
                f"{title} | category: {category or '-'} | priority: {priority}",
            )
            return connection.execute(
                """
                SELECT
                    purchase_requests.*,
                    users.full_name,
                    users.username,
                    users.tg_id
                FROM purchase_requests
                JOIN users ON users.id = purchase_requests.user_id
                WHERE purchase_requests.id = ?
                """,
                (request_id,),
            ).fetchone()

    def list_purchase_queue(self, limit: int = 15) -> list[sqlite3.Row]:
        with self._connect() as connection:
            return connection.execute(
                """
                SELECT
                    purchase_requests.*,
                    users.full_name,
                    users.username,
                    users.tg_id
                FROM purchase_requests
                JOIN users ON users.id = purchase_requests.user_id
                WHERE purchase_requests.status = 'approved'
                ORDER BY
                    CASE
                        WHEN purchase_requests.needed_by IS NULL OR purchase_requests.needed_by = '' THEN 1
                        ELSE 0
                    END,
                    purchase_requests.needed_by ASC,
                    CASE purchase_requests.priority
                        WHEN 'high' THEN 0
                        WHEN 'medium' THEN 1
                        ELSE 2
                    END,
                    purchase_requests.created_at ASC
                LIMIT ?
                """,
                (limit,),
            ).fetchall()

    def list_overdue_requests(
        self,
        limit: int = 20,
        user_id: int | None = None,
    ) -> list[sqlite3.Row]:
        today = datetime.now(ZoneInfo(self.timezone)).strftime("%Y-%m-%d")
        query = """
            SELECT
                purchase_requests.*,
                users.full_name,
                users.username,
                users.tg_id
            FROM purchase_requests
            JOIN users ON users.id = purchase_requests.user_id
            WHERE purchase_requests.status IN ('pending', 'approved')
              AND purchase_requests.needed_by IS NOT NULL
              AND purchase_requests.needed_by != ''
              AND purchase_requests.needed_by < ?
        """
        params: list[Any] = [today]
        if user_id is not None:
            query += " AND purchase_requests.user_id = ?"
            params.append(user_id)
        query += """
            ORDER BY purchase_requests.needed_by ASC,
                     CASE purchase_requests.priority
                         WHEN 'high' THEN 0
                         WHEN 'medium' THEN 1
                         ELSE 2
                     END,
                     purchase_requests.created_at ASC
            LIMIT ?
        """
        params.append(limit)
        with self._connect() as connection:
            return connection.execute(query, tuple(params)).fetchall()

    def list_requests(
        self,
        status: str | None = None,
        limit: int = 15,
        user_id: int | None = None,
    ) -> list[sqlite3.Row]:
        query = """
            SELECT
                purchase_requests.*,
                users.full_name,
                users.username,
                users.tg_id
            FROM purchase_requests
            JOIN users ON users.id = purchase_requests.user_id
        """
        filters: list[str] = []
        params: list[Any] = []

        if status:
            filters.append("purchase_requests.status = ?")
            params.append(status)

        if user_id is not None:
            filters.append("purchase_requests.user_id = ?")
            params.append(user_id)

        if filters:
            query += " WHERE " + " AND ".join(filters)

        query += " ORDER BY purchase_requests.created_at DESC LIMIT ?"
        params.append(limit)

        with self._connect() as connection:
            return connection.execute(query, tuple(params)).fetchall()

    def search_requests(self, query: str, limit: int = 10, user_id: int | None = None) -> list[sqlite3.Row]:
        pattern = f"%{query.lower()}%"
        sql = """
            SELECT
                purchase_requests.*,
                users.full_name,
                users.username,
                users.tg_id
            FROM purchase_requests
            JOIN users ON users.id = purchase_requests.user_id
            WHERE (
                lower(purchase_requests.title) LIKE ?
                OR lower(COALESCE(purchase_requests.description, '')) LIKE ?
                OR lower(COALESCE(purchase_requests.category, '')) LIKE ?
            )
        """
        params: list[Any] = [pattern, pattern, pattern]
        if user_id is not None:
            sql += " AND purchase_requests.user_id = ?"
            params.append(user_id)
        sql += " ORDER BY purchase_requests.created_at DESC LIMIT ?"
        params.append(limit)
        with self._connect() as connection:
            return connection.execute(sql, tuple(params)).fetchall()

    def get_request(self, request_id: int) -> sqlite3.Row | None:
        with self._connect() as connection:
            return connection.execute(
                """
                SELECT
                    purchase_requests.*,
                    users.full_name,
                    users.username,
                    users.tg_id
                FROM purchase_requests
                JOIN users ON users.id = purchase_requests.user_id
                WHERE purchase_requests.id = ?
                """,
                (request_id,),
            ).fetchone()

    def review_request(
        self,
        request_id: int,
        status: str,
        reviewed_by: int,
        review_note: str | None = None,
    ) -> sqlite3.Row | None:
        with self._connect() as connection:
            connection.execute(
                """
                UPDATE purchase_requests
                SET status = ?, reviewed_at = ?, reviewed_by = ?, review_note = ?
                WHERE id = ?
                """,
                (status, self._now(), reviewed_by, review_note, request_id),
            )
            self._insert_audit_log(
                connection,
                "request_reviewed",
                "request",
                request_id,
                reviewed_by,
                None,
                f"status={status} | note={review_note or '-'}",
            )
        return self.get_request(request_id)

    def cancel_request(self, request_id: int, user_id: int) -> sqlite3.Row | None:
        with self._connect() as connection:
            connection.execute(
                """
                UPDATE purchase_requests
                SET status = 'cancelled',
                    review_note = CASE
                        WHEN review_note IS NULL OR review_note = '' THEN 'User tomonidan bekor qilindi'
                        ELSE review_note
                    END
                WHERE id = ? AND user_id = ? AND status = 'pending'
                """,
                (request_id, user_id),
            )
            self._insert_audit_log(
                connection,
                "request_cancelled",
                "request",
                request_id,
                user_id,
                None,
                "User tomonidan bekor qilindi",
            )
        return self.get_request(request_id)

    def reopen_request(self, request_id: int, reviewed_by: int) -> sqlite3.Row | None:
        with self._connect() as connection:
            connection.execute(
                """
                UPDATE purchase_requests
                SET status = 'pending',
                    reviewed_at = ?,
                    reviewed_by = ?,
                    review_note = 'Qayta ochildi'
                WHERE id = ? AND status IN ('rejected', 'cancelled')
                """,
                (self._now(), reviewed_by, request_id),
            )
            self._insert_audit_log(
                connection,
                "request_reopened",
                "request",
                request_id,
                reviewed_by,
                None,
                "Pendingga qaytarildi",
            )
        return self.get_request(request_id)

    def get_category_spending(self, period: str | None = None, limit: int = 10) -> list[sqlite3.Row]:
        query = """
            SELECT
                COALESCE(NULLIF(category, ''), 'uncategorized') AS category_name,
                COUNT(*) AS purchase_count,
                COALESCE(SUM(amount), 0) AS total_amount
            FROM purchases
        """
        params: list[Any] = []
        if period:
            query += " WHERE substr(purchased_at, 1, 7) = ?"
            params.append(period)
        query += """
            GROUP BY COALESCE(NULLIF(category, ''), 'uncategorized')
            ORDER BY total_amount DESC, purchase_count DESC
            LIMIT ?
        """
        params.append(limit)

        with self._connect() as connection:
            return connection.execute(query, tuple(params)).fetchall()

    def list_recent_transactions(self, limit: int = 15) -> list[sqlite3.Row]:
        with self._connect() as connection:
            return connection.execute(
                """
                SELECT *
                FROM (
                    SELECT
                        'contribution' AS entry_type,
                        contributions.amount AS amount,
                        contributions.paid_at AS happened_at,
                        users.full_name AS title,
                        COALESCE(contributions.note, contributions.period || ' uchun yig''im') AS description,
                        NULL AS category
                    FROM contributions
                    JOIN users ON users.id = contributions.user_id
                    WHERE contributions.status = 'paid' AND contributions.paid_at IS NOT NULL

                    UNION ALL

                    SELECT
                        'income' AS entry_type,
                        manual_incomes.amount AS amount,
                        manual_incomes.received_at AS happened_at,
                        manual_incomes.title AS title,
                        manual_incomes.description AS description,
                        NULL AS category
                    FROM manual_incomes

                    UNION ALL

                    SELECT
                        'purchase' AS entry_type,
                        purchases.amount AS amount,
                        purchases.purchased_at AS happened_at,
                        purchases.title AS title,
                        purchases.description AS description,
                        purchases.category AS category
                    FROM purchases
                )
                ORDER BY happened_at DESC
                LIMIT ?
                """,
                (limit,),
            ).fetchall()

    def get_financial_summary(self, period: str | None = None) -> dict[str, int]:
        period = period or self.current_period()
        self.ensure_monthly_contributions(period)

        with self._connect() as connection:
            totals = connection.execute(
                """
                SELECT
                    COALESCE((SELECT SUM(amount) FROM contributions WHERE status = 'paid'), 0) AS paid_contributions,
                    COALESCE((SELECT SUM(amount) FROM manual_incomes), 0) AS manual_incomes,
                    COALESCE((SELECT SUM(amount) FROM purchases), 0) AS purchases,
                    COALESCE((SELECT SUM(amount) FROM manual_incomes WHERE substr(received_at, 1, 7) = ?), 0) AS monthly_income,
                    COALESCE((SELECT SUM(amount) FROM purchases WHERE substr(purchased_at, 1, 7) = ?), 0) AS monthly_purchase
                """,
                (period, period),
            ).fetchone()

        balance = int(totals["paid_contributions"]) + int(totals["manual_incomes"]) - int(totals["purchases"])
        return {
            "paid_contributions": int(totals["paid_contributions"]),
            "manual_incomes": int(totals["manual_incomes"]),
            "purchases": int(totals["purchases"]),
            "monthly_income": int(totals["monthly_income"]),
            "monthly_purchase": int(totals["monthly_purchase"]),
            "balance": balance,
        }

    def get_monthly_trend(self, months: int = 6) -> list[dict[str, Any]]:
        now = datetime.now(ZoneInfo(self.timezone))
        periods: list[str] = []
        year = now.year
        month = now.month
        for offset in range(months - 1, -1, -1):
            temp_month = month - offset
            temp_year = year
            while temp_month <= 0:
                temp_month += 12
                temp_year -= 1
            periods.append(f"{temp_year:04d}-{temp_month:02d}")

        trend: list[dict[str, Any]] = []
        for period in periods:
            report = self.get_monthly_report(period)
            trend.append(
                {
                    "period": period,
                    "expected_amount": int(report["expected_amount"]),
                    "paid_amount": int(report["paid_amount"]),
                    "manual_income_month": int(report["manual_income_month"]),
                    "purchase_month": int(report["purchase_month"]),
                    "balance": int(report["balance"]),
                    "paid_count": int(report["paid_count"]),
                    "pending_count": int(report["pending_count"]),
                }
            )
        return trend

    def get_balance(self) -> int:
        return self.get_financial_summary()["balance"]

    def get_monthly_report(self, period: str | None = None) -> dict[str, Any]:
        period = period or self.current_period()
        self.ensure_monthly_contributions(period)

        with self._connect() as connection:
            totals = connection.execute(
                """
                SELECT
                    COUNT(*) AS total_users,
                    COALESCE(SUM(amount), 0) AS expected_amount,
                    COALESCE(SUM(CASE WHEN status = 'paid' THEN amount ELSE 0 END), 0) AS paid_amount,
                    COALESCE(SUM(CASE WHEN status = 'pending' THEN amount ELSE 0 END), 0) AS pending_amount,
                    COALESCE(SUM(CASE WHEN status = 'paid' THEN 1 ELSE 0 END), 0) AS paid_count,
                    COALESCE(SUM(CASE WHEN status = 'pending' THEN 1 ELSE 0 END), 0) AS pending_count
                FROM contributions
                JOIN users ON users.id = contributions.user_id
                WHERE contributions.period = ? AND users.is_active = 1
                """,
                (period,),
            ).fetchone()

            pending_users = connection.execute(
                """
                SELECT users.full_name, users.username
                FROM contributions
                JOIN users ON users.id = contributions.user_id
                WHERE contributions.period = ? AND contributions.status = 'pending' AND users.is_active = 1
                ORDER BY users.full_name COLLATE NOCASE
                """,
                (period,),
            ).fetchall()

        financial_summary = self.get_financial_summary(period)
        return {
            "period": period,
            "total_users": totals["total_users"],
            "expected_amount": totals["expected_amount"],
            "paid_amount": totals["paid_amount"],
            "pending_amount": totals["pending_amount"],
            "paid_count": totals["paid_count"],
            "pending_count": totals["pending_count"],
            "pending_users": pending_users,
            "manual_income_total": financial_summary["manual_incomes"],
            "manual_income_month": financial_summary["monthly_income"],
            "purchase_total": financial_summary["purchases"],
            "purchase_month": financial_summary["monthly_purchase"],
            "balance": financial_summary["balance"],
        }
