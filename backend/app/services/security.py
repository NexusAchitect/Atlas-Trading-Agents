import hashlib
import json
import secrets
from datetime import timedelta

from cryptography.fernet import Fernet
from fastapi import Depends, HTTPException, Request
from pwdlib import PasswordHash
from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

from app.config import settings
from app.db import get_db
from app.models import AuthSession, AuthToken, RateLimit, User, now

passwords = PasswordHash.recommended()
DUMMY_HASH = passwords.hash("timing-equalization-only")


def hashed(value: str) -> str:
    return hashlib.sha256(value.encode()).hexdigest()


def cipher() -> Fernet:
    return Fernet(settings().encryption_key.encode())


def throttle(db: Session, request: Request, purpose: str, identity: str = "") -> None:
    host = request.client.host if request.client else "unknown"
    bucket = int(now().timestamp()) // 300
    for key, limit in [(host, 60), (identity.casefold(), 10)] if identity else [(host, 60)]:
        digest = hashed(f"{purpose}:{key}:{bucket}")
        count = db.scalar(
            insert(RateLimit)
            .values(id=digest, count=1)
            .on_conflict_do_update(
                index_elements=[RateLimit.id], set_={"count": RateLimit.count + 1}
            )
            .returning(RateLimit.count)
        )
        db.commit()
        if count is not None and count > limit:
            raise HTTPException(429, "Too many attempts; retry after five minutes")


def current_session(request: Request, db: Session = Depends(get_db)) -> AuthSession:
    token = request.cookies.get("atlas_session", "")
    session = db.get(AuthSession, hashed(token)) if token else None
    if session is None or session.expires_at <= now():
        raise HTTPException(401, "Authentication required")
    if request.method not in {"GET", "HEAD", "OPTIONS"}:
        if not secrets.compare_digest(request.headers.get("x-csrf-token", ""), session.csrf):
            raise HTTPException(403, "Invalid CSRF token")
    return session


def current_user(
    session: AuthSession = Depends(current_session), db: Session = Depends(get_db)
) -> User:
    user = db.get(User, session.user_id)
    if user is None:
        raise HTTPException(401, "Unknown session")
    return user


def verified_user(user: User = Depends(current_user)) -> User:
    if not user.verified:
        raise HTTPException(403, "Verify your email first")
    return user


def send_token(db: Session, user: User, purpose: str) -> None:
    token = secrets.token_urlsafe(32)
    db.add(
        AuthToken(
            id=hashed(token),
            user_id=user.id,
            purpose=purpose,
            expires_at=now() + timedelta(minutes=30),
        )
    )
    db.flush()
    directory = settings().mail_dir
    directory.mkdir(mode=0o700, parents=True, exist_ok=True)
    path = directory / f"{secrets.token_hex(16)}.json"
    with path.open("x", encoding="utf-8") as stream:
        path.chmod(0o600)
        json.dump({"to": user.email, "purpose": purpose, "token": token}, stream)


def consume_token(db: Session, token: str, purpose: str) -> User:
    entry = db.scalar(select(AuthToken).where(AuthToken.id == hashed(token)).with_for_update())
    if entry is None or entry.used or entry.purpose != purpose or entry.expires_at <= now():
        raise HTTPException(400, "Invalid or expired token")
    entry.used = True
    return db.execute(select(User).where(User.id == entry.user_id).with_for_update()).scalar_one()
