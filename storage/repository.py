from datetime import datetime, timedelta

from storage.db import ChannelRecord, InMemoryDB, LastDigestRecord, MessageRecord, RuleRecord


class Repository:
    def __init__(self, db: InMemoryDB) -> None:
        self._db = db

    def add_channel(self, user_id: int, channel: str, source: str) -> ChannelRecord:
        user = self._db.get_user(user_id)
        record = ChannelRecord(channel_id=user.next_channel_id, value=channel, source=source)
        user.next_channel_id += 1
        user.channels.append(record)
        return record

    def list_channels(self, user_id: int) -> list[ChannelRecord]:
        return list(self._db.get_user(user_id).channels)

    def delete_channel_by_id(self, user_id: int, channel_id: int) -> bool:
        user = self._db.get_user(user_id)
        for idx, channel in enumerate(user.channels):
            if channel.channel_id == channel_id:
                del user.channels[idx]
                return True
        return False

    def add_rule(self, user_id: int, level: str, rule_type: str, value: str) -> RuleRecord:
        user = self._db.get_user(user_id)
        record = RuleRecord(
            rule_id=self._db.allocate_rule_id(),
            level=level,
            rule_type=rule_type,
            value=value,
            is_enabled=True,
        )
        user.rules.append(record)
        return record

    def list_rules(self, user_id: int, level: str | None = None) -> list[RuleRecord]:
        rules = self._db.get_user(user_id).rules
        if level is None:
            return list(rules)
        return [item for item in rules if item.level == level]

    def delete_rule(self, user_id: int, level: str, rule_id: int) -> bool:
        user = self._db.get_user(user_id)
        for idx, rule in enumerate(user.rules):
            if rule.rule_id == rule_id and rule.level == level:
                del user.rules[idx]
                return True
        return False

    def toggle_rule(self, user_id: int, level: str, rule_id: int) -> RuleRecord | None:
        user = self._db.get_user(user_id)
        for rule in user.rules:
            if rule.rule_id == rule_id and rule.level == level:
                rule.is_enabled = not rule.is_enabled
                return rule
        return None

    def set_last_digest(self, user_id: int, digest_text: str, period_hours: int, created_at: str) -> None:
        self._db.get_user(user_id).last_digest = LastDigestRecord(
            text=digest_text,
            period_hours=period_hours,
            created_at=created_at,
        )

    def get_last_digest(self, user_id: int) -> LastDigestRecord | None:
        return self._db.get_user(user_id).last_digest

    def add_message(
        self,
        user_id: int,
        text: str,
        source: str = "manual",
        created_at: datetime | None = None,
    ) -> MessageRecord:
        user = self._db.get_user(user_id)
        message = MessageRecord(
            message_id=user.next_message_id,
            text=text,
            source=source,
            created_at=created_at or datetime.now(),
        )
        user.next_message_id += 1
        user.messages.append(message)
        return message

    def list_messages_for_period(
        self,
        user_id: int,
        period_hours: int,
        now: datetime | None = None,
    ) -> list[MessageRecord]:
        current = now or datetime.now()
        threshold = current - timedelta(hours=period_hours)
        return [msg for msg in self._db.get_user(user_id).messages if msg.created_at >= threshold]