from aiogram import F, Router
from aiogram.filters import StateFilter
from aiogram.fsm.context import FSMContext
from aiogram.fsm.state import State, StatesGroup
from aiogram.types import CallbackQuery, Message
from aiogram.utils.keyboard import InlineKeyboardBuilder

from services.digest_service import DigestService
from storage.repository import Repository
from aiogram.exceptions import TelegramBadRequest

router = Router()


class DigestStates(StatesGroup):
    waiting_custom_hours = State()
    waiting_start = State()


def digest_period_keyboard():
    kb = InlineKeyboardBuilder()
    kb.button(text="1 hour", callback_data="digest:period:1")
    kb.button(text="6 hours", callback_data="digest:period:6")
    kb.button(text="24 hours", callback_data="digest:period:24")
    kb.button(text="🕓 Your period (in hours)", callback_data="digest:period:custom")
    kb.button(text="⬅️ Back to menu", callback_data="nav:menu")
    kb.adjust(1)
    return kb.as_markup()


def digest_start_keyboard():
    kb = InlineKeyboardBuilder()
    kb.button(text="START", callback_data="digest:start")
    kb.button(text="⬅️ Back to menu", callback_data="nav:menu")
    kb.adjust(1)
    return kb.as_markup()


def waiting_keyboard(back_cb: str):
    kb = InlineKeyboardBuilder()
    kb.button(text="⬅️ Back", callback_data=back_cb)
    kb.button(text="⬅️ Back to menu", callback_data="nav:menu")
    kb.adjust(1)
    return kb.as_markup()


@router.message(F.text == "📊 Digest")
async def open_digest(message: Message, state: FSMContext) -> None:
    await state.clear()
    await message.answer(
        "Select the digest period:", reply_markup=digest_period_keyboard()
    )


@router.callback_query(F.data == "digest:home")
async def digest_home(call: CallbackQuery, state: FSMContext) -> None:
    await state.clear()
    await call.answer()
    if call.message:
        await call.message.edit_text(
            "Select the digest period:", reply_markup=digest_period_keyboard()
        )


@router.callback_query(F.data.startswith("digest:period:"))
async def select_period(call: CallbackQuery, state: FSMContext) -> None:
    await call.answer()
    if not call.message:
        return

    value = call.data.removeprefix("digest:period:")
    if value == "custom":
        await state.set_state(DigestStates.waiting_custom_hours)
        await call.message.edit_text(
            "Enter the number of hours (a whole number, such as 12)",
            reply_markup=waiting_keyboard("digest:home"),
        )
        return

    hours = int(value)
    await state.set_state(DigestStates.waiting_start)
    await state.update_data(hours=hours)
    await call.message.edit_text(
        f"Period selected: {hours} ч.\nPress START.",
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
            "Incorrect. Please enter an integer between 1 and 168.",
            reply_markup=waiting_keyboard("digest:home"),
        )
        return

    await state.set_state(DigestStates.waiting_start)
    await state.update_data(hours=hours)
    await message.answer(
        f"Period selected: {hours} ч.\nPress START.",
        reply_markup=digest_start_keyboard(),
    )


from services.security import check_rate_limit


@router.callback_query(F.data == "digest:start")
async def run_digest(call: CallbackQuery, state: FSMContext, repo: Repository) -> None:
    await call.answer()

    print("DEBUG: run() called")

    # 1️⃣ Базовая валидация
    if not call.message or not call.from_user:
        return

    user_id = call.from_user.id

    # 2️⃣ Rate limit (один механизм!)
    print("DEBUG: checking rate limit")

    if not repo.can_generate_digest(user_id, 10):

        print("DEBUG: rate limit blocked")

        await call.message.answer("Please wait before generating another digest.")
        return

    # 3️⃣ Получаем период
    data = await state.get_data()
    hours = data.get("hours")

    print("DEBUG: hours from state =", hours)

    if not isinstance(hours, int):
        await state.clear()
        await call.message.answer(
            "First, select the period.",
            reply_markup=digest_period_keyboard(),
        )
        return

    # 4️⃣ Ограничиваем диапазон (защита от 9999 часов)
    hours = min(max(hours, 1), 168)

    # 5️⃣ Пытаемся показать статус
    from aiogram.exceptions import TelegramBadRequest

    try:
        await call.message.edit_text("⏳ Generating a digest...")
    except TelegramBadRequest as e:
        if "message is not modified" not in str(e):
            print("[digest] edit_text failed:", repr(e))
    except Exception as e:
        print("[digest] unexpected edit_text error:", repr(e))

        # 6️⃣ Создаём сервис
        print("DEBUG: creating service")
    service = DigestService(repo)

    # 7️⃣ Запускаем в отдельном потоке (чтобы бот не зависал)
    import asyncio

    try:
        print("DEBUG: calling service.run()")
        digest_text = await asyncio.to_thread(service.run, user_id, hours)
        print("DEBUG: service.run() returned")
    except Exception as e:
        print("[digest] service.run ERROR:", repr(e))
        await state.clear()
        await call.message.answer(f"❌ Error generating digest.")
        return

    await state.clear()

    # 8 Готовим клавиатуру
    kb = InlineKeyboardBuilder()
    kb.button(text="⬅ Back to menu", callback_data="nav:menu")

    # 🔴 Проверка на отсутствие данных
    if "Insufficient data" in digest_text:
        text_out = (
            "⚠️ Not enough data to generate a digest for this period.\n"
            "Try selecting a longer time range."
        )
    else:
        text_out = f"The digest is ready ✅\n\n{digest_text}"

    # 9 Пытаемся отредактировать сообщение
    try:
        await call.message.edit_text(text_out[:4096], reply_markup=kb.as_markup())
    except TelegramBadRequest:
        await call.message.answer(text_out[:4096], reply_markup=kb.as_markup())
