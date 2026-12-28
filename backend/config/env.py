"""Tiny environment helpers. Reads backend/.env when present so local setup is one file."""
import os
from pathlib import Path


def load_dotenv(path: Path) -> None:
    if not path.exists():
        return
    for raw in path.read_text(encoding="utf-8").splitlines():
        line = raw.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        os.environ.setdefault(key.strip(), value.strip().strip("'\""))


def text(name: str, default: str = "") -> str:
    # An empty value in .env means "not set", so the default applies.
    return os.environ.get(name, "").strip() or default


def flag(name: str, default: bool = False) -> bool:
    value = text(name)
    return default if not value else value.lower() in {"1", "true", "yes", "on"}


def number(name: str, default: float) -> float:
    return float(text(name) or default)


def items(name: str) -> list[str]:
    return [part.strip() for part in text(name).split(",") if part.strip()]
