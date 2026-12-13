import hashlib

PREFIX = "atlas-"
MAX_LENGTH = 36


def client_order_id(tenant: str, key: str) -> str:
    """Stable broker id for one order: at most 36 characters from [a-z0-9-]."""
    digest = hashlib.sha256(f"{tenant}:{key}".encode()).hexdigest()
    return PREFIX + digest[: MAX_LENGTH - len(PREFIX)]
