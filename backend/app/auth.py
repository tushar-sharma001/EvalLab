from __future__ import annotations

import hashlib
import hmac
import secrets
from datetime import timedelta, timezone

from argon2 import PasswordHasher
from fastapi import Cookie, Depends, Header, HTTPException, Request
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core import COOKIE_SECURE, db_session, utcnow
from app.models import ApiKey, LoginSession, ProjectMember, User

hasher = PasswordHasher()


def digest(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


def create_login(db: Session, user: User) -> tuple[str, str]:
    session_token, csrf_token = secrets.token_urlsafe(32), secrets.token_urlsafe(32)
    db.add(LoginSession(
        user_id=user.id,
        token_hash=digest(session_token),
        csrf_hash=digest(csrf_token),
        expires_at=utcnow() + timedelta(days=7),
    ))
    db.commit()
    return session_token, csrf_token


def set_login_cookie(response, token: str) -> None:
    response.set_cookie(
        "evallab_session", token, httponly=True, secure=COOKIE_SECURE,
        samesite="strict", max_age=7 * 24 * 3600, path="/",
    )


def current_session(
    request: Request,
    db: Session = Depends(db_session),
    evallab_session: str | None = Cookie(default=None),
) -> tuple[User, LoginSession]:
    if not evallab_session:
        raise HTTPException(401, "Authentication required")
    item = db.scalar(select(LoginSession).where(LoginSession.token_hash == digest(evallab_session)))
    if item is None or item.revoked_at is not None:
        raise HTTPException(401, "Session expired")
    expires = item.expires_at.replace(tzinfo=timezone.utc) if item.expires_at.tzinfo is None else item.expires_at
    if expires <= utcnow():
        raise HTTPException(401, "Session expired")
    user = db.get(User, item.user_id)
    if user is None or not user.is_active:
        raise HTTPException(401, "Account unavailable")
    if request.method not in ("GET", "HEAD", "OPTIONS"):
        provided = request.headers.get("X-CSRF-Token", "")
        if not hmac.compare_digest(digest(provided), item.csrf_hash):
            raise HTTPException(403, "CSRF token required")
    return user, item


def current_user(
    request: Request,
    db: Session = Depends(db_session),
    authorization: str | None = Header(default=None),
    evallab_session: str | None = Cookie(default=None),
) -> User:
    if authorization is None:
        return current_session(request, db, evallab_session)[0]
    if not authorization.startswith("Bearer "):
        raise HTTPException(401, "Invalid authorization header")
    raw_key = authorization[7:]
    if not raw_key.startswith("evl_") or len(raw_key) > 100:
        raise HTTPException(401, "Invalid API key")
    key = db.scalar(select(ApiKey).where(ApiKey.key_hash == digest(raw_key)))
    if key is None or key.revoked_at is not None:
        raise HTTPException(401, "Invalid API key")
    if key.expires_at:
        expires = key.expires_at.replace(tzinfo=timezone.utc) if key.expires_at.tzinfo is None else key.expires_at
        if expires <= utcnow():
            raise HTTPException(401, "API key expired")
    required_scope = "read" if request.method in ("GET", "HEAD", "OPTIONS") else "write"
    if required_scope not in key.scopes:
        raise HTTPException(403, "API key scope does not allow this request")
    user = db.get(User, key.user_id)
    if user is None or not user.is_active:
        raise HTTPException(401, "Account unavailable")
    key.last_used_at = utcnow()
    db.commit()
    return user


def require_project(db: Session, project_id: str, user: User, write: bool = False) -> ProjectMember:
    membership = db.get(ProjectMember, (project_id, user.id))
    if membership is None:
        raise HTTPException(404, "Project not found")
    if write and membership.role not in ("owner", "editor"):
        raise HTTPException(403, "Project is read only")
    return membership


def check_auth_rate(db: Session, action: str, email: str, address: str) -> str:
    from app.models import AuthAttempt
    key = digest(f"{action}:{email}:{address}")
    attempt = db.get(AuthAttempt, key)
    if attempt and attempt.blocked_until:
        until = attempt.blocked_until.replace(tzinfo=timezone.utc) if attempt.blocked_until.tzinfo is None else attempt.blocked_until
        if until > utcnow():
            raise HTTPException(429, "Too many attempts; try again later")
    return key


def record_auth_failure(db: Session, key: str) -> None:
    from app.models import AuthAttempt
    attempt = db.get(AuthAttempt, key)
    now = utcnow()
    if attempt is None:
        attempt = AuthAttempt(key_hash=key, failures=0, window_started_at=now)
        db.add(attempt)
    started = attempt.window_started_at.replace(tzinfo=timezone.utc) if attempt.window_started_at.tzinfo is None else attempt.window_started_at
    if started < now - timedelta(minutes=15):
        attempt.window_started_at = now
        attempt.failures = 0
    attempt.failures += 1
    if attempt.failures >= 5:
        attempt.blocked_until = now + timedelta(minutes=15)
    db.commit()


def clear_auth_failures(db: Session, key: str) -> None:
    from app.models import AuthAttempt
    item = db.get(AuthAttempt, key)
    if item:
        db.delete(item)
        db.commit()
