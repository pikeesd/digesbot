from dataclasses import dataclass, field
from datetime import datetime

import sqlite3
from pathlib import Path


@dataclass
class ChannelRecord:
    channel_id: int
    value: str
    source: str


@dataclass
class RuleRecord:
    rule_id: int
    level: str
    rule_type: str
    value: str
    is_enabled: bool = True


@dataclass
class LastDigestRecord:
    text: str
    hours: int
    period_hours: int
    created_at: str


@dataclass
class MessageRecord:
    message_id: int
    text: str
    source: str
    created_at: datetime


@dataclass
class UserRecord:
    channels: list[ChannelRecord] = field(default_factory=list)
    next_channel_id: int = 1
    rules: list[RuleRecord] = field(default_factory=list)
    messages: list[MessageRecord] = field(default_factory=list)
    next_message_id: int = 1
    last_digest: LastDigestRecord | None = None


class InMemoryDB:
    def __init__(self) -> None:
        self._users: dict[int, UserRecord] = {}
        self._next_rule_id: int = 1

    def get_user(self, user_id: int) -> UserRecord:
        if user_id not in self._users:
            self._users[user_id] = UserRecord()
        return self._users[user_id]

    def allocate_rule_id(self) -> int:
        value = self._next_rule_id
        self._next_rule_id += 1
        return value


class SQLiteDB:
    def __init__(self, path: str) -> None:
        self.path = str(Path(path))
        self.conn = sqlite3.connect(self.path, check_same_thread=False)
        self.conn.row_factory = sqlite3.Row

        # Нормально для 2 процессов (бот + воркер)
        self.conn.execute("PRAGMA journal_mode=WAL;")
        self.conn.execute("PRAGMA synchronous=NORMAL;")
        self.conn.execute("PRAGMA busy_timeout=5000;")
        self.conn.execute("PRAGMA foreign_keys = ON;")

    def init(self) -> None:
        cur = self.conn.cursor()

        cur.execute(
            """
        CREATE TABLE IF NOT EXISTS users (
            id INTEGER PRIMARY KEY
        )
        """
        )

        cur.execute(
            """
        CREATE TABLE IF NOT EXISTS channels (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            user_id INTEGER NOT NULL,
            value TEXT NOT NULL,
            source TEXT NOT NULL,
            FOREIGN KEY(user_id) REFERENCES users(id) ON DELETE CASCADE
        )
        """
        )

        cur.execute(
            """
        CREATE TABLE IF NOT EXISTS rules (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            user_id INTEGER NOT NULL,
            level TEXT NOT NULL,
            rule_type TEXT NOT NULL,
            value TEXT NOT NULL,
            is_enabled INTEGER NOT NULL,
            FOREIGN KEY(user_id) REFERENCES users(id) ON DELETE CASCADE

        )
        """
        )

        cur.execute(
            """
        CREATE TABLE IF NOT EXISTS messages (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            user_id INTEGER NOT NULL,
            text TEXT NOT NULL,
            source TEXT NOT NULL,
            created_at TEXT NOT NULL,
            FOREIGN KEY(user_id) REFERENCES users(id) ON DELETE CASCADE

        )
        """
        )

        cur.execute(
            """
        CREATE TABLE IF NOT EXISTS last_digest (
            user_id INTEGER PRIMARY KEY,
            text TEXT NOT NULL,
            hours INTEGER NOT NULL,
            period_hours INTEGER NOT NULL,
            created_at TEXT NOT NULL,
            FOREIGN KEY(user_id) REFERENCES users(id) ON DELETE CASCADE

        )
        """
        )
        cur.execute(
            """
        CREATE TABLE IF NOT EXISTS llm_usage (
        user_id INTEGER NOT NULL,
        date TEXT NOT NULL,
        count INTEGER NOT NULL,
        PRIMARY KEY(user_id, date)
        );
        """
        )

        cur.execute(
            """
        CREATE UNIQUE INDEX IF NOT EXISTS idx_messages_dedupe
        ON messages(user_id, source, created_at, text)
        """
        )

        cur.execute("CREATE INDEX IF NOT EXISTS idx_channels_user ON channels(user_id)")
        cur.execute("CREATE INDEX IF NOT EXISTS idx_rules_user ON rules(user_id)")
        cur.execute("CREATE INDEX IF NOT EXISTS idx_messages_user ON messages(user_id)")

        self.conn.commit()
