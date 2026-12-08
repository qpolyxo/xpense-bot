from dataclasses import dataclass
import os
from pathlib import Path


def load_env_file(env_path: str = ".env") -> None:
    path = Path(env_path)
    if not path.exists():
        return
    for raw_line in path.read_text(encoding="utf-8").splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        key = key.strip()
        value = value.strip().strip("\"'")
        if key and key not in os.environ:
            os.environ[key] = value


@dataclass(frozen=True)
class Config:
    bot_token: str
    db_path: str
    currency: str = "сом"

    @classmethod
    def from_env(cls, env_path: str = ".env") -> "Config":
        load_env_file(env_path)
        token = os.getenv("BOT_TOKEN", "").strip()
        if not token:
            raise RuntimeError("не задан BOT_TOKEN в .env или окружении")
        db_path = os.getenv("DB_PATH", "data/expenses.db").strip() or "data/expenses.db"
        return cls(bot_token=token, db_path=db_path)
