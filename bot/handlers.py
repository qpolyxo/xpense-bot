import asyncio
from decimal import Decimal
import math

from aiogram import Bot, F, Router
from aiogram.exceptions import TelegramBadRequest
from aiogram.filters import CommandStart
from aiogram.fsm.context import FSMContext
from aiogram.types import CallbackQuery, InlineKeyboardMarkup, Message

from bot.keyboards import (
    AddCatCb,
    CatCb,
    DemoCb,
    ExpenseCb,
    ListCb,
    MenuCb,
    StatsCb,
    add_done_kb,
    cancel_kb,
    categories_kb,
    choose_category_for_add_kb,
    date_step_kb,
    delete_confirm_kb,
    demo_clear_confirm_kb,
    demo_kb,
    edit_category_kb,
    edit_fields_kb,
    expense_card_kb,
    expense_list_kb,
    list_category_filter_kb,
    main_menu_kb,
    note_step_kb,
    search_results_kb,
    stats_kb,
)
from bot.states import AddExpenseState, CategoryState, EditExpenseState, SearchState
from models.entities import Expense, ValidationError, bishkek_today
from services.expense_service import ExpenseService
from services.formatters import TextFormatter

PERIOD_CYCLE = ("all", "day", "week", "month")
SORT_CYCLE = ("date_desc", "date_asc", "amount_desc", "amount_asc")
PAGE_SIZE = 5


# однократное сохранение расхода под блокировкой для защиты от двойного нажатия
async def save_pending_expense(
    service: ExpenseService,
    state: FSMContext,
    user_id: int,
    note: str,
    lock: asyncio.Lock,
) -> Expense | None:
    async with lock:
        data = await state.get_data()
        if not data.get("add_pending"):
            return None
        created = service.add_expense(
            user_id=user_id,
            category_id=data["add_cat_id"],
            amount=data["add_amount"],
            spent_at=data["add_date"],
            note=note,
        )
        await state.update_data(add_pending=False)
        await state.set_state(None)
        return created


def build_router(service: ExpenseService, fmt: TextFormatter) -> Router:
    router = Router()
    user_locks: dict[int, asyncio.Lock] = {}

    def get_user_lock(user_id: int) -> asyncio.Lock:
        lock = user_locks.get(user_id)
        if lock is None:
            lock = asyncio.Lock()
            user_locks[user_id] = lock
        return lock

    # обновление активного сообщения бота для поддержания чистого чата
    async def render_panel(
        bot: Bot,
        chat_id: int,
        state: FSMContext,
        text: str,
        reply_markup: InlineKeyboardMarkup,
        message_id: int | None = None,
    ) -> None:
        data = await state.get_data()
        target_id = message_id or data.get("menu_msg_id")
        if target_id:
            try:
                await bot.edit_message_text(
                    chat_id=chat_id,
                    message_id=target_id,
                    text=text,
                    reply_markup=reply_markup,
                )
                await state.update_data(menu_msg_id=target_id)
                return
            except TelegramBadRequest as exc:
                if "message is not modified" in str(exc).lower():
                    return
        sent = await bot.send_message(chat_id=chat_id, text=text, reply_markup=reply_markup)
        await state.update_data(menu_msg_id=sent.message_id)

    async def safe_delete_user_msg(message: Message) -> None:
        try:
            await message.delete()
        except TelegramBadRequest:
            pass

    async def show_main_menu(
        bot: Bot, chat_id: int, user_id: int, state: FSMContext, msg_id: int | None = None
    ) -> None:
        await state.set_state(None)
        stats = service.get_statistics(user_id)
        await render_panel(bot, chat_id, state, fmt.main_menu(stats), main_menu_kb(), msg_id)

    async def render_list_screen(
        bot: Bot, chat_id: int, user_id: int, state: FSMContext, msg_id: int | None = None
    ) -> None:
        data = await state.get_data()
        period = data.get("list_period", "all")
        sort_by = data.get("list_sort", "date_desc")
        cat_id = data.get("list_cat_id")
        page = data.get("list_page", 1)

        items, total = service.list_expenses(
            user_id=user_id,
            period=period,
            category_id=cat_id,
            sort_by=sort_by,
            page=page,
            page_size=PAGE_SIZE,
        )
        total_pages = max(1, math.ceil(total / PAGE_SIZE))
        if page > total_pages:
            page = total_pages
            await state.update_data(list_page=page)
            items, total = service.list_expenses(
                user_id=user_id,
                period=period,
                category_id=cat_id,
                sort_by=sort_by,
                page=page,
                page_size=PAGE_SIZE,
            )

        cat_name = None
        if cat_id:
            cat = service.get_category(user_id, cat_id)
            cat_name = cat.name if cat else None

        text = fmt.expense_list(items, total, period, sort_by, cat_name, page, total_pages)
        await render_panel(
            bot, chat_id, state, text, expense_list_kb(items, page, total_pages), msg_id
        )

    @router.message(CommandStart())
    async def cmd_start(message: Message, state: FSMContext) -> None:
        if not message.from_user or not message.bot:
            return
        await state.clear()
        stats = service.get_statistics(message.from_user.id)
        sent = await message.answer(fmt.main_menu(stats), reply_markup=main_menu_kb())
        await state.update_data(menu_msg_id=sent.message_id)

    @router.callback_query(MenuCb.filter(F.action == "home"))
    async def cb_home(callback: CallbackQuery, state: FSMContext) -> None:
        if not callback.message or not callback.bot:
            return
        await callback.answer()
        await show_main_menu(
            callback.bot,
            callback.message.chat.id,
            callback.from_user.id,
            state,
            callback.message.message_id,
        )

    @router.callback_query(MenuCb.filter(F.action == "add"))
    async def cb_add_start(callback: CallbackQuery, state: FSMContext) -> None:
        if not callback.message or not callback.bot:
            return
        await callback.answer()
        await state.set_state(AddExpenseState.amount)
        await state.update_data(menu_msg_id=callback.message.message_id)
        text = (
            "<b>Добавление расхода</b>\n"
            "---------------\n"
            "шаг 1/4: введите сумму в сомах (пример: 250 или 150.5)"
        )
        await render_panel(
            callback.bot,
            callback.message.chat.id,
            state,
            text,
            cancel_kb(),
            callback.message.message_id,
        )

    @router.message(AddExpenseState.amount)
    async def msg_add_amount(message: Message, state: FSMContext) -> None:
        if not message.from_user or not message.bot:
            return
        await safe_delete_user_msg(message)
        try:
            probe = Expense(
                user_id=message.from_user.id,
                category_id=1,
                amount=message.text or "",
                spent_at=bishkek_today(),
            )
        except ValidationError as exc:
            text = (
                "<b>Ошибка</b>\n"
                "---------------\n"
                f"{exc}"
            )
            await render_panel(
                message.bot, message.chat.id, state, text, cancel_kb()
            )
            return

        await state.update_data(add_amount=str(probe.amount), add_pending=False)
        await state.set_state(AddExpenseState.category)
        categories = service.list_categories(message.from_user.id)
        text = (
            "<b>Добавление расхода</b>\n"
            "---------------\n"
            f"сумма: <code>{fmt.format_amount(probe.amount)}</code>\n"
            "шаг 2/4: выберите категорию"
        )
        await render_panel(
            message.bot,
            message.chat.id,
            state,
            text,
            choose_category_for_add_kb(categories),
        )

    @router.callback_query(AddExpenseState.category, AddCatCb.filter())
    async def cb_add_category(
        callback: CallbackQuery, callback_data: AddCatCb, state: FSMContext
    ) -> None:
        if not callback.message or not callback.bot:
            return
        cat = service.get_category(callback.from_user.id, callback_data.cat_id)
        if cat is None:
            await callback.answer("категория не найдена", show_alert=True)
            return
        await callback.answer()
        await state.update_data(add_cat_id=cat.id, add_cat_name=cat.name)
        await state.set_state(AddExpenseState.spent_at)
        data = await state.get_data()
        amount_val = Decimal(data["add_amount"])
        text = (
            "<b>Добавление расхода</b>\n"
            "---------------\n"
            f"сумма: <code>{fmt.format_amount(amount_val)}</code>\n"
            f"категория: <code>{cat.name}</code>\n"
            "шаг 3/4: нажмите 'сегодня' или введите дату (пример: 08.12.2026)"
        )
        await render_panel(
            callback.bot,
            callback.message.chat.id,
            state,
            text,
            date_step_kb(),
            callback.message.message_id,
        )

    @router.callback_query(AddExpenseState.spent_at, MenuCb.filter(F.action == "add_today"))
    async def cb_add_today(callback: CallbackQuery, state: FSMContext) -> None:
        if not callback.message or not callback.bot:
            return
        await callback.answer()
        today = bishkek_today()
        await state.update_data(add_date=today.isoformat(), add_pending=True)
        await state.set_state(AddExpenseState.note)
        data = await state.get_data()
        amount_val = Decimal(data["add_amount"])
        text = (
            "<b>Добавление расхода</b>\n"
            "---------------\n"
            f"сумма: <code>{fmt.format_amount(amount_val)}</code>\n"
            f"категория: <code>{data['add_cat_name']}</code>\n"
            f"дата: <code>{fmt.format_date(today)}</code>\n"
            "шаг 4/4: введите комментарий или нажмите 'пропустить'"
        )
        await render_panel(
            callback.bot,
            callback.message.chat.id,
            state,
            text,
            note_step_kb(),
            callback.message.message_id,
        )

    @router.message(AddExpenseState.spent_at)
    async def msg_add_date(message: Message, state: FSMContext) -> None:
        if not message.from_user or not message.bot:
            return
        await safe_delete_user_msg(message)
        try:
            probe = Expense(
                user_id=message.from_user.id,
                category_id=1,
                amount=1,
                spent_at=message.text or "",
            )
        except ValidationError as exc:
            text = (
                "<b>Ошибка</b>\n"
                "---------------\n"
                f"{exc}"
            )
            await render_panel(
                message.bot, message.chat.id, state, text, date_step_kb()
            )
            return

        await state.update_data(add_date=probe.spent_at.isoformat(), add_pending=True)
        await state.set_state(AddExpenseState.note)
        data = await state.get_data()
        amount_val = Decimal(data["add_amount"])
        text = (
            "<b>Добавление расхода</b>\n"
            "---------------\n"
            f"сумма: <code>{fmt.format_amount(amount_val)}</code>\n"
            f"категория: <code>{data['add_cat_name']}</code>\n"
            f"дата: <code>{fmt.format_date(probe.spent_at)}</code>\n"
            "шаг 4/4: введите комментарий или нажмите 'пропустить'"
        )
        await render_panel(
            message.bot, message.chat.id, state, text, note_step_kb()
        )

    @router.callback_query(AddExpenseState.note, MenuCb.filter(F.action == "add_skip_note"))
    async def cb_add_skip_note(callback: CallbackQuery, state: FSMContext) -> None:
        if not callback.message or not callback.bot:
            return
        created = await save_pending_expense(
            service=service,
            state=state,
            user_id=callback.from_user.id,
            note="",
            lock=get_user_lock(callback.from_user.id),
        )
        if created is None:
            await callback.answer("запись уже сохранена")
            return
        await callback.answer()
        await render_panel(
            callback.bot,
            callback.message.chat.id,
            state,
            fmt.expense_added(created),
            add_done_kb(),
            callback.message.message_id,
        )

    @router.message(AddExpenseState.note)
    async def msg_add_note(message: Message, state: FSMContext) -> None:
        if not message.from_user or not message.bot:
            return
        await safe_delete_user_msg(message)
        try:
            created = await save_pending_expense(
                service=service,
                state=state,
                user_id=message.from_user.id,
                note=message.text or "",
                lock=get_user_lock(message.from_user.id),
            )
        except ValidationError as exc:
            text = (
                "<b>Ошибка</b>\n"
                "---------------\n"
                f"{exc}"
            )
            await render_panel(
                message.bot, message.chat.id, state, text, note_step_kb()
            )
            return

        if created is None:
            return
        await render_panel(
            message.bot,
            message.chat.id,
            state,
            fmt.expense_added(created),
            add_done_kb(),
        )

    @router.callback_query(MenuCb.filter(F.action == "list"))
    async def cb_list(callback: CallbackQuery, state: FSMContext) -> None:
        if not callback.message or not callback.bot:
            return
        await callback.answer()
        await state.set_state(None)
        await render_list_screen(
            callback.bot,
            callback.message.chat.id,
            callback.from_user.id,
            state,
            callback.message.message_id,
        )

    @router.callback_query(ListCb.filter())
    async def cb_list_controls(
        callback: CallbackQuery, callback_data: ListCb, state: FSMContext
    ) -> None:
        if not callback.message or not callback.bot:
            return
        await callback.answer()
        data = await state.get_data()
        action = callback_data.action

        if action == "page":
            await state.update_data(list_page=callback_data.page)
        elif action == "period":
            cur = data.get("list_period", "all")
            nxt = PERIOD_CYCLE[(PERIOD_CYCLE.index(cur) + 1) % len(PERIOD_CYCLE)]
            await state.update_data(list_period=nxt, list_page=1)
        elif action == "sort":
            cur = data.get("list_sort", "date_desc")
            nxt = SORT_CYCLE[(SORT_CYCLE.index(cur) + 1) % len(SORT_CYCLE)]
            await state.update_data(list_sort=nxt, list_page=1)
        elif action == "reset":
            await state.update_data(
                list_period="all", list_sort="date_desc", list_cat_id=None, list_page=1
            )
        elif action == "cat_menu":
            categories = service.list_categories(callback.from_user.id)
            text = (
                "<b>Фильтр по категории</b>\n"
                "---------------\n"
                "выберите категорию:"
            )
            await render_panel(
                callback.bot,
                callback.message.chat.id,
                state,
                text,
                list_category_filter_kb(categories),
                callback.message.message_id,
            )
            return
        elif action == "set_cat":
            cat_id = callback_data.cat_id if callback_data.cat_id > 0 else None
            await state.update_data(list_cat_id=cat_id, list_page=1)

        await render_list_screen(
            callback.bot,
            callback.message.chat.id,
            callback.from_user.id,
            state,
            callback.message.message_id,
        )

    # открытие карточки расхода, редактирование и удаление записи
    @router.callback_query(ExpenseCb.filter())
    async def cb_expense_card(
        callback: CallbackQuery, callback_data: ExpenseCb, state: FSMContext
    ) -> None:
        if not callback.message or not callback.bot:
            return
        user_id = callback.from_user.id
        expense_id = callback_data.expense_id
        action = callback_data.action

        if action == "del_yes":
            deleted = service.delete_expense(user_id, expense_id)
            await callback.answer("запись удалена" if deleted else "запись не найдена")
            await render_list_screen(
                callback.bot,
                callback.message.chat.id,
                user_id,
                state,
                callback.message.message_id,
            )
            return

        item = service.get_expense(user_id, expense_id)
        if item is None:
            await callback.answer("запись не найдена", show_alert=True)
            await render_list_screen(
                callback.bot,
                callback.message.chat.id,
                user_id,
                state,
                callback.message.message_id,
            )
            return

        await callback.answer()
        if action == "view":
            await state.set_state(None)
            await render_panel(
                callback.bot,
                callback.message.chat.id,
                state,
                fmt.expense_card(item),
                expense_card_kb(expense_id),
                callback.message.message_id,
            )
        elif action == "del_ask":
            text = (
                "<b>Удаление расхода</b>\n"
                "---------------\n"
                "подтвердить удаление записи?"
            )
            await render_panel(
                callback.bot,
                callback.message.chat.id,
                state,
                text,
                delete_confirm_kb(expense_id),
                callback.message.message_id,
            )
        elif action == "edit_menu":
            await state.set_state(None)
            text = (
                "<b>Редактирование расхода</b>\n"
                "---------------\n"
                "выберите поле для изменения:"
            )
            await render_panel(
                callback.bot,
                callback.message.chat.id,
                state,
                text,
                edit_fields_kb(expense_id),
                callback.message.message_id,
            )
        elif action == "set_cat":
            updated = service.update_expense(
                user_id, expense_id, category_id=callback_data.cat_id
            )
            await render_panel(
                callback.bot,
                callback.message.chat.id,
                state,
                fmt.expense_card(updated),
                expense_card_kb(expense_id),
                callback.message.message_id,
            )
        elif action == "edit_field":
            await state.update_data(
                edit_expense_id=expense_id, menu_msg_id=callback.message.message_id
            )
            field = callback_data.field
            if field == "category":
                categories = service.list_categories(user_id)
                text = (
                    "<b>Редактирование расхода</b>\n"
                    "---------------\n"
                    "выберите новую категорию:"
                )
                await render_panel(
                    callback.bot,
                    callback.message.chat.id,
                    state,
                    text,
                    edit_category_kb(expense_id, categories),
                    callback.message.message_id,
                )
            elif field == "amount":
                await state.set_state(EditExpenseState.amount)
                text = (
                    "<b>Редактирование расхода</b>\n"
                    "---------------\n"
                    "введите новую сумму (пример: 350 или 120.5)"
                )
                await render_panel(
                    callback.bot,
                    callback.message.chat.id,
                    state,
                    text,
                    cancel_kb(),
                    callback.message.message_id,
                )
            elif field == "date":
                await state.set_state(EditExpenseState.spent_at)
                text = (
                    "<b>Редактирование расхода</b>\n"
                    "---------------\n"
                    "введите новую дату (пример: 08.12.2026)"
                )
                await render_panel(
                    callback.bot,
                    callback.message.chat.id,
                    state,
                    text,
                    cancel_kb(),
                    callback.message.message_id,
                )
            elif field == "note":
                await state.set_state(EditExpenseState.note)
                text = (
                    "<b>Редактирование расхода</b>\n"
                    "---------------\n"
                    "введите новый комментарий (пример: ужин дома)"
                )
                await render_panel(
                    callback.bot,
                    callback.message.chat.id,
                    state,
                    text,
                    cancel_kb(),
                    callback.message.message_id,
                )

    @router.message(EditExpenseState.amount)
    async def msg_edit_amount(message: Message, state: FSMContext) -> None:
        await _handle_edit_text(message, state, "amount")

    @router.message(EditExpenseState.spent_at)
    async def msg_edit_date(message: Message, state: FSMContext) -> None:
        await _handle_edit_text(message, state, "spent_at")

    @router.message(EditExpenseState.note)
    async def msg_edit_note(message: Message, state: FSMContext) -> None:
        await _handle_edit_text(message, state, "note")

    async def _handle_edit_text(message: Message, state: FSMContext, field: str) -> None:
        if not message.from_user or not message.bot:
            return
        await safe_delete_user_msg(message)
        data = await state.get_data()
        expense_id = data.get("edit_expense_id")
        if not expense_id:
            await show_main_menu(message.bot, message.chat.id, message.from_user.id, state)
            return

        kwargs = {field: message.text or ""}
        try:
            updated = service.update_expense(message.from_user.id, expense_id, **kwargs)
        except ValidationError as exc:
            text = (
                "<b>Ошибка</b>\n"
                "---------------\n"
                f"{exc}"
            )
            await render_panel(message.bot, message.chat.id, state, text, cancel_kb())
            return

        await state.set_state(None)
        await render_panel(
            message.bot,
            message.chat.id,
            state,
            fmt.expense_card(updated),
            expense_card_kb(expense_id),
        )

    @router.callback_query(MenuCb.filter(F.action == "stats"))
    async def cb_stats(callback: CallbackQuery, state: FSMContext) -> None:
        if not callback.message or not callback.bot:
            return
        await callback.answer()
        stats = service.get_statistics(callback.from_user.id, breakdown_period="month")
        await render_panel(
            callback.bot,
            callback.message.chat.id,
            state,
            fmt.statistics(stats, "month"),
            stats_kb(),
            callback.message.message_id,
        )

    @router.callback_query(StatsCb.filter())
    async def cb_stats_period(
        callback: CallbackQuery, callback_data: StatsCb, state: FSMContext
    ) -> None:
        if not callback.message or not callback.bot:
            return
        await callback.answer()
        stats = service.get_statistics(
            callback.from_user.id, breakdown_period=callback_data.period
        )
        await render_panel(
            callback.bot,
            callback.message.chat.id,
            state,
            fmt.statistics(stats, callback_data.period),
            stats_kb(),
            callback.message.message_id,
        )

    @router.callback_query(MenuCb.filter(F.action == "search"))
    async def cb_search_start(callback: CallbackQuery, state: FSMContext) -> None:
        if not callback.message or not callback.bot:
            return
        await callback.answer()
        await state.set_state(SearchState.query)
        await state.update_data(menu_msg_id=callback.message.message_id)
        text = (
            "<b>Поиск расходов</b>\n"
            "---------------\n"
            "введите слово из комментария или категории (пример: обед)"
        )
        await render_panel(
            callback.bot,
            callback.message.chat.id,
            state,
            text,
            cancel_kb(),
            callback.message.message_id,
        )

    @router.message(SearchState.query)
    async def msg_search_query(message: Message, state: FSMContext) -> None:
        if not message.from_user or not message.bot:
            return
        await safe_delete_user_msg(message)
        query = (message.text or "").strip()
        if not query:
            text = (
                "<b>Ошибка</b>\n"
                "---------------\n"
                "пустой запрос, введите слово для поиска (пример: обед)"
            )
            await render_panel(message.bot, message.chat.id, state, text, cancel_kb())
            return

        await state.set_state(None)
        items, total = service.list_expenses(
            user_id=message.from_user.id,
            search_text=query,
            page=1,
            page_size=8,
        )
        await render_panel(
            message.bot,
            message.chat.id,
            state,
            fmt.search_results(query, items, total),
            search_results_kb(items),
        )

    @router.callback_query(MenuCb.filter(F.action == "cats"))
    async def cb_categories(callback: CallbackQuery, state: FSMContext) -> None:
        if not callback.message or not callback.bot:
            return
        await callback.answer()
        categories = service.list_categories(callback.from_user.id)
        await render_panel(
            callback.bot,
            callback.message.chat.id,
            state,
            fmt.categories_screen(categories),
            categories_kb(categories),
            callback.message.message_id,
        )

    @router.callback_query(CatCb.filter())
    async def cb_categories_action(
        callback: CallbackQuery, callback_data: CatCb, state: FSMContext
    ) -> None:
        if not callback.message or not callback.bot:
            return
        if callback_data.action == "add":
            await callback.answer()
            await state.set_state(CategoryState.name)
            await state.update_data(menu_msg_id=callback.message.message_id)
            text = (
                "<b>Новая категория</b>\n"
                "---------------\n"
                "введите название от 2 до 24 символов (пример: подписки)"
            )
            await render_panel(
                callback.bot,
                callback.message.chat.id,
                state,
                text,
                cancel_kb("cats"),
                callback.message.message_id,
            )
            return

        if callback_data.action == "del":
            deleted = service.delete_category(callback.from_user.id, callback_data.cat_id)
            await callback.answer(
                "категория удалена, расходы перенесены в 'прочее'"
                if deleted
                else "нельзя удалить базовую категорию"
            )
            categories = service.list_categories(callback.from_user.id)
            await render_panel(
                callback.bot,
                callback.message.chat.id,
                state,
                fmt.categories_screen(categories),
                categories_kb(categories),
                callback.message.message_id,
            )

    @router.message(CategoryState.name)
    async def msg_category_name(message: Message, state: FSMContext) -> None:
        if not message.from_user or not message.bot:
            return
        await safe_delete_user_msg(message)
        try:
            service.create_category(message.from_user.id, message.text or "")
        except ValidationError as exc:
            text = (
                "<b>Ошибка</b>\n"
                "---------------\n"
                f"{exc}"
            )
            await render_panel(
                message.bot, message.chat.id, state, text, cancel_kb("cats")
            )
            return

        await state.set_state(None)
        categories = service.list_categories(message.from_user.id)
        await render_panel(
            message.bot,
            message.chat.id,
            state,
            fmt.categories_screen(categories),
            categories_kb(categories),
        )

    @router.callback_query(MenuCb.filter(F.action == "demo"))
    async def cb_demo(callback: CallbackQuery, state: FSMContext) -> None:
        if not callback.message or not callback.bot:
            return
        await callback.answer()
        text = (
            "<b>Демонстрационные данные</b>\n"
            "---------------\n"
            "можно загрузить набор тестовых расходов или очистить все записи"
        )
        await render_panel(
            callback.bot,
            callback.message.chat.id,
            state,
            text,
            demo_kb(),
            callback.message.message_id,
        )

    @router.callback_query(DemoCb.filter())
    async def cb_demo_action(
        callback: CallbackQuery, callback_data: DemoCb, state: FSMContext
    ) -> None:
        if not callback.message or not callback.bot:
            return
        if callback_data.action == "clear_ask":
            await callback.answer()
            text = (
                "<b>Очистка расходов</b>\n"
                "---------------\n"
                "удалить все записи расходов без возможности отмены?"
            )
            await render_panel(
                callback.bot,
                callback.message.chat.id,
                state,
                text,
                demo_clear_confirm_kb(),
                callback.message.message_id,
            )
            return

        async with get_user_lock(callback.from_user.id):
            if callback_data.action == "load":
                added = service.load_demo_data(callback.from_user.id)
                notice = (
                    f"добавлено записей: {added}"
                    if added > 0
                    else "демо-данные уже загружены"
                )
                await callback.answer(notice)
            elif callback_data.action == "clear_yes":
                removed = service.clear_expenses(callback.from_user.id)
                await callback.answer(f"удалено записей: {removed}")

        await show_main_menu(
            callback.bot,
            callback.message.chat.id,
            callback.from_user.id,
            state,
            callback.message.message_id,
        )

    return router
