"""SQLite schema, legacy upgrades and database selection."""
import sqlite3
from pathlib import Path
import community
import mail_signup
import user_admin
import dashboard
import network
import upgrades


def connect(path):
    conn = sqlite3.connect(path, timeout=8)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys=ON")
    return conn


def initialize(path):
    from sample import SITE, POSTS

    path.parent.mkdir(parents=True, exist_ok=True)
    db = connect(path)
    try:
        with db:
            db.executescript("""
                CREATE TABLE IF NOT EXISTS site (
                    id INTEGER PRIMARY KEY, name TEXT, subtitle TEXT, bio TEXT);
                CREATE TABLE IF NOT EXISTS posts (
                    id INTEGER PRIMARY KEY AUTOINCREMENT, title TEXT, category TEXT,
                    summary TEXT, body TEXT, published INTEGER, created TEXT, cover TEXT);
                CREATE TABLE IF NOT EXISTS images (
                    key TEXT PRIMARY KEY, mime TEXT, content BLOB);
                CREATE TABLE IF NOT EXISTS admin (
                    id INTEGER PRIMARY KEY CHECK (id=1), password TEXT NOT NULL,
                    version TEXT NOT NULL, initial INTEGER NOT NULL);
            """)
            columns = {r[1] for r in db.execute("PRAGMA table_info(posts)")}
            for col in ("published_at", "updated_at", "trashed"):
                if col not in columns:
                    db.execute(f"ALTER TABLE posts ADD COLUMN {col} TEXT")
            db.executescript("""
                CREATE TABLE IF NOT EXISTS revisions (
                  id INTEGER PRIMARY KEY AUTOINCREMENT, post_id INTEGER REFERENCES posts(id) ON DELETE CASCADE,
                  title TEXT, category TEXT, summary TEXT, body TEXT, cover TEXT, saved TEXT);
                CREATE TABLE IF NOT EXISTS autosaves (
                  slot INTEGER PRIMARY KEY, title TEXT, category TEXT, summary TEXT, body TEXT, cover TEXT, saved TEXT);
            """)
            db.executescript(community.SCHEMA)
            mail_signup.initialize(db)
            user_admin.initialize(db)
            db.executescript(dashboard.SCHEMA)
            db.executescript(network.SCHEMA)
            upgrades.upgrade(db)
            if not db.execute("SELECT 1 FROM site").fetchone():
                db.execute("INSERT INTO site VALUES (1,?,?,?)", SITE)
                db.executemany("""INSERT INTO posts
                    (title,category,summary,body,published,created,cover)
                    VALUES (?,?,?,?,1,?,?)""", POSTS)
            db.execute("UPDATE posts SET published_at=created WHERE published=1 AND published_at IS NULL")
            db.execute("UPDATE posts SET updated_at=created WHERE updated_at IS NULL")
    finally:
        db.close()




def backend(path, url):
    if url:
        from postgres_store import database
        path.parent.mkdir(parents=True,exist_ok=True)
        return database(url)
    initialize(path)
    return lambda: connect(path)
