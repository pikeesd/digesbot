import re

from aiogram import F, Router
from aiogram.filters import StateFilter
from aiogram.fsm.context import FSMContext
from aiogram.fsm.state import State, StatesGroup
from aiogram.types import CallbackQuery, Message
from aiogram.utils.keyboard import InlineKeyboardBuilder

from handlers.menu import BTN_ADD_CHANNEL
from storage.db import ChannelRecord
from storage.repository import Repository

router = Router()

PAGE_SIZE = 10
USERNAME_RE = re.compile(r"^@[A-Za-z0-9_]{5,32}$")
LINK_USERNAME_RE = re.compile(r"^(?:https?://)?(?:www\.)?t\.me/([A-Za-z0-9_]{5,32})/?$", re.IGNORECASE)
INVITE_RE = re.compile(r"^(?:https?://)?(?:www\.)?t\.me/(?:\+|joinchat/).+$", re.IGNORECASE)


class ChannelStates(StatesGroup):
    waiting_for_username = State()
    waiting_for_link = State()
    waiting_for_delete_id = State()


def channels_home_keyboard():
    kb = InlineKeyboardBuilder()
    kb.button(text="➕ Добавить по @username", callback_data="channels:add_username")
    kb.button(text="➕ Добавить по ссылке", callback_data="channels:add_link")
    kb.button(text="📋 Список каналов", callback_data="channels:list:1")
    kb.button(text="⬅️ Назад в меню", callback_data="nav:menu")
    kb.adjust(1)
    return kb.as_markup()


def waiting_keyboard(back_cb: str):
    kb = InlineKeyboardBuilder()
    kb.button(text="⬅️ Назад", callback_data=back_cb)
    kb.button(text="⬅️ Назад в меню", callback_data="nav:menu")
    kb.adjust(1)
    return kb.as_markup()


def channel_added_keyboard(add_more_cb: str):
    kb = InlineKeyboardBuilder()
    kb.button(text="➕ Добавить ещё", callback_data=add_more_cb)
    kb.button(text="📋 Список каналов", callback_data="channels:list:1")
    kb.button(text="⬅️ Назад в меню", callback_data="nav:menu")
    kb.adjust(1)
    return kb.as_markup()


def channels_list_keyboard(page: int, total_pages: int):
    kb = InlineKeyboardBuilder()
    if page > 1:
        kb.button(text="⬅️ Предыдущая", callback_data=f"channels:list:{page - 1}")
    if page < total_pages:
        kb.button(text="➡️ Следующая", callback_data=f"channels:list:{page + 1}")
    kb.button(text="❌ Удалить канал", callback_data=f"channels:delete_prompt:{page}")
    kb.button(text="⬅️ Назад", callback_data="channels:home")
    kb.button(text="⬅️ Назад в меню", callback_data="nav:menu")
    kb.adjust(2, 1, 1, 1)
    return kb.as_markup()


def _channels_page(channels: list[ChannelRecord], page: int) -> tuple[str, int]:
    if not channels:
        return "Раздел: Добавить канал\n\nСписок каналов пуст.", 1

    total_pages = (len(channels) + PAGE_SIZE - 1) // PAGE_SIZE
    page = max(1, min(page, total_pages))
    start = (page - 1) * PAGE_SIZE
    end = start + PAGE_SIZE
    page_items = channels[start:end]

    lines = [f"{item.channel_id}) {item.value}" for item in page_items]
    text = "Раздел: Добавить канал\n\nСписок каналов:\n" + "\n".join(lines)
    if total_pages > 1:
        text += f"\n\nСтраница {page}/{total_pages}"
    return text, total_pages


@router.message(F.text == BTN_ADD_CHANNEL)
async def open_channels(message: Message, state: FSMContext) -> None:
    await state.clear()
    await message.answer("Раздел: Добавить канал", reply_markup=channels_home_keyboard())


@router.callback_query(F.data == "channels:home")
async def channels_home(call: CallbackQuery, state: FSMContext) -> None:
    await state.clear()
    await call.answer()
    if call.message:
        await call.message.edit_text("Раздел: Добавить канал", reply_markup=channels_home_keyboard())


@router.callback_query(F.data == "channels:add_username")
async def add_by_username_prompt(call: CallbackQuery, state: FSMContext) -> None:
    await state.set_state(ChannelStates.waiting_for_username)
    await call.answer()
    if call.message:
        await call.message.edit_text(
            "Вставьте username канала в формате @channelname",
            reply_markup=waiting_keyboard("channels:home"),
        )


@router.message(StateFilter(ChannelStates.waiting_for_username))
async def add_by_username_save(message: Message, state: FSMContext, repo: Repository) -> None:
    text = (message.text or "").strip()
    if not USERNAME_RE.fullmatch(text):
        await message.answer(
            "Некорректный username. Нужен формат @channelname, после '@' только [A-Za-z0-9_], длина 5..32.",
            reply_markup=waiting_keyboard("channels:home"),
        )
        return

    repo.add_channel(message.from_user.id, text, source="username")
    await state.clear()
    await message.answer(
        f"Канал {text} добавлен ✅",
        reply_markup=channel_added_keyboard("channels:add_username"),
    )


@router.callback_query(F.data == "channels:add_link")
async def add_by_link_prompt(call: CallbackQuery, state: FSMContext) -> None:
    await state.set_state(ChannelStates.waiting_for_link)
    await call.answer()
    if call.message:
        await call.message.edit_text(
            "Вставьте ссылку на канал (t.me/...)",
            reply_markup=waiting_keyboard("channels:home"),
        )


def _parse_channel_link(raw_link: str) -> str | None:
    link = raw_link.strip()
    if "t.me/" not in link.lower():
        return None

    invite_match = INVITE_RE.fullmatch(link)
    if invite_match:
        return link

    username_match = LINK_USERNAME_RE.fullmatch(link)
    if username_match:
        return f"@{username_match.group(1)}"

    return None


@router.message(StateFilter(ChannelStates.waiting_for_link))
async def add_by_link_save(message: Message, state: FSMContext, repo: Repository) -> None:
    text = (message.text or "").strip()
    parsed = _parse_channel_link(text)
    if not parsed:
        await message.answer(
            "Ссылка не похожа на t.me. Вставьте корректную ссылку на канал.",
            reply_markup=waiting_keyboard("channels:home"),
        )
        return

    source = "invite_link" if parsed == text else "username"
    repo.add_channel(message.from_user.id, parsed, source=source)
    await state.clear()
    await message.answer(
        "Канал добавлен ✅",
        reply_markup=channel_added_keyboard("channels:add_link"),
    )


@router.callback_query(F.data.startswith("channels:list:"))
async def channels_list(call: CallbackQuery, repo: Repository) -> None:
    await call.answer()
    if not call.message or not call.from_user:
        return

    _, _, raw_page = call.data.split(":")
    page = int(raw_page)
    channels = repo.list_channels(call.from_user.id)
    text, total_pages = _channels_page(channels, page)
    page = max(1, min(page, total_pages))
    await call.message.edit_text(text, reply_markup=channels_list_keyboard(page, total_pages))


@router.callback_query(F.data.startswith("channels:delete_prompt:"))
async def delete_prompt(call: CallbackQuery, state: FSMContext) -> None:
    await call.answer()
    if not call.message:
        return

    _, _, _, raw_page = call.data.split(":")
    page = int(raw_page)
    await state.set_state(ChannelStates.waiting_for_delete_id)
    await state.update_data(delete_return_page=page)
    await call.message.edit_text(
        "Введите ID канала для удаления (число)",
        reply_markup=waiting_keyboard(f"channels:list:{page}"),
    )


@router.message(StateFilter(ChannelStates.waiting_for_delete_id))
async def delete_channel_by_id(message: Message, state: FSMContext, repo: Repository) -> None:
    value = (message.text or "").strip()
    data = await state.get_data()
    page = int(data.get("delete_return_page", 1))

    if not value.isdigit():
        await message.answer(
            "Неверный формат. Введите ID канала для удаления (число).",
            reply_markup=waiting_keyboard(f"channels:list:{page}"),
        )
        return

    channel_id = int(value)
    deleted = repo.delete_channel_by_id(message.from_user.id, channel_id)
    if not deleted:
        await message.answer(
            "Нет канала с таким ID. Попробуйте снова.",
            reply_markup=waiting_keyboard(f"channels:list:{page}"),
        )
        return

    await state.clear()
    channels = repo.list_channels(message.from_user.id)
    text, total_pages = _channels_page(channels, page)
    page = max(1, min(page, total_pages))
    await message.answer("Удалено ✅")
    await message.answer(text, reply_markup=channels_list_keyboard(page, total_pages))