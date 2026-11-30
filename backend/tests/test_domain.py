from dataclasses import replace
from datetime import timedelta
from decimal import Decimal

import pytest
from conftest import ANSWERS

from app.domain.risk import RiskContext, evaluate
from app.domain.strategy import signal
from app.domain.suitability import assess
from app.models import now
from app.schemas import ProfileInput


def context():
    timestamp = now()
    return RiskContext(
        quantity=Decimal(1),
        price=Decimal(100),
        cash=Decimal(10000),
        reserved=Decimal(0),
        exposure=Decimal(0),
        agent_exposure=Decimal(0),
        agent_capital=Decimal(5000),
        max_order=Decimal(1000),
        max_exposure=Decimal(5000),
        killed=False,
        monitoring=True,
        strategy_available=True,
        eligible=True,
        quote_time=timestamp,
        now=timestamp,
    )


@pytest.mark.parametrize(
    "updates,reason",
    [
        ({"killed": True}, "KILL_SWITCH"),
        ({"monitoring": False}, "AGENT_NOT_MONITORING"),
        ({"strategy_available": False}, "STRATEGY_UNAVAILABLE"),
        ({"eligible": False}, "NOT_ELIGIBLE"),
        ({"cash": Decimal(1)}, "INSUFFICIENT_CASH"),
        ({"max_order": Decimal(1)}, "ORDER_LIMIT"),
        ({"exposure": Decimal(5000)}, "ACCOUNT_EXPOSURE"),
        ({"agent_capital": Decimal(1)}, "AGENT_CAPITAL"),
        ({"quantity": Decimal(0)}, "INVALID_NOTIONAL"),
    ],
)
def test_risk_rules(updates, reason):
    assert reason in evaluate(replace(context(), **updates))


def test_stale_and_future_data_blocked():
    ctx = context()
    assert "STALE_MARKET_DATA" in evaluate(replace(ctx, quote_time=ctx.now - timedelta(seconds=31)))
    assert "STALE_MARKET_DATA" in evaluate(replace(ctx, quote_time=ctx.now + timedelta(seconds=1)))
    assert evaluate(ctx) == []


def test_capacity_overrides_tolerance():
    result = assess(ProfileInput(**{**ANSWERS, "tolerance": 4, "loss_capacity": 0}))
    assert result["tolerance_score"] == 100
    assert result["effective_score"] == 0
    assert result["eligible"] is False


def test_completed_bar_signal():
    assert signal([Decimal(i) for i in range(1, 7)]) == "BUY"
    assert signal([Decimal(1)] * 6) == "HOLD"
    assert signal([Decimal(100)]) == "HOLD"
