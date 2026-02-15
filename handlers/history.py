from aiogram import F, Router
from aiogram.fsm.context import FSMContext
from aiogram.types import Message
from aiogram.utils.keyboard import InlineKeyboardBuilder

from handlers.menu import BTN_HISTORY
from storage.repository import Repository

router = Router()


def history_keyboard():
    kb = InlineKeyboardBuilder()
    kb.button(text="⬅️ Назад в меню", callback_data="nav:menu")
    return kb.as_markup()


@router.message(F.text == BTN_HISTORY)
async def open_history(message: Message, state: FSMContext, repo: Repository) -> None:
    await state.clear()
    digest = repo.get_last_digest(message.from_user.id)
    if digest is None:
        await message.answer(
            "История пуста. Сначала запустите дайджест.",
            reply_markup=history_keyboard(),
        )
        return

    text = (
        "Последний дайджест:\n"
        f"Период: {digest.period_hours} ч.\n"
        f"Создан: {digest.created_at}\n\n"
        f"{digest.text}"
    )
    await message.answer(text, reply_markup=history_keyboard())