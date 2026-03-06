from dataclasses import dataclass
import os
from dotenv import load_dotenv


@dataclass(frozen=True)
class Config:
    bot_token: str
    db_path: str
    tg_api_id: int | None = None
    tg_api_hash: str | None = None

    @classmethod
    def from_env(cls) -> "Config":
        load_dotenv()

        bot_token = os.getenv("BOT_TOKEN", "").strip()
        if not bot_token:
            raise RuntimeError("BOT_TOKEN is not set. Put it in .env.")

        db_path = os.getenv("DB_PATH", "./data.sqlite3").strip()

        tg_api_id_raw = os.getenv("TG_API_ID", "").strip()
        tg_api_hash = os.getenv("TG_API_HASH", "").strip()

        tg_api_id = int(tg_api_id_raw) if tg_api_id_raw else None
        tg_api_hash_val = tg_api_hash if tg_api_hash else None

        return cls(
            bot_token=bot_token,
            db_path=db_path,
            tg_api_id=tg_api_id,
            tg_api_hash=tg_api_hash_val,
        )
