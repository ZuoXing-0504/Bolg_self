"""Small additive migrations shared by PostgreSQL and SQLite."""
SCHEMA = """
CREATE TABLE IF NOT EXISTS workspaces(
    token TEXT PRIMARY KEY, pid INTEGER NOT NULL, title TEXT, category TEXT,
    summary TEXT, body TEXT, cover TEXT, saved TEXT);
"""


def upgrade(db, postgres=False):
    for sql in SCHEMA.split(";"):
        if sql.strip():
            if postgres:
                sql = sql.replace("INTEGER PRIMARY KEY AUTOINCREMENT", "SERIAL PRIMARY KEY")
                db.exec_driver_sql(sql)
            else:
                db.execute(sql)
