from contextlib import contextmanager
from collections.abc import Iterator
from datetime import date, datetime
from pathlib import Path
import sqlite3

from models.entities import Category, Expense

DEFAULT_CATEGORIES = (
    "еда",
    "транспорт",
    "жильё",
    "развлечения",
    "здоровье",
    "одежда",
    "прочее",
)


def _py_lower(value: str | None) -> str:
    return value.lower() if value else ""


class DatabaseManager:
    def __init__(self, db_path: str) -> None:
        self._db_path = db_path
        Path(db_path).parent.mkdir(parents=True, exist_ok=True)
        self._init_schema()

    @contextmanager
    def _connect(self) -> Iterator[sqlite3.Connection]:
        conn = sqlite3.connect(self._db_path)
        try:
            conn.row_factory = sqlite3.Row
            conn.execute("PRAGMA foreign_keys = ON")
            conn.create_function("py_lower", 1, _py_lower)
            with conn:
                yield conn
        finally:
            conn.close()

    def _init_schema(self) -> None:
        with self._connect() as conn:
            conn.executescript(
                """
                CREATE TABLE IF NOT EXISTS categories (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    user_id INTEGER NOT NULL,
                    name TEXT NOT NULL,
                    is_default INTEGER NOT NULL DEFAULT 0,
                    UNIQUE(user_id, name)
                );

                CREATE TABLE IF NOT EXISTS expenses (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    user_id INTEGER NOT NULL,
                    category_id INTEGER NOT NULL,
                    amount REAL NOT NULL,
                    spent_at TEXT NOT NULL,
                    note TEXT NOT NULL DEFAULT '',
                    created_at TEXT NOT NULL,
                    FOREIGN KEY(category_id) REFERENCES categories(id) ON DELETE RESTRICT
                );

                CREATE INDEX IF NOT EXISTS idx_expenses_user_date
                ON expenses(user_id, spent_at DESC);
                """
            )

    def ensure_default_categories(self, user_id: int) -> None:
        with self._connect() as conn:
            row = conn.execute(
                "SELECT COUNT(*) AS cnt FROM categories WHERE user_id = ?",
                (user_id,),
            ).fetchone()
            if row and row["cnt"] > 0:
                return
            conn.executemany(
                "INSERT OR IGNORE INTO categories (user_id, name, is_default) VALUES (?, ?, 1)",
                [(user_id, name) for name in DEFAULT_CATEGORIES],
            )

    def list_categories(self, user_id: int) -> list[Category]:
        self.ensure_default_categories(user_id)
        with self._connect() as conn:
            rows = conn.execute(
                """
                SELECT id, user_id, name, is_default
                FROM categories
                WHERE user_id = ?
                ORDER BY is_default DESC, name ASC
                """,
                (user_id,),
            ).fetchall()
        return [
            Category(
                user_id=row["user_id"],
                name=row["name"],
                is_default=bool(row["is_default"]),
                entity_id=row["id"],
            )
            for row in rows
        ]

    def get_category(self, user_id: int, category_id: int) -> Category | None:
        with self._connect() as conn:
            row = conn.execute(
                """
                SELECT id, user_id, name, is_default
                FROM categories
                WHERE id = ? AND user_id = ?
                """,
                (category_id, user_id),
            ).fetchone()
        if not row:
            return None
        return Category(
            user_id=row["user_id"],
            name=row["name"],
            is_default=bool(row["is_default"]),
            entity_id=row["id"],
        )

    def get_category_by_name(self, user_id: int, name: str) -> Category | None:
        with self._connect() as conn:
            row = conn.execute(
                """
                SELECT id, user_id, name, is_default
                FROM categories
                WHERE user_id = ? AND name = ?
                """,
                (user_id, name.strip().lower()),
            ).fetchone()
        if not row:
            return None
        return Category(
            user_id=row["user_id"],
            name=row["name"],
            is_default=bool(row["is_default"]),
            entity_id=row["id"],
        )

    def add_category(self, category: Category) -> Category:
        category.validate()
        with self._connect() as conn:
            cursor = conn.execute(
                "INSERT INTO categories (user_id, name, is_default) VALUES (?, ?, ?)",
                (category.user_id, category.name, int(category.is_default)),
            )
            category.id = cursor.lastrowid
        return category

    # перенос расходов в категорию "прочее" перед удалением пользовательской категории
    def delete_category(self, user_id: int, category_id: int) -> bool:
        with self._connect() as conn:
            target = conn.execute(
                "SELECT id, is_default FROM categories WHERE id = ? AND user_id = ?",
                (category_id, user_id),
            ).fetchone()
            if not target or target["is_default"]:
                return False
            fallback = conn.execute(
                "SELECT id FROM categories WHERE user_id = ? AND name = 'прочее'",
                (user_id,),
            ).fetchone()
            if fallback:
                conn.execute(
                    "UPDATE expenses SET category_id = ? WHERE user_id = ? AND category_id = ?",
                    (fallback["id"], user_id, category_id),
                )
            cursor = conn.execute(
                "DELETE FROM categories WHERE id = ? AND user_id = ?",
                (category_id, user_id),
            )
            return cursor.rowcount > 0

    def add_expense(self, expense: Expense) -> Expense:
        expense.validate()
        now_iso = datetime.now().isoformat(timespec="seconds")
        with self._connect() as conn:
            cursor = conn.execute(
                """
                INSERT INTO expenses (user_id, category_id, amount, spent_at, note, created_at)
                VALUES (?, ?, ?, ?, ?, ?)
                """,
                (
                    expense.user_id,
                    expense.category_id,
                    expense.amount,
                    expense.spent_at.isoformat(),
                    expense.note,
                    now_iso,
                ),
            )
            expense.id = cursor.lastrowid
        return self.get_expense(expense.user_id, expense.id) or expense

    def get_expense(self, user_id: int, expense_id: int) -> Expense | None:
        with self._connect() as conn:
            row = conn.execute(
                """
                SELECT e.id, e.user_id, e.category_id, c.name AS category_name,
                       e.amount, e.spent_at, e.note
                FROM expenses e
                JOIN categories c ON c.id = e.category_id
                WHERE e.id = ? AND e.user_id = ?
                """,
                (expense_id, user_id),
            ).fetchone()
        if not row:
            return None
        return self._row_to_expense(row)

    def update_expense(self, expense: Expense) -> Expense:
        expense.validate()
        with self._connect() as conn:
            conn.execute(
                """
                UPDATE expenses
                SET category_id = ?, amount = ?, spent_at = ?, note = ?
                WHERE id = ? AND user_id = ?
                """,
                (
                    expense.category_id,
                    expense.amount,
                    expense.spent_at.isoformat(),
                    expense.note,
                    expense.id,
                    expense.user_id,
                ),
            )
        return self.get_expense(expense.user_id, expense.id) or expense

    def delete_expense(self, user_id: int, expense_id: int) -> bool:
        with self._connect() as conn:
            cursor = conn.execute(
                "DELETE FROM expenses WHERE id = ? AND user_id = ?",
                (expense_id, user_id),
            )
            return cursor.rowcount > 0

    def clear_expenses(self, user_id: int) -> int:
        with self._connect() as conn:
            cursor = conn.execute(
                "DELETE FROM expenses WHERE user_id = ?",
                (user_id,),
            )
            return cursor.rowcount

    # выборка расходов с фильтрацией, поиском по тексту и сортировкой
    def query_expenses(
        self,
        user_id: int,
        start_date: date | None = None,
        end_date: date | None = None,
        category_id: int | None = None,
        search_text: str = "",
        sort_by: str = "date_desc",
        limit: int = 5,
        offset: int = 0,
    ) -> tuple[list[Expense], int]:
        conditions = ["e.user_id = ?"]
        params: list[object] = [user_id]

        if start_date is not None:
            conditions.append("e.spent_at >= ?")
            params.append(start_date.isoformat())
        if end_date is not None:
            conditions.append("e.spent_at <= ?")
            params.append(end_date.isoformat())
        if category_id is not None:
            conditions.append("e.category_id = ?")
            params.append(category_id)
        if search_text.strip():
            pattern = f"%{search_text.strip().lower()}%"
            conditions.append("(py_lower(e.note) LIKE ? OR py_lower(c.name) LIKE ?)")
            params.extend([pattern, pattern])

        where_sql = " AND ".join(conditions)
        order_map = {
            "date_desc": "e.spent_at DESC, e.id DESC",
            "date_asc": "e.spent_at ASC, e.id ASC",
            "amount_desc": "e.amount DESC, e.id DESC",
            "amount_asc": "e.amount ASC, e.id ASC",
        }
        order_sql = order_map.get(sort_by, order_map["date_desc"])

        with self._connect() as conn:
            count_row = conn.execute(
                f"""
                SELECT COUNT(*) AS cnt
                FROM expenses e
                JOIN categories c ON c.id = e.category_id
                WHERE {where_sql}
                """,
                params,
            ).fetchone()
            total = int(count_row["cnt"]) if count_row else 0

            rows = conn.execute(
                f"""
                SELECT e.id, e.user_id, e.category_id, c.name AS category_name,
                       e.amount, e.spent_at, e.note
                FROM expenses e
                JOIN categories c ON c.id = e.category_id
                WHERE {where_sql}
                ORDER BY {order_sql}
                LIMIT ? OFFSET ?
                """,
                [*params, limit, offset],
            ).fetchall()

        return [self._row_to_expense(row) for row in rows], total

    def sum_expenses(
        self,
        user_id: int,
        start_date: date | None = None,
        end_date: date | None = None,
    ) -> float:
        conditions = ["user_id = ?"]
        params: list[object] = [user_id]
        if start_date is not None:
            conditions.append("spent_at >= ?")
            params.append(start_date.isoformat())
        if end_date is not None:
            conditions.append("spent_at <= ?")
            params.append(end_date.isoformat())
        where_sql = " AND ".join(conditions)

        with self._connect() as conn:
            row = conn.execute(
                f"SELECT COALESCE(SUM(amount), 0) AS total FROM expenses WHERE {where_sql}",
                params,
            ).fetchone()
        return float(row["total"]) if row else 0.0

    def sum_by_category(
        self,
        user_id: int,
        start_date: date | None = None,
        end_date: date | None = None,
    ) -> list[tuple[str, float]]:
        conditions = ["e.user_id = ?"]
        params: list[object] = [user_id]
        if start_date is not None:
            conditions.append("e.spent_at >= ?")
            params.append(start_date.isoformat())
        if end_date is not None:
            conditions.append("e.spent_at <= ?")
            params.append(end_date.isoformat())
        where_sql = " AND ".join(conditions)

        with self._connect() as conn:
            rows = conn.execute(
                f"""
                SELECT c.name AS category_name, COALESCE(SUM(e.amount), 0) AS total
                FROM expenses e
                JOIN categories c ON c.id = e.category_id
                WHERE {where_sql}
                GROUP BY c.id, c.name
                ORDER BY total DESC, c.name ASC
                """,
                params,
            ).fetchall()
        return [(row["category_name"], float(row["total"])) for row in rows]

    @staticmethod
    def _row_to_expense(row: sqlite3.Row) -> Expense:
        return Expense(
            user_id=row["user_id"],
            category_id=row["category_id"],
            amount=row["amount"],
            spent_at=row["spent_at"],
            note=row["note"],
            category_name=row["category_name"],
            entity_id=row["id"],
        )
