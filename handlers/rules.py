import re
from urllib.parse import urlparse

from aiogram import F, Router
from aiogram.filters import StateFilter
from aiogram.fsm.context import FSMContext
from aiogram.fsm.state import State, StatesGroup
from aiogram.types import CallbackQuery, Message
from aiogram.utils.keyboard import InlineKeyboardBuilder

from handlers.menu import BTN_RULES
from storage.db import RuleRecord
from storage.repository import Repository

router = Router()

LEVEL_LABELS = {
    "L1": "L1 Hard Reject",
    "L2": "L2 Soft Reject",
    "L3": "L3 Candidate",
    "L4": "L4 High Priority",
}
VALID_LEVELS = set(LEVEL_LABELS.keys())
VALID_RULE_TYPES = {"keyword", "hashtag", "entity", "event", "domain"}
VALID_EVENTS = {
    "listing",
    "funding",
    "launch",
    "hack",
    "airdrop",
    "partnership",
    "upgrade",
}
DOMAIN_RE = re.compile(r"^(?:[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?\.)+[a-z]{2,63}$")


class RuleStates(StatesGroup):
    waiting_for_value = State()
    waiting_for_delete_id = State()
    waiting_for_toggle_id = State()


def levels_keyboard():
    kb = InlineKeyboardBuilder()
    kb.button(text="L1 Hard Reject", callback_data="rules:level:L1")
    kb.button(text="L2 Soft Reject", callback_data="rules:level:L2")
    kb.button(text="L3 Candidate", callback_data="rules:level:L3")
    kb.button(text="L4 High Priority", callback_data="rules:level:L4")
    kb.button(text="⬅️ Back to menu", callback_data="nav:menu")
    kb.adjust(1)
    return kb.as_markup()


def rules_actions_keyboard(level: str):
    kb = InlineKeyboardBuilder()
    kb.button(text="➕ Add a rule", callback_data=f"rules:add:{level}")
    kb.button(
        text="🗑 Delete rule (by ID)", callback_data=f"rules:delete_prompt:{level}"
    )
    kb.button(
        text="🔁 On/Off rule (by ID)", callback_data=f"rules:toggle_prompt:{level}"
    )
    kb.button(text="⬅️ Back", callback_data="rules:levels")
    kb.button(text="⬅️ Back to menu", callback_data="nav:menu")
    kb.adjust(1)
    return kb.as_markup()


def add_type_keyboard(level: str):
    kb = InlineKeyboardBuilder()
    kb.button(text="keyword", callback_data=f"rules:add_type:{level}:keyword")
    kb.button(text="hashtag", callback_data=f"rules:add_type:{level}:hashtag")
    kb.button(text="entity", callback_data=f"rules:add_type:{level}:entity")
    kb.button(text="event", callback_data=f"rules:add_type:{level}:event")
    kb.button(text="domain", callback_data=f"rules:add_type:{level}:domain")
    kb.button(text="⬅️ Back", callback_data=f"rules:level:{level}")
    kb.button(text="⬅️ Back to menu", callback_data="nav:menu")
    kb.adjust(1)
    return kb.as_markup()


def waiting_keyboard(back_cb: str):
    kb = InlineKeyboardBuilder()
    kb.button(text="⬅️ Back", callback_data=back_cb)
    kb.button(text="⬅️ Back to menu", callback_data="nav:menu")
    kb.adjust(1)
    return kb.as_markup()


def render_rules(level: str, rules: list[RuleRecord]) -> str:
    lines = [f"Rules {level} ({len(rules)}):"]
    for rule in rules:
        status = "ON" if rule.is_enabled else "OFF"
        lines.append(
            f"ID {rule.rule_id} | {rule.rule_type} | '{rule.value}' | {status}"
        )
    if not rules:
        lines.append("—")
    return "\n".join(lines)


def _extract_domain(raw_text: str) -> str | None:
    value = raw_text.strip().lower()
    if not value:
        return None

    if "://" in value:
        parsed = urlparse(value)
        host = parsed.hostname or ""
    else:
        if "/" in value:
            parsed = urlparse(f"https://{value}")
            host = parsed.hostname or ""
        else:
            host = value

    host = host.strip(".")
    if host.startswith("www."):
        host = host[4:]
    if not DOMAIN_RE.fullmatch(host):
        return None
    return host


def _validate_rule(rule_type: str, raw_value: str) -> str | None:
    value = raw_value.strip()
    if rule_type == "keyword":
        if not value or len(value) > 64:
            return None
        return value
    if rule_type == "hashtag":
        if not value.startswith("#"):
            return None
        return value
    if rule_type == "entity":
        if not value or len(value) > 64:
            return None
        return value
    if rule_type == "event":
        event = value.lower()
        if event not in VALID_EVENTS:
            return None
        return event
    if rule_type == "domain":
        return _extract_domain(value)
    return None


@router.message(F.text == BTN_RULES)
async def open_rules(message: Message, state: FSMContext) -> None:
    await state.clear()
    await message.answer("Select the rule level:", reply_markup=levels_keyboard())


@router.callback_query(F.data == "rules:levels")
async def open_levels(call: CallbackQuery, state: FSMContext) -> None:
    await state.clear()
    await call.answer()
    if call.message:
        await call.message.edit_text(
            "Select the rule level:", reply_markup=levels_keyboard()
        )


@router.callback_query(F.data.startswith("rules:level:"))
async def open_level_rules(
    call: CallbackQuery, state: FSMContext, repo: Repository
) -> None:
    await state.clear()
    await call.answer()
    if not call.message or not call.from_user:
        return

    _, _, level = call.data.split(":")
    if level not in VALID_LEVELS:
        return
    rules = repo.list_rules(call.from_user.id, level=level)
    await call.message.edit_text(
        render_rules(level, rules), reply_markup=rules_actions_keyboard(level)
    )


@router.callback_query(F.data.startswith("rules:add:"))
async def add_rule_type_select(call: CallbackQuery, state: FSMContext) -> None:
    await state.clear()
    await call.answer()
    if not call.message:
        return

    _, _, level = call.data.split(":")
    if level not in VALID_LEVELS:
        return
    await call.message.edit_text(
        "Select rule type:", reply_markup=add_type_keyboard(level)
    )

    if len(rule_value) > 200:
        await message.answer("Rule value is too long.")
        return


@router.callback_query(F.data.startswith("rules:add_type:"))
async def add_rule_value_prompt(call: CallbackQuery, state: FSMContext) -> None:
    await call.answer()
    if not call.message:
        return

    _, _, level, rule_type = call.data.split(":")
    if level not in VALID_LEVELS or rule_type not in VALID_RULE_TYPES:
        return

    await state.set_state(RuleStates.waiting_for_value)
    await state.update_data(level=level, rule_type=rule_type)
    await call.message.edit_text(
        f"Enter a value for the type '{rule_type}'",
        reply_markup=waiting_keyboard(f"rules:add:{level}"),
    )


@router.message(StateFilter(RuleStates.waiting_for_value))
async def add_rule_value_save(
    message: Message, state: FSMContext, repo: Repository
) -> None:
    data = await state.get_data()
    level = data.get("level")
    rule_type = data.get("rule_type")
    if level not in VALID_LEVELS or rule_type not in VALID_RULE_TYPES:
        await state.clear()
        await message.answer(
            "The session has expired. Please reopen the rules section."
        )
        return

    validated = _validate_rule(rule_type, message.text or "")
    if validated is None:
        if rule_type == "event":
            hint = "Acceptable: listing, funding, launch, hack, airdrop, partnership, upgrade."
        elif rule_type == "hashtag":
            hint = "Hashtag must start with '#'."
        elif rule_type == "domain":
            hint = "Need a domain or a URL from which to extract the domain."
        else:
            hint = "The value must be non-empty and no longer than 64 characters."
        await message.answer(hint, reply_markup=waiting_keyboard(f"rules:add:{level}"))
        return

    repo.add_rule(
        message.from_user.id, level=level, rule_type=rule_type, value=validated
    )
    await state.clear()

    rules = repo.list_rules(message.from_user.id, level=level)
    await message.answer("Rule added ✅")
    await message.answer(
        render_rules(level, rules), reply_markup=rules_actions_keyboard(level)
    )


@router.callback_query(F.data.startswith("rules:delete_prompt:"))
async def delete_prompt(call: CallbackQuery, state: FSMContext) -> None:
    await call.answer()
    if not call.message:
        return

    _, _, level = call.data.split(":")
    if level not in VALID_LEVELS:
        return
    await state.set_state(RuleStates.waiting_for_delete_id)
    await state.update_data(level=level)
    await call.message.edit_text(
        "Enter the rule ID to delete",
        reply_markup=waiting_keyboard(f"rules:level:{level}"),
    )


@router.message(StateFilter(RuleStates.waiting_for_delete_id))
async def delete_rule_input(
    message: Message, state: FSMContext, repo: Repository
) -> None:
    data = await state.get_data()
    level = data.get("level")
    if level not in VALID_LEVELS:
        await state.clear()
        await message.answer(
            "The session has expired. Please reopen the rules section."
        )
        return

    value = (message.text or "").strip()
    if not value.isdigit():
        await message.answer(
            "Invalid ID format. Please enter a number.",
            reply_markup=waiting_keyboard(f"rules:level:{level}"),
        )
        return

    rule_id = int(value)
    deleted = repo.delete_rule(message.from_user.id, level=level, rule_id=rule_id)
    if not deleted:
        await message.answer(
            "Rule not found for this level. Try again.",
            reply_markup=waiting_keyboard(f"rules:level:{level}"),
        )
        return

    await state.clear()
    rules = repo.list_rules(message.from_user.id, level=level)
    await message.answer("Deleted ✅")
    await message.answer(
        render_rules(level, rules), reply_markup=rules_actions_keyboard(level)
    )


@router.callback_query(F.data.startswith("rules:toggle_prompt:"))
async def toggle_prompt(call: CallbackQuery, state: FSMContext) -> None:
    await call.answer()
    if not call.message:
        return

    _, _, level = call.data.split(":")
    if level not in VALID_LEVELS:
        return
    await state.set_state(RuleStates.waiting_for_toggle_id)
    await state.update_data(level=level)
    await call.message.edit_text(
        "Enter the rule ID to toggle ON/OFF",
        reply_markup=waiting_keyboard(f"rules:level:{level}"),
    )


@router.message(StateFilter(RuleStates.waiting_for_toggle_id))
async def toggle_rule_input(
    message: Message, state: FSMContext, repo: Repository
) -> None:
    data = await state.get_data()
    level = data.get("level")
    if level not in VALID_LEVELS:
        await state.clear()
        await message.answer(
            "The session has expired. Please reopen the rules section."
        )
        return

    value = (message.text or "").strip()
    if not value.isdigit():
        await message.answer(
            "Invalid ID format. Please enter a number.",
            reply_markup=waiting_keyboard(f"rules:level:{level}"),
        )
        return

    rule_id = int(value)

    new_enabled = repo.toggle_rule(message.from_user.id, level=level, rule_id=rule_id)
    if new_enabled is None:
        await message.answer(
            "Правило не найдено для этого уровня. Попробуйте снова.",
            reply_markup=waiting_keyboard(f"rules:level:{level}"),
        )
        return

    status = "ON" if new_enabled == 1 else "OFF"

    await state.clear()
    rules = repo.list_rules(message.from_user.id, level=level)
    await message.answer(f"ID Rule {rule_id} Now {status} ✅")
    await message.answer(
        render_rules(level, rules), reply_markup=rules_actions_keyboard(level)
    )
