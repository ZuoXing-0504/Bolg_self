"""SQLAlchemy Core backend. Use the SQLite schema as the portable export format."""
import argparse
import os
import sqlite3
import tempfile
from pathlib import Path
import sqlalchemy as sa
from sqlalchemy.engine import URL
import storage


def engine(url):
    if not url.startswith("postgresql+psycopg://"):
        raise ValueError("Use postgresql+psycopg:// for FOLIO_DATABASE_URL")
    return sa.create_engine(url,pool_size=2,max_overflow=1,pool_pre_ping=True,hide_parameters=True)


class Row:
    def __init__(self, row):
        self.row = row

    def __iter__(self):
        return iter(self.row)

    def __getitem__(self, key):
        return self.row[key] if isinstance(key,int) else self.row._mapping[key]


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
        self.conn.rollback() if exc else self.conn.commit()

    def close(self):
        self.conn.close()

    def execute(self, sql, args=()):
        if sql == "BEGIN IMMEDIATE":
            # Serialize the short check-and-write sections in comments and verification.
            return Result(self.conn.execute(sa.text("SELECT pg_advisory_xact_lock(761902)")))
        if not isinstance(args,dict):
            parts = sql.split("?")
            if len(parts)!=len(args)+1:
                raise ValueError("Incorrect number of parameters")
            sql = parts[0]+"".join(f":p{i}"+part for i,part in enumerate(parts[1:]))
            args = {f"p{i}":value for i,value in enumerate(args)}
        try:
            return Result(self.conn.execute(sa.text(sql),args))
        except sa.exc.IntegrityError as err:
            self.conn.rollback()
            raise sqlite3.IntegrityError("Constraint violation") from err

    def backup(self, dest):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder)/"empty.db"
            storage.initialize(path)
            empty = storage.connect(path)
            empty.backup(dest)
            empty.close()
        self.conn.rollback()
        self.conn.exec_driver_sql("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ, READ ONLY")
        metadata = sa.MetaData()
        metadata.reflect(self.conn)
        with dest:
            dest.execute("PRAGMA defer_foreign_keys=ON")
            # Legacy accounts have no known registration time. Preserve those NULLs.
            joined_trigger = dest.execute(
                "SELECT sql FROM sqlite_master WHERE type='trigger' AND name='member_joined'"
            ).fetchone()[0]
            dest.execute("DROP TRIGGER member_joined")
            for table in reversed(metadata.sorted_tables):
                if dest.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name=?",(table.name,)).fetchone():
                    dest.execute(f'DELETE FROM "{table.name}"')
            for table in metadata.sorted_tables:
                if not dest.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name=?",(table.name,)).fetchone():
                    continue
                columns = ",".join(table.columns.keys())
                marks = ",".join("?" for _ in table.columns)
                result = self.conn.execute(sa.select(table).execution_options(yield_per=16))
                dest.executemany(f'INSERT INTO "{table.name}" ({columns}) VALUES ({marks})',
                                 (tuple(row) for row in result))
            dest.execute(joined_trigger)
            if dest.execute("PRAGMA foreign_key_check").fetchone():
                raise ValueError("Foreign key error in export")
        self.conn.rollback()


def database(url):
    pool = engine(url)
    if not sa.inspect(pool).has_table("site"):
        raise RuntimeError("Run postgres_store.py on a SQLite snapshot before starting.")
    if not sa.inspect(pool).has_table("alerts"):
        import network
        with pool.begin() as conn:
            for sql in network.SCHEMA.replace("INTEGER PRIMARY KEY AUTOINCREMENT","SERIAL PRIMARY KEY").split(";"):
                if sql.strip():
                    conn.exec_driver_sql(sql)
    import upgrades
    with pool.begin() as conn:
        upgrades.upgrade(conn,postgres=True)
    def open_connection():
        return Connection(pool)
    open_connection.dispose = pool.dispose
    return open_connection


def import_sqlite(snapshot, url):
    """Create a fresh target in a single transaction. Never mutate the input."""
    if not snapshot.is_file():
        raise FileNotFoundError(snapshot)
    target = engine(url)
    with tempfile.TemporaryDirectory() as folder:
        path = Path(folder)/"copy.sqlite3"
        source, temp = storage.connect(snapshot), storage.connect(path)
        try:
            source.backup(temp)
            if temp.execute("PRAGMA integrity_check").fetchone()[0]!="ok" or temp.execute("PRAGMA foreign_key_check").fetchone():
                raise ValueError("Invalid SQLite snapshot")
            if not temp.execute("SELECT 1 FROM site").fetchone():
                raise ValueError("Empty source")
        finally:
            source.close()
            temp.close()
        storage.initialize(path)
        schema = Path(folder)/"schema.db"
        storage.initialize(schema)
        template = sa.create_engine(URL.create("sqlite",database=str(schema)))
        src = sa.create_engine(URL.create("sqlite",database=str(path)))
        try:
            with src.connect() as old,target.begin() as new:
                if sa.inspect(new).get_table_names():
                    raise RuntimeError("Target must be an empty dedicated database")
                metadata = sa.MetaData()
                metadata.reflect(template)
                # Inline SQLite REFERENCES clauses can lose ON DELETE during
                # SQLAlchemy reflection. Read the actual actions from SQLite.
                with template.connect() as schema_db:
                    for table in metadata.tables.values():
                        actions = {row[3]:row[6] for row in schema_db.exec_driver_sql(
                            f'PRAGMA foreign_key_list("{table.name}")')}
                        for fk in table.foreign_key_constraints:
                            action = actions.get(fk.column_keys[0])
                            if action in {"CASCADE","SET NULL"}:
                                fk.ondelete = action
                for table in metadata.tables.values():
                    for col in table.columns:
                        if isinstance(col.type,sa.LargeBinary):
                            col.type = sa.LargeBinary()
                        if col.primary_key:
                            col.nullable = False
                            col.autoincrement = col.name=="id"
                metadata.create_all(new)
                new.exec_driver_sql("CREATE UNIQUE INDEX members_folded ON members(lower(name))")
                new.exec_driver_sql("CREATE FUNCTION instr(text,text) RETURNS integer LANGUAGE sql IMMUTABLE AS 'SELECT strpos($1,$2)'")
                new.exec_driver_sql("ALTER TABLE members ALTER joined SET DEFAULT to_char(now() AT TIME ZONE 'Asia/Shanghai','YYYY-MM-DD HH24:MI:SS')")
                with template.connect() as clean:
                    view = clean.exec_driver_sql("SELECT sql FROM sqlite_master WHERE name='visible_comments'").scalar_one()
                new.exec_driver_sql(view)
                counts = {}
                for table in metadata.sorted_tables:
                    stmt = sa.select(table)
                    if "id" in table.c:
                        stmt = stmt.order_by(table.c.id)
                    for batch in old.execute(stmt).mappings().partitions(32):
                        new.execute(table.insert(),[dict(row) for row in batch])
                    if "id" in table.c:
                        new.exec_driver_sql(f"SELECT setval(pg_get_serial_sequence('{table.name}','id'),coalesce(max(id),0)+1,false) FROM {table.name}")
                    count = sa.select(sa.func.count()).select_from(table)
                    counts[table.name] = new.scalar(count)
                    if counts[table.name] != old.scalar(count):
                        raise RuntimeError(f"Row count mismatch for {table.name}")
                return counts
        finally:
            template.dispose()
            src.dispose()
            target.dispose()


if __name__=="__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("snapshot",type=Path)
    args = parser.parse_args()
    print(import_sqlite(args.snapshot,os.environ["FOLIO_DATABASE_URL"]))
