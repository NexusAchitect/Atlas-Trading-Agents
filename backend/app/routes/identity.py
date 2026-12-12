import secrets
from datetime import timedelta

import pyotp
from fastapi import APIRouter, Depends, HTTPException, Request, Response
from sqlalchemy import delete, select, text
from sqlalchemy.orm import Session

from app.config import settings
from app.db import get_db
from app.models import Account, AuthSession, Organization, RecoveryCode, User, now
from app.schemas import Forgot, Login, OTPInput, RecoverInput, Register, Reset, StepUp, TokenInput
from app.services.audit import audit
from app.services.security import (
    DUMMY_HASH,
    cipher,
    consume_token,
    current_session,
    current_user,
    hashed,
    passwords,
    send_token,
    throttle,
)

router = APIRouter(prefix="/auth", tags=["Identity"])


@router.post("/register", status_code=201)
def register(body: Register, request: Request, db: Session = Depends(get_db)):
    email = str(body.email).casefold()
    throttle(db, request, "register", email)
    db.execute(text("SELECT pg_advisory_xact_lock(hashtext(:email))"), {"email": email})
    if db.scalar(select(User).where(User.email == email)):
        raise HTTPException(409, "Account already exists")
    org = Organization(name=body.name)
    db.add(org)
    db.flush()
    user = User(tenant_id=org.id, email=email, password_hash=passwords.hash(body.password))
    db.add(user)
    db.add(Account(tenant_id=org.id))
    db.flush()
    send_token(db, user, "verify")
    audit(db, org.id, user.id, "user.registered", {})
    return {"message": "Verification written to local mail transport", "transport": "LOCAL_FILE"}


def verify_otp(user: User, otp: str | None):
    if not user.mfa_secret or not otp:
        raise HTTPException(401, "MFA code required")
    totp = pyotp.TOTP(cipher().decrypt(user.mfa_secret.encode()).decode())
    step = int(now().timestamp()) // 30
    if step <= user.mfa_last_step or not totp.verify(otp, valid_window=0):
        raise HTTPException(401, "Invalid or reused MFA code")
    user.mfa_last_step = step


@router.post("/login")
def login(body: Login, request: Request, response: Response, db: Session = Depends(get_db)):
    throttle(db, request, "login", str(body.email))
    user = db.scalar(select(User).where(User.email == str(body.email).casefold()).with_for_update())
    if not passwords.verify(body.password, user.password_hash if user else DUMMY_HASH) or not user:
        raise HTTPException(401, "Invalid credentials")
    if user.mfa_enabled:
        verify_otp(user, body.otp)
    token, csrf = secrets.token_urlsafe(32), secrets.token_hex(32)
    db.add(
        AuthSession(
            id=hashed(token),
            user_id=user.id,
            csrf=csrf,
            expires_at=now() + timedelta(hours=settings().session_hours),
        )
    )
    response.set_cookie(
        "atlas_session",
        token,
        httponly=True,
        samesite="strict",
        secure=False,
        max_age=settings().session_hours * 3600,
        path="/api",
    )
    audit(db, user.tenant_id, user.id, "session.created", {})
    return {"csrf_token": csrf}


@router.get("/session")
def session_info(
    session: AuthSession = Depends(current_session), user: User = Depends(current_user)
):
    return {
        "id": user.id,
        "email": user.email,
        "verified": user.verified,
        "mfa_enabled": user.mfa_enabled,
        "role": user.role,
        "csrf_token": session.csrf,
        "expires_at": session.expires_at,
    }


@router.post("/logout", status_code=204)
def logout(
    response: Response,
    session: AuthSession = Depends(current_session),
    db: Session = Depends(get_db),
):
    db.delete(session)
    response.delete_cookie("atlas_session", path="/api")


@router.get("/sessions")
def sessions(user: User = Depends(current_user), db: Session = Depends(get_db)):
    return [
        {"id": s.id, "created_at": s.created_at, "expires_at": s.expires_at}
        for s in db.scalars(
            select(AuthSession).where(
                AuthSession.user_id == user.id, AuthSession.expires_at > now()
            )
        )
    ]


@router.delete("/sessions/{session_id}", status_code=204)
def revoke(session_id: str, user: User = Depends(current_user), db: Session = Depends(get_db)):
    db.execute(
        delete(AuthSession).where(AuthSession.id == session_id, AuthSession.user_id == user.id)
    )
    audit(db, user.tenant_id, user.id, "session.revoked", {})


@router.post("/verify")
def verify_email(body: TokenInput, request: Request, db: Session = Depends(get_db)):
    throttle(db, request, "verify")
    user = consume_token(db, body.token, "verify")
    user.verified = True
    audit(db, user.tenant_id, user.id, "email.verified", {})
    return {"verified": True}


@router.post("/forgot")
def forgot(body: Forgot, request: Request, db: Session = Depends(get_db)):
    throttle(db, request, "forgot", str(body.email))
    user = db.scalar(select(User).where(User.email == str(body.email).casefold()))
    if user:
        send_token(db, user, "reset")
    return {"message": "If this account exists, instructions were written to local mail"}


@router.post("/reset")
def reset(body: Reset, request: Request, db: Session = Depends(get_db)):
    throttle(db, request, "reset")
    user = consume_token(db, body.token, "reset")
    user.password_hash = passwords.hash(body.password)
    db.execute(delete(AuthSession).where(AuthSession.user_id == user.id))
    audit(db, user.tenant_id, user.id, "password.reset", {})
    return {"reset": True}


@router.post("/mfa/setup")
def mfa_setup(
    body: StepUp,
    request: Request,
    user: User = Depends(current_user),
    db: Session = Depends(get_db),
):
    throttle(db, request, "mfa-setup", user.id)
    user = db.execute(select(User).where(User.id == user.id).with_for_update()).scalar_one()
    if not passwords.verify(body.password, user.password_hash):
        raise HTTPException(401, "Invalid credentials")
    if user.mfa_enabled:
        raise HTTPException(409, "MFA already enabled")
    secret = pyotp.random_base32()
    user.mfa_secret = cipher().encrypt(secret.encode()).decode()
    return {
        "secret": secret,
        "uri": pyotp.TOTP(secret).provisioning_uri(name=user.email, issuer_name="Atlas Local"),
    }


@router.post("/mfa/confirm")
def mfa_confirm(
    body: OTPInput,
    request: Request,
    user: User = Depends(current_user),
    db: Session = Depends(get_db),
):
    throttle(db, request, "mfa-confirm", user.id)
    user = db.execute(select(User).where(User.id == user.id).with_for_update()).scalar_one()
    verify_otp(user, body.otp)
    user.mfa_enabled = True
    db.execute(delete(AuthSession).where(AuthSession.user_id == user.id))
    codes = [secrets.token_hex(8) for _ in range(8)]
    for code in codes:
        db.add(RecoveryCode(id=hashed(code), user_id=user.id))
    audit(db, user.tenant_id, user.id, "mfa.enabled", {})
    return {"enabled": True, "reauthenticate": True, "recovery_codes": codes}


@router.post("/mfa/recover")
def mfa_recover(body: RecoverInput, request: Request, db: Session = Depends(get_db)):
    throttle(db, request, "mfa-recover", str(body.email))
    user = db.scalar(select(User).where(User.email == str(body.email).casefold()).with_for_update())
    if user is None or not passwords.verify(
        body.password, user.password_hash if user else DUMMY_HASH
    ):
        raise HTTPException(401, "Invalid credentials")
    entry = db.scalar(
        select(RecoveryCode).where(
            RecoveryCode.id == hashed(body.code),
            RecoveryCode.user_id == user.id,
            RecoveryCode.used.is_(False),
        )
    )
    if entry is None:
        raise HTTPException(400, "Invalid recovery code")
    entry.used = True
    user.mfa_enabled = False
    user.mfa_secret = None
    user.mfa_last_step = -1
    db.execute(delete(AuthSession).where(AuthSession.user_id == user.id))
    audit(db, user.tenant_id, user.id, "mfa.recovered", {})
    return {"mfa_enabled": False}
