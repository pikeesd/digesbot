import asyncio
import logging
from urllib.parse import urlparse

from telethon import TelegramClient, events

from config import Config
from storage import SQLiteDB, Repository

log = logging.getLogger("worker")


def extract_username(value: str) -> str | None:
    """
    Supports:
      - @channelname
      - t.me/channelname
      - https://t.me/channelname
      - plain channelname
    Rejects invite links:
      - t.me/+xxxx
      - t.me/joinchat/xxxx
    """
    v = (value or "").strip()
    if not v:
        return None

    # "@channelname"
    if v.startswith("@"):
        u = v[1:].strip()
        return u if u else None

    # "t.me/channelname" or "https://t.me/channelname"
    if "t.me/" in v:
        s = v if v.startswith(("http://", "https://")) else "https://" + v
        p = urlparse(s)
        path = (p.path or "").strip("/")  # "channelname" or "+xxxx" or "joinchat/xxxx"
        if not path:
            return None

        path = path.split("?", 1)[0].strip("/")
        if not path:
            return None

        if path.startswith("+") or path.startswith("joinchat/"):
            return None

        # keep only first segment if any
        return path.split("/", 1)[0].strip() or None

    # plain "channelname" (simple heuristic)
    if v.isidentifier():
        return v

    return None


async def main():
    logging.basicConfig(level=logging.INFO)
    log.info("WORKER STARTED")

    config = Config.from_env()

    if not getattr(config, "tg_api_id", None) or not getattr(
        config, "tg_api_hash", None
    ):
        raise RuntimeError("TG_API_ID / TG_API_HASH missing in .env")

    db = SQLiteDB(config.db_path)
    db.init()
    repo = Repository(db)

    client = TelegramClient("tg_digest_worker", config.tg_api_id, config.tg_api_hash)
    await client.start()  # first time: phone/code/2FA

    # map chat_id -> set(user_id) who added this channel
    chat_to_users: dict[int, set[int]] = {}

    async def refresh_sources():
        nonlocal chat_to_users
        log.info("refresh_sources tick")

        new_map: dict[int, set[int]] = {}

        cur = db.conn.cursor()
        cur.execute("SELECT user_id, value, source FROM channels")
        rows = cur.fetchall()
        log.info("channels_in_db=%d", len(rows))

        for r in rows:
            user_id = int(r["user_id"])
            value = r["value"]

            username = extract_username(value)
            if not username:
                log.warning("Skip unsupported channel link (invite?) value=%s", value)
                continue

            try:
                entity = await client.get_entity(username)
                chat_id = int(entity.id)
                new_map.setdefault(chat_id, set()).add(user_id)
                log.info("Resolved %s -> chat_id=%s", username, chat_id)

                # BACKFILL: take last 20 messages so DB fills immediately (no waiting)
                count = 0
                try:
                    async for msg in client.iter_messages(entity, limit=20):
                        text = (msg.message or "").strip()
                        if not text:
                            continue
                        try:
                            # IMPORTANT: name must match Repository.add_message signature
                            repo.add_message(
                                user_id=user_id,
                                text=text,
                                source=username,  # readable in DB
                                created_at=msg.date,
                            )
                            count += 1
                        except Exception as e:
                            log.warning("DB insert error for %s: %s", username, e)

                    log.info("Backfill %s: %d msgs", username, count)
                except Exception as e:
                    log.exception("DB insert error for %s", username)

            except Exception as e:
                log.warning("Failed to resolve %s: %s", username, e)

        chat_to_users = new_map
        log.info("Active sources=%d", len(chat_to_users))

    @client.on(events.NewMessage)
    async def on_message(event):
        chat_id = int(event.chat_id or 0)
        if chat_id == 0:
            return
        if chat_id not in chat_to_users:
            return

        text = (event.raw_text or "").strip()
        if not text:
            return

        dt = event.message.date

        # write message for EACH user that subscribed this source
        for user_id in chat_to_users[chat_id]:
            try:
                repo.add_message(
                    user_id=user_id,
                    text=text,
                    source=str(chat_id),
                    created_at=dt,
                )
            except Exception as e:
                log.exception(
                    "DB insert failed user_id=%s chat_id=%s err=%s", user_id, chat_id, e
                )

        log.info(
            "saved chat_id=%s len=%s users=%s",
            chat_id,
            len(text),
            len(chat_to_users[chat_id]),
        )

    # refresh loop (keeps worker alive)
    while True:
        await refresh_sources()
        await asyncio.sleep(30)


if __name__ == "__main__":
    asyncio.run(main())
