"""Moderated member articles, short updates, follows and activity messages."""
from datetime import datetime, timedelta, timezone
from member_images import picture
from flask import Response, abort, flash, g, redirect, render_template, request
from community import social, moderation, one, rows, review_reason




def now():
    return datetime.now(timezone(timedelta(hours=8))).isoformat(timespec="seconds")


def member_id():
    if not g.member:
        abort(403)
    return g.member["id"]


def alert(member, text, path, sender=None):
    g.db.execute("INSERT INTO alerts(member_id,stamp,message,link,sender_id) VALUES(%s,%s,%s,%s,%s)",
                 (member,now(),text,path,sender))


@social.post("/people/<int:uid>/follow")
def follow(uid):
    actor = member_id()
    if uid == actor or not one("SELECT 1 FROM members WHERE id=%s AND disabled=false",uid):
        abort(400)
    with g.db:
        if request.form.get("action")=="unfollow":
            g.db.execute("DELETE FROM follows WHERE follower=%s AND author=%s",(actor,uid))
        else:
            added = g.db.execute("INSERT INTO follows VALUES(%s,%s) ON CONFLICT DO NOTHING",(actor,uid))
            if added.rowcount:
                alert(uid," 关注了你",f"/people/{actor}",actor)
    return redirect(f"/people/{uid}")


@social.get("/square")
def square():
    uid = g.member["id"] if g.member else 0
    only = bool(uid and request.args.get("feed")=="following")
    page = min(100000,max(1,request.args.get("page",1,type=int)))
    entries = rows("""SELECT e.*,m.name,EXISTS(SELECT 1 FROM note_photos WHERE entry_id=e.id) AS has_photo,
        (SELECT count(*) FROM note_likes WHERE entry_id=e.id) AS likes,
        (SELECT count(*) FROM note_comments c JOIN members u ON u.id=c.member_id
         WHERE c.entry_id=e.id AND c.state='live' AND u.disabled=false) AS replies
        FROM entries e JOIN public_members m ON e.member_id=m.id
        LEFT JOIN posts p ON e.post_id=p.id WHERE m.disabled=false AND e.state='live'
        AND (e.post_id IS NULL OR p.published=true) AND
        (%s=0 OR EXISTS(SELECT 1 FROM follows f WHERE f.author=e.member_id AND f.follower=%s))
        ORDER BY e.id DESC LIMIT 21 OFFSET %s""",int(only),uid,(page-1)*20)
    return render_template("square.html",entries=entries[:20],more=len(entries)>20,page=page,only=only)


@social.route("/submit",methods=["GET","POST"])
def submit():
    if not g.member:
        return redirect("/signin?next=/submit" if not g.editor else "/write")
    uid = member_id()
    if request.method=="POST":
        short = request.form.get("kind")=="note"
        title = "" if short else request.form.get("title","").strip()
        body = request.form.get("content","").strip()
        if (not short and not 1<=len(title)<=120) or not 1<=len(body)<=(500 if short else 50000):
            abort(400)
        try:
            photo = picture(request.files.get("photo"), (1600,1600)) if short else None
        except ValueError as err:
            flash(str(err))
            return redirect("/square")
        with g.db:
            g.db.lock()
            if photo and one("""SELECT count(*) FROM note_photos n JOIN entries e ON e.id=n.entry_id
                WHERE e.member_id=%s AND e.state='pending'""",uid)[0] >= 10:
                flash("已有 10 条图片动态待审核，请稍后再发。")
                return redirect("/square")
            last = one("SELECT content FROM entries WHERE member_id=%s ORDER BY id DESC LIMIT 1",uid)
            if last and last[0]==body:
                flash("已经收到，请勿重复提交。")
                return redirect("/submit")
            settings = one("SELECT * FROM discussion_settings WHERE id=1")
            live = short and not photo and not review_reason(body,settings)
            eid = one("""INSERT INTO entries(member_id,title,content,stamp,state)
                VALUES(%s,%s,%s,%s,%s) RETURNING id""",uid,title,body,now(),"live" if live else "pending")[0]
            from guard import bind
            bind(eid)
            if photo:
                g.db.execute("INSERT INTO note_photos(entry_id,photo) VALUES(%s,%s)",(eid,photo))
        flash("动态已发布。" if live else "已进入审核队列。")
        return redirect("/square" if live else "/submit")
    page = min(100000,max(1,request.args.get("page",1,type=int)))
    mine = rows("""SELECT e.*,EXISTS(SELECT 1 FROM note_photos WHERE entry_id=e.id) AS has_photo
        FROM entries e WHERE member_id=%s ORDER BY id DESC LIMIT 21 OFFSET %s""",uid,(page-1)*20)
    return render_template("submit.html",mine=mine[:20],page=page,more=len(mine)>20)


@moderation.route("/admin/entries",methods=["POST","GET"])
def entries_admin():
    if not g.editor:
        abort(403)
    if request.method=="POST":
        eid = request.form.get("id",type=int)
        action = request.form.get("action")
        with g.db:
            g.db.lock()
            from safety_center import verify_version
            verify_version("entries",eid)
            entry = one("SELECT * FROM entries WHERE id=%s",eid)
            if not entry or entry["post_id"] or action not in {"accept","reject"}:
                abort(400)
            public = action=="accept"
            if public and entry["state"]!="pending":
                abort(409)
            decide_entry(entry,public)
        return redirect("/admin/entries")
    page = min(100000,max(1,request.args.get("page",1,type=int)))
    items = rows("""SELECT e.*,e.xmin::text AS revision,m.name,EXISTS(SELECT 1 FROM note_photos WHERE entry_id=e.id) AS has_photo FROM entries e JOIN members m ON m.id=e.member_id
        WHERE e.post_id IS NULL AND e.state<>'hidden'
        ORDER BY CASE WHEN e.state='pending' THEN 0 ELSE 1 END,e.id DESC LIMIT 21 OFFSET %s""",(page-1)*20)
    return render_template("entries.html",items=items[:20],page=page,more=len(items)>20)


@social.get("/notes/<int:eid>/photo.jpg")
def note_photo(eid):
    uid = g.member["id"] if g.member else 0
    row = one("""SELECT n.photo FROM note_photos n JOIN entries e ON n.entry_id=e.id
        JOIN members m ON m.id=e.member_id WHERE e.id=%s AND e.title=''
        AND (%s OR (NOT m.disabled AND (e.state='live' OR e.member_id=%s)))""",eid,g.editor,uid)
    if not row:
        abort(404)
    return Response(row[0],mimetype="image/jpeg")


def decide_entry(entry,public):
    eid = entry["id"]
    pid = None
    if public and entry["title"]:
        stamp = now()
        pid = g.db.execute("""INSERT INTO posts
            (title,body,summary,category,created,updated_at,published_at,published,cover)
            VALUES(%s,%s,%s,'投稿',%s,%s,%s,true,'forest') RETURNING id""",
            (entry["title"],entry["content"],entry["content"][:80],stamp,stamp,stamp)).fetchone()[0]
    state = "live" if public else "hidden"
    g.db.execute("UPDATE entries SET state=%s,post_id=%s WHERE id=%s",(state,pid,eid))
    label = entry["title"] or "动态"
    alert(entry["member_id"],label+(" 已发布" if public else " 未公开"),
          f"/post/{pid}" if pid else "/submit")
