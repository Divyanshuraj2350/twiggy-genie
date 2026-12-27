from __future__ import annotations

from collections.abc import Generator
from uuid import UUID

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, delete
from sqlalchemy.orm import Session, sessionmaker

from backend.app.core.config import ensure_distinct_test_database, settings
from backend.app.core.database import get_db
from backend.app.main import app
from backend.app.models.entities import User

# Hard safety guard BEFORE creating any test database engine.
ensure_distinct_test_database(settings.database_url, settings.test_database_url or "")

test_engine = create_engine(
    settings.sqlalchemy_test_database_url,
    pool_pre_ping=True,
    future=True,
)
TestSessionLocal = sessionmaker(
    bind=test_engine,
    autoflush=False,
    autocommit=False,
    expire_on_commit=False,
)


def _override_get_db() -> Generator[Session, None, None]:
    db = TestSessionLocal()
    try:
        yield db
    finally:
        db.close()


app.dependency_overrides[get_db] = _override_get_db


@pytest.fixture(scope="session")
def test_session_factory():
    yield TestSessionLocal
    test_engine.dispose()


@pytest.fixture()
def db_session(test_session_factory) -> Generator[Session, None, None]:
    db = test_session_factory()
    try:
        yield db
    finally:
        db.close()


@pytest.fixture(scope="session")
def client() -> Generator[TestClient, None, None]:
    with TestClient(app) as c:
        yield c


@pytest.fixture()
def cleanup_users(db_session: Session):
    created_ids: list[UUID] = []
    yield created_ids
    if created_ids:
        db_session.execute(delete(User).where(User.id.in_(created_ids)))
        db_session.commit()
