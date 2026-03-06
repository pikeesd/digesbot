from aiogram import F, Router
from aiogram.fsm.context import FSMContext
from aiogram.types import Message
from aiogram.utils.keyboard import InlineKeyboardBuilder

from handlers.menu import BTN_HISTORY
from storage.repository import Repository

router = Router()


def history_keyboard():
    kb = InlineKeyboardBuilder()
    kb.button(text="⬅️ Back to menu", callback_data="nav:menu")
    return kb.as_markup()


@router.message(F.text == BTN_HISTORY)
async def open_history(message: Message, state: FSMContext, repo: Repository) -> None:
    await state.clear()
    digest = repo.get_last_digest(message.from_user.id)
    if digest is None:
        await message.answer(
            "The history is empty. Please run the digest first.",
            reply_markup=history_keyboard(),
        )
        return

    text = (
        "Latest digest:\n"
        f"Period: {digest.period_hours} ч.\n"
        f"Created: {digest.created_at}\n\n"
        f"{digest.text}"
    )
    MAX_LEN = 4096
    if len(text) > MAX_LEN:
        text = text[: MAX_LEN - 20] + "\n\n... (truncated)"

    await message.answer(text, reply_markup=history_keyboard())
