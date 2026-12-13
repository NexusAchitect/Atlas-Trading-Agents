"""Which broker connection may carry the orders of one tenant and one mode."""

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.adapters.brokers import AlpacaBroker, BrokerAdapter, CcxtBroker, IbkrBroker
from app.models import BrokerCredential
from app.services.security import cipher

BROKER_FACTORY = None
_brokers: dict[tuple[str, str], tuple[tuple[str, str, str], BrokerAdapter]] = {}


def reset() -> None:
    _brokers.clear()


def resolve_broker(
    db: Session, tenant: str, mode: str, venue: str = "binance"
) -> BrokerAdapter | None:
    """The connection built from the credential saved for exactly this mode. A LIVE request
    never falls back to a PAPER credential, nor the other way round."""
    if BROKER_FACTORY is not None:
        return BROKER_FACTORY(db, tenant, mode)
    credential = db.scalar(
        select(BrokerCredential).where(
            BrokerCredential.tenant_id == tenant,
            BrokerCredential.mode == mode,
            BrokerCredential.venue == venue,
        )
    )
    if credential is None:
        credential = db.scalar(
            select(BrokerCredential).where(
                BrokerCredential.tenant_id == tenant, BrokerCredential.mode == mode
            )
        )
    if credential is None:
        return None
    stamp = (credential.venue, credential.key_cipher, credential.secret_cipher)
    cached = _brokers.get((tenant, mode))
    if cached is not None and cached[0] == stamp:
        return cached[1]
    box = cipher()
    key = box.decrypt(credential.key_cipher.encode()).decode()
    secret = box.decrypt(credential.secret_cipher.encode()).decode()
    broker: BrokerAdapter
    if credential.venue == "alpaca":
        broker = AlpacaBroker(key)
    elif credential.venue == "ibkr":
        broker = IbkrBroker(key)
    else:
        broker = CcxtBroker(key, secret, testnet=mode != "LIVE")
    _brokers[(tenant, mode)] = (stamp, broker)
    return broker


def route(db: Session, tenant: str, mode: str) -> tuple[BrokerAdapter | None, str]:
    """The connection allowed to carry orders of `mode`, or the reason there is none:
    NO_BROKER without a credential, VENUE_UNSUPPORTED for a venue Atlas does not send to,
    BROKER_MODE for a connection built for the other mode."""
    broker = resolve_broker(db, tenant, mode)
    if broker is None:
        return None, "NO_BROKER"
    if not broker.serves(mode):
        return None, "BROKER_MODE" if isinstance(broker, CcxtBroker) else "VENUE_UNSUPPORTED"
    return broker, ""
