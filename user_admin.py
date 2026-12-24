"""Member administration. Administrator credentials live in a separate table."""
import secrets

from flask import Blueprint, abort, flash, g, redirect, render_template, request, url_for

users = Blueprint("users", __name__, url_prefix="/admin/users")
PAGE_SIZE = 20


def initialize(db):
    columns = {row[1] for row in db.execute("PRAGMA table_info(members)")}
    if "disabled" not in columns:
        db.execute("ALTER TABLE members ADD COLUMN disabled INTEGER NOT NULL DEFAULT 0")
    if "joined" not in columns:
        db.execute("ALTER TABLE members ADD COLUMN joined TEXT")
    db.execute("""CREATE TRIGGER IF NOT EXISTS member_joined AFTER INSERT ON members
        WHEN NEW.joined IS NULL BEGIN
          UPDATE members SET joined=datetime('now','+8 hours') WHERE id=NEW.id;
        END""")


@users.before_request
def require_admin():
    if not g.editor:
        abort(403)


def paginate(total):
    pages = max(1, (total + PAGE_SIZE - 1) // PAGE_SIZE)
    page = min(pages, max(1, request.values.get("page", 1, type=int)))
    return page, pages, (page - 1) * PAGE_SIZE


@users.route("", methods=["GET", "POST"])
def index():
    # Searches use POST to keep email addresses out of URL and proxy logs.
    query = request.form.get("q", "").strip()[:254]
    state = request.values.get("state", "all")
    status = {"all": -1, "active": 0, "disabled": 1}.get(state)
    if status is None:
        abort(400)
    where = """FROM members m WHERE (:status=-1 OR disabled=:status) AND
        (instr(lower(m.name),lower(:q))>0 OR instr(lower(m.email),lower(:q))>0
         OR CAST(m.id AS TEXT)=:q)"""
    params = dict(q=query, status=status)
    total = g.db.execute("SELECT count(*) " + where, params).fetchone()[0]
    page, pages, offset = paginate(total)
    items = g.db.execute("""SELECT m.id,m.name,m.email,m.disabled,m.joined,
        (SELECT count(*) FROM comments c WHERE c.member_id=m.id) AS posts
        """ + where + " ORDER BY m.id DESC LIMIT :size OFFSET :offset",
        dict(params, size=PAGE_SIZE, offset=offset)).fetchall()
    return render_template("users.html", items=items, q=query, total=total,
                           state=state, page=page, pages=pages)


@users.get("/<int:uid>")
def detail(uid):
    if uid >= 2**63:
        abort(404)
    member = g.db.execute("SELECT id,name,email,disabled,joined FROM members WHERE id=?",
                          (uid,)).fetchone()
    if member is None:
        abort(404)
    total = g.db.execute("SELECT count(*) FROM comments WHERE member_id=?", (uid,)).fetchone()[0]
    page, pages, offset = paginate(total)
    comments = g.db.execute("""SELECT c.id,c.content,c.created,c.state,p.title,v.id AS visible
        FROM comments c LEFT JOIN posts p ON c.post_id=p.id
        LEFT JOIN visible_comments v ON v.id=c.id WHERE c.member_id=?
        ORDER BY c.id DESC LIMIT ? OFFSET ?""", (uid,PAGE_SIZE,offset)).fetchall()
    return render_template("user_detail.html", member=member, comments=comments,
                           total=total, page=page, pages=pages)


@users.post("/<int:uid>/status")
def change_status(uid):
    action = request.form.get("action")
    if action not in ("disable", "enable") or uid >= 2**63:
        abort(400)
    disabled = int(action == "disable")
    with g.db:
        result = g.db.execute("""UPDATE members SET disabled=?,version=?
            WHERE id=? AND disabled<>?""", (disabled,secrets.token_hex(16),uid,disabled))
        if not result.rowcount:
            abort(409)
    flash("该账号已停用，所有设备上的登录已失效。" if disabled else "账号已恢复，可重新登录。")
    return redirect(url_for("users.detail", uid=uid))
