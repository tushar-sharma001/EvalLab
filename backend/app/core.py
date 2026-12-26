from __future__ import annotations

import os
from datetime import datetime, timezone
from pathlib import Path
from uuid import uuid4

from sqlalchemy import create_engine, event
from sqlalchemy.orm import DeclarativeBase, sessionmaker

DATABASE_URL = os.getenv("EVALLAB_DATABASE_URL", "sqlite:///./evallab.db")
FRONTEND_ORIGIN = os.getenv("EVALLAB_FRONTEND_ORIGIN", "http://localhost:5173")
COOKIE_SECURE = os.getenv("EVALLAB_COOKIE_SECURE", "false").lower() == "true"
OLLAMA_HOSTS = set(os.getenv("EVALLAB_OLLAMA_HOSTS", "localhost,127.0.0.1,host.docker.internal").split(","))
MAX_IMPORT_BYTES = 2_000_000
MAX_CASES = 2_000
engine = create_engine(
    DATABASE_URL,
    connect_args={"check_same_thread": False} if DATABASE_URL.startswith("sqlite") else {},
    pool_pre_ping=True,
)

if DATABASE_URL.startswith("sqlite"):
    @event.listens_for(engine, "connect")
    def enable_foreign_keys(dbapi_connection, _connection_record):
        cursor = dbapi_connection.cursor()
        cursor.execute("PRAGMA foreign_keys=ON")
        cursor.close()

SessionLocal = sessionmaker(bind=engine, expire_on_commit=False)


class Base(DeclarativeBase):
    pass


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


def new_id() -> str:
    return str(uuid4())


def db_session():
    with SessionLocal() as session:
        yield session
