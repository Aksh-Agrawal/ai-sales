import logging
import os
import sqlite3
from collections.abc import Iterator
from datetime import datetime, timezone
from pathlib import Path

from dotenv import load_dotenv
from sqlalchemy import create_engine, event, inspect, text
from sqlalchemy.orm import DeclarativeBase, Session, sessionmaker

logger = logging.getLogger(__name__)
ROOT = Path(__file__).resolve().parents[1]
load_dotenv(ROOT / ".env")
DATA_DIR = (ROOT / os.getenv("DATA_DIR", "data")).resolve()


def now() -> datetime:
    return datetime.now(timezone.utc).replace(tzinfo=None)


class Base(DeclarativeBase):
    pass


def database(path: Path):
    engine = create_engine(
        "sqlite:///" + path.as_posix(), connect_args={"check_same_thread": False, "timeout": 15}
    )

    @event.listens_for(engine, "connect")
    def configure_sqlite(connection, _):
        cursor = connection.cursor()
        cursor.execute("PRAGMA foreign_keys=ON")
        cursor.execute("PRAGMA journal_mode=WAL")
        cursor.close()

    return engine, sessionmaker(engine, expire_on_commit=False)


engine, Sessions = database(DATA_DIR / "bizvoice.sqlite3")


def backup(target_engine, reason):
    """Copy the live database, including changes still in the write-ahead log."""
    source = Path(target_engine.url.database)
    folder = source.parent / "backups"
    folder.mkdir(parents=True, exist_ok=True)
    target = folder / f"{source.stem}-{now():%Y%m%d-%H%M%S-%f}-{reason}.sqlite3"
    reader, writer = sqlite3.connect(source), sqlite3.connect(target)
    try:
        reader.backup(writer)
    finally:
        reader.close()
        writer.close()
    logger.info("Database backed up to %s", target)
    return target


def migrate(target_engine):
    # shortcut: only adds new tables and nullable columns, use Alembic once a column must change or move
    inspector = inspect(target_engine)
    existing = set(inspector.get_table_names())
    missing = [
        (table, column) for table in Base.metadata.sorted_tables if table.name in existing
        for column in table.columns if column.name not in {item["name"] for item in inspector.get_columns(table.name)}
    ]
    if missing:
        backup(target_engine, "before-upgrade")
    Base.metadata.create_all(target_engine)
    with target_engine.begin() as connection:
        for table, column in missing:
            if not column.nullable:
                raise RuntimeError(f"{table.name}.{column.name} must be nullable to upgrade an existing database")
            connection.execute(text(f"ALTER TABLE {table.name} ADD COLUMN {column.name} {column.type.compile(target_engine.dialect)}"))
        for table in {table for table, _ in missing}:
            for index in table.indexes:
                index.create(connection, checkfirst=True)


def session_dependency() -> Iterator[Session]:
    with Sessions() as db:
        yield db


def row(record):
    if record is None:
        return None
    return {
        col.key: value.isoformat() + "Z" if isinstance(value, datetime) else value
        for col in record.__mapper__.column_attrs
        for value in [getattr(record, col.key)]
    }
