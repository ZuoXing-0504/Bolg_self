"""Compare the current and restored databases without emitting any row data."""
import argparse
from collections import Counter
from hashlib import sha256
import sqlalchemy as sa
from schema import metadata
import storage


def signature(conn,name):
    result = conn.execution_options(stream_results=True).exec_driver_sql(
        f'SELECT row_to_json(r)::text FROM "{name}" r')
    return Counter(sha256(row[0].encode()).digest() for row in result)


def verify(target):
    url = sa.engine.make_url(storage.database_url())
    if target==url.database:
        raise ValueError("Use a separate restore database")
    source,dest = storage.engine(url), storage.engine(url.set(database=target))
    try:
        with source.connect() as a, dest.connect() as b:
            for conn in (a,b):
                conn.exec_driver_sql("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ, READ ONLY")
            for name in sorted(metadata.tables):
                original = signature(a,name)
                if original!=signature(b,name):
                    raise ValueError("Different data: "+name)
                print(name,original.total())
    finally:
        source.dispose()
        dest.dispose()


if __name__=="__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("target")
    verify(parser.parse_args().target)
