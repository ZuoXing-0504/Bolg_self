"""PostgreSQL connections. SQLAlchemy owns pooling and transactions."""
import os
from datetime import date
from pathlib import Path

import sqlalchemy as sa
from alembic import command
from alembic.config import Config


def database_url():
    if os.getenv("FOLIO_DATABASE_URL"):
        return os.environ["FOLIO_DATABASE_URL"]
    if not os.getenv("PGDATABASE"):
        raise RuntimeError("Set FOLIO_DATABASE_URL or PostgreSQL PG* environment variables")
    return sa.URL.create("postgresql+psycopg", database=os.environ["PGDATABASE"])


def engine(url=None):
    target = sa.engine.make_url(url or database_url())
    if target.drivername != "postgresql+psycopg":
        raise ValueError("Expected postgresql+psycopg")
    return sa.create_engine(target, pool_size=3, max_overflow=2, pool_timeout=8,
                            pool_pre_ping=True, hide_parameters=True,
                            connect_args={"options":"-c timezone=Asia/Shanghai","connect_timeout":6})


def migrate(url=None):
    config = Config(str(Path(__file__).with_name("alembic.ini")))
    config.attributes["url"] = url or database_url()
    command.upgrade(config, "head")


class Row:
    """Preserve ISO dates in the presentation layer, including timezone offsets."""
    def __init__(self, row):
        self.values = tuple(x.isoformat() if isinstance(x,date) else x for x in row)
        self.names = dict(zip(row._fields,self.values))

    def __iter__(self):
        return iter(self.values)

    def __getitem__(self, key):
        return self.values[key] if isinstance(key,int) else self.names[key]


class Result:
    def __init__(self, result):
        self.result = result
        self.rowcount = result.rowcount

    def __iter__(self):
        return (Row(row) for row in self.result)

    def fetchone(self):
        row = self.result.fetchone()
        return Row(row) if row is not None else None

    def fetchall(self):
        return list(self)


class Connection:
    def __init__(self, pool):
        self.pool = pool
        self.conn = pool.connect()

    def __enter__(self):
        return self

    def __exit__(self, exc, *_):
        if exc:
            self.conn.rollback()
        else:
            self.conn.commit()

    def close(self):
        self.conn.close()

    def lock(self):
        self.conn.exec_driver_sql("SELECT pg_advisory_xact_lock(761902)")

    def execute(self, sql, args=()):
        if isinstance(args, dict):
            return Result(self.conn.execute(sa.text(sql),args))
        return Result(self.conn.exec_driver_sql(sql,args))

    def executemany(self, sql, rows):
        return self.execute(sql,list(rows))
