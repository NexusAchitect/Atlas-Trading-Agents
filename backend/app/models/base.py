import uuid
from datetime import UTC, datetime

from app.db import Base

__all__ = ["Base", "now", "uid"]


def uid() -> str:
    return str(uuid.uuid4())


def now() -> datetime:
    return datetime.now(UTC)
