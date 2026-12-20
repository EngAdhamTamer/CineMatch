from sqlalchemy import create_engine, inspect, text
from sqlalchemy.orm import DeclarativeBase, sessionmaker

from .config import settings

_kwargs = {"connect_args": {"check_same_thread": False}} if settings.database_url.startswith("sqlite") else {
    "pool_pre_ping": True}
engine = create_engine(settings.database_url, **_kwargs)
SessionLocal = sessionmaker(bind=engine, autoflush=False, expire_on_commit=False)


class Base(DeclarativeBase):
    pass


def get_db():
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()


# Columns added after the first release: (table, column, SQL type + default)
_ADDED_COLUMNS = [
    ("movies", "certification", "VARCHAR(10) DEFAULT '' NOT NULL"),
    ("movies", "family_friendly", "BOOLEAN DEFAULT FALSE NOT NULL"),
    ("movies", "collection", "VARCHAR(20) DEFAULT '' NOT NULL"),
]


def upgrade_schema() -> None:
    """Tiny migration step: add new columns to tables created by an older version."""
    insp = inspect(engine)
    with engine.begin() as conn:
        for table, col, ddl in _ADDED_COLUMNS:
            if insp.has_table(table) and col not in {c["name"] for c in insp.get_columns(table)}:
                conn.execute(text(f"ALTER TABLE {table} ADD COLUMN {col} {ddl}"))
