from aiogram import F, Router
from aiogram.filters import StateFilter
from aiogram.fsm.context import FSMContext
from aiogram.fsm.state import State, StatesGroup
from aiogram.types import CallbackQuery, Message
from aiogram.utils.keyboard import InlineKeyboardBuilder

from handlers.menu import BTN_DIGEST
from services.digest_service import DigestService
from storage.repository import Repository

router = Router()


class DigestStates(StatesGroup):
    waiting_custom_hours = State()
    waiting_start = State()


def digest_period_keyboard():
    kb = InlineKeyboardBuilder()
    kb.button(text="1 час", callback_data="digest:period:1")
    kb.button(text="6 часов", callback_data="digest:period:6")
    kb.button(text="24 часа", callback_data="digest:period:24")
    kb.button(text="🕓 Свой период (в часах)", callback_data="digest:period:custom")
    kb.button(text="⬅️ Назад в меню", callback_data="nav:menu")
    kb.adjust(1)
    return kb.as_markup()


def digest_start_keyboard():
    kb = InlineKeyboardBuilder()
    kb.button(text="START", callback_data="digest:start")
    kb.button(text="⬅️ Назад в меню", callback_data="nav:menu")
    kb.adjust(1)
    return kb.as_markup()


def waiting_keyboard(back_cb: str):
    kb = InlineKeyboardBuilder()
    kb.button(text="⬅️ Назад", callback_data=back_cb)
    kb.button(text="⬅️ Назад в меню", callback_data="nav:menu")
    kb.adjust(1)
    return kb.as_markup()


@router.message(F.text == BTN_DIGEST)
async def open_digest(message: Message, state: FSMContext) -> None:
    await state.clear()
    await message.answer("Выберите период дайджеста:", reply_markup=digest_period_keyboard())


@router.callback_query(F.data == "digest:home")
async def digest_home(call: CallbackQuery, state: FSMContext) -> None:
    await state.clear()
    await call.answer()
    if call.message:
        await call.message.edit_text("Выберите период дайджеста:", reply_markup=digest_period_keyboard())


@router.callback_query(F.data.startswith("digest:period:"))
async def select_period(call: CallbackQuery, state: FSMContext) -> None:
    await call.answer()
    if not call.message:
        return

    value = call.data.removeprefix("digest:period:")
    if value == "custom":
        await state.set_state(DigestStates.waiting_custom_hours)
        await call.message.edit_text(
            "Введите количество часов (целое число, например 12)",
            reply_markup=waiting_keyboard("digest:home"),
        )
        return

    hours = int(value)
    await state.set_state(DigestStates.waiting_start)
    await state.update_data(hours=hours)
    await call.message.edit_text(
        f"Период выбран: {hours} ч.\nНажмите START.",
        reply_markup=digest_start_keyboard(),
    )


@router.message(StateFilter(DigestStates.waiting_custom_hours))
async def custom_period_input(message: Message, state: FSMContext) -> None:
    raw = (message.text or "").strip()
    try:
        hours = int(raw)
    except ValueError:
        hours = 0

    if hours <= 0 or hours > 168:
        await message.answer(
            "Некорректно. Введите целое число от 1 до 168.",
            reply_markup=waiting_keyboard("digest:home"),
        )
        return

    await state.set_state(DigestStates.waiting_start)
    await state.update_data(hours=hours)
    await message.answer(
        f"Период выбран: {hours} ч.\nНажмите START.",
        reply_markup=digest_start_keyboard(),
    )


@router.callback_query(F.data == "digest:start")
async def run_digest(call: CallbackQuery, state: FSMContext, repo: Repository) -> None:
    await call.answer("Запускаю...")
    if not call.message or not call.from_user:
        return

    data = await state.get_data()
    hours = data.get("hours")
    if not isinstance(hours, int):
        await state.clear()
        await call.message.edit_text("Сначала выберите период дайджеста.", reply_markup=digest_period_keyboard())
        return

    service = DigestService(repo)
    digest_text = service.run(call.from_user.id, hours=hours)
    await state.clear()

    kb = InlineKeyboardBuilder()
    kb.button(text="⬅️ Назад в меню", callback_data="nav:menu")
    await call.message.edit_text(f"Дайджест готов ✅\n\n{digest_text}", reply_markup=kb.as_markup())