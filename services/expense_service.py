from datetime import date, timedelta
from decimal import Decimal

from database.db import DatabaseManager
from models.entities import Category, Expense, PeriodStats, ValidationError, bishkek_today


class ExpenseService:
    def __init__(self, db: DatabaseManager) -> None:
        self._db = db

    def list_categories(self, user_id: int) -> list[Category]:
        return self._db.list_categories(user_id)

    def get_category(self, user_id: int, category_id: int) -> Category | None:
        return self._db.get_category(user_id, category_id)

    # добавление новой категории с проверкой на дубликат
    def create_category(self, user_id: int, name: str) -> Category:
        self._db.ensure_default_categories(user_id)
        candidate = Category(user_id=user_id, name=name, is_default=False)
        existing = self._db.get_category_by_name(user_id, candidate.name)
        if existing is not None:
            raise ValidationError(
                f"категория '{candidate.name}' уже существует (пример: подарки)"
            )
        return self._db.add_category(candidate)

    def delete_category(self, user_id: int, category_id: int) -> bool:
        return self._db.delete_category(user_id, category_id)

    def add_expense(
        self,
        user_id: int,
        category_id: int,
        amount: Decimal | float | int | str,
        spent_at: date | str,
        note: str = "",
    ) -> Expense:
        self._db.ensure_default_categories(user_id)
        category = self._db.get_category(user_id, category_id)
        if category is None:
            raise ValidationError("выбранная категория не найдена")
        expense = Expense(
            user_id=user_id,
            category_id=category_id,
            amount=amount,
            spent_at=spent_at,
            note=note,
            category_name=category.name,
        )
        return self._db.add_expense(expense)

    def get_expense(self, user_id: int, expense_id: int) -> Expense | None:
        return self._db.get_expense(user_id, expense_id)

    def update_expense(
        self,
        user_id: int,
        expense_id: int,
        category_id: int | None = None,
        amount: Decimal | float | int | str | None = None,
        spent_at: date | str | None = None,
        note: str | None = None,
    ) -> Expense:
        expense = self._db.get_expense(user_id, expense_id)
        if expense is None:
            raise ValidationError("запись расхода не найдена")
        if category_id is not None:
            category = self._db.get_category(user_id, category_id)
            if category is None:
                raise ValidationError("выбранная категория не найдена")
            expense.category_id = category_id
            expense.category_name = category.name
        if amount is not None:
            expense.amount = amount
        if spent_at is not None:
            expense.spent_at = spent_at
        if note is not None:
            expense.note = note
        return self._db.update_expense(expense)

    def delete_expense(self, user_id: int, expense_id: int) -> bool:
        return self._db.delete_expense(user_id, expense_id)

    def clear_expenses(self, user_id: int) -> int:
        return self._db.clear_expenses(user_id)

    def _period_bounds(
        self, period: str, today: date | None = None
    ) -> tuple[date | None, date | None]:
        ref = today or bishkek_today()
        if period == "day":
            return ref, ref
        if period == "week":
            return ref - timedelta(days=6), ref
        if period == "month":
            return ref - timedelta(days=29), ref
        return None, None

    def list_expenses(
        self,
        user_id: int,
        period: str = "all",
        category_id: int | None = None,
        search_text: str = "",
        sort_by: str = "date_desc",
        page: int = 1,
        page_size: int = 5,
        today: date | None = None,
    ) -> tuple[list[Expense], int]:
        self._db.ensure_default_categories(user_id)
        start_date, end_date = self._period_bounds(period, today)
        safe_page = max(1, page)
        offset = (safe_page - 1) * page_size
        return self._db.query_expenses(
            user_id=user_id,
            start_date=start_date,
            end_date=end_date,
            category_id=category_id,
            search_text=search_text,
            sort_by=sort_by,
            limit=page_size,
            offset=offset,
        )

    # расчёт итогов за все периоды и долей по категориям
    def get_statistics(
        self,
        user_id: int,
        breakdown_period: str = "month",
        today: date | None = None,
    ) -> PeriodStats:
        self._db.ensure_default_categories(user_id)
        ref = today or bishkek_today()
        all_time = self._db.sum_expenses(user_id)
        month_total = self._db.sum_expenses(user_id, ref - timedelta(days=29), ref)
        week_total = self._db.sum_expenses(user_id, ref - timedelta(days=6), ref)
        day_total = self._db.sum_expenses(user_id, ref, ref)

        b_start, b_end = self._period_bounds(breakdown_period, ref)
        raw_categories = self._db.sum_by_category(user_id, b_start, b_end)
        breakdown_sum = sum((total for _, total in raw_categories), Decimal("0.00"))
        by_category = [
            (
                name,
                total.quantize(Decimal("0.01")),
                ((total / breakdown_sum) * Decimal("100")).quantize(Decimal("0.1"))
                if breakdown_sum > Decimal("0")
                else Decimal("0.0"),
            )
            for name, total in raw_categories
        ]
        return PeriodStats(
            all_time=all_time,
            month=month_total,
            week=week_total,
            day=day_total,
            by_category=by_category,
        )

    # заполнение базы тестовыми расходами без дублирования уже загруженных записей
    def load_demo_data(self, user_id: int, today: date | None = None) -> int:
        self._db.ensure_default_categories(user_id)
        ref = today or bishkek_today()
        categories = {cat.name: cat.id for cat in self._db.list_categories(user_id)}
        samples = [
            ("еда", Decimal("320.00"), ref, "обед"),
            ("транспорт", Decimal("120.00"), ref, "автобуссы"),
            ("еда", Decimal("850.50"), ref - timedelta(days=2), "продукты в магазине"),
            ("развлечения", Decimal("600.00"), ref - timedelta(days=4), "билеты на каток"),
            ("здоровье", Decimal("1400.00"), ref - timedelta(days=6), "аптека"),
            ("одежда", Decimal("2500.00"), ref - timedelta(days=12), "ботинки"),
            ("жильё", Decimal("12000.00"), ref - timedelta(days=18), "аренда и услуги"),
            ("прочее", Decimal("450.00"), ref - timedelta(days=35), "канцелярия"),
        ]
        added = 0
        for cat_name, amount, spent_at, note in samples:
            cat_id = categories.get(cat_name) or categories.get("прочее")
            if cat_id is None:
                continue
            amount_tiyin = int(amount * 100)
            if self._db.has_expense(user_id, cat_id, amount_tiyin, spent_at, note):
                continue
            self.add_expense(
                user_id=user_id,
                category_id=cat_id,
                amount=amount,
                spent_at=spent_at,
                note=note,
            )
            added += 1
        return added
