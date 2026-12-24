"""Member actions and the moderation queue for reported content."""
from flask import abort, flash, g, redirect, render_template, request
from community import social, moderation, one, rows, review_reason
from network import alert, member_id, now

NOTE = """SELECT e.*,m.name FROM entries e JOIN members m ON m.id=e.member_id
          WHERE e.title='' AND e.state='live' AND m.disabled=0"""
REPLY = """SELECT c.*,m.name FROM note_comments c JOIN members m ON m.id=c.member_id
           JOIN entries e ON e.id=c.entry_id JOIN members a ON a.id=e.member_id
           WHERE e.state='live' AND m.disabled=0 AND a.disabled=0"""
PUBLIC = {"note": NOTE+" AND e.id=?", "reply": REPLY+" AND c.state='live' AND c.id=?",
          "comment": "SELECT * FROM visible_comments WHERE id=? AND reason<>'removed'"}
TABLE = {"note":"entries", "reply":"note_comments", "comment":"comments"}


def page_number():
    return min(100000, max(1, request.args.get("page",1,type=int)))


def field(key, limit):
    value = request.form.get(key,"").strip()
    if not 1 <= len(value) <= limit:
        abort(400)
    return value


def review(body):
    return review_reason(body,one("SELECT * FROM discussion_settings WHERE id=1"))


@social.get("/people/<int:uid>/<group>")
def connections(uid,group):
    person = one("SELECT name FROM members WHERE id=? AND disabled=0",uid)
    if not person or group not in {"followers","following"}:
        abort(404)
    source,target = ("author","follower") if group=="followers" else ("follower","author")
    page = page_number()
    items = rows(f"""SELECT m.id,m.name FROM follows f JOIN members m ON m.id=f.{target}
        WHERE f.{source}=? AND m.disabled=0 ORDER BY m.id DESC LIMIT 21 OFFSET ?""",uid,(page-1)*20)
    return render_template("connections.html",person=person,uid=uid,group=group,
                           items=items[:20],more=len(items)>20,page=page)


@social.post("/mine/<kind>/<int:key>")
def manage(kind,key):
    uid = member_id()
    action = request.form.get("action")
    if kind not in TABLE or action not in {"delete","edit"}:
        abort(400)
    table = TABLE[kind]
    dest = "/me#mine"
    with g.db:
        g.db.execute("BEGIN IMMEDIATE")
        item = one(f"SELECT * FROM {table} WHERE id=? AND member_id=?",key,uid)
        if not item:
            abort(404)
        if kind=="note":
            dest = "/submit"
            if item["post_id"] or (item["title"] and item["state"]!="pending"):
                abort(409)
        if kind=="reply":
            dest = f"/notes/{item['entry_id']}"
        if action=="delete":
            if kind=="comment" and one("SELECT 1 FROM comments WHERE root_id=?",key):
                g.db.execute("""UPDATE comments SET content='[已删除]',author='匿名',member_id=NULL,
                                reason='removed' WHERE id=?""",(key,))
                g.db.execute("DELETE FROM inbox WHERE comment_id=?",(key,))
                g.db.execute("DELETE FROM reactions WHERE comment_id=?",(key,))
            else:
                g.db.execute(f"DELETE FROM {table} WHERE id=?",(key,))
        elif item["state"]=="hidden":
            abort(409)
        elif kind=="note":
            if not item["title"] or item["state"]!="pending":
                abort(409)
            g.db.execute("UPDATE entries SET title=?,content=?,stamp=? WHERE id=?",
                         (field("title",120),field("content",50000),now(),key))
        else:
            body = field("content",1000)
            reason = review(g.member["name"]+" "+body)
            state = "pending" if reason else "live"
            if kind=="comment":
                g.db.execute("UPDATE comments SET content=?,state=?,reason=? WHERE id=?",
                             (body,state,reason,key))
            else:
                g.db.execute("UPDATE note_comments SET content=?,state=? WHERE id=?",(body,state,key))
            if reason:
                flash("修改已进入审核队列。")
    return redirect(dest)


@social.route("/notes/<int:eid>",methods=["GET","POST"])
def note(eid):
    uid = g.member["id"] if g.member else 0
    if request.method=="POST":
        member_id()
        with g.db:
            g.db.execute("BEGIN IMMEDIATE")
            entry = one(PUBLIC["note"],eid)
            if not entry:
                abort(404)
            action = request.form.get("action")
            if action=="like":
                g.db.execute("INSERT INTO note_likes VALUES(?,?) ON CONFLICT DO NOTHING",(eid,uid))
            elif action=="unlike":
                g.db.execute("DELETE FROM note_likes WHERE entry_id=? AND member_id=?",(eid,uid))
            elif action=="reply":
                body = field("content",1000)
                pending = review(g.member["name"]+" "+body)
                g.db.execute("INSERT INTO note_comments(entry_id,member_id,content,stamp,state) VALUES(?,?,?,?,?)",
                             (eid,uid,body,now(),"pending" if pending else "live"))
                if pending:
                    flash("评论已进入审核队列。")
                elif uid!=entry["member_id"]:
                    alert(entry["member_id"],g.member["name"]+" 评论了你的动态",f"/notes/{eid}")
            else:
                abort(400)
        return redirect(f"/notes/{eid}")
    entry = one(PUBLIC["note"],eid)
    if not entry:
        abort(404)
    page = page_number()
    items = rows(REPLY+""" AND c.entry_id=? AND (c.state='live' OR (c.state='pending' AND c.member_id=?))
                 ORDER BY c.id DESC LIMIT 21 OFFSET ?""",eid,uid,(page-1)*20)
    return render_template("note.html",e=entry,items=items[:20],page=page,more=len(items)>20,
                           likes=one("SELECT count(*) FROM note_likes WHERE entry_id=?",eid)[0],
                           liked=one("SELECT 1 FROM note_likes WHERE entry_id=? AND member_id=?",eid,uid))


@social.route("/report/<kind>/<int:key>",methods=["GET","POST"])
def report(kind,key):
    uid = member_id()
    if kind not in PUBLIC:
        abort(404)
    item = one(PUBLIC[kind],key)
    if not item or uid==item["member_id"]:
        abort(404)
    if request.method=="GET":
        return render_template("report.html",item=item)
    with g.db:
        g.db.execute("""INSERT INTO reports(kind,target,reporter,reason,stamp,state)
            VALUES(?,?,?,?,?,'pending') ON CONFLICT DO NOTHING""",(kind,key,uid,field("reason",300),now()))
    flash("已收到举报，重复举报只记录一次。")
    return redirect("/me")


@moderation.route("/admin/reports",methods=["GET","POST"])
def reports():
    if not g.editor:
        abort(403)
    if request.method=="POST":
        action = request.form.get("action")
        key = request.form.get("id",type=int)
        with g.db:
            g.db.execute("BEGIN IMMEDIATE")
            if action in {"live","hidden"}:
                if not g.db.execute("UPDATE note_comments SET state=? WHERE id=? AND state='pending'",
                                    (action,key)).rowcount:
                    abort(409)
            elif action in {"hide","dismiss"}:
                record = one("SELECT * FROM reports WHERE id=? AND state='pending'",key)
                if not record:
                    abort(409)
                kind,target = record["kind"],record["target"]
                if action=="hide" and one(PUBLIC[kind],target):
                    g.db.execute(f"UPDATE {TABLE[kind]} SET state='hidden' WHERE id=?",(target,))
                g.db.execute("UPDATE reports SET state=? WHERE kind=? AND target=? AND state='pending'",
                             (action,kind,target))
            else:
                abort(400)
        return redirect("/admin/reports")
    queue = rows("SELECT * FROM reports WHERE state='pending' ORDER BY id LIMIT 30")
    items = [(r,one(PUBLIC[r["kind"]],r["target"])) for r in queue]
    pending = rows(REPLY+" AND c.state='pending' ORDER BY c.id LIMIT 30")
    return render_template("reports.html",items=items,pending=pending)
