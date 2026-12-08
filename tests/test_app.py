from datetime import date, timedelta
from pathlib import Path
import tempfile
import unittest

from database.db import DatabaseManager
from models.entities import ValidationError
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
        self.assertEqual(created.amount, 250.5)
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
        self.assertEqual(week_items[0].amount, 1200)

    # проверка обрабокти некорректных пользовательских данных
    def test_3_invalid_input_validation(self) -> None:
        cats = self.service.list_categories(self.user_id)
        cat_id = cats[0].id or 0

        for bad_amount in ("-100", "0", "много", ""):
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
        self.assertEqual(updated.amount, 650.5)
        self.assertEqual(updated.category_name, "транспорт")
        self.assertEqual(updated.note, "поездка")

        self.assertTrue(self.service.delete_expense(self.user_id, expense_id))
        self.assertIsNone(self.service.get_expense(self.user_id, expense_id))

    # проверка сохранности записей после переподключения к sqlite
    def test_5_persistence_and_reload(self) -> None:
        cats = self.service.list_categories(self.user_id)
        created = self.service.add_expense(
            self.user_id, cats[0].id or 0, 1500.5, "08.12.2026", "проверка бд"
        )

        reopened_db = DatabaseManager(self.db_path)
        reopened_service = ExpenseService(reopened_db)
        loaded = reopened_service.get_expense(self.user_id, created.id or 0)

        self.assertIsNotNone(loaded)
        self.assertEqual(loaded.amount, 1500.5)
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
        self.assertEqual(stats.day, 200.0)
        self.assertEqual(stats.week, 500.0)
        self.assertEqual(stats.month, 1500.0)
        self.assertEqual(stats.all_time, 2000.0)

        fmt = TextFormatter("сом")
        self.assertEqual(fmt.format_amount(1500.5), "1 500.5 сом")
        self.assertEqual(fmt.format_amount(1500.0), "1 500 сом")

    def test_7_demo_data_and_category_deletion(self) -> None:
        added = self.service.load_demo_data(self.user_id, today=date(2026, 12, 8))
        self.assertEqual(added, 8)

        custom = self.service.create_category(self.user_id, "хобби")
        item = self.service.add_expense(self.user_id, custom.id or 0, 900, "08.12.2026")
        self.assertTrue(self.service.delete_category(self.user_id, custom.id or 0))

        reloaded = self.service.get_expense(self.user_id, item.id or 0)
        self.assertIsNotNone(reloaded)
        self.assertEqual(reloaded.category_name, "прочее")


if __name__ == "__main__":
    unittest.main()
