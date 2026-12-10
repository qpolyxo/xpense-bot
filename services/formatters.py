from datetime import date
from decimal import Decimal
import html

from models.entities import Category, Expense, PeriodStats

PERIOD_LABELS = {
    "all": "всё время",
    "month": "30 дней",
    "week": "7 дней",
    "day": "день",
}

SORT_LABELS = {
    "date_desc": "сначала новые",
    "date_asc": "сначала старые",
    "amount_desc": "сначала дорогие",
    "amount_asc": "сначала дешёвые",
}


class TextFormatter:
    def __init__(self, currency: str = "сом") -> None:
        self._currency = currency

    # форматирование суммы с пробелами и отбрасыванием лишних нулей
    def format_amount(self, amount: Decimal | float | int) -> str:
        text = f"{amount:,.2f}".replace(",", " ").rstrip("0").rstrip(".")
        return f"{text} {self._currency}"

    @staticmethod
    def format_date(value: date) -> str:
        return value.strftime("%d.%m.%Y")

    def main_menu(self, stats: PeriodStats) -> str:
        return (
            "<b>Главное меню</b>\n"
            "---------------\n"
            f"расходы за день: <code>{self.format_amount(stats.day)}</code>\n"
            f"расходы за 30 дней: <code>{self.format_amount(stats.month)}</code>\n\n"
            "выберите действие:"
        )

    def statistics(self, stats: PeriodStats, breakdown_period: str) -> str:
        period_name = PERIOD_LABELS.get(breakdown_period, "30 дней")
        lines = [
            "<b>Статистика</b>",
            "---------------",
            f"за всё время: <code>{self.format_amount(stats.all_time)}</code>",
            "",
            f"за 30 дней: <code>{self.format_amount(stats.month)}</code>",
            f"за 7 дней: <code>{self.format_amount(stats.week)}</code>",
            f"за день: <code>{self.format_amount(stats.day)}</code>",
            "",
            f"<b>По категориям</b> ({period_name})",
            "---------------",
        ]
        if not stats.by_category:
            lines.append("данных за выбранный период нет")
        else:
            for name, total, percent in stats.by_category:
                safe_name = html.escape(name)
                lines.append(
                    f"- {safe_name}: <code>{self.format_amount(total)}</code> ({percent}%)"
                )
        return "\n".join(lines)

    # сборка экрана списка расходов с активными фильтрами
    def expense_list(
        self,
        expenses: list[Expense],
        total_count: int,
        period: str,
        sort_by: str,
        category_name: str | None,
        page: int,
        total_pages: int,
    ) -> str:
        period_name = PERIOD_LABELS.get(period, "всё время")
        sort_name = SORT_LABELS.get(sort_by, "сначала новые")
        cat_label = html.escape(category_name) if category_name else "все"

        lines = [
            "<b>Список расходов</b>",
            "---------------",
            f"период: <code>{period_name}</code> | категория: <code>{cat_label}</code>",
            f"сортировка: <code>{sort_name}</code>",
            f"найдено записей: <code>{total_count}</code> (стр. {page}/{total_pages})",
            "",
        ]
        if not expenses:
            lines.append("записей по заданным условиям нет")
        else:
            for item in expenses:
                safe_cat = html.escape(item.category_name)
                note_part = f" | {html.escape(item.note)}" if item.note else ""
                lines.append(
                    f"- <code>{self.format_amount(item.amount)}</code> "
                    f"| {safe_cat} | {self.format_date(item.spent_at)}{note_part}"
                )
        return "\n".join(lines)

    def search_results(self, query: str, expenses: list[Expense], total_count: int) -> str:
        safe_query = html.escape(query)
        lines = [
            "<b>Поиск расходов</b>",
            "---------------",
            f"запрос: <code>{safe_query}</code>",
            f"найдено: <code>{total_count}</code>",
            "",
        ]
        if not expenses:
            lines.append("совпадений не найдено")
        else:
            for item in expenses:
                safe_cat = html.escape(item.category_name)
                note_part = f" | {html.escape(item.note)}" if item.note else ""
                lines.append(
                    f"- <code>{self.format_amount(item.amount)}</code> "
                    f"| {safe_cat} | {self.format_date(item.spent_at)}{note_part}"
                )
        return "\n".join(lines)

    def expense_card(self, item: Expense) -> str:
        safe_cat = html.escape(item.category_name)
        safe_note = html.escape(item.note) if item.note else "без комментария"
        return (
            "<b>Карточка расхода</b>\n"
            "---------------\n"
            f"сумма: <code>{self.format_amount(item.amount)}</code>\n"
            f"категория: <code>{safe_cat}</code>\n"
            f"дата: <code>{self.format_date(item.spent_at)}</code>\n"
            f"комментарий: {safe_note}"
        )

    def expense_added(self, item: Expense) -> str:
        safe_cat = html.escape(item.category_name)
        note_part = f"\nкомментарий: {html.escape(item.note)}" if item.note else ""
        return (
            "<b>Расход добавлен</b>\n"
            "---------------\n"
            f"сумма: <code>{self.format_amount(item.amount)}</code>\n"
            f"категория: <code>{safe_cat}</code>\n"
            f"дата: <code>{self.format_date(item.spent_at)}</code>"
            f"{note_part}"
        )

    def categories_screen(self, categories: list[Category]) -> str:
        lines = [
            "<b>Категории</b>",
            "---------------",
        ]
        for cat in categories:
            safe_name = html.escape(cat.name)
            mark = " [базовая]" if cat.is_default else ""
            lines.append(f"- {safe_name}{mark}")
        lines.append("")
        lines.append("базовые категории удалить нельзя")
        return "\n".join(lines)
