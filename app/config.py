from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path

from dotenv import load_dotenv


BASE_DIR = Path(__file__).resolve().parent.parent
load_dotenv(BASE_DIR / ".env")


def _parse_admin_ids(raw_value: str) -> tuple[int, ...]:
    if not raw_value.strip():
        return tuple()

    admin_ids: list[int] = []
    for item in raw_value.split(","):
        item = item.strip()
        if not item:
            continue
        admin_ids.append(int(item))
    return tuple(admin_ids)


@dataclass(frozen=True)
class Config:
    bot_token: str
    admin_ids: tuple[int, ...]
    monthly_fee: int
    db_path: str
    timezone: str


def load_config() -> Config:
    bot_token = os.getenv("BOT_TOKEN", "").strip()
    if not bot_token:
        raise ValueError("BOT_TOKEN topilmadi. .env faylga token yozing.")

    monthly_fee = int(os.getenv("MONTHLY_FEE", "100000"))
    db_path = os.getenv("DB_PATH", "fund_bot.db").strip() or "fund_bot.db"
    timezone = os.getenv("TIMEZONE", "Asia/Tashkent").strip() or "Asia/Tashkent"

    if not Path(db_path).is_absolute():
        db_path = str(BASE_DIR / db_path)

    return Config(
        bot_token=bot_token,
        admin_ids=_parse_admin_ids(os.getenv("ADMIN_IDS", "")),
        monthly_fee=monthly_fee,
        db_path=db_path,
        timezone=timezone,
    )

