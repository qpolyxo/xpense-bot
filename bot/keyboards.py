from aiogram.filters.callback_data import CallbackData
from aiogram.types import InlineKeyboardButton, InlineKeyboardMarkup
from aiogram.utils.keyboard import InlineKeyboardBuilder

from models.entities import Category, Expense


class MenuCb(CallbackData, prefix="m"):
    action: str


class ListCb(CallbackData, prefix="l"):
    action: str
    page: int = 1
    cat_id: int = 0


class ExpenseCb(CallbackData, prefix="e"):
    action: str
    expense_id: int
    field: str = ""
    cat_id: int = 0


class AddCatCb(CallbackData, prefix="ac"):
    cat_id: int


class StatsCb(CallbackData, prefix="s"):
    period: str


class CatCb(CallbackData, prefix="c"):
    action: str
    cat_id: int = 0


class DemoCb(CallbackData, prefix="d"):
    action: str


# клавиатура главного меню с короткими подписями
def main_menu_kb() -> InlineKeyboardMarkup:
    builder = InlineKeyboardBuilder()
    builder.button(text="+ расход", callback_data=MenuCb(action="add"))
    builder.button(text="список", callback_data=MenuCb(action="list"))
    builder.button(text="статистика", callback_data=MenuCb(action="stats"))
    builder.button(text="поиск", callback_data=MenuCb(action="search"))
    builder.button(text="категории", callback_data=MenuCb(action="cats"))
    builder.button(text="демо", callback_data=MenuCb(action="demo"))
    builder.adjust(2, 2, 2)
    return builder.as_markup()


def cancel_kb(back_action: str = "home") -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [InlineKeyboardButton(text="отмена", callback_data=MenuCb(action=back_action).pack())]
        ]
    )


def date_step_kb() -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [InlineKeyboardButton(text="сегодня", callback_data=MenuCb(action="add_today").pack())],
            [InlineKeyboardButton(text="отмена", callback_data=MenuCb(action="home").pack())],
        ]
    )


def note_step_kb() -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [InlineKeyboardButton(text="пропустить", callback_data=MenuCb(action="add_skip_note").pack())],
            [InlineKeyboardButton(text="отмена", callback_data=MenuCb(action="home").pack())],
        ]
    )


def add_done_kb() -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [
                InlineKeyboardButton(text="+ еще", callback_data=MenuCb(action="add").pack()),
                InlineKeyboardButton(text="список", callback_data=MenuCb(action="list").pack()),
            ],
            [InlineKeyboardButton(text="меню", callback_data=MenuCb(action="home").pack())],
        ]
    )


def choose_category_for_add_kb(categories: list[Category]) -> InlineKeyboardMarkup:
    builder = InlineKeyboardBuilder()
    for cat in categories:
        builder.button(text=cat.name, callback_data=AddCatCb(cat_id=cat.id or 0))
    builder.adjust(2)
    builder.row(InlineKeyboardButton(text="отмена", callback_data=MenuCb(action="home").pack()))
    return builder.as_markup()


# клавиатура списка с открытием карточек, фильтрацией и пагинацией
def expense_list_kb(
    expenses: list[Expense],
    page: int,
    total_pages: int,
) -> InlineKeyboardMarkup:
    builder = InlineKeyboardBuilder()
    for item in expenses:
        amount_text = f"{item.amount:,.2f}".replace(",", " ").rstrip("0").rstrip(".")
        short_date = item.spent_at.strftime("%d.%m")
        builder.row(
            InlineKeyboardButton(
                text=f"{amount_text} сом | {item.category_name} | {short_date}",
                callback_data=ExpenseCb(action="view", expense_id=item.id or 0).pack(),
            )
        )

    nav_buttons: list[InlineKeyboardButton] = []
    if page > 1:
        nav_buttons.append(
            InlineKeyboardButton(
                text="< пред",
                callback_data=ListCb(action="page", page=page - 1).pack(),
            )
        )
    if page < total_pages:
        nav_buttons.append(
            InlineKeyboardButton(
                text="след >",
                callback_data=ListCb(action="page", page=page + 1).pack(),
            )
        )
    if nav_buttons:
        builder.row(*nav_buttons)

    builder.row(
        InlineKeyboardButton(text="период", callback_data=ListCb(action="period").pack()),
        InlineKeyboardButton(text="сорт", callback_data=ListCb(action="sort").pack()),
        InlineKeyboardButton(text="категория", callback_data=ListCb(action="cat_menu").pack()),
    )
    builder.row(
        InlineKeyboardButton(text="сброс", callback_data=ListCb(action="reset").pack()),
        InlineKeyboardButton(text="меню", callback_data=MenuCb(action="home").pack()),
    )
    return builder.as_markup()


def list_category_filter_kb(categories: list[Category]) -> InlineKeyboardMarkup:
    builder = InlineKeyboardBuilder()
    builder.row(
        InlineKeyboardButton(
            text="все категории",
            callback_data=ListCb(action="set_cat", cat_id=0).pack(),
        )
    )
    for cat in categories:
        builder.button(
            text=cat.name,
            callback_data=ListCb(action="set_cat", cat_id=cat.id or 0),
        )
    builder.adjust(1, *[2] * ((len(categories) + 1) // 2))
    builder.row(
        InlineKeyboardButton(text="назад", callback_data=ListCb(action="page", page=1).pack())
    )
    return builder.as_markup()


def search_results_kb(expenses: list[Expense]) -> InlineKeyboardMarkup:
    builder = InlineKeyboardBuilder()
    for item in expenses:
        amount_text = f"{item.amount:,.2f}".replace(",", " ").rstrip("0").rstrip(".")
        short_date = item.spent_at.strftime("%d.%m")
        builder.row(
            InlineKeyboardButton(
                text=f"{amount_text} сом | {item.category_name} | {short_date}",
                callback_data=ExpenseCb(action="view", expense_id=item.id or 0).pack(),
            )
        )
    builder.row(
        InlineKeyboardButton(text="новый поиск", callback_data=MenuCb(action="search").pack()),
        InlineKeyboardButton(text="меню", callback_data=MenuCb(action="home").pack()),
    )
    return builder.as_markup()


def expense_card_kb(expense_id: int) -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [
                InlineKeyboardButton(
                    text="изменить",
                    callback_data=ExpenseCb(action="edit_menu", expense_id=expense_id).pack(),
                ),
                InlineKeyboardButton(
                    text="удалить",
                    callback_data=ExpenseCb(action="del_ask", expense_id=expense_id).pack(),
                ),
            ],
            [
                InlineKeyboardButton(text="к списку", callback_data=MenuCb(action="list").pack()),
                InlineKeyboardButton(text="меню", callback_data=MenuCb(action="home").pack()),
            ],
        ]
    )


def delete_confirm_kb(expense_id: int) -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [
                InlineKeyboardButton(
                    text="да, удалить",
                    callback_data=ExpenseCb(action="del_yes", expense_id=expense_id).pack(),
                ),
                InlineKeyboardButton(
                    text="отмена",
                    callback_data=ExpenseCb(action="view", expense_id=expense_id).pack(),
                ),
            ]
        ]
    )


def edit_fields_kb(expense_id: int) -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [
                InlineKeyboardButton(
                    text="сумма",
                    callback_data=ExpenseCb(
                        action="edit_field", expense_id=expense_id, field="amount"
                    ).pack(),
                ),
                InlineKeyboardButton(
                    text="категория",
                    callback_data=ExpenseCb(
                        action="edit_field", expense_id=expense_id, field="category"
                    ).pack(),
                ),
            ],
            [
                InlineKeyboardButton(
                    text="дата",
                    callback_data=ExpenseCb(
                        action="edit_field", expense_id=expense_id, field="date"
                    ).pack(),
                ),
                InlineKeyboardButton(
                    text="комментарий",
                    callback_data=ExpenseCb(
                        action="edit_field", expense_id=expense_id, field="note"
                    ).pack(),
                ),
            ],
            [
                InlineKeyboardButton(
                    text="назад",
                    callback_data=ExpenseCb(action="view", expense_id=expense_id).pack(),
                )
            ],
        ]
    )


def edit_category_kb(expense_id: int, categories: list[Category]) -> InlineKeyboardMarkup:
    builder = InlineKeyboardBuilder()
    for cat in categories:
        builder.button(
            text=cat.name,
            callback_data=ExpenseCb(
                action="set_cat", expense_id=expense_id, cat_id=cat.id or 0
            ),
        )
    builder.adjust(2)
    builder.row(
        InlineKeyboardButton(
            text="назад",
            callback_data=ExpenseCb(action="edit_menu", expense_id=expense_id).pack(),
        )
    )
    return builder.as_markup()


def stats_kb() -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [
                InlineKeyboardButton(text="день", callback_data=StatsCb(period="day").pack()),
                InlineKeyboardButton(text="7 дней", callback_data=StatsCb(period="week").pack()),
                InlineKeyboardButton(text="30 дней", callback_data=StatsCb(period="month").pack()),
                InlineKeyboardButton(text="всё", callback_data=StatsCb(period="all").pack()),
            ],
            [InlineKeyboardButton(text="меню", callback_data=MenuCb(action="home").pack())],
        ]
    )


def categories_kb(categories: list[Category]) -> InlineKeyboardMarkup:
    builder = InlineKeyboardBuilder()
    builder.row(
        InlineKeyboardButton(text="+ добавить", callback_data=CatCb(action="add").pack())
    )
    custom = [cat for cat in categories if not cat.is_default]
    for cat in custom:
        builder.button(
            text=f"- {cat.name}",
            callback_data=CatCb(action="del", cat_id=cat.id or 0),
        )
    if custom:
        builder.adjust(1, *[2] * ((len(custom) + 1) // 2))
    builder.row(InlineKeyboardButton(text="меню", callback_data=MenuCb(action="home").pack()))
    return builder.as_markup()


def demo_kb() -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [
                InlineKeyboardButton(
                    text="загрузить демо", callback_data=DemoCb(action="load").pack()
                ),
                InlineKeyboardButton(
                    text="очистить всё", callback_data=DemoCb(action="clear_ask").pack()
                ),
            ],
            [InlineKeyboardButton(text="меню", callback_data=MenuCb(action="home").pack())],
        ]
    )


def demo_clear_confirm_kb() -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [
                InlineKeyboardButton(
                    text="да, очистить", callback_data=DemoCb(action="clear_yes").pack()
                ),
                InlineKeyboardButton(
                    text="отмена", callback_data=MenuCb(action="demo").pack()
                ),
            ]
        ]
    )
