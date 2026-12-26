"""PostgreSQL when DATABASE_URL is set, SQLite otherwise."""
import os
from pathlib import Path

from sqlalchemy import JSON, Column, MetaData, String, Table, Text, create_engine, insert, select, update
from sqlalchemy.engine import make_url

STORE = Path(__file__).parents[1] / "storage"
STORE.mkdir(exist_ok=True)


def _database_url():
    value = os.environ.get("DATABASE_URL", f"sqlite:///{STORE / 'mrclean.db'}")
    if value.startswith("postgres://"):
        value = "postgresql://" + value[len("postgres://"):]
    url = make_url(value)
    if url.get_backend_name() == "postgresql":
        return url.set(drivername="postgresql+psycopg")
    return url


engine = create_engine(_database_url())
meta = MetaData()
datasets = Table("datasets", meta, Column("id", String(32), primary_key=True),
                 Column("status", String(16)), Column("error", Text),
                 Column("settings", JSON), Column("report", JSON))
meta.create_all(engine)


def add(**values):
    with engine.begin() as c:
        c.execute(insert(datasets).values(**values))


def change(dataset_id, **values):
    with engine.begin() as c:
        c.execute(update(datasets).where(datasets.c.id == dataset_id).values(**values))


def get(dataset_id):
    with engine.connect() as c:
        row = c.execute(select(datasets).where(datasets.c.id == dataset_id)).mappings().first()
    return dict(row) if row else None


def get_status(dataset_id):
    # Polling must not retrieve and deserialize the completed analysis payload.
    with engine.connect() as c:
        row = c.execute(select(datasets.c.status, datasets.c.error,
                               datasets.c.report["progress"].label("progress"))
                        .where(datasets.c.id == dataset_id)).mappings().first()
    return dict(row) if row else None
