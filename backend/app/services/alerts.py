import json
import logging
from pathlib import Path
from urllib import request

from app.config import settings

log = logging.getLogger("atlas.alerts")
LIVE_TAG = "[LIVE] "


def configured() -> bool:
    """True when both Telegram settings exist, so an alert can leave this machine."""
    cfg = settings()
    return bool(cfg.telegram_bot_token and cfg.telegram_chat_id)


def telegram(message: str) -> bool:
    """Send one message to the configured chat. False when it is not configured or failed."""
    if not configured():
        return False
    cfg = settings()
    body = json.dumps({"chat_id": cfg.telegram_chat_id, "text": message}).encode()
    call = request.Request(
        f"https://api.telegram.org/bot{cfg.telegram_bot_token}/sendMessage",
        data=body,
        headers={"Content-Type": "application/json"},
        method="POST",
    )
    try:
        request.urlopen(call, timeout=10)  # noqa: S310
    except (OSError, ValueError) as error:
        # An alert that cannot be delivered must not undo the action it reports: a pause or
        # a booked fill is worth more than its message.
        log.warning("Telegram alert not delivered: %s", type(error).__name__)
        return False
    return True


def notify(message: str) -> Path:
    directory = Path(settings().mail_dir).parent / "alerts"
    directory.mkdir(mode=0o700, parents=True, exist_ok=True)
    path = directory / "latest.json"
    path.write_text(json.dumps({"message": message}) + "\n", encoding="utf-8")
    telegram(message)
    return path


def notify_mode(mode: str, message: str) -> Path:
    """Alert about an order or a book; anything LIVE is tagged so it stands out in the chat."""
    return notify(f"{LIVE_TAG}{message}" if mode == "LIVE" else message)
