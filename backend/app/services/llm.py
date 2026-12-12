import json
import urllib.request
from decimal import Decimal

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.config import settings
from app.models import LlmSpend, now

CALL_USD = Decimal("0.01")


class SpendCap(RuntimeError):
    pass


def charge(db: Session, tenant: str, amount: Decimal = CALL_USD) -> None:
    day = now().date().isoformat()
    row = db.scalar(select(LlmSpend).where(LlmSpend.tenant_id == tenant, LlmSpend.day == day))
    if row is None:
        row = LlmSpend(tenant_id=tenant, day=day, usd=Decimal(0), calls=0)
        db.add(row)
        db.flush()
    if row.usd + amount > Decimal(str(settings().llm_daily_usd)):
        raise SpendCap("daily LLM spend cap reached")
    row.usd += amount
    row.calls += 1


def _priced(raw) -> tuple[str, Decimal]:
    if isinstance(raw, tuple):
        text, usage = raw
        if isinstance(usage, dict) and usage.get("usd") is not None:
            return str(text), Decimal(str(usage["usd"]))
        if isinstance(usage, dict) and usage.get("total_tokens") is not None:
            return str(text), Decimal(str(usage["total_tokens"])) * Decimal("0.000002")
        return str(text), CALL_USD
    return str(raw), CALL_USD


def complete(db: Session, tenant: str, system: str, user: str, transport=None) -> str:
    if transport is not None:
        text, amount = _priced(transport(system, user))
        charge(db, tenant, amount)
        return text
    key = settings().llm_api_key
    if not key:
        raise RuntimeError("LLM key is not configured")
    body = json.dumps(
        {
            "model": settings().llm_model,
            "messages": [{"role": "system", "content": system}, {"role": "user", "content": user}],
        }
    ).encode()
    request = urllib.request.Request(  # noqa: S310
        settings().llm_base_url.rstrip("/") + "/chat/completions",
        data=body,
        headers={"Authorization": f"Bearer {key}", "Content-Type": "application/json"},
        method="POST",
    )
    with urllib.request.urlopen(request, timeout=60) as response:  # noqa: S310
        payload = json.loads(response.read().decode())
    text = payload["choices"][0]["message"]["content"]
    usage = payload.get("usage")
    priced, amount = _priced((text, usage) if usage else text)
    charge(db, tenant, amount)
    return priced
