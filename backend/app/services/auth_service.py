"""Authentication, bcrypt password hashing, and persistent SQLite session management."""

import hashlib
import secrets
from datetime import datetime, timedelta, timezone
from typing import Optional
from uuid import uuid4

import bcrypt
from fastapi import Depends, Header, HTTPException, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.database.models import AuthSession, Customer, UserAccount
from app.database.session import get_db

SESSION_TTL_DAYS = 7


def _hash_password(password: str) -> str:
    return bcrypt.hashpw(password.encode("utf-8"), bcrypt.gensalt()).decode("utf-8")


def _verify_password(password: str, password_hash: str) -> bool:
    return bcrypt.checkpw(password.encode("utf-8"), password_hash.encode("utf-8"))


def _hash_token(raw_token: str) -> str:
    return hashlib.sha256(raw_token.encode("utf-8")).hexdigest()


def _as_utc(dt: datetime) -> datetime:
    return dt.replace(tzinfo=timezone.utc) if dt.tzinfo is None else dt.astimezone(timezone.utc)


def _create_session(db: Session, user: UserAccount) -> str:
    raw_token = secrets.token_urlsafe(32)
    sess = AuthSession(
        session_id=f"SESS-{uuid4().hex[:10].upper()}",
        token_hash=_hash_token(raw_token),
        user_id=user.user_id,
        customer_id=user.customer_id,
        expires_at=datetime.now(timezone.utc) + timedelta(days=SESSION_TTL_DAYS),
    )
    db.add(sess)
    db.commit()
    return raw_token


def register_user(
    db: Session,
    full_name: str,
    email: str,
    password: str,
    phone: str = "0300-0000000",
    area: str = "DHA",
    preferred_language: str = "English",
) -> tuple[str, UserAccount]:
    """Create a new Customer + UserAccount with hashed password and active session."""
    norm_email = email.strip().lower()
    if db.scalar(select(UserAccount).where(UserAccount.email == norm_email)):
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="An account with this email already exists.",
        )

    existing_customer = db.scalar(select(Customer).where(Customer.email == norm_email))
    if existing_customer:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="An account with this email already exists.",
        )

    customer_id = f"U{uuid4().hex[:8].upper()}"
    user_id = f"USR-{uuid4().hex[:10].upper()}"
    today = datetime.now(timezone.utc).strftime("%Y-%m-%d")

    customer = Customer(
        customer_id=customer_id,
        full_name=full_name.strip(),
        gender="U",
        email=norm_email,
        phone=phone.strip() or "0300-0000000",
        area=area.strip() or "DHA",
        city="Karachi",
        signup_date=today,
        preferred_language=preferred_language.strip() or "English",
    )
    user = UserAccount(
        user_id=user_id,
        customer_id=customer_id,
        email=norm_email,
        full_name=full_name.strip(),
        area=area.strip() or "DHA",
        preferred_language=preferred_language.strip() or "English",
        password_hash=_hash_password(password),
    )
    db.add(customer)
    db.flush()
    db.add(user)
    db.commit()
    db.refresh(user)

    token = _create_session(db, user)
    return token, user


def login_user(db: Session, email: str, password: str) -> tuple[str, UserAccount]:
    """Authenticate an email + password pair and return a new persistent Bearer token."""
    norm_email = email.strip().lower()
    user = db.scalar(select(UserAccount).where(UserAccount.email == norm_email))
    if not user or not _verify_password(password, user.password_hash):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid email or password.",
        )
    token = _create_session(db, user)
    return token, user


def logout_user(db: Session, raw_token: str) -> None:
    """Revoke a persistent AuthSession by its Bearer token."""
    token_hash = _hash_token(raw_token)
    sess = db.scalar(select(AuthSession).where(AuthSession.token_hash == token_hash))
    if sess:
        db.delete(sess)
        db.commit()


def _extract_bearer_token(authorization: Optional[str]) -> Optional[str]:
    if not authorization:
        return None
    parts = authorization.strip().split(" ", 1)
    if len(parts) != 2 or parts[0].lower() != "bearer" or not parts[1].strip():
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid authorization header.",
        )
    return parts[1].strip()


def resolve_user_from_token(db: Session, raw_token: str) -> UserAccount:
    """Look up a non-expired session token and return the owning UserAccount."""
    token_hash = _hash_token(raw_token)
    sess = db.scalar(select(AuthSession).where(AuthSession.token_hash == token_hash))
    if not sess:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Your session has expired or is invalid. Please sign in again.",
        )
    if _as_utc(sess.expires_at) < datetime.now(timezone.utc):
        db.delete(sess)
        db.commit()
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Your session has expired. Please sign in again.",
        )
    user = db.scalar(select(UserAccount).where(UserAccount.user_id == sess.user_id))
    if not user:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Account not found.",
        )
    return user


def get_optional_auth_user(
    authorization: Optional[str] = Header(default=None),
    db: Session = Depends(get_db),
) -> Optional[UserAccount]:
    """Return UserAccount when Bearer token is present; None for unauthenticated legacy calls."""
    token = _extract_bearer_token(authorization)
    if not token:
        return None
    return resolve_user_from_token(db, token)


def require_auth_user(
    authorization: Optional[str] = Header(default=None),
    db: Session = Depends(get_db),
) -> UserAccount:
    """Require a valid authenticated UserAccount via Bearer token."""
    token = _extract_bearer_token(authorization)
    if not token:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Authentication required. Please sign in.",
        )
    return resolve_user_from_token(db, token)
