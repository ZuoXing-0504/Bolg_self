"""Small additive migrations shared by PostgreSQL and SQLite."""
SCHEMA = """
CREATE TABLE IF NOT EXISTS image_info(
    image_key TEXT PRIMARY KEY REFERENCES images(key) ON DELETE CASCADE,
    filename TEXT NOT NULL, width INTEGER NOT NULL, height INTEGER NOT NULL, added TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS publishing(
    post_id INTEGER PRIMARY KEY REFERENCES posts(id) ON DELETE CASCADE,
    pinned INTEGER NOT NULL DEFAULT 0, due TEXT);
CREATE INDEX IF NOT EXISTS publishing_due ON publishing(due);
CREATE TABLE IF NOT EXISTS tags(
    post_id INTEGER NOT NULL REFERENCES posts(id) ON DELETE CASCADE, label TEXT NOT NULL,
    PRIMARY KEY(post_id,label));
CREATE INDEX IF NOT EXISTS tag_names ON tags(label,post_id);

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
CREATE TABLE IF NOT EXISTS workspace_options(
    token TEXT PRIMARY KEY REFERENCES workspaces(token) ON DELETE CASCADE,
    labels TEXT, pinned INTEGER, due TEXT);
"""


def upgrade(db, postgres=False):
    for sql in SCHEMA.split(";"):
        if sql.strip():
            if postgres:
                sql = sql.replace("INTEGER PRIMARY KEY AUTOINCREMENT", "SERIAL PRIMARY KEY")
                db.exec_driver_sql(sql)
            else:
                db.execute(sql)
