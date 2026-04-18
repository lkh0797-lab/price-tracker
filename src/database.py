"""DB 엔진/세션 + 스키마 생성.

- DATABASE_URL 환경변수에서 URL을 읽는다. 기본값 sqlite:///data/stalker.db.
- 나중에 PostgreSQL 이전 예정 — 모든 접근은 SQLAlchemy ORM 으로.
- SQLite 사용 시 WAL + foreign_keys PRAGMA 자동 활성화.

CLI:
    python -m src.database          # 스키마 생성
"""
from __future__ import annotations

import os
from contextlib import contextmanager
from pathlib import Path
from typing import Iterator

from dotenv import load_dotenv
from sqlalchemy import create_engine, event
from sqlalchemy.engine import Engine
from sqlalchemy.orm import Session, sessionmaker

from src.models import Base

load_dotenv()

DEFAULT_DATABASE_URL = "sqlite:///data/stalker.db"
DATABASE_URL: str = os.getenv("DATABASE_URL", DEFAULT_DATABASE_URL)


def _ensure_sqlite_parent_dir(url: str) -> None:
    """sqlite:///relative/path.db 의 부모 디렉토리를 미리 만든다."""
    if not url.startswith("sqlite:///"):
        return
    db_path = Path(url.replace("sqlite:///", "", 1))
    if not db_path.is_absolute():
        # 프로젝트 루트 기준으로 해석
        db_path = Path(__file__).resolve().parent.parent / db_path
    db_path.parent.mkdir(parents=True, exist_ok=True)


def _build_engine(url: str) -> Engine:
    connect_args = {}
    if url.startswith("sqlite"):
        # Streamlit 멀티스레드 환경에서 필요
        connect_args["check_same_thread"] = False
    return create_engine(url, future=True, connect_args=connect_args)


_ensure_sqlite_parent_dir(DATABASE_URL)
engine: Engine = _build_engine(DATABASE_URL)


# SQLite 전용 PRAGMA — Streamlit + 배치 동시 쓰기 경합 방지
if DATABASE_URL.startswith("sqlite"):

    @event.listens_for(engine, "connect")
    def _sqlite_pragmas(dbapi_conn, _record) -> None:  # type: ignore[no-untyped-def]
        cur = dbapi_conn.cursor()
        cur.execute("PRAGMA journal_mode=WAL")
        cur.execute("PRAGMA foreign_keys=ON")
        cur.close()


SessionLocal = sessionmaker(
    bind=engine,
    autoflush=False,
    autocommit=False,
    expire_on_commit=False,
    class_=Session,
)


@contextmanager
def session_scope() -> Iterator[Session]:
    """트랜잭션 스코프. 예외 시 자동 롤백."""
    session = SessionLocal()
    try:
        yield session
        session.commit()
    except Exception:
        session.rollback()
        raise
    finally:
        session.close()


def init_db() -> None:
    """스키마 생성 (존재하면 skip)."""
    Base.metadata.create_all(bind=engine)


def drop_all() -> None:
    """테스트 전용."""
    Base.metadata.drop_all(bind=engine)


if __name__ == "__main__":
    init_db()
    print(f"[OK] DB initialized: {DATABASE_URL}")
    print(f"     tables: {', '.join(sorted(Base.metadata.tables.keys()))}")
