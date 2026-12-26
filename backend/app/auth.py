from __future__ import annotations

import hashlib
import hmac
import secrets
from datetime import timedelta, timezone

from argon2 import PasswordHasher
from fastapi import Cookie, Depends, HTTPException, Request
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core import COOKIE_SECURE, db_session, utcnow
from app.models import LoginSession, ProjectMember, User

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


def current_user(identity: tuple[User, LoginSession] = Depends(current_session)) -> User:
    return identity[0]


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
