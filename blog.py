import argparse
import os
import secrets
import sqlite3
import tempfile
from datetime import datetime, timezone, timedelta
from werkzeug.security import check_password_hash, generate_password_hash
from pathlib import Path

from flask import Flask, Response, abort, g, redirect, render_template, request, url_for, session, send_file
import reading
from reading import markdown
from waitress import serve
import community
import mail_signup
import user_admin
import dashboard
import accounts

ROOT = Path(__file__).resolve().parent
DATABASE = Path(os.environ.get("BLOG_DB", ROOT / "data" / "blog.sqlite3")).resolve()



def now():
    return datetime.now(timezone(timedelta(hours=8))).isoformat(timespec="seconds")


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
            if not db.execute("SELECT 1 FROM site").fetchone():
                db.execute("INSERT INTO site VALUES (1,?,?,?)", SITE)
                db.executemany("""INSERT INTO posts
                    (title,category,summary,body,published,created,cover)
                    VALUES (?,?,?,?,1,?,?)""", POSTS)
            db.execute("UPDATE posts SET published_at=created WHERE published=1 AND published_at IS NULL")
            db.execute("UPDATE posts SET updated_at=created WHERE updated_at IS NULL")
    finally:
        db.close()


def session_key(path):
    keyfile = Path(path).with_suffix(".session-key")
    if not keyfile.exists():
        with tempfile.NamedTemporaryFile(dir=keyfile.parent, delete=False) as tmp:
            tmp.write(secrets.token_bytes(32))
        try:
            os.link(tmp.name, keyfile)
        except FileExistsError:
            pass
        finally:
            Path(tmp.name).unlink()
    key = keyfile.read_bytes()
    if len(key) != 32:
        raise RuntimeError("会话配置无效")
    return key


def backup(path=DATABASE):
    if not path.is_file():
        raise FileNotFoundError(path)
    folder = ROOT / "backups"
    folder.mkdir(exist_ok=True)
    output = folder / datetime.now().strftime("blog-%Y%m%d-%H%M%S-%f.sqlite3")
    src, dest = connect(path), connect(output)
    try:
        src.backup(dest)
        if dest.execute("PRAGMA integrity_check").fetchone()[0] != "ok":
            raise RuntimeError("备份完整性校验失败")
    finally:
        src.close()
        dest.close()
    return output


def set_password(db, encoded, initial=True):
    with db:
        db.execute("INSERT OR REPLACE INTO admin VALUES(1,?,?,?)",
                   (encoded, secrets.token_hex(24), int(initial)))


def create_app(path=DATABASE, editor=False, web=False):
    initialize(path)
    app = Flask(__name__)
    reading.discovery(app)
    app.config["SMTP_FILE"] = Path(path).parent / "qq-smtp.json"
    app.config.update(MAX_CONTENT_LENGTH=5 * 1024 * 1024, MAX_FORM_MEMORY_SIZE=1024 * 1024)
    app.config.update(SECRET_KEY=session_key(path),
                      SESSION_COOKIE_NAME="__Host-folio" if web else "folio_local",
                      SESSION_COOKIE_HTTPONLY=True, SESSION_COOKIE_SECURE=web,
                      SESSION_COOKIE_SAMESITE="Lax", PERMANENT_SESSION_LIFETIME=timedelta(hours=12))
    if editor:
        app.config["TRUSTED_HOSTS"] = ["127.0.0.1", "localhost"]

    @app.before_request
    def before():
        if editor and request.remote_addr not in {"127.0.0.1", "::1", "localhost"}:
            abort(403)
        if request.endpoint == "static":
            return
        g.db = connect(path)
        g.editor = editor
        if web:
            g.account = g.db.execute("SELECT * FROM admin WHERE id=1").fetchone()
            g.signed_in = bool(g.account and session.get("version") == g.account["version"])
            g.editor = g.signed_in and not g.account["initial"]
            if request.blueprint != "social" and request.endpoint not in {
                    None, "home", "archive", "about", "article", "image", "login", "admin", "robots", "sitemap", "feed"}:
                if not g.signed_in:
                    if request.method == "POST":
                        abort(403)
                    return redirect(url_for("login"))
                if not g.editor and request.endpoint not in {"change_password", "logout"}:
                    return redirect(url_for("change_password"))
        if request.method == "POST" and (not (web or editor) or not session.get("csrf")
                or request.form.get("csrf") != session["csrf"]):
            abort(403)
        if web or editor:
            community.load_identity()

    @app.teardown_appcontext
    def cleanup(error):
        db = g.pop("db", None)
        if db is not None:
            db.close()

    @app.after_request
    def headers(response):
        dashboard.record(response, now())
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["Content-Security-Policy"] = (
            "default-src 'self'; img-src 'self' https: data:; object-src 'none'; "
            "frame-ancestors 'none'; base-uri 'none'; form-action 'self'")
        response.headers["Referrer-Policy"] = "same-origin"
        if request.endpoint != "static":
            response.headers["Cache-Control"] = "no-store"
        return response

    @app.context_processor
    def common():
        needs_token = web or editor
        return dict(site=g.db.execute("SELECT * FROM site WHERE id=1").fetchone(),
                    editor=g.editor, web=web, year=now()[:4],
                    csrf=session.setdefault("csrf", secrets.token_hex(32)) if needs_token else "")

    @app.get("/")
    def home():
        q = request.args.get("q", "").strip()[:80]
        category = request.args.get("category", "")
        cats = g.db.execute("""SELECT DISTINCT category FROM posts
            WHERE published=1 ORDER BY category""").fetchall()
        posts = g.db.execute("""SELECT id,title,category,summary,published_at AS created,cover FROM posts
            WHERE published=1 AND (?='' OR category=?)
            AND instr(lower(title||summary||category||body), lower(?))>0
            ORDER BY published_at DESC,id DESC""", (category, category, q)).fetchall()
        return render_template("home.html", posts=posts, cats=cats, q=q, category=category)

    @app.get("/archive")
    def archive():
        posts = g.db.execute("""SELECT id,title,category,published_at AS created FROM posts
            WHERE published=1 ORDER BY published_at DESC,id DESC""").fetchall()
        return render_template("archive.html", posts=posts)

    @app.get("/about")
    def about():
        bio = g.db.execute("SELECT bio FROM site").fetchone()[0]
        return render_template("article.html", post=None, html=markdown.render(bio))

    def find_post(pid):
        row = g.db.execute("SELECT * FROM posts WHERE id=?", (pid,)).fetchone()
        if row is None or row["trashed"] or (not g.editor and not row["published"]):
            abort(404)
        return row

    @app.get("/post/<int:pid>")
    def article(pid):
        post = find_post(pid)
        discussion = community.discussion(pid) if (web or editor) and post["published"] else None
        html, toc = reading.article(post["body"])
        return render_template("article.html", post=post, html=html, toc=toc,
                               discussion=discussion, favorite=g.get("member") and
                               community.one("SELECT 1 FROM favorites WHERE member_id=? AND post_id=?",g.member["id"],pid))

    @app.get("/media/<key>")
    def image(key):
        if not g.editor and not g.db.execute("""SELECT 1 FROM posts
            WHERE published=1 AND instr(body,?)>0 UNION ALL SELECT 1 FROM site
            WHERE instr(bio,?)>0 LIMIT 1""", (request.path, request.path)).fetchone():
            abort(404)
        row = g.db.execute("SELECT * FROM images WHERE key=?", (key,)).fetchone()
        if not row:
            abort(404)
        return Response(row["content"], mimetype=row["mime"])

    if web:
        register_admin(app)
        app.register_blueprint(user_admin.users)
        app.add_url_rule("/admin/mail", "mail_settings", mail_signup.configure, methods=["GET","POST"])
    if editor or web:
        register_editor(app, find_post)
        app.register_blueprint(dashboard.panel)
        app.register_blueprint(community.social)
        app.register_blueprint(community.moderation)
    return app


def register_admin(app):
    @app.post("/admin/backup")
    def download_backup():
        # Keep the temporary file private and stream it without loading it into RAM.
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "blog.sqlite3"
            dest = connect(path)
            try:
                g.db.backup(dest)
                dest.execute("PRAGMA secure_delete=ON")
                with dest:
                    dest.execute("DELETE FROM admin")
                    dest.execute("DELETE FROM signup_codes")
                    dest.execute("DELETE FROM mail_events")
                dest.execute("VACUUM")
                if dest.execute("PRAGMA integrity_check").fetchone()[0] != "ok":
                    abort(500)
            finally:
                dest.close()
            stream = tempfile.TemporaryFile()
            import shutil
            with path.open("rb") as src:
                shutil.copyfileobj(src, stream)
            stream.seek(0)
        return send_file(stream, mimetype="application/octet-stream", as_attachment=True,
                         download_name=datetime.now().strftime("blog-%Y%m%d-%H%M%S.sqlite3"))

    @app.get("/admin")
    @app.get("/admin/")
    def admin():
        return redirect(url_for("studio" if g.signed_in else "login"))

    @app.route("/admin/login", methods=["GET", "POST"])
    def login():
        if g.signed_in:
            return redirect(url_for("studio"))
        if request.method == "POST":
            password = request.form.get("password", "")
            if (g.account and 0 < len(password) <= 256
                    and check_password_hash(g.account["password"], password)
                    and request.form.get("username") == "admin"):
                session.clear()
                session.permanent = True
                session["version"] = g.account["version"]
                return redirect(url_for("change_password" if g.account["initial"] else "studio"))
            return render_template("login.html", error="账号或密码有误，请重新输入。"), 401
        return render_template("login.html")

    @app.route("/admin/password", methods=["GET", "POST"])
    def change_password():
        error = ""
        if request.method == "POST":
            old = request.form["current"]
            password = request.form["password"]
            if not check_password_hash(g.account["password"], old):
                error = "当前密码不正确。"
            elif not 12 <= len(password) <= 256 or password == old or not password.strip():
                error = "请使用不同于当前密码的 12 至 256 位新密码。"
            elif password != request.form["repeat"]:
                error = "两次输入的新密码不一致。"
            else:
                set_password(g.db, generate_password_hash(password), initial=False)
                session.clear()
                session.permanent = True
                session["version"] = g.db.execute("SELECT version FROM admin").fetchone()[0]
                return redirect(url_for("studio"))
        return render_template("login.html", changing=True, error=error,
                               initial=g.account["initial"])

    @app.post("/admin/logout")
    def logout():
        with g.db:
            g.db.execute("UPDATE admin SET version=? WHERE version=?",
                         (secrets.token_hex(24), session["version"]))
        session.clear()
        return redirect(url_for("login"))


def register_editor(app, find_post):
    @app.route("/studio", methods=["GET", "POST"])
    def studio():
        if request.method == "POST":
            name = request.form["name"].strip()
            if not name:
                abort(400)
            with g.db:
                g.db.execute("UPDATE site SET name=?,subtitle=?,bio=? WHERE id=1",
                             (name, request.form["subtitle"], request.form["bio"]))
            return redirect(url_for("home"))
        rows = g.db.execute("SELECT id,title,published FROM posts WHERE trashed IS NULL ORDER BY id DESC").fetchall()
        pending = g.db.execute("SELECT count(*) FROM comments WHERE state='pending'").fetchone()[0]
        return render_template("studio.html", posts=rows, pending=pending, **dashboard.stats(now()[:10]))

    @app.get("/studio/trash")
    def trash():
        posts = g.db.execute("SELECT id,title,trashed FROM posts WHERE trashed IS NOT NULL ORDER BY trashed DESC")
        return render_template("trash.html",posts=posts)

    @app.post("/studio/restore/<int:pid>")
    def restore(pid):
        with g.db:
            g.db.execute("UPDATE posts SET trashed=NULL WHERE id=? AND trashed IS NOT NULL",(pid,))
        return redirect(url_for("write",pid=pid))

    @app.post("/write/preview")
    def preview():
        return {"html":markdown.render(request.form["body"])}

    @app.post("/write/autosave/<int:slot>")
    def autosave(slot):
        if slot:
            find_post(slot)
        fields = [request.form[key] for key in ("title","category","summary","body","cover")]
        with g.db:
            g.db.execute("""INSERT INTO autosaves(slot,title,category,summary,body,cover,saved)
                VALUES(?,?,?,?,?,?,?) ON CONFLICT(slot) DO UPDATE SET title=excluded.title,
                category=excluded.category,summary=excluded.summary,body=excluded.body,
                cover=excluded.cover,saved=excluded.saved""",(slot,*fields,now()))
        return {"ok": True}

    @app.route("/write", methods=["GET", "POST"])
    @app.route("/write/<int:pid>", methods=["GET", "POST"])
    def write(pid=None):
        post = find_post(pid) if pid is not None else None
        if request.method == "GET":
            autosaved = g.db.execute("SELECT * FROM autosaves WHERE slot=?", (pid or 0,)).fetchone()
            history = g.db.execute("SELECT id,saved,title FROM revisions WHERE post_id=? ORDER BY id DESC",(pid,)).fetchall()
            draft = post
            if request.args.get("recover") and autosaved:
                draft = autosaved
            elif request.args.get("rev"):
                draft = g.db.execute("SELECT * FROM revisions WHERE post_id=? AND id=?",
                                     (pid,request.args["rev"])).fetchone() or post
            return render_template("write.html",post=post, draft=draft, history=history, autosaved=autosaved)
        f = request.form
        if f.get("action") == "delete" and post:
            with g.db:
                g.db.execute("UPDATE posts SET published=0,trashed=? WHERE id=?", (now(),pid))
            return redirect(url_for("studio"))
        fields = (f["title"].strip(), f["category"].strip() or "随笔",
                  f["summary"].strip() or f["body"].strip()[:64], f["body"].strip(),
                  int(f.get("action") == "publish"), f["cover"])
        if not fields[0] or not fields[3]:
            abort(400)
        stamp = now()
        with g.db:
            g.db.execute("DELETE FROM autosaves WHERE slot=?", (pid or 0,))
            if post:
                g.db.execute("""INSERT INTO revisions(post_id,title,category,summary,body,cover,saved)
                    SELECT id,title,category,summary,body,cover,updated_at FROM posts WHERE id=?""", (pid,))
                g.db.execute("""UPDATE posts SET title=?,category=?,summary=?,body=?,
                    published=?,cover=?,updated_at=?,published_at=coalesce(published_at,?)
                    WHERE id=?""", (*fields, stamp, stamp if fields[4] else None, pid))
            else:
                pid = g.db.execute("""INSERT INTO posts
                    (title,category,summary,body,published,cover,created,updated_at,published_at)
                    VALUES (?,?,?,?,?,?,?,?,?)""", (*fields, stamp, stamp, stamp if fields[4] else None)).lastrowid
        return redirect(url_for("article", pid=pid))

    @app.post("/upload")
    def upload():
        raw = request.files["image"].read()
        if raw.startswith(bytes.fromhex("89504e470d0a1a0a")):
            mime = "image/png"
        elif raw.startswith(bytes.fromhex("ffd8ff")):
            mime = "image/jpeg"
        elif raw[:4] == b"RIFF" and raw[8:12] == b"WEBP":
            mime = "image/webp"
        else:
            abort(400)
        key = secrets.token_hex(16)
        with g.db:
            g.db.execute("INSERT INTO images VALUES (?,?,?)", (key, mime, raw))
        return {"url": url_for("image", key=key)}


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("mode", choices=["local", "public", "backup", "web", "reset"], default="local", nargs="?")
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int)
    args = parser.parse_args()
    if args.mode == "backup":
        print(backup())
    elif args.mode == "reset":
        from getpass import getpass
        password = getpass("New temporary password: ")
        if len(password) < 12 or password != getpass("Confirm: "):
            parser.error("Require matching passwords of at least 12 characters")
        initialize(DATABASE)
        db = connect(DATABASE)
        set_password(db, generate_password_hash(password))
        db.close()
    else:
        edit = args.mode == "local"
        port = args.port or (8765 if edit else 8080)
        print(f"http://127.0.0.1:{port}/", flush=True)
        serve(create_app(editor=edit, web=args.mode == "web"),
              host=args.host if args.mode == "public" else "127.0.0.1",
              port=port, threads=3, url_scheme="https" if args.mode == "web" else "http",
              max_request_body_size=5 * 1024 * 1024)
