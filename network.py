"""Moderated member articles, short updates, follows and activity messages."""
from datetime import datetime, timedelta, timezone
from flask import abort, flash, g, redirect, render_template, request
from community import social, moderation, one, rows, review_reason

SCHEMA = """
CREATE TABLE IF NOT EXISTS follows(
    follower INTEGER REFERENCES members(id) ON DELETE CASCADE,
    author INTEGER REFERENCES members(id) ON DELETE CASCADE,
    PRIMARY KEY(follower,author), CHECK(follower<>author));
CREATE TABLE IF NOT EXISTS entries(
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    member_id INTEGER NOT NULL REFERENCES members(id),
    title TEXT NOT NULL, content TEXT NOT NULL, stamp TEXT NOT NULL,
    state TEXT NOT NULL, post_id INTEGER UNIQUE REFERENCES posts(id));
CREATE INDEX IF NOT EXISTS entries_state ON entries(state,id);
CREATE TABLE IF NOT EXISTS alerts(
    id INTEGER PRIMARY KEY AUTOINCREMENT, member_id INTEGER NOT NULL REFERENCES members(id),
    stamp TEXT NOT NULL, message TEXT NOT NULL, link TEXT NOT NULL, seen INTEGER NOT NULL DEFAULT 0);
CREATE INDEX IF NOT EXISTS alerts_recipient ON alerts(member_id,seen,id);
"""


def now():
    return datetime.now(timezone(timedelta(hours=8))).isoformat(timespec="seconds")


def member_id():
    if not g.member:
        abort(403)
    return g.member["id"]


def alert(member, text, path):
    g.db.execute("INSERT INTO alerts(member_id,stamp,message,link) VALUES(?,?,?,?)",
                 (member,now(),text,path))


@social.post("/people/<int:uid>/follow")
def follow(uid):
    actor = member_id()
    if uid == actor or not one("SELECT 1 FROM members WHERE id=? AND disabled=0",uid):
        abort(400)
    with g.db:
        if request.form.get("action")=="unfollow":
            g.db.execute("DELETE FROM follows WHERE follower=? AND author=?",(actor,uid))
        else:
            added = g.db.execute("INSERT INTO follows VALUES(?,?) ON CONFLICT DO NOTHING",(actor,uid))
            if added.rowcount:
                alert(uid,g.member["name"]+" 关注了你",f"/people/{actor}")
    return redirect(f"/people/{uid}")


@social.get("/square")
def square():
    uid = g.member["id"] if g.member else 0
    only = bool(uid and request.args.get("feed")=="following")
    page = min(100000,max(1,request.args.get("page",1,type=int)))
    entries = rows("""SELECT e.*,m.name,
        (SELECT count(*) FROM note_likes WHERE entry_id=e.id) AS likes,
        (SELECT count(*) FROM note_comments c JOIN members u ON u.id=c.member_id
         WHERE c.entry_id=e.id AND c.state='live' AND u.disabled=0) AS replies
        FROM entries e JOIN members m ON e.member_id=m.id
        LEFT JOIN posts p ON e.post_id=p.id WHERE m.disabled=0 AND e.state='live'
        AND (e.post_id IS NULL OR p.published=1) AND
        (?=0 OR EXISTS(SELECT 1 FROM follows f WHERE f.author=e.member_id AND f.follower=?))
        ORDER BY e.id DESC LIMIT 21 OFFSET ?""",int(only),uid,(page-1)*20)
    return render_template("square.html",entries=entries[:20],more=len(entries)>20,page=page,only=only)


@social.route("/submit",methods=["GET","POST"])
def submit():
    if not g.member:
        return redirect("/signin" if not g.editor else "/write")
    uid = member_id()
    if request.method=="POST":
        short = request.form.get("kind")=="note"
        title = "" if short else request.form.get("title","").strip()
        body = request.form.get("content","").strip()
        if (not short and not 1<=len(title)<=120) or not 1<=len(body)<=(500 if short else 50000):
            abort(400)
        with g.db:
            g.db.execute("BEGIN IMMEDIATE")
            last = one("SELECT content FROM entries WHERE member_id=? ORDER BY id DESC LIMIT 1",uid)
            if last and last[0]==body:
                flash("已经收到，请勿重复提交。")
                return redirect("/submit")
            settings = one("SELECT * FROM discussion_settings WHERE id=1")
            live = short and not review_reason(body,settings)
            g.db.execute("""INSERT INTO entries(member_id,title,content,stamp,state)
                VALUES(?,?,?,?,?)""",(uid,title,body,now(),"live" if live else "pending"))
        flash("动态已发布。" if live else "已进入审核队列。")
        return redirect("/square" if live else "/submit")
    page = min(100000,max(1,request.args.get("page",1,type=int)))
    mine = rows("SELECT * FROM entries WHERE member_id=? ORDER BY id DESC LIMIT 21 OFFSET ?",uid,(page-1)*20)
    return render_template("submit.html",mine=mine[:20],page=page,more=len(mine)>20)


@moderation.route("/admin/entries",methods=["POST","GET"])
def entries_admin():
    if not g.editor:
        abort(403)
    if request.method=="POST":
        eid = request.form.get("id",type=int)
        action = request.form.get("action")
        with g.db:
            g.db.execute("BEGIN IMMEDIATE")
            entry = one("SELECT * FROM entries WHERE id=?",eid)
            if not entry or entry["post_id"] or action not in {"accept","reject"}:
                abort(400)
            public = action=="accept"
            if public and entry["state"]!="pending":
                abort(409)
            pid = None
            if public and entry["title"]:
                stamp = now()
                pid = g.db.execute("""INSERT INTO posts
                    (title,body,summary,category,created,updated_at,published_at,published,cover)
                    VALUES(?,?,?,'投稿',?,?,?,1,'forest') RETURNING id""",
                    (entry["title"],entry["content"],entry["content"][:80],stamp,stamp,stamp)).fetchone()[0]
            state = "live" if public else "hidden"
            g.db.execute("UPDATE entries SET state=?,post_id=? WHERE id=?",(state,pid,eid))
            label = entry["title"] or "动态"
            alert(entry["member_id"],label+(" 已发布" if public else " 未公开"),
                  f"/post/{pid}" if pid else "/submit")
        return redirect("/admin/entries")
    page = min(100000,max(1,request.args.get("page",1,type=int)))
    items = rows("""SELECT e.*,m.name FROM entries e JOIN members m ON m.id=e.member_id
        WHERE e.post_id IS NULL AND e.state<>'hidden'
        ORDER BY CASE WHEN e.state='pending' THEN 0 ELSE 1 END,e.id DESC LIMIT 21 OFFSET ?""",(page-1)*20)
    return render_template("entries.html",items=items[:20],page=page,more=len(items)>20)
