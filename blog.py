import argparse
import re
import os
import secrets
import storage
from storage import initialize, connect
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
import interactions
import publishing
import assets
from PIL import Image

ROOT = Path(__file__).resolve().parent
DATABASE = Path(os.environ.get("BLOG_DB", ROOT / "data" / "blog.sqlite3")).resolve()



def database_url():
    url = os.getenv("FOLIO_DATABASE_URL")
    config = Path("/etc/folio.env")
    if not url and config.is_file() and ROOT == Path("/opt/folio"):
        for line in config.read_text().splitlines():
            if line.startswith("FOLIO_DATABASE_URL="):
                url = line.split("=",1)[1].strip().strip(chr(34)).strip(chr(39))
        if not url:
            raise RuntimeError("请明确指定 FOLIO_DATABASE_URL，避免误用本地数据库")
    return url


def now():
    return datetime.now(timezone(timedelta(hours=8))).isoformat(timespec="seconds")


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


def backup(path=DATABASE, url=None):
    if not url and not path.is_file():
        raise FileNotFoundError(path)
    folder = ROOT / "backups"
    folder.mkdir(exist_ok=True)
    output = folder / datetime.now().strftime("blog-%Y%m%d-%H%M%S-%f.sqlite3")
    src, dest = storage.backend(path,url)() if url else connect(path), connect(output)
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
        db.execute("INSERT INTO admin VALUES(1,?,?,?) ON CONFLICT(id) DO UPDATE SET password=excluded.password,version=excluded.version,initial=excluded.initial",
                   (encoded, secrets.token_hex(24), int(initial)))


def create_app(path=DATABASE, editor=False, web=False, url=None):
    open_db = storage.backend(path,url)
    app = Flask(__name__)
    if url:
        app.extensions["folio_database"] = open_db
    reading.discovery(app)
    app.jinja_env.globals.update(cover_url=assets.cover_url,builtin_covers=assets.BUILTINS)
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
        g.db = open_db()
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
        tag = request.args.get("tag","")[:20]
        labels = community.rows("""SELECT DISTINCT label FROM tags t JOIN posts p ON p.id=t.post_id
            WHERE published=1 ORDER BY label""")
        cats = g.db.execute("""SELECT DISTINCT category FROM posts
            WHERE published=1 ORDER BY category""").fetchall()
        page = min(100000,max(1,request.args.get("page",1,type=int)))
        posts = community.rows("""SELECT p.id,title,category,summary,published_at AS created,cover,
            coalesce(pub.pinned,0) AS pinned,coalesce(v.hits,0) AS hits, count(*) OVER() AS total,
            (SELECT count(*) FROM visible_comments c WHERE c.post_id=p.id) AS comments
            FROM posts p LEFT JOIN post_views v ON v.post_id=p.id LEFT JOIN publishing pub ON pub.post_id=p.id
            WHERE published=1 AND (?='' OR category=?)
            AND instr(lower(title||summary||category||body), lower(?))>0
            AND (?='' OR EXISTS(SELECT 1 FROM tags t WHERE t.post_id=p.id AND t.label=?))
            ORDER BY coalesce(pub.pinned,0) DESC,published_at DESC,p.id DESC LIMIT 7 OFFSET ?""",category,category,q,tag,tag,(page-1)*7)
        total = posts[0]["total"] if posts else 0
        return render_template("home.html",posts=posts,cats=cats,q=q,category=category,
                               page=page,total=total,labels=labels,tag=tag,pages=(total+6)//7)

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
        def adjacent(op,order):
            return community.one(f"""SELECT id,title FROM posts WHERE published=1
                AND (published_at,id) {op} (?,?) ORDER BY published_at {order},id {order} LIMIT 1""",
                post["published_at"],pid)
        related = community.rows("""SELECT id,title FROM posts WHERE published=1 AND category=? AND id<>?
            ORDER BY published_at DESC,id DESC LIMIT 3""",post["category"],pid)
        return render_template("article.html", post=post, html=html, toc=toc,related=related,labels=publishing.labels_for(pid),
                               older=adjacent("<","DESC"),newer=adjacent(">","ASC"),
                               hits=community.one("SELECT coalesce(sum(hits),0) FROM post_views WHERE post_id=?",pid)[0],
                               author=community.one("SELECT m.name,m.id FROM members m JOIN entries e ON m.id=e.member_id WHERE e.post_id=?",pid),
                               discussion=discussion, favorite=g.get("member") and
                               community.one("SELECT 1 FROM favorites WHERE member_id=? AND post_id=?",g.member["id"],pid))

    @app.get("/media/<key>")
    def image(key):
        if not g.editor and not g.db.execute("""SELECT 1 FROM posts
            WHERE published=1 AND (instr(body,?)>0 OR cover=?) UNION ALL SELECT 1 FROM site
            WHERE instr(bio,?)>0 LIMIT 1""", (request.path, request.path, request.path)).fetchone():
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
    publishing.register(app,find_post)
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
        rows = community.rows("""SELECT p.id,p.title,p.published,p.category,o.due,o.pinned
            FROM posts p LEFT JOIN publishing o ON o.post_id=p.id WHERE trashed IS NULL ORDER BY p.id DESC""")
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

    @app.get("/studio/backups")
    def backup_history():
        folder = ROOT/"backups"
        items = [(f.name,round(f.stat().st_size/1048576,2)) for f in folder.glob("daily-*")
                 if f.suffix in {".dump",".sqlite3"}]
        return render_template("backups.html",items=sorted(items,reverse=True),
                               failed=(folder/"failed").exists())

    @app.post("/write/preview")
    def preview():
        return {"html":markdown.render(request.form["body"])}

    @app.post("/write/autosave/<int:slot>")
    def autosave(slot):
        token = request.form.get("workspace","")
        if token:
            if not re.fullmatch("[a-f0-9]{32}",token):
                abort(400)
            values = [request.form[k] for k in ("title","category","summary","body","cover")]
            with g.db:
                assets.lock_cover(values[-1])
                g.db.execute("""INSERT INTO workspaces VALUES(?,?,?,?,?,?,?,?)
                    ON CONFLICT(token) DO UPDATE SET title=excluded.title,category=excluded.category,
                    summary=excluded.summary,body=excluded.body,cover=excluded.cover,saved=excluded.saved""",
                    (token,slot,*values,now()))
                g.db.execute("""INSERT INTO workspace_options VALUES(?,?,?,?)
                    ON CONFLICT(token) DO UPDATE SET labels=excluded.labels,pinned=excluded.pinned,due=excluded.due""",
                    (token,request.form.get("tags",""),int("pinned" in request.form),request.form.get("due","")))
            return {"ok":True}
        if not slot:
            abort(400)
        find_post(slot)
        fields = [request.form[key] for key in ("title","category","summary","body","cover")]
        with g.db:
            assets.lock_cover(fields[-1])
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
            saved = g.db.execute("SELECT token,title,saved FROM workspaces WHERE pid=? ORDER BY saved DESC",(pid or 0,)).fetchall()
            token = request.args.get("workspace")
            if token:
                draft = g.db.execute("SELECT * FROM workspaces WHERE token=? AND pid=?", (token,pid or 0)).fetchone()
                if not draft:
                    abort(404)
            elif request.args.get("recover") and autosaved:
                draft = autosaved
            elif request.args.get("rev"):
                draft = g.db.execute("SELECT * FROM revisions WHERE post_id=? AND id=?",
                                     (pid,request.args["rev"])).fetchone() or post
            choice = draft["cover"] if draft else request.args.get("cover","forest")
            if not choice or not assets.exists(choice):
                choice = "forest"
            return render_template("write.html",choice=choice,post=post, draft=draft, history=history, autosaved=autosaved,saved=saved,
                                   workspace=token or secrets.token_hex(16),**publishing.options(pid,token))
        f = request.form
        if f.get("action") == "delete" and post:
            with g.db:
                g.db.execute("BEGIN IMMEDIATE")
                if f.get("base") and not community.one("SELECT 1 FROM posts WHERE id=? AND updated_at=?",pid,f["base"]):
                    abort(409)
                g.db.execute("UPDATE publishing SET due=NULL WHERE post_id=?",(pid,))
                g.db.execute("UPDATE posts SET published=0,trashed=?,updated_at=? WHERE id=?", (now(),now(),pid))
            return redirect(url_for("studio"))
        if f.get("action","draft") not in {"draft","schedule","publish"}:
            abort(400)
        try:
            labels = publishing.split_tags(f.get("tags",""))
            due = publishing.scheduled_time(f.get("due","")) if f.get("action")=="schedule" else None
        except ValueError:
            return "请检查定时发布时间（北京时间，须晚于现在）或标签（最多 10 个，每个不超过 20 字）。",400
        if due and post and post["published"]:
            return "请先转为草稿，再安排定时发布。",409
        fields = (f["title"].strip(), f["category"].strip() or "随笔",
                  f["summary"].strip() or f["body"].strip()[:64], f["body"].strip(),
                  int(f.get("action") == "publish"), f["cover"])
        if (not fields[0] or not fields[3] or len(fields[0])>120 or len(fields[1])>18
                or len(fields[2])>150):
            abort(400)
        stamp = datetime.now(timezone(timedelta(hours=8))).isoformat(timespec="microseconds")
        with g.db:
            assets.lock_cover(fields[5])
            if pid and f.get("base") and not g.db.execute(
                    "SELECT 1 FROM posts WHERE id=? AND updated_at=?", (pid,f["base"])).fetchone():
                return "文章已在其他窗口更新，为避免覆盖，请返回复制修改内容后刷新。",409
            if f.get("workspace"):
                g.db.execute("DELETE FROM workspaces WHERE token=? AND pid=?",(f["workspace"],pid or 0))
            else:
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
                    VALUES (?,?,?,?,?,?,?,?,?) RETURNING id""", (*fields, stamp, stamp, stamp if fields[4] else None)).fetchone()[0]
            publishing.save_options(pid,labels,int("pinned" in f),due)
        return redirect(url_for("studio",_anchor="articles") if due else url_for("article", pid=pid))

    @app.post("/upload")
    def upload():
        try:
            url = assets.save_image(request.files["image"],request.form.get("purpose")=="cover")
        except (OSError, ValueError, SyntaxError, Image.DecompressionBombError):
            return {"error":"请选择有效的 JPG、PNG 或 WebP 静态图片，最多 2400 万像素。"},400
        return {"url":url}


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("mode", choices=["local", "public", "backup", "web", "reset"], default="local", nargs="?")
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int)
    args = parser.parse_args()
    if args.mode == "backup":
        print(backup(url=database_url()))
    elif args.mode == "reset":
        from getpass import getpass
        password = getpass("New temporary password: ")
        if len(password) < 12 or password != getpass("Confirm: "):
            parser.error("Require matching passwords of at least 12 characters")
        db = storage.backend(DATABASE,database_url())()
        set_password(db, generate_password_hash(password))
        db.close()
    else:
        edit = args.mode == "local"
        port = args.port or (8765 if edit else 8080)
        print(f"http://127.0.0.1:{port}/", flush=True)
        serve(create_app(editor=edit, web=args.mode == "web",url=database_url()),
              host=args.host if args.mode == "public" else "127.0.0.1",
              port=port, threads=3, url_scheme="https" if args.mode == "web" else "http",
              max_request_body_size=5 * 1024 * 1024)
