import asyncio
from concurrent.futures import ThreadPoolExecutor
from datetime import date, datetime, timedelta, timezone
from decimal import Decimal
from pathlib import Path
import tempfile
import unittest

from aiogram.fsm.context import FSMContext
from aiogram.fsm.storage.base import StorageKey
from aiogram.fsm.storage.memory import MemoryStorage

from bot.handlers import save_pending_expense
from database.db import DatabaseManager
from models.entities import ValidationError, bishkek_today
from services.expense_service import ExpenseService
from services.formatters import TextFormatter


class ExpenseBotTests(unittest.TestCase):
    # времення база sqlite
    def setUp(self) -> None:
        self._tmp_dir = tempfile.TemporaryDirectory()
        self.db_path = str(Path(self._tmp_dir.name) / "test_expenses.db")
        self.db = DatabaseManager(self.db_path)
        self.service = ExpenseService(self.db)
        self.user_id = 1001

    def tearDown(self) -> None:
        self._tmp_dir.cleanup()

    def test_1_add_expense_and_category(self) -> None:
        cats = self.service.list_categories(self.user_id)
        food = next(c for c in cats if c.name == "еда")

        created = self.service.add_expense(
            user_id=self.user_id,
            category_id=food.id or 0,
            amount="250.5",
            spent_at="08.12.2026",
            note="обед в столовой",
        )
        self.assertIsNotNone(created.id)
        self.assertEqual(created.amount, Decimal("250.50"))
        self.assertEqual(created.amount_tiyin, 25050)
        self.assertEqual(created.category_name, "еда")
        self.assertEqual(created.spent_at, date(2026, 12, 8))

        custom = self.service.create_category(self.user_id, "Подписки")
        self.assertEqual(custom.name, "подписки")

    def test_2_search_filter_and_sort(self) -> None:
        cats = {c.name: c.id for c in self.service.list_categories(self.user_id)}
        today = date(2026, 12, 8)

        self.service.add_expense(self.user_id, cats["еда"] or 0, 300, today, "Кофе и сэндвич")
        self.service.add_expense(
            self.user_id, cats["транспорт"] or 0, 1200, today - timedelta(days=3), "такси"
        )
        self.service.add_expense(
            self.user_id, cats["еда"] or 0, 150, today - timedelta(days=20), "чай"
        )

        found, total = self.service.list_expenses(self.user_id, search_text="кофе")
        self.assertEqual(total, 1)
        self.assertEqual(found[0].note, "Кофе и сэндвич")

        week_items, week_total = self.service.list_expenses(
            self.user_id, period="week", sort_by="amount_desc", today=today
        )
        self.assertEqual(week_total, 2)
        self.assertEqual(week_items[0].amount, Decimal("1200.00"))

    # проверка обрабокти некорректных пользовательских данных
    def test_3_invalid_input_validation(self) -> None:
        cats = self.service.list_categories(self.user_id)
        cat_id = cats[0].id or 0

        bad_amounts = (
            "-100",
            "0",
            "много",
            "",
            "100000000.01",
            "999999999999",
            "150.555",
            "10.1234",
            "0.001",
        )
        for bad_amount in bad_amounts:
            with self.assertRaises(ValidationError):
                self.service.add_expense(self.user_id, cat_id, bad_amount, "08.12.2026")

        for bad_date in ("32.12.2026", "2026/12/08", "вчера"):
            with self.assertRaises(ValidationError):
                self.service.add_expense(self.user_id, cat_id, 100, bad_date)

        with self.assertRaises(ValidationError):
            self.service.create_category(self.user_id, "а")

    def test_4_update_and_delete_expense(self) -> None:
        cats = {c.name: c.id for c in self.service.list_categories(self.user_id)}
        created = self.service.add_expense(
            self.user_id, cats["еда"] or 0, 500, "08.12.2026", "завтрак"
        )
        expense_id = created.id or 0

        updated = self.service.update_expense(
            self.user_id,
            expense_id,
            category_id=cats["транспорт"],
            amount=650.5,
            note="поездка",
        )
        self.assertEqual(updated.amount, Decimal("650.50"))
        self.assertEqual(updated.category_name, "транспорт")
        self.assertEqual(updated.note, "поездка")

        self.assertTrue(self.service.delete_expense(self.user_id, expense_id))
        self.assertIsNone(self.service.get_expense(self.user_id, expense_id))

    # проверка сохранности записей после переподключения к sqlite
    def test_5_persistence_and_reload(self) -> None:
        cats = self.service.list_categories(self.user_id)
        created = self.service.add_expense(
            self.user_id, cats[0].id or 0, "1500.5", "08.12.2026", "проверка бд"
        )

        reopened_db = DatabaseManager(self.db_path)
        reopened_service = ExpenseService(reopened_db)
        loaded = reopened_service.get_expense(self.user_id, created.id or 0)

        self.assertIsNotNone(loaded)
        self.assertEqual(loaded.amount, Decimal("1500.50"))
        self.assertEqual(loaded.note, "проверка бд")

    def test_6_statistics_and_formatting(self) -> None:
        cats = {c.name: c.id for c in self.service.list_categories(self.user_id)}
        today = date(2026, 12, 8)
        self.service.add_expense(self.user_id, cats["еда"] or 0, 200, today)
        self.service.add_expense(
            self.user_id, cats["транспорт"] or 0, 300, today - timedelta(days=4)
        )
        self.service.add_expense(
            self.user_id, cats["жильё"] or 0, 1000, today - timedelta(days=15)
        )
        self.service.add_expense(
            self.user_id, cats["прочее"] or 0, 500, today - timedelta(days=40)
        )

        stats = self.service.get_statistics(self.user_id, breakdown_period="month", today=today)
        self.assertEqual(stats.day, Decimal("200.00"))
        self.assertEqual(stats.week, Decimal("500.00"))
        self.assertEqual(stats.month, Decimal("1500.00"))
        self.assertEqual(stats.all_time, Decimal("2000.00"))

        fmt = TextFormatter("сом")
        self.assertEqual(fmt.format_amount(Decimal("1500.50")), "1 500.5 сом")
        self.assertEqual(fmt.format_amount(Decimal("1500.00")), "1 500 сом")

    def test_7_demo_data_and_category_deletion(self) -> None:
        added_first = self.service.load_demo_data(self.user_id, today=date(2026, 12, 8))
        added_second = self.service.load_demo_data(self.user_id, today=date(2026, 12, 8))
        self.assertEqual(added_first, 8)
        self.assertEqual(added_second, 0)

        custom = self.service.create_category(self.user_id, "хобби")
        item = self.service.add_expense(self.user_id, custom.id or 0, 900, "08.12.2026")
        self.assertTrue(self.service.delete_category(self.user_id, custom.id or 0))

        reloaded = self.service.get_expense(self.user_id, item.id or 0)
        self.assertIsNotNone(reloaded)
        self.assertEqual(reloaded.category_name, "прочее")

    def test_8_user_isolation_and_security(self) -> None:
        other_user = 2002
        cats_a = {c.name: c.id for c in self.service.list_categories(self.user_id)}
        cats_b = {c.name: c.id for c in self.service.list_categories(other_user)}

        rec_a = self.service.add_expense(
            self.user_id, cats_a["еда"] or 0, "350.25", "08.12.2026", "личный расход"
        )
        self.service.add_expense(
            other_user, cats_b["еда"] or 0, "999.00", "08.12.2026", "чужой расход"
        )

        self.assertIsNone(self.service.get_expense(other_user, rec_a.id or 0))
        self.assertFalse(self.service.delete_expense(other_user, rec_a.id or 0))
        with self.assertRaises(ValidationError):
            self.service.update_expense(other_user, rec_a.id or 0, amount="1")
        with self.assertRaises(ValidationError):
            self.service.add_expense(other_user, cats_a["еда"] or 0, "100", "08.12.2026")

        _, total_inj = self.service.list_expenses(
            self.user_id, search_text="' OR 1=1 --"
        )
        self.assertEqual(total_inj, 0)

        still_a = self.service.get_expense(self.user_id, rec_a.id or 0)
        self.assertIsNotNone(still_a)
        self.assertEqual(still_a.amount, Decimal("350.25"))

    def test_9_concurrent_multi_user_access(self) -> None:
        user_ids = [3001, 3002, 3003, 3004]

        def worker(uid: int) -> None:
            cats = self.service.list_categories(uid)
            cat_id = cats[0].id or 0
            for idx in range(5):
                self.service.add_expense(
                    uid, cat_id, Decimal("100.10") + idx, "08.12.2026", f"u{uid}-{idx}"
                )

        with ThreadPoolExecutor(max_workers=4) as pool:
            futures = [pool.submit(worker, uid) for uid in user_ids]
            for fut in futures:
                fut.result()

        for uid in user_ids:
            items, total = self.service.list_expenses(uid, page_size=10)
            self.assertEqual(total, 5)
            self.assertTrue(all(item.user_id == uid for item in items))
            stats = self.service.get_statistics(uid, today=date(2026, 12, 8))
            self.assertEqual(stats.all_time, Decimal("510.50"))

    def test_10_bishkek_timezone_midnight_rollover(self) -> None:
        cats = self.service.list_categories(self.user_id)
        before_midnight_utc = datetime(2026, 12, 8, 17, 59, tzinfo=timezone.utc)
        after_midnight_utc = datetime(2026, 12, 8, 18, 1, tzinfo=timezone.utc)

        day_before = bishkek_today(before_midnight_utc)
        day_after = bishkek_today(after_midnight_utc)
        self.assertEqual(day_before, date(2026, 12, 8))
        self.assertEqual(day_after, date(2026, 12, 9))

        self.service.add_expense(self.user_id, cats[0].id or 0, "450", day_before)
        stats_before = self.service.get_statistics(self.user_id, today=day_before)
        stats_after = self.service.get_statistics(self.user_id, today=day_after)
        self.assertEqual(stats_before.day, Decimal("450.00"))
        self.assertEqual(stats_after.day, Decimal("0.00"))
        self.assertEqual(stats_after.week, Decimal("450.00"))

    def test_11_decimal_precision_tiyins(self) -> None:
        cats = self.service.list_categories(self.user_id)
        cat_id = cats[0].id or 0
        for value in ("0.1", "0.2", "100.15", "200.85"):
            self.service.add_expense(self.user_id, cat_id, value, "08.12.2026")

        stats = self.service.get_statistics(self.user_id, today=date(2026, 12, 8))
        self.assertEqual(stats.all_time, Decimal("301.30"))

    def test_12_backup_and_restore_database(self) -> None:
        cats = self.service.list_categories(self.user_id)
        self.service.add_expense(self.user_id, cats[0].id or 0, "777.77", "08.12.2026", "до бэкапа")

        backup_file = str(Path(self._tmp_dir.name) / "backups" / "expenses_backup.db")
        self.db.backup_database(backup_file)

        self.service.clear_expenses(self.user_id)
        self.assertEqual(self.service.list_expenses(self.user_id)[1], 0)

        self.db.restore_database(backup_file)
        items, total = self.service.list_expenses(self.user_id)
        self.assertEqual(total, 1)
        self.assertEqual(items[0].amount, Decimal("777.77"))

    def test_13_double_click_save_prevention(self) -> None:
        cats = self.service.list_categories(self.user_id)
        storage = MemoryStorage()
        key = StorageKey(bot_id=1, chat_id=self.user_id, user_id=self.user_id)
        state = FSMContext(storage=storage, key=key)
        lock = asyncio.Lock()

        async def scenario() -> tuple[object, object]:
            await state.update_data(
                add_cat_id=cats[0].id or 0,
                add_amount="500.00",
                add_date="2026-12-08",
                add_pending=True,
            )
            return await asyncio.gather(
                save_pending_expense(self.service, state, self.user_id, "", lock),
                save_pending_expense(self.service, state, self.user_id, "", lock),
            )

        first, second = asyncio.run(scenario())
        created_count = sum(1 for res in (first, second) if res is not None)
        self.assertEqual(created_count, 1)
        self.assertEqual(self.service.list_expenses(self.user_id)[1], 1)


if __name__ == "__main__":
    unittest.main()
