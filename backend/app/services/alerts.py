import json
from pathlib import Path
from urllib import request

from app.config import settings


def notify(message: str) -> Path:
    directory = Path(settings().mail_dir).parent / "alerts"
    directory.mkdir(mode=0o700, parents=True, exist_ok=True)
    path = directory / "latest.json"
    path.write_text(json.dumps({"message": message}) + "\n", encoding="utf-8")
    token, chat = settings().telegram_bot_token, settings().telegram_chat_id
    if token and chat:
        body = json.dumps({"chat_id": chat, "text": message}).encode()
        call = request.Request(
            f"https://api.telegram.org/bot{token}/sendMessage",
            data=body,
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        request.urlopen(call, timeout=10)  # noqa: S310
    return path
