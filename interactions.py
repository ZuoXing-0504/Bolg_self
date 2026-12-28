"""Member actions and the moderation queue for reported content."""
from flask import abort, flash, g, redirect, render_template, request
from community import social, moderation, one, rows, review_reason
from network import alert, member_id, now

NOTE = """SELECT e.*,m.name,EXISTS(SELECT 1 FROM note_photos WHERE entry_id=e.id) AS has_photo
          FROM entries e JOIN public_members m ON m.id=e.member_id
          WHERE e.title='' AND e.state='live' AND m.disabled=false"""
REPLY = """SELECT c.*,c.xmin::text AS revision,m.name FROM note_comments c JOIN public_members m ON m.id=c.member_id
           JOIN entries e ON e.id=c.entry_id JOIN members a ON a.id=e.member_id
           WHERE e.state='live' AND m.disabled=false AND a.disabled=false"""
PUBLIC = {"note": NOTE+" AND e.id=%s", "reply": REPLY+" AND c.state='live' AND c.id=%s",
          "comment": "SELECT * FROM visible_comments WHERE id=%s AND reason<>'removed'"}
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
    person = one("SELECT name FROM public_members WHERE id=%s AND disabled=false",uid)
    if not person or group not in {"followers","following"}:
        abort(404)
    source,target = ("author","follower") if group=="followers" else ("follower","author")
    page = page_number()
    items = rows(f"""SELECT m.id,m.name FROM follows f JOIN public_members m ON m.id=f.{target}
        WHERE f.{source}=%s AND m.disabled=false ORDER BY m.id DESC LIMIT 21 OFFSET %s""",uid,(page-1)*20)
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
        g.db.lock()
        item = one(f"SELECT * FROM {table} WHERE id=%s AND member_id=%s",key,uid)
        if not item:
            abort(404)
        if kind=="note":
            dest = "/submit"
            if item["post_id"] or (item["title"] and item["state"]!="pending"):
                abort(409)
        if kind=="reply":
            dest = f"/notes/{item['entry_id']}"
        if action=="delete":
            if kind=="comment" and one("SELECT 1 FROM comments WHERE root_id=%s",key):
                g.db.execute("""UPDATE comments SET content='[已删除]',author='匿名',member_id=NULL,
                                reason='removed' WHERE id=%s""",(key,))
                g.db.execute("DELETE FROM inbox WHERE comment_id=%s",(key,))
                g.db.execute("DELETE FROM reactions WHERE comment_id=%s",(key,))
            else:
                g.db.execute(f"DELETE FROM {table} WHERE id=%s",(key,))
        elif item["state"]=="hidden":
            abort(409)
        elif kind=="note":
            if not item["title"] or item["state"]!="pending":
                abort(409)
            g.db.execute("UPDATE entries SET title=%s,content=%s,stamp=%s WHERE id=%s",
                         (field("title",120),field("content",50000),now(),key))
        else:
            body = field("content",1000)
            reason = review(g.member["name"]+" "+body)
            state = "pending" if reason else "live"
            if kind=="comment":
                g.db.execute("UPDATE comments SET content=%s,state=%s,reason=%s WHERE id=%s",
                             (body,state,reason,key))
            else:
                g.db.execute("UPDATE note_comments SET content=%s,state=%s WHERE id=%s",(body,state,key))
            if reason:
                flash("修改已进入审核队列。")
        if action=="edit":
            from guard import bind
            bind(key)
    return redirect(dest)


@social.route("/notes/<int:eid>",methods=["GET","POST"])
def note(eid):
    uid = g.member["id"] if g.member else 0
    if request.method=="POST":
        member_id()
        with g.db:
            g.db.lock()
            entry = one(PUBLIC["note"],eid)
            if not entry:
                abort(404)
            action = request.form.get("action")
            if action=="like":
                g.db.execute("INSERT INTO note_likes VALUES(%s,%s) ON CONFLICT DO NOTHING",(eid,uid))
            elif action=="unlike":
                g.db.execute("DELETE FROM note_likes WHERE entry_id=%s AND member_id=%s",(eid,uid))
            elif action=="reply":
                body = field("content",1000)
                pending = review(g.member["name"]+" "+body)
                cid = one("""INSERT INTO note_comments(entry_id,member_id,content,stamp,state)
                    VALUES(%s,%s,%s,%s,%s) RETURNING id""",eid,uid,body,now(),"pending" if pending else "live")[0]
                from guard import bind
                bind(cid)
                if pending:
                    flash("评论已进入审核队列。")
                elif uid!=entry["member_id"]:
                    alert(entry["member_id"]," 评论了你的动态",f"/notes/{eid}",uid)
            else:
                abort(400)
        if action=="reply" and request.accept_mimetypes.best=="application/json":
            return {"location":f"/notes/{eid}"}
        return redirect(f"/notes/{eid}")
    entry = one(PUBLIC["note"],eid)
    if not entry:
        abort(404)
    page = page_number()
    items = rows(REPLY+""" AND c.entry_id=%s AND (c.state='live' OR (c.state='pending' AND c.member_id=%s))
                 ORDER BY c.id DESC LIMIT 21 OFFSET %s""",eid,uid,(page-1)*20)
    return render_template("note.html",e=entry,items=items[:20],page=page,more=len(items)>20,
                           likes=one("SELECT count(*) FROM note_likes WHERE entry_id=%s",eid)[0],
                           liked=one("SELECT 1 FROM note_likes WHERE entry_id=%s AND member_id=%s",eid,uid))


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
            VALUES(%s,%s,%s,%s,%s,'pending') ON CONFLICT DO NOTHING""",(kind,key,uid,field("reason",300),now()))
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
            g.db.lock()
            if action in {"live","hidden"}:
                from safety_center import verify_version
                verify_version("note_comments",key)
                if not g.db.execute("UPDATE note_comments SET state=%s WHERE id=%s AND state='pending'",
                                    (action,key)).rowcount:
                    abort(409)
            elif action in {"hide","dismiss"}:
                record = one("SELECT * FROM reports WHERE id=%s AND state='pending'",key)
                if not record:
                    abort(409)
                kind,target = record["kind"],record["target"]
                if action=="hide" and one(PUBLIC[kind],target):
                    g.db.execute(f"UPDATE {TABLE[kind]} SET state='hidden' WHERE id=%s",(target,))
                g.db.execute("UPDATE reports SET state=%s WHERE kind=%s AND target=%s AND state='pending'",
                             (action,kind,target))
            else:
                abort(400)
        return redirect("/admin/reports")
    queue = rows("SELECT * FROM reports WHERE state='pending' ORDER BY id LIMIT 30")
    items = [(r,one(PUBLIC[r["kind"]],r["target"])) for r in queue]
    pending = rows(REPLY+" AND c.state='pending' ORDER BY c.id LIMIT 30")
    return render_template("reports.html",items=items,pending=pending)
