from collections.abc import Generator
from unittest.mock import Mock

import pytest
from pydantic import SecretStr
from sqlalchemy.orm import Session

from datapilot.core.config import Settings
from datapilot.database import Base
from datapilot.database import engine as engine_module
from datapilot.database import session as session_module


def test_database_url_loads_from_environment_as_secret(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    database_url = "mysql+pymysql://root:change_me@127.0.0.1:3307/datapilot_db"
    monkeypatch.setenv("DATABASE_URL", database_url)

    settings = Settings(_env_file=None)

    assert isinstance(settings.DATABASE_URL, SecretStr)
    assert settings.DATABASE_URL.get_secret_value() == database_url
    assert database_url not in str(settings.DATABASE_URL)


def test_database_engine_uses_secret_url_and_pool_options(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    database_url = "mysql+pymysql://root:change_me@127.0.0.1:3307/datapilot_db"
    monkeypatch.setattr(
        engine_module.settings,
        "DATABASE_URL",
        SecretStr(database_url),
    )
    fake_engine = object()
    create_engine = Mock(return_value=fake_engine)
    monkeypatch.setattr(engine_module, "create_engine", create_engine)

    result = engine_module.create_database_engine()

    assert result is fake_engine
    create_engine.assert_called_once_with(
        database_url,
        pool_pre_ping=True,
        pool_size=5,
        max_overflow=10,
        pool_recycle=1800,
    )


def test_session_factory_is_configured_without_autocommit() -> None:
    factory = session_module.SessionLocal

    assert factory.kw["bind"] is session_module.engine
    assert factory.class_.__name__ == "Session"
    assert factory.kw["autoflush"] is False
    assert factory.kw["autocommit"] is False
    assert factory.kw["expire_on_commit"] is False


def test_get_db_closes_session_when_generator_finishes(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    mock_session = Mock(spec=Session)
    monkeypatch.setattr(
        session_module,
        "SessionLocal",
        Mock(return_value=mock_session),
    )

    db_generator: Generator[Session] = session_module.get_db()

    assert next(db_generator) is mock_session
    db_generator.close()

    mock_session.close.assert_called_once_with()


def test_database_package_exposes_declarative_base() -> None:
    assert Base.__name__ == "Base"
    assert hasattr(Base, "metadata")
