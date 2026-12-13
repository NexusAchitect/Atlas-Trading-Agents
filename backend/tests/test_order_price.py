"""Owner limits, the paper taker when the testnet charges nothing, and the testnet ticker."""

from decimal import Decimal

import ccxt
from conftest import signup
from paper_kit import (
    account,
    audits,
    connect,
    mark,
    order,
    paper_agent,
    place,
    publish,
    round_trip,
    set_ticker,
)
from sqlalchemy import select

from app.db import SessionLocal
from app.models import User
from app.services.drift import measure
from app.worker import maintain

TAKER = Decimal("0.001")


def _desk(client, monkeypatch, email: str):
    signup(client, email)
    exchange = connect(monkeypatch)
    agent = paper_agent(client)
    mark(client, "100")
    mark(client, "100")
    return exchange, agent


def _posts(exchange) -> list[dict]:
    return [
        params for verb, path, params in exchange.requests if (verb, path) == ("POST", "/order")
    ]


def test_owner_limit_rests_away_from_the_market_and_can_be_cancelled(client, monkeypatch):
    exchange, agent = _desk(client, monkeypatch, "limit@example.com")
    set_ticker(exchange, "100")
    placed = place(client, agent, "limit-far-1", price="40")
    assert (placed.priced_by, placed.price) == ("owner", Decimal("40"))
    assert maintain() == 1
    sent = order("limit-far-1")
    assert sent.state == "SUBMITTED"
    assert sent.price == Decimal("40")
    assert audits("order.repriced") == []
    assert Decimal(_posts(exchange)[-1]["price"]) == Decimal("40")
    cancelled = client.post(f"/api/orders/{sent.id}/cancel")
    assert cancelled.status_code == 200, cancelled.text
    assert cancelled.json()["state"] == "CANCELLED"
    assert exchange.book[sent.client_order_id]["status"] == "CANCELED"
    assert exchange.count("POST", "/order") == 1


def test_non_positive_price_is_rejected(client, monkeypatch):
    _desk(client, monkeypatch, "bad-price@example.com")
    agent = paper_agent(client, name="Again")
    for price in ("0", "-1", "0.00"):
        refused = client.post(
            "/api/orders",
            json={
                "agent_id": agent["id"],
                "quantity": "1",
                "idempotency_key": f"bad-price-{price}",
                "price": price,
            },
        )
        assert refused.status_code == 422, refused.text


def test_owner_price_outside_the_band_or_the_notional_cap_is_refused(client, monkeypatch):
    client_desk, agent = _desk(client, monkeypatch, "band-owner@example.com")
    del client_desk
    tight = client.put(
        "/api/risk/policy",
        json={"max_order": "5000", "max_exposure": "20000", "price_band": "1"},
    )
    assert tight.status_code == 200, tight.text
    inside = place(client, agent, "band-inside", price="100")
    assert (inside.state, inside.priced_by, inside.price) == ("QUEUED", "owner", Decimal("100"))
    outside = client.post(
        "/api/orders",
        json={
            "agent_id": agent["id"],
            "quantity": "1",
            "idempotency_key": "band-outside",
            "price": "110",
        },
    )
    assert outside.status_code == 200, outside.text
    assert outside.json()["accepted"] is False
    assert "PRICE_BAND" in outside.json()["reasons"]

    opened = client.put(
        "/api/risk/policy",
        json={"max_order": "1000", "max_exposure": "20000"},
    )
    assert opened.status_code == 200, opened.text
    # The candle is 100, inside the order cap. The limit of 1500 is what the notional uses.
    large = client.post(
        "/api/orders",
        json={
            "agent_id": agent["id"],
            "quantity": "1",
            "idempotency_key": "notional-outside",
            "price": "1500",
        },
    )
    assert large.json()["accepted"] is False
    assert "ORDER_LIMIT" in large.json()["reasons"]


def test_zero_testnet_fee_books_the_taker_and_stays_reconciled(client, monkeypatch):
    exchange, agent = _desk(client, monkeypatch, "sim-fee@example.com")
    placed = place(client, agent, "sim-fee-buy")
    assert maintain() == 1
    exchange.fill(placed.client_order_id, "1")
    assert maintain() == 0
    done = order("sim-fee-buy")
    assert done.fee == Decimal("100") * TAKER
    charged = sum(
        (
            Decimal(str(amount))
            for asset, amount in (done.broker_fees or {}).items()
            if asset == "USDT"
        ),
        Decimal(0),
    )
    assert charged == 0
    assert Decimal(audits("order.filled")[-1]["simulated_fee"]) == done.fee
    book = account()
    assert book.paper_cash == Decimal("10000") - Decimal("100") - done.fee
    assert exchange.wallet["USDT"] == Decimal("9900")
    assert (book.paper_reconcile_status, book.paper_reconcile_reasons) == ("ok", [])


def test_a_reported_fee_is_booked_as_reported(client, monkeypatch):
    exchange, agent = _desk(client, monkeypatch, "real-fee@example.com")
    placed = place(client, agent, "real-fee-buy")
    assert maintain() == 1
    exchange.fill(placed.client_order_id, "1", commission="0.04")
    assert maintain() == 0
    done = order("real-fee-buy")
    assert done.fee == Decimal("0.04")
    assert done.broker_fees == {"USDT": "0.04"}
    assert "simulated_fee" not in audits("order.filled")[-1]
    assert account().paper_reconcile_status == "ok"


def test_closed_trade_return_includes_the_simulated_fee(client, monkeypatch):
    signup(client, "fee-return@example.com")
    exchange = connect(monkeypatch)
    publish("fee-strat", ["0.01"])
    agent = paper_agent(client, strategy_id="fee-strat")
    round_trip(client, exchange, agent, "fee-trip", "100", "102")
    with SessionLocal() as db:
        tenant = db.scalars(select(User.tenant_id)).one()
        report = measure(db, tenant, "fee-strat")
    gross = (Decimal("102") - Decimal("100")) / Decimal("100")
    net = (
        Decimal("102") - Decimal("100") - Decimal("100") * TAKER - Decimal("102") * TAKER
    ) / Decimal("100")
    assert report.closed_trades == 1
    assert report.realized == net
    assert report.realized != gross
    assert account().paper_reconcile_status == "ok"


def test_market_paper_order_leaves_at_the_testnet_price(client, monkeypatch):
    exchange, agent = _desk(client, monkeypatch, "reprice@example.com")
    set_ticker(exchange, "250")
    placed = place(client, agent, "reprice-buy")
    assert (placed.priced_by, placed.price) == ("market", Decimal("100"))
    assert maintain() == 1
    sent = order("reprice-buy")
    assert sent.state == "SUBMITTED"
    assert sent.price == Decimal("250")
    assert Decimal(_posts(exchange)[-1]["price"]) == Decimal("250")
    event = audits("order.repriced")[-1]
    assert (Decimal(event["previous"]), Decimal(event["price"])) == (Decimal("100"), Decimal("250"))
    exchange.fill(sent.client_order_id, "1", price="250")
    assert maintain() == 0
    assert order("reprice-buy").slippage_bps == 0


def test_owner_order_keeps_its_price_when_the_testnet_differs(client, monkeypatch):
    exchange, agent = _desk(client, monkeypatch, "owner-keeps@example.com")
    set_ticker(exchange, "250")
    place(client, agent, "owner-keeps-1", price="80")
    assert maintain() == 1
    sent = order("owner-keeps-1")
    assert (sent.state, sent.priced_by, sent.price) == ("SUBMITTED", "owner", Decimal("80"))
    assert Decimal(_posts(exchange)[-1]["price"]) == Decimal("80")
    assert audits("order.repriced") == []


def test_missing_ticker_leaves_the_order_queued(client, monkeypatch):
    exchange, agent = _desk(client, monkeypatch, "no-ticker@example.com")
    set_ticker(exchange, None)
    place(client, agent, "no-ticker-1")
    assert maintain() == 0
    waiting = order("no-ticker-1")
    assert waiting.state == "QUEUED"
    assert waiting.submitted_at is None
    assert waiting.price == Decimal("100")
    assert exchange.count("POST", "/order") == 0
    assert maintain() == 0
    assert exchange.count("POST", "/order") == 0
    set_ticker(exchange, "180")
    assert maintain() == 1
    sent = order("no-ticker-1")
    assert (sent.state, sent.price) == ("SUBMITTED", Decimal("180"))
    assert exchange.count("POST", "/order") == 1


def test_unreachable_ticker_does_not_send_the_candle_price(client, monkeypatch):
    exchange, agent = _desk(client, monkeypatch, "ticker-down@example.com")
    set_ticker(exchange, "250")
    exchange.fail("GET", "/24hr", ccxt.NetworkError("ticker down"))
    place(client, agent, "ticker-down-1")
    assert maintain() == 0
    waiting = order("ticker-down-1")
    assert waiting.state == "QUEUED"
    assert waiting.submitted_at is None
    assert waiting.price == Decimal("100")
    assert exchange.count("POST", "/order") == 0
