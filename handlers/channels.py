import re

from aiogram import F, Router
from aiogram.filters import StateFilter
from aiogram.fsm.context import FSMContext
from aiogram.fsm.state import State, StatesGroup
from aiogram.types import CallbackQuery, Message
from aiogram.utils.keyboard import InlineKeyboardBuilder

from storage.db import ChannelRecord
from storage.repository import Repository

router = Router()

PAGE_SIZE = 10
USERNAME_RE = re.compile(r"^@[A-Za-z0-9_]{5,32}$")
LINK_USERNAME_RE = re.compile(
    r"^(?:https?://)?(?:www\.)?t\.me/([A-Za-z0-9_]{5,32})/?$", re.IGNORECASE
)
INVITE_RE = re.compile(
    r"^(?:https?://)?(?:www\.)?t\.me/(?:\+|joinchat/).+$", re.IGNORECASE
)


class ChannelStates(StatesGroup):
    waiting_for_username = State()
    waiting_for_link = State()
    waiting_for_delete_id = State()


def channels_home_keyboard():
    kb = InlineKeyboardBuilder()
    kb.button(text="➕ Add by @username", callback_data="channels:add_username")
    kb.button(text="➕ Add by link", callback_data="channels:add_link")
    kb.button(text="📋 Channel list", callback_data="channels:list:1")
    kb.button(text="⬅️ Back to menu", callback_data="nav:menu")
    kb.adjust(1)
    return kb.as_markup()


def waiting_keyboard(back_cb: str):
    kb = InlineKeyboardBuilder()
    kb.button(text="⬅️ Back", callback_data=back_cb)
    kb.button(text="⬅️ Back to menu", callback_data="nav:menu")
    kb.adjust(1)
    return kb.as_markup()


def channel_added_keyboard(add_more_cb: str):
    kb = InlineKeyboardBuilder()
    kb.button(text="➕ Add more", callback_data=add_more_cb)
    kb.button(text="📋 Channel list", callback_data="channels:list:1")
    kb.button(text="⬅️ Back to menu", callback_data="nav:menu")
    kb.adjust(1)
    return kb.as_markup()


def channels_list_keyboard(page: int, total_pages: int):
    kb = InlineKeyboardBuilder()
    if page > 1:
        kb.button(text="⬅️ Previous", callback_data=f"channels:list:{page - 1}")
    if page < total_pages:
        kb.button(text="➡️ Next", callback_data=f"channels:list:{page + 1}")
    kb.button(text="❌ Delete channel", callback_data=f"channels:delete_prompt:{page}")
    kb.button(text="⬅️ Back", callback_data="channels:home")
    kb.button(text="⬅️ Back to menu", callback_data="nav:menu")
    kb.adjust(2, 1, 1, 1)
    return kb.as_markup()


def _channels_page(channels: list[ChannelRecord], page: int) -> tuple[str, int]:
    if not channels:
        return "Section: Add channel\n\nThe channel list is empty.", 1

    total_pages = (len(channels) + PAGE_SIZE - 1) // PAGE_SIZE
    page = max(1, min(page, total_pages))
    start = (page - 1) * PAGE_SIZE
    end = start + PAGE_SIZE
    page_items = channels[start:end]

    lines = [f"{item.channel_id}) {item.value}" for item in page_items]
    text = "Раздел: Add channel\n\nСписок каналов:\n" + "\n".join(lines)
    if total_pages > 1:
        text += f"\n\nPage {page}/{total_pages}"
    return text, total_pages


@router.message(F.text == "➕ Add channel")
async def open_channels(message: Message, state: FSMContext) -> None:
    await state.clear()
    await message.answer("Section: Add channel", reply_markup=channels_home_keyboard())


@router.callback_query(F.data == "channels:home")
async def channels_home(call: CallbackQuery, state: FSMContext) -> None:
    await state.clear()
    await call.answer()
    if call.message:
        await call.message.edit_text(
            "Section: Add channel", reply_markup=channels_home_keyboard()
        )


@router.callback_query(F.data == "channels:add_username")
async def add_by_username_prompt(call: CallbackQuery, state: FSMContext) -> None:
    await state.set_state(ChannelStates.waiting_for_username)
    await call.answer()
    if call.message:
        await call.message.edit_text(
            "Insert the channel username in the format @channelname",
            reply_markup=waiting_keyboard("channels:home"),
        )


@router.message(StateFilter(ChannelStates.waiting_for_username))
async def add_by_username_save(
    message: Message, state: FSMContext, repo: Repository
) -> None:
    text = (message.text or "").strip()
    if not USERNAME_RE.fullmatch(text):
        await message.answer(
            "Invalid username. The format required is @channelname, with only [A-Za-z0-9_] after the '@', length 5..32.",
            reply_markup=waiting_keyboard("channels:home"),
        )
        return

    repo.add_channel(message.from_user.id, text, source="username")
    await state.clear()
    await message.answer(
        f"Channel {text} added ✅",
        reply_markup=channel_added_keyboard("channels:add_username"),
    )


@router.callback_query(F.data == "channels:add_link")
async def add_by_link_prompt(call: CallbackQuery, state: FSMContext) -> None:
    await state.set_state(ChannelStates.waiting_for_link)
    await call.answer()
    if call.message:
        await call.message.edit_text(
            "Insert the channel link (t.me/...)",
            reply_markup=waiting_keyboard("channels:home"),
        )


# --- Telegram link validation ---

TELEGRAM_LINK_RE = re.compile(
    r"^https?://t\.me/[A-Za-z0-9_]+/?$",
    re.IGNORECASE,
)


def _parse_channel_link(raw_link: str) -> str | None:
    link = raw_link.strip()

    if not TELEGRAM_LINK_RE.match(link):
        return None

    return link


# --- Handler ---


@router.message(StateFilter(ChannelStates.waiting_for_link))
async def add_by_link_save(
    message: Message,
    state: FSMContext,
    repo: Repository,
) -> None:

    if not message.from_user:
        return

    channel_input = (message.text or "").strip()

    # 1️⃣ Length protection
    if len(channel_input) > 200:
        await message.answer("Channel link is too long.")
        return

    # 2️⃣ Format validation
    parsed = _parse_channel_link(channel_input)

    if not parsed:
        await message.answer(
            "The link doesn't look like a valid t.me channel link.",
            reply_markup=waiting_keyboard("channels:home"),
        )
        return

    # 3️⃣ Save (limit protection inside repo)
    try:
        repo.add_channel(
            user_id=message.from_user.id,
            channel=parsed,
            source="invite_link",
        )
    except ValueError:
        await message.answer("Channel limit reached (max 20).")
        return

    # 4️⃣ Success
    await state.clear()

    await message.answer(
        "Channel added ✅",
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
    await call.message.edit_text(
        text, reply_markup=channels_list_keyboard(page, total_pages)
    )


@router.callback_query(F.data.startswith("channels:delete_prompt:"))
async def delete_prompt(call: CallbackQuery, state: FSMContext) -> None:
    await call.answer()
    if not call.message:
        return

    _, _, raw_page = call.data.split(":")
    page = int(raw_page)

    await state.set_state(ChannelStates.waiting_for_delete_id)
    await state.update_data(delete_return_page=page)

    await call.message.edit_text(
        "Enter the channel ID to delete (number)",
        reply_markup=waiting_keyboard(f"channels:list:{page}"),
    )


@router.message(StateFilter(ChannelStates.waiting_for_delete_id))
async def delete_channel_by_id(
    message: Message, state: FSMContext, repo: Repository
) -> None:
    value = (message.text or "").strip()
    data = await state.get_data()
    page = int(data.get("delete_return_page", 1))

    if not value.isdigit():
        await message.answer(
            "Invalid format. Please enter the channel ID to delete (number).",
            reply_markup=waiting_keyboard(f"channels:list:{page}"),
        )
        return

    channel_id = int(value)
    deleted = repo.delete_channel_by_id(message.from_user.id, channel_id)
    if not deleted:
        await message.answer(
            "There is no channel with this ID. Try again.",
            reply_markup=waiting_keyboard(f"channels:list:{page}"),
        )
        return

    await state.clear()
    channels = repo.list_channels(message.from_user.id)
    text, total_pages = _channels_page(channels, page)
    page = max(1, min(page, total_pages))
    await message.answer("Deleted ✅")
    await message.answer(text, reply_markup=channels_list_keyboard(page, total_pages))
