import asyncio
import json
import logging
from datetime import timezone

from telethon import TelegramClient, events

from config import Config
from storage import Repository, SQLiteDB  # <-- после того, как добавим SQLiteDB


log = logging.getLogger("worker")


async def main():
    logging.basicConfig(level=logging.INFO)

    config = Config.from_env()

    db = SQLiteDB(config.db_path)
    db.init()
    repo = Repository(db)

    client = TelegramClient("tg_digest_worker", config.tg_api_id, config.tg_api_hash)
    await client.start()  # при первом запуске попросит телефон/код

    active_chat_ids: set[int] = set()

    async def refresh_sources():
        nonlocal active_chat_ids
        sources = repo.list_channels()  # должен возвращать список каналов

        new_ids = set()
        for s in sources:
            try:
                # s.value: "@channel" или "https://t.me/...."
                val = s.value.strip()

                if val.startswith("@"):
                    entity = await client.get_entity(val[1:])
                elif "t.me/" in val:
                    # t.me/username
                    username = val.split("t.me/")[-1].split("?")[0].strip("/")
                    if username.startswith("+") or "joinchat" in val:
                        # invite: для MVP можно пока пропустить или обработать позже
                        log.warning("Invite links not handled in MVP yet: %s", val)
                        continue
                    entity = await client.get_entity(username)
                else:
                    log.warning("Unknown channel value: %s", val)
                    continue

                new_ids.add(entity.id)

            except Exception as e:
                log.warning("Failed to resolve source=%s error=%s", s, e)

        active_chat_ids = new_ids
        log.info("Active sources=%d", len(active_chat_ids))

    @client.on(events.NewMessage)
    async def on_message(event):
        if event.chat_id not in active_chat_ids:
            return

        text = event.raw_text or ""
        msg = event.message

        dt = msg.date
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=timezone.utc)

        raw = json.dumps(msg.to_dict(), ensure_ascii=False)

        repo.save_message(
            source=str(event.chat_id),
            msg_id=msg.id,
            dt=dt.isoformat(),
            text=text,
            raw=raw,
        )
        log.info("saved chat_id=%s msg_id=%s len=%s", event.chat_id, msg.id, len(text))

    # периодическое обновление списка источников
    while True:
        await refresh_sources()
        await asyncio.sleep(30)


if __name__ == "__main__":
    asyncio.run(main())