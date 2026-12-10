from abc import ABC, abstractmethod
from datetime import date, datetime, timedelta, timezone, tzinfo
from decimal import Decimal, InvalidOperation
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError


class ValidationError(ValueError):
    pass


# получение часового пояса кыргызстана с резервным смещением utc+6 для windows
def get_bishkek_tz() -> tzinfo:
    try:
        return ZoneInfo("Asia/Bishkek")
    except ZoneInfoNotFoundError:
        return timezone(timedelta(hours=6))


def bishkek_now(utc_now: datetime | None = None) -> datetime:
    tz = get_bishkek_tz()
    if utc_now is None:
        return datetime.now(tz)
    if utc_now.tzinfo is None:
        utc_now = utc_now.replace(tzinfo=timezone.utc)
    return utc_now.astimezone(tz)


def bishkek_today(utc_now: datetime | None = None) -> date:
    return bishkek_now(utc_now).date()


# базовый абстрактный класс для сущностей учёта расходов
class BaseEntity(ABC):
    def __init__(self, entity_id: int | None = None) -> None:
        self._id = entity_id

    @property
    def id(self) -> int | None:
        return self._id

    @id.setter
    def id(self, value: int | None) -> None:
        if value is not None and value <= 0:
            raise ValidationError("неверный идентификатор записи")
        self._id = value

    @abstractmethod
    def validate(self) -> None:
        pass

    @abstractmethod
    def to_dict(self) -> dict:
        pass

    @abstractmethod
    def format_line(self) -> str:
        pass


class Category(BaseEntity):
    # проверка и нормализация названия категории
    def __init__(
        self,
        user_id: int,
        name: str,
        is_default: bool = False,
        entity_id: int | None = None,
    ) -> None:
        super().__init__(entity_id)
        self._user_id = user_id
        self._is_default = bool(is_default)
        self._name = ""
        self.name = name

    @property
    def user_id(self) -> int:
        return self._user_id

    @property
    def is_default(self) -> bool:
        return self._is_default

    @property
    def name(self) -> str:
        return self._name

    @name.setter
    def name(self, value: str) -> None:
        cleaned = " ".join(str(value).strip().lower().split())
        if len(cleaned) < 2 or len(cleaned) > 24:
            raise ValidationError(
                "неверное название категории, введите от 2 до 24 символов "
                "(пример: подписки)"
            )
        self._name = cleaned

    def validate(self) -> None:
        if self._user_id <= 0:
            raise ValidationError("неверный идентификатор пользователя")
        self.name = self._name

    def to_dict(self) -> dict:
        return {
            "id": self._id,
            "user_id": self._user_id,
            "name": self._name,
            "is_default": self._is_default,
        }

    def format_line(self) -> str:
        tag = " [базовая]" if self._is_default else ""
        return f"- {self._name}{tag}"


class Expense(BaseEntity):
    # инкапсуляция полей расхода с проверкой входных значений
    def __init__(
        self,
        user_id: int,
        category_id: int,
        amount: Decimal | float | int | str,
        spent_at: date | str,
        note: str = "",
        category_name: str = "",
        entity_id: int | None = None,
    ) -> None:
        super().__init__(entity_id)
        self._user_id = user_id
        self._category_id = category_id
        self._category_name = category_name
        self._amount = Decimal("0.00")
        self._spent_at = bishkek_today()
        self._note = ""
        self.amount = amount
        self.spent_at = spent_at
        self.note = note

    @property
    def user_id(self) -> int:
        return self._user_id

    @property
    def category_id(self) -> int:
        return self._category_id

    @category_id.setter
    def category_id(self, value: int) -> None:
        if value <= 0:
            raise ValidationError("неверная категория расхода")
        self._category_id = value

    @property
    def category_name(self) -> str:
        return self._category_name

    @category_name.setter
    def category_name(self, value: str) -> None:
        self._category_name = value.strip().lower()

    @property
    def amount(self) -> Decimal:
        return self._amount

    @property
    def amount_tiyin(self) -> int:
        return int(self._amount * 100)

    # парсинг и валидация суммы расхода через decimal до двух знаков после запятой
    @amount.setter
    def amount(self, value: Decimal | float | int | str) -> None:
        raw = str(value).strip().replace(" ", "").replace(",", ".")
        try:
            parsed = Decimal(raw)
        except InvalidOperation as exc:
            raise ValidationError(
                "неверная сумма, введите число больше нуля (пример: 250 или 150.5)"
            ) from exc
        if not parsed.is_finite() or parsed <= Decimal("0") or parsed > Decimal("100000000"):
            raise ValidationError(
                "сумма должна быть больше нуля и до 100 000 000 (пример: 250 или 150.5)"
            )
        quantized = parsed.quantize(Decimal("0.01"))
        if parsed != quantized:
            raise ValidationError(
                "допускается не более двух знаков после запятой (пример: 250 или 150.55)"
            )
        self._amount = quantized

    @property
    def spent_at(self) -> date:
        return self._spent_at

    # преобразование даты из форматов дд.мм.гггг и гггг-мм-дд
    @spent_at.setter
    def spent_at(self, value: date | str) -> None:
        if isinstance(value, date) and not isinstance(value, datetime):
            self._spent_at = value
            return
        text = str(value).strip()
        for fmt in ("%d.%m.%Y", "%Y-%m-%d"):
            try:
                self._spent_at = datetime.strptime(text, fmt).date()
                return
            except ValueError:
                continue
        raise ValidationError(
            "неверная дата, введите дату в формате дд.мм.гггг (пример: 08.12.2026)"
        )

    @property
    def note(self) -> str:
        return self._note

    @note.setter
    def note(self, value: str) -> None:
        cleaned = " ".join(str(value).strip().split())
        if len(cleaned) > 100:
            raise ValidationError(
                "слишком длинный комментарий, максимум 100 символов "
                "(пример: обед в столовой)"
            )
        self._note = cleaned

    def validate(self) -> None:
        if self._user_id <= 0 or self._category_id <= 0:
            raise ValidationError("неверные параметры расхода")
        self.amount = self._amount
        self.spent_at = self._spent_at
        self.note = self._note

    def to_dict(self) -> dict:
        return {
            "id": self._id,
            "user_id": self._user_id,
            "category_id": self._category_id,
            "category_name": self._category_name,
            "amount": self._amount,
            "spent_at": self._spent_at.isoformat(),
            "note": self._note,
        }

    def format_line(self) -> str:
        amount_text = f"{self._amount:,.2f}".replace(",", " ").rstrip("0").rstrip(".")
        date_text = self._spent_at.strftime("%d.%m.%Y")
        note_part = f" | {self._note}" if self._note else ""
        return f"{amount_text} сом | {self._category_name} | {date_text}{note_part}"


class PeriodStats(BaseEntity):
    # хранение агрегированной статистики по периодам и категориям
    def __init__(
        self,
        all_time: Decimal,
        month: Decimal,
        week: Decimal,
        day: Decimal,
        by_category: list[tuple[str, Decimal, Decimal]],
    ) -> None:
        super().__init__(None)
        self._all_time = all_time.quantize(Decimal("0.01"))
        self._month = month.quantize(Decimal("0.01"))
        self._week = week.quantize(Decimal("0.01"))
        self._day = day.quantize(Decimal("0.01"))
        self._by_category = by_category

    @property
    def all_time(self) -> Decimal:
        return self._all_time

    @property
    def month(self) -> Decimal:
        return self._month

    @property
    def week(self) -> Decimal:
        return self._week

    @property
    def day(self) -> Decimal:
        return self._day

    @property
    def by_category(self) -> list[tuple[str, Decimal, Decimal]]:
        return self._by_category

    def validate(self) -> None:
        if any(val < Decimal("0") for val in (self._all_time, self._month, self._week, self._day)):
            raise ValidationError("итоги статистики не могут быть отрицательными")

    def to_dict(self) -> dict:
        return {
            "all_time": self._all_time,
            "month": self._month,
            "week": self._week,
            "day": self._day,
            "by_category": self._by_category,
        }

    def format_line(self) -> str:
        return (
            f"всё время: {self._all_time} | 30 дней: {self._month} | "
            f"7 дней: {self._week} | день: {self._day}"
        )
