"""Conexión a base de datos relacional (SQLite local / PostgreSQL Supabase-Azure)."""

from __future__ import annotations

from pathlib import Path
from typing import Generator

from sqlalchemy import create_engine, event
from sqlalchemy.engine import Engine
from sqlalchemy.orm import DeclarativeBase, Session, sessionmaker

from .config import settings


class Base(DeclarativeBase):
    """Clase base declarativa para los modelos SQLAlchemy de Quara."""


def _normalize_db_url(url: str) -> str:
    # Compatibilidad con URLs postgres:// de Render/Supabase
    if url.startswith("postgres://"):
        return url.replace("postgres://", "postgresql+psycopg://", 1)
    if url.startswith("postgresql://") and "+psycopg" not in url:
        return url.replace("postgresql://", "postgresql+psycopg://", 1)
    return url


def build_engine(database_url: str | None = None) -> Engine:
    url = _normalize_db_url(database_url or settings.database_url)
    connect_args = {}
    if url.startswith("sqlite"):
        if ":///" in url and ":memory:" not in url:
            file_path = Path(url.split(":///", 1)[1])
            file_path.parent.mkdir(parents=True, exist_ok=True)
        connect_args = {"check_same_thread": False}

    eng = create_engine(url, connect_args=connect_args, future=True, pool_pre_ping=True)

    if url.startswith("sqlite"):
        @event.listens_for(eng, "connect")
        def _set_sqlite_pragma(dbapi_connection, _connection_record):
            cursor = dbapi_connection.cursor()
            cursor.execute("PRAGMA foreign_keys=ON")
            cursor.execute("PRAGMA journal_mode=WAL")
            cursor.close()

    return eng


engine: Engine = build_engine()
SessionLocal = sessionmaker(bind=engine, autoflush=False, autocommit=False, future=True)


def reconfigure_database(database_url: str) -> Engine:
    """Permite reconfigurar el motor de BD (útil en pruebas automatizadas y reinicios)."""
    global engine
    engine.dispose()
    engine = build_engine(database_url)
    SessionLocal.configure(bind=engine)
    return engine


def init_db() -> None:
    """Crea todas las tablas relacionales si aún no existen."""
    from . import models  # noqa: F401

    Base.metadata.create_all(bind=engine)


def get_db() -> Generator[Session, None, None]:
    """Dependencia FastAPI que entrega una sesión transaccional por solicitud."""
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()
