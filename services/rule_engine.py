import re
from dataclasses import dataclass
from urllib.parse import urlparse

from storage.db import MessageRecord, RuleRecord

LEVEL_PRIORITY = {"L1": 4, "L2": 3, "L4": 2, "L3": 1}
URL_RE = re.compile(r"https?://[^\s]+", re.IGNORECASE)


@dataclass
class ClassifiedMessage:
    message: MessageRecord
    level: str
    matched_rule_ids: list[int]


class RuleEngine:
    @staticmethod
    def normalize_rule(raw_text: str) -> str:
        return raw_text.strip()

    @staticmethod
    def classify_message(
        message: MessageRecord, rules: list[RuleRecord]
    ) -> ClassifiedMessage:
        text = message.text
        text_lc = text.lower()
        matched_levels: set[str] = set()
        matched_rule_ids: list[int] = []

        for rule in rules:
            if not rule.is_enabled:
                continue
            if RuleEngine._rule_matches(rule, text, text_lc):
                matched_levels.add(rule.level)
                matched_rule_ids.append(rule.rule_id)

        if not matched_levels:
            # Default candidate level when no explicit match exists.
            return ClassifiedMessage(message=message, level="L3", matched_rule_ids=[])

        level = max(matched_levels, key=lambda item: LEVEL_PRIORITY.get(item, 0))
        return ClassifiedMessage(
            message=message, level=level, matched_rule_ids=matched_rule_ids
        )

    @staticmethod
    def _rule_matches(rule: RuleRecord, text: str, text_lc: str) -> bool:
        value = rule.value.strip()
        value_lc = value.lower()

        if rule.rule_type in {"keyword", "entity", "event"}:
            return value_lc in text_lc

        if rule.rule_type == "hashtag":
            return value in text

        if rule.rule_type == "domain":
            for url in URL_RE.findall(text):
                host = (urlparse(url).hostname or "").lower()
                if host.startswith("www."):
                    host = host[4:]
                if host == value_lc:
                    return True
            return False

        return False
