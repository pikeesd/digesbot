from aiogram import F, Router
from aiogram.fsm.context import FSMContext
from aiogram.types import CallbackQuery, InlineKeyboardMarkup, KeyboardButton, Message
from aiogram.utils.keyboard import InlineKeyboardBuilder, ReplyKeyboardBuilder

router = Router()

BTN_ADD_CHANNEL = "➕ Добавить канал"
BTN_RULES = "📌 Правила/Триггеры"
BTN_DIGEST = "⚡ Запуск дайджеста"
BTN_HISTORY = "🕘 История"

CB_BACK_MENU = "nav:menu"


def main_menu_keyboard():
    kb = ReplyKeyboardBuilder()
    kb.row(KeyboardButton(text=BTN_ADD_CHANNEL), KeyboardButton(text=BTN_RULES))
    kb.row(KeyboardButton(text=BTN_DIGEST), KeyboardButton(text=BTN_HISTORY))
    return kb.as_markup(resize_keyboard=True)


def inline_back_to_menu() -> InlineKeyboardMarkup:
    kb = InlineKeyboardBuilder()
    kb.button(text="⬅️ Назад в меню", callback_data=CB_BACK_MENU)
    return kb.as_markup()


def inline_section_nav(back_cb: str) -> InlineKeyboardMarkup:
    kb = InlineKeyboardBuilder()
    kb.button(text="⬅️ Назад", callback_data=back_cb)
    kb.button(text="⬅️ Назад в меню", callback_data=CB_BACK_MENU)
    kb.adjust(1)
    return kb.as_markup()


@router.message(F.text == "/start")
async def start(message: Message, state: FSMContext) -> None:
    await state.clear()
    await message.answer("Главное меню", reply_markup=main_menu_keyboard())


@router.message(F.text == "/menu")
async def menu_cmd(message: Message, state: FSMContext) -> None:
    await state.clear()
    await message.answer("Главное меню", reply_markup=main_menu_keyboard())


@router.callback_query(F.data == CB_BACK_MENU)
async def back_to_menu(call: CallbackQuery, state: FSMContext) -> None:
    await state.clear()
    await call.answer()
    if call.message:
        await call.message.answer("Главное меню", reply_markup=main_menu_keyboard())