"""Small additive migrations shared by PostgreSQL and SQLite."""
SCHEMA = """
CREATE TABLE IF NOT EXISTS post_views(
    post_id INTEGER PRIMARY KEY REFERENCES posts(id) ON DELETE CASCADE, hits INTEGER NOT NULL);
CREATE TABLE IF NOT EXISTS note_likes(
    entry_id INTEGER REFERENCES entries(id) ON DELETE CASCADE,
    member_id INTEGER REFERENCES members(id) ON DELETE CASCADE,
    PRIMARY KEY(entry_id,member_id));
CREATE TABLE IF NOT EXISTS note_comments(
    id INTEGER PRIMARY KEY AUTOINCREMENT, entry_id INTEGER NOT NULL REFERENCES entries(id) ON DELETE CASCADE,
    member_id INTEGER NOT NULL REFERENCES members(id), content TEXT NOT NULL, stamp TEXT NOT NULL, state TEXT NOT NULL);
CREATE INDEX IF NOT EXISTS note_thread ON note_comments(entry_id,state,id);
CREATE TABLE IF NOT EXISTS reports(
    id INTEGER PRIMARY KEY AUTOINCREMENT, kind TEXT NOT NULL, target INTEGER NOT NULL,
    reporter INTEGER NOT NULL REFERENCES members(id), reason TEXT NOT NULL, stamp TEXT NOT NULL,
    state TEXT NOT NULL, UNIQUE(kind,target,reporter));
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
