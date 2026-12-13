from decimal import Decimal

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import Account, Agent, Execution, Instrument, Order, Position

SYNTHETIC_SYMBOLS = {"SYNTH-ETF"}


def add_cash(account: Account, mode: str, delta: Decimal) -> None:
    if mode == "PAPER":
        account.paper_cash += delta
    elif mode == "LIVE":
        account.live_cash += delta
    else:
        account.cash += delta


def instrument_kind(db: Session, symbol: str) -> str:
    row = db.scalar(select(Instrument).where(Instrument.symbol == symbol))
    return row.kind if row is not None else "spot"


def fill_cost(
    db: Session, order: Order, price: Decimal, quantity: Decimal
) -> tuple[Decimal, Decimal, Decimal]:
    if order.symbol in SYNTHETIC_SYMBOLS:
        return price, Decimal(0), Decimal(0)
    instrument = db.scalar(select(Instrument).where(Instrument.symbol == order.symbol))
    if instrument is None:
        return price, Decimal(0), Decimal(0)
    bps = Decimal(5)
    slip = price * bps / Decimal(10000)
    fill = price + slip if order.side == "BUY" else price - slip
    fee = fill * quantity * instrument.taker_fee
    return fill, fee, bps


def _position(db: Session, order: Order) -> Position | None:
    return db.scalar(
        select(Position).where(
            Position.tenant_id == order.tenant_id,
            Position.agent_id == order.agent_id,
            Position.symbol == order.symbol,
            Position.mode == order.mode,
        )
    )


def _open_position(db: Session, account: Account, order: Order) -> Position:
    position = _position(db, order)
    if position is None:
        position = Position(
            tenant_id=order.tenant_id,
            account_id=account.id,
            agent_id=order.agent_id,
            symbol=order.symbol,
            mode=order.mode,
            quantity=Decimal(0),
            cost=Decimal(0),
        )
        db.add(position)
    return position


def _book(
    db: Session,
    account: Account,
    order: Order,
    fill_qty: Decimal,
    fill_price: Decimal,
    fee: Decimal,
) -> None:
    order.filled_quantity += fill_qty
    order.fee += fee
    db.add(
        Execution(tenant_id=order.tenant_id, order_id=order.id, quantity=fill_qty, price=fill_price)
    )
    order.state = "FILLED" if order.filled_quantity >= order.quantity else "PARTIAL"
    if order.mode != "SIMULATION":
        return
    mark = account.cash + sum(
        (
            item.cost
            for item in db.scalars(
                select(Position).where(
                    Position.account_id == account.id, Position.mode == "SIMULATION"
                )
            )
        ),
        Decimal(0),
    )
    if mark > account.equity_peak:
        account.equity_peak = mark


def _reduce_long(
    db: Session,
    account: Account,
    order: Order,
    position: Position,
    fill_qty: Decimal,
    fill_price: Decimal,
    fee: Decimal,
) -> None:
    basis = position.cost * fill_qty / position.quantity
    proceeds = fill_qty * fill_price - fee
    position.quantity -= fill_qty
    position.cost -= basis
    position.realized += proceeds - basis
    add_cash(account, order.mode, proceeds)
    if order.mode == "SIMULATION":
        account.day_pnl += proceeds - basis
    _book(db, account, order, fill_qty, fill_price, fee)


def apply_fill(
    db: Session,
    account: Account,
    order: Order,
    agent: Agent,
    fill_qty: Decimal,
    fill_price: Decimal,
    fee: Decimal,
) -> bool:
    del agent
    kind = instrument_kind(db, order.symbol)
    position = _position(db, order)
    if order.side == "SELL" and kind != "future":
        if position is None or position.quantity < fill_qty:
            return False
        _reduce_long(db, account, order, position, fill_qty, fill_price, fee)
        return True
    if order.side == "SELL" and kind == "future":
        position = position or _open_position(db, account, order)
        if position.quantity >= fill_qty and position.quantity > 0:
            _reduce_long(db, account, order, position, fill_qty, fill_price, fee)
            return True
        long_qty = max(position.quantity, Decimal(0))
        if long_qty > 0:
            _reduce_long(db, account, order, position, long_qty, fill_price, Decimal(0))
            fill_qty -= long_qty
            fee = Decimal(0)
        position.quantity -= fill_qty
        debit = fill_qty * fill_price + fee
        position.cost += debit
        add_cash(account, order.mode, -debit)
        _book(db, account, order, fill_qty, fill_price, fee)
        return True
    if order.side == "BUY" and kind == "future" and position is not None and position.quantity < 0:
        cover = min(fill_qty, abs(position.quantity))
        basis = position.cost * cover / abs(position.quantity)
        pnl = basis - (cover * fill_price + fee)
        position.quantity += cover
        position.cost -= basis
        position.realized += pnl
        add_cash(account, order.mode, basis - cover * fill_price - fee)
        if position.quantity == 0:
            position.cost = Decimal(0)
        _book(db, account, order, cover, fill_price, fee)
        return True
    add_cash(account, order.mode, -(fill_qty * fill_price + fee))
    if position is None:
        position = _open_position(db, account, order)
    position.quantity += fill_qty
    position.cost += fill_qty * fill_price + fee
    _book(db, account, order, fill_qty, fill_price, fee)
    return True
