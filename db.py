"""SQLAlchemy database engine, session, and base configuration for Order Service."""

from collections.abc import Generator
from sqlalchemy import create_engine
from sqlalchemy.orm import DeclarativeBase, Session, sessionmaker

from app.config import get_settings


class Base(DeclarativeBase):
    """Base declarative class for SQLAlchemy ORM models."""


_engine = None
_SessionLocal = None


def _init_engine():
    """Initialize SQLAlchemy engine and session factory lazily from env config."""
    global _engine, _SessionLocal
    if _engine is None:
        settings = get_settings()
        connect_args = (
            {"check_same_thread": False}
            if settings.database_url.startswith("sqlite")
            else {}
        )
        _engine = create_engine(
            settings.database_url,
            connect_args=connect_args,
            echo=False,
        )
        _SessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=_engine)
    return _engine, _SessionLocal


def reset_engine() -> None:
    """Reset cached engine (primarily used in automated tests)."""
    global _engine, _SessionLocal
    if _engine is not None:
        _engine.dispose()
    _engine = None
    _SessionLocal = None


def init_db() -> None:
    """Create all order database tables if they do not exist."""
    from models.order import Order, OrderItem  # noqa: F401

    engine, _ = _init_engine()
    Base.metadata.create_all(bind=engine)


def get_db() -> Generator[Session, None, None]:
    """Yield a database session per request and ensure it closes cleanly."""
    _, session_factory = _init_engine()
    db = session_factory()
    try:
        yield db
    finally:
        db.close()
