import http.client
import json
import urllib.request
from decimal import Decimal

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.config import settings
from app.models import LlmSpend, now

CALL_USD = Decimal("0.01")
TICKS_PER_USD = Decimal(10) ** 10
MILLION = Decimal(1_000_000)


class SpendCap(RuntimeError):
    pass


class LlmError(RuntimeError):
    pass


def _today(db: Session, tenant: str) -> LlmSpend:
    day = now().date().isoformat()
    row = db.scalar(select(LlmSpend).where(LlmSpend.tenant_id == tenant, LlmSpend.day == day))
    if row is None:
        row = LlmSpend(tenant_id=tenant, day=day, usd=Decimal(0), calls=0)
        db.add(row)
        db.flush()
    return row


def _cap() -> Decimal:
    return Decimal(str(settings().llm_daily_usd))


def affordable(db: Session, tenant: str) -> bool:
    day = now().date().isoformat()
    spent = db.scalar(select(LlmSpend.usd).where(LlmSpend.tenant_id == tenant, LlmSpend.day == day))
    return (spent or Decimal(0)) + CALL_USD <= _cap()


def charge(db: Session, tenant: str, amount: Decimal = CALL_USD, strict: bool = True) -> None:
    row = _today(db, tenant)
    if strict and row.usd + amount > _cap():
        raise SpendCap("daily LLM spend cap reached")
    row.usd += amount
    row.calls += 1


def _tokens_usd(usage: dict) -> Decimal | None:
    """Price by token type. Reasoning bills as output when completion_tokens leaves it out.

    Gemini reports thinking only through total_tokens, so whatever the total holds beyond
    the prompt bills as output.
    """
    cfg = settings()
    if usage.get("prompt_tokens") is None or usage.get("completion_tokens") is None:
        if usage.get("total_tokens") is None:
            return None
        return Decimal(int(usage["total_tokens"])) * cfg.llm_output_usd_per_million / MILLION
    prompt = int(usage["prompt_tokens"])
    output = int(usage["completion_tokens"])
    reasoning = int((usage.get("completion_tokens_details") or {}).get("reasoning_tokens") or 0)
    total = usage.get("total_tokens")
    if total is None:
        output += reasoning
    else:
        output = max(output, int(total) - prompt)
    return (
        Decimal(prompt) * cfg.llm_input_usd_per_million
        + Decimal(output) * cfg.llm_output_usd_per_million
    ) / MILLION


def _priced(raw) -> tuple[str, Decimal]:
    if isinstance(raw, tuple):
        text, usage = raw
        if isinstance(usage, dict) and usage.get("usd") is not None:
            return str(text), Decimal(str(usage["usd"]))
        if isinstance(usage, dict) and usage.get("cost_in_usd_ticks") is not None:
            return str(text), Decimal(int(usage["cost_in_usd_ticks"])) / TICKS_PER_USD
        if isinstance(usage, dict):
            amount = _tokens_usd(usage)
            if amount is not None:
                return str(text), amount
        return str(text), CALL_USD
    return str(raw), CALL_USD


def remote(system: str, user: str):
    cfg = settings()
    body = json.dumps(
        {
            "model": cfg.llm_model,
            "messages": [{"role": "system", "content": system}, {"role": "user", "content": user}],
        }
    ).encode()
    request = urllib.request.Request(  # noqa: S310
        cfg.llm_base_url.rstrip("/") + "/chat/completions",
        data=body,
        headers={"Authorization": f"Bearer {cfg.llm_api_key}", "Content-Type": "application/json"},
        method="POST",
    )
    try:
        with urllib.request.urlopen(request, timeout=cfg.llm_timeout_seconds) as response:  # noqa: S310
            payload = json.loads(response.read().decode())
        text = payload["choices"][0]["message"]["content"]
        usage = payload.get("usage")
    except (
        OSError,
        http.client.HTTPException,
        ValueError,
        LookupError,
        TypeError,
        AttributeError,
    ) as error:
        raise LlmError("LLM request failed") from error
    return (text, usage) if usage else text


def complete(db: Session, tenant: str, system: str, user: str, transport=None) -> str:
    """Refuse before the call when the day's budget is spent; charge every call that was made."""
    if transport is None and not settings().llm_api_key:
        raise RuntimeError("LLM key is not configured")
    if not affordable(db, tenant):
        raise SpendCap("daily LLM spend cap reached")
    raw = transport(system, user) if transport is not None else remote(system, user)
    text, amount = _priced(raw)
    charge(db, tenant, amount, strict=False)
    return text
