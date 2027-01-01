from sqlalchemy import create_engine
from sqlalchemy.engine import Engine

from datapilot.core.config import settings


def create_database_engine() -> Engine:
    """Create and configure the SQLAlchemy database engine."""

    return create_engine(
        settings.DATABASE_URL.get_secret_value(),
        pool_pre_ping=True,
        pool_size=5,
        max_overflow=10,
        pool_recycle=1800,
    )


engine = create_database_engine()
