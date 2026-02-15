from datetime import datetime, timedelta

from storage.db import SQLiteDB, ChannelRecord, RuleRecord, MessageRecord, LastDigestRecord


class Repository:
    def __init__(self, db: SQLiteDB) -> None:
        self._db = db

    # ---------- Channels ----------
    def add_channel(self, user_id: int, channel: str, source: str) -> ChannelRecord:
        cur = self._db.conn.cursor()
        cur.execute(
            "INSERT INTO channels(user_id, value, source) VALUES (?, ?, ?)",
            (user_id, channel, source),
        )
        self._db.conn.commit()
        channel_id = int(cur.lastrowid)
        return ChannelRecord(channel_id=channel_id, value=channel, source=source)

    def list_channels(self, user_id: int) -> list[ChannelRecord]:
        cur = self._db.conn.cursor()
        cur.execute(
            "SELECT id, value, source FROM channels WHERE user_id=? ORDER BY id ASC",
            (user_id,),
        )
        rows = cur.fetchall()
        return [ChannelRecord(channel_id=int(r["id"]), value=r["value"], source=r["source"]) for r in rows]

    def delete_channel_by_id(self, user_id: int, channel_id: int) -> bool:
        cur = self._db.conn.cursor()
        cur.execute("DELETE FROM channels WHERE user_id=? AND id=?", (user_id, channel_id))
        self._db.conn.commit()
        return cur.rowcount > 0

    # ---------- Rules ----------
    def add_rule(self, user_id: int, level: str, rule_type: str, value: str) -> RuleRecord:
        cur = self._db.conn.cursor()
        cur.execute(
            "INSERT INTO rules(user_id, level, rule_type, value, is_enabled) VALUES (?, ?, ?, ?, 1)",
            (user_id, level, rule_type, value),
        )
        self._db.conn.commit()
        rule_id = int(cur.lastrowid)
        return RuleRecord(rule_id=rule_id, level=level, rule_type=rule_type, value=value, is_enabled=True)

    def list_rules(self, user_id: int, level: str | None = None) -> list[RuleRecord]:
        cur = self._db.conn.cursor()
        if level is None:
            cur.execute(
                "SELECT id, level, rule_type, value, is_enabled FROM rules WHERE user_id=? ORDER BY id ASC",
                (user_id,),
            )
        else:
            cur.execute(
                "SELECT id, level, rule_type, value, is_enabled FROM rules WHERE user_id=? AND level=? ORDER BY id ASC",
                (user_id, level),
            )
        rows = cur.fetchall()
        return [
            RuleRecord(
                rule_id=int(r["id"]),
                level=r["level"],
                rule_type=r["rule_type"],
                value=r["value"],
                is_enabled=bool(r["is_enabled"]),
            )
            for r in rows
        ]

    def delete_rule(self, user_id: int, level: str, rule_id: int) -> bool:
        cur = self._db.conn.cursor()
        cur.execute("DELETE FROM rules WHERE user_id=? AND level=? AND id=?", (user_id, level, rule_id))
        self._db.conn.commit()
        return cur.rowcount > 0

    def toggle_rule(self, user_id: int, rule_id: int) -> bool:
        cur = self._db.conn.cursor()
        cur.execute(
            "UPDATE rules SET is_enabled = CASE is_enabled WHEN 1 THEN 0 ELSE 1 END WHERE user_id=? AND id=?",
            (user_id, rule_id),
        )
        self._db.conn.commit()
        return cur.rowcount > 0

    # ---------- Messages ----------
    def add_message(self, user_id: int, text: str, source: str, created_at: datetime) -> MessageRecord:
        created_at_s = created_at.strftime("%Y-%m-%d %H:%M:%S")
        cur = self._db.conn.cursor()
        cur.execute(
            "INSERT OR IGNORE INTO messages(user_id, text, source, created_at) VALUES (?, ?, ?, ?)",
            (user_id, text, source, created_at_s),
        )
        self._db.conn.commit()
        message_id = int(cur.lastrowid)
        return MessageRecord(message_id=message_id, text=text, source=source, created_at=created_at)

    def list_messages_for_period(self, user_id: int, period_hours: int, now: datetime) -> list[MessageRecord]:
        cutoff = now - timedelta(hours=period_hours)
        cutoff_s = cutoff.strftime("%Y-%m-%d %H:%M:%S")

        cur = self._db.conn.cursor()
        cur.execute(
            "SELECT id, text, source, created_at FROM messages "
            "WHERE user_id=? AND created_at>=? "
            "ORDER BY id DESC",
            (user_id, cutoff_s),
        )
        rows = cur.fetchall()
        out: list[MessageRecord] = []
        for r in rows:
            dt = datetime.strptime(r["created_at"], "%Y-%m-%d %H:%M:%S")
            out.append(MessageRecord(message_id=int(r["id"]), text=r["text"], source=r["source"], created_at=dt))
        return out

    # ---------- Last digest ----------
    def set_last_digest(self, user_id: int, digest_text: str, hours: int, period_hours: int, created_at: str) -> None:
        cur = self._db.conn.cursor()
        cur.execute("""
        INSERT INTO last_digest(user_id, text, hours, period_hours, created_at)
        VALUES (?, ?, ?, ?, ?)
        ON CONFLICT(user_id) DO UPDATE SET
            text=excluded.text,
            hours=excluded.hours,
            period_hours=excluded.period_hours,
            created_at=excluded.created_at
        """, (user_id, digest_text, hours, period_hours, created_at))
        self._db.conn.commit()

    def get_last_digest(self, user_id: int) -> LastDigestRecord | None:
        cur = self._db.conn.cursor()
        cur.execute("SELECT text, hours, period_hours, created_at FROM last_digest WHERE user_id=?", (user_id,))
        row = cur.fetchone()
        if not row:
            return None
        return LastDigestRecord(
            text=row["text"],
            hours=int(row["hours"]),
            period_hours=int(row["period_hours"]),
            created_at=row["created_at"],
        )