"""Member administration. Administrator credentials live in a separate table."""
import secrets

from flask import Blueprint, abort, flash, g, redirect, render_template, request, url_for

users = Blueprint("users", __name__, url_prefix="/admin/users")
PAGE_SIZE = 20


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
    where = """FROM members m LEFT JOIN nickname_labels n ON n.member_id=m.id WHERE (:status=-1 OR CAST(disabled AS int)=:status) AND
        (strpos(lower(m.name),lower(:q))>0 OR strpos(lower(m.email),lower(:q))>0
         OR strpos(lower(n.label),lower(:q))>0 OR CAST(m.id AS TEXT)=:q)"""
    params = dict(q=query, status=status)
    total = g.db.execute("SELECT count(*) " + where, params).fetchone()[0]
    page, pages, offset = paginate(total)
    items = g.db.execute("""SELECT m.id,m.name,m.email,m.disabled,m.joined,n.label,
        (SELECT count(*) FROM comments c WHERE c.member_id=m.id) AS posts
        """ + where + " ORDER BY m.id DESC LIMIT :size OFFSET :offset",
        dict(params, size=PAGE_SIZE, offset=offset)).fetchall()
    return render_template("users.html", items=items, q=query, total=total,
                           state=state, page=page, pages=pages)


@users.get("/<int:uid>")
def detail(uid):
    if uid >= 2**63:
        abort(404)
    member = g.db.execute("""SELECT m.id,m.name,m.email,m.disabled,m.joined,n.label,n.mode
        FROM members m LEFT JOIN nickname_labels n ON n.member_id=m.id WHERE m.id=%s""",
                          (uid,)).fetchone()
    if member is None:
        abort(404)
    total = g.db.execute("SELECT count(*) FROM comments WHERE member_id=%s", (uid,)).fetchone()[0]
    page, pages, offset = paginate(total)
    comments = g.db.execute("""SELECT c.id,c.content,c.created,c.state,p.title,v.id AS visible
        FROM comments c LEFT JOIN posts p ON c.post_id=p.id
        LEFT JOIN visible_comments v ON v.id=c.id WHERE c.member_id=%s
        ORDER BY c.id DESC LIMIT %s OFFSET %s""", (uid,PAGE_SIZE,offset)).fetchall()
    from penalties import history
    actor = f"m{uid}"
    strikes = g.db.execute("SELECT count(*) FROM violations WHERE actor=%s AND revoked IS NULL",(actor,)).fetchone()[0]
    return render_template("user_detail.html", member=member, comments=comments,
                           restrictions=history(actor),actor=actor,strikes=strikes,
                           total=total, page=page, pages=pages)


@users.post("/<int:uid>/status")
def change_status(uid):
    action = request.form.get("action")
    if action not in ("disable", "enable") or uid >= 2**63:
        abort(400)
    disabled = action == "disable"
    with g.db:
        result = g.db.execute("""UPDATE members SET disabled=%s,version=%s
            WHERE id=%s AND disabled<>%s""", (disabled,secrets.token_hex(16),uid,disabled))
        if not result.rowcount:
            abort(409)
    flash("该账号已停用，所有设备上的登录已失效。" if disabled else "账号已恢复，可重新登录。")
    return redirect(url_for("users.detail", uid=uid))


GUEST = "member_id IS NULL AND NOT blogger AND reason<>'removed'"


@users.route("/guests", methods=["GET","POST"])
def guests():
    query = request.form.get("q","").strip()[:64]
    where = f"""FROM (SELECT lower(author) AS key,max(id) AS cid,count(*) AS total
                   FROM comments WHERE {GUEST} GROUP BY lower(author)) grouped
                JOIN comments c ON c.id=grouped.cid
                LEFT JOIN nickname_labels n ON n.guest_key=grouped.key
                WHERE strpos(grouped.key,lower(:q))>0 OR strpos(n.label,:q)>0"""
    total = g.db.execute("SELECT count(*) "+where,dict(q=query)).fetchone()[0]
    page,pages,offset = paginate(total)
    items = g.db.execute("""SELECT c.id,c.author,c.content,grouped.total,n.label,n.mode """
                         + where + " ORDER BY c.id DESC LIMIT :size OFFSET :offset",
                         dict(q=query,size=PAGE_SIZE,offset=offset)).fetchall()
    return render_template("guest_names.html",items=items,q=query,total=total,page=page,pages=pages)


@users.post("/nickname/<kind>/<int:key>")
def nickname(kind,key):
    mode = request.form.get("mode")
    if kind not in {"member","guest"} or not 0 < key < 2**31 or mode not in {"normal","hidden","violation"}:
        abort(400)
    with g.db:
        g.db.lock()
        if kind == "guest":
            row = g.db.execute(f"SELECT lower(author) FROM comments WHERE id=%s AND {GUEST}",(key,)).fetchone()
            column = "guest_key"
            dest = url_for("users.guests",page=max(1,request.form.get("page",1,type=int)))
        else:
            row = g.db.execute("SELECT id FROM members WHERE id=%s",(key,)).fetchone()
            column = "member_id"
            dest = url_for("users.detail",uid=key)
        if not row:
            abort(404)
        # Keep the identifier on restore so a later restriction reuses it.
        changed = g.db.execute(f"UPDATE nickname_rules SET mode=%s WHERE {column}=%s",(mode,row[0]))
        if not changed.rowcount and mode != "normal":
            g.db.execute(f"INSERT INTO nickname_rules({column},mode) VALUES(%s,%s)",(row[0],mode))
        if kind=="member" and mode!="normal":
            g.db.execute("DELETE FROM pending_names WHERE member_id=%s",(key,))
        result = g.db.execute(f"SELECT label FROM nickname_labels WHERE {column}=%s",(row[0],)).fetchone()
    flash("公开昵称已改为「"+result[0]+"」。" if result else "已恢复原昵称。")
    if kind=="guest" and request.form.get("source")=="review":
        state = request.form.get("state")
        if state in {"pending","live","hidden"}:
            dest = url_for("moderation.review",state=state,page=max(1,request.form.get("page",1,type=int)))
    return redirect(dest)
