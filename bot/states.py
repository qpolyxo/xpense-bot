from aiogram.fsm.state import State, StatesGroup


# состояния пошагового ввода для добавления, редактирования, поиска и категорий
class AddExpenseState(StatesGroup):
    amount = State()
    category = State()
    spent_at = State()
    note = State()


class EditExpenseState(StatesGroup):
    amount = State()
    spent_at = State()
    note = State()


class SearchState(StatesGroup):
    query = State()


class CategoryState(StatesGroup):
    name = State()
