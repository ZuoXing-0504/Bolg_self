"""Two levels of discussion shared by articles and the guestbook."""
import re
import secrets
import mail_signup
import unicodedata
from datetime import datetime, timedelta, timezone

from flask import (Blueprint, abort, flash, g, redirect, render_template, request,
                   session, url_for)
from werkzeug.security import check_password_hash, generate_password_hash

social = Blueprint("social", __name__)
moderation = Blueprint("moderation", __name__)
PAGE = 12
SCHEMA = """
CREATE TABLE IF NOT EXISTS members(
    id INTEGER PRIMARY KEY, name TEXT UNIQUE COLLATE NOCASE NOT NULL,
    password TEXT NOT NULL, version TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS profiles(
    member_id INTEGER PRIMARY KEY REFERENCES members(id) ON DELETE CASCADE,
    bio TEXT NOT NULL, avatar BLOB);
CREATE TABLE IF NOT EXISTS favorites(
    member_id INTEGER REFERENCES members(id) ON DELETE CASCADE,
    post_id INTEGER REFERENCES posts(id) ON DELETE CASCADE, PRIMARY KEY(member_id,post_id));
CREATE TABLE IF NOT EXISTS comments(
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    post_id INTEGER REFERENCES posts(id) ON DELETE CASCADE,
    root_id INTEGER REFERENCES comments(id) ON DELETE CASCADE,
    reply_to_id INTEGER REFERENCES comments(id) ON DELETE SET NULL,
    member_id INTEGER REFERENCES members(id), author TEXT NOT NULL,
    blogger INTEGER NOT NULL, content TEXT NOT NULL, created TEXT NOT NULL,
    state TEXT NOT NULL CHECK(state IN ('live','pending','hidden')),
    reason TEXT NOT NULL DEFAULT '');
CREATE INDEX IF NOT EXISTS comments_topic ON comments(post_id,root_id,state,id);
CREATE INDEX IF NOT EXISTS comments_member ON comments(member_id,id);
CREATE INDEX IF NOT EXISTS comments_status ON comments(state,id);
CREATE TABLE IF NOT EXISTS reactions(
    comment_id INTEGER REFERENCES comments(id) ON DELETE CASCADE,
    actor TEXT NOT NULL, PRIMARY KEY(comment_id,actor));
CREATE TABLE IF NOT EXISTS inbox(
    comment_id INTEGER PRIMARY KEY REFERENCES comments(id) ON DELETE CASCADE,
    recipient TEXT NOT NULL, seen INTEGER NOT NULL DEFAULT 0);
CREATE INDEX IF NOT EXISTS inbox_owner ON inbox(recipient,seen);
CREATE TABLE IF NOT EXISTS discussion_settings(
    id INTEGER PRIMARY KEY, guests INTEGER NOT NULL, review_all INTEGER NOT NULL,
    keywords TEXT NOT NULL);
INSERT OR IGNORE INTO discussion_settings VALUES(1,1,0,'代开发票
加微信
刷单
博彩
返利');
CREATE VIEW IF NOT EXISTS visible_comments AS
    SELECT c.* FROM comments c
    LEFT JOIN posts p ON c.post_id=p.id
    LEFT JOIN comments r ON c.root_id=r.id
    WHERE c.state='live' AND (c.post_id IS NULL OR p.published=1)
    AND (c.root_id IS NULL OR r.state='live');
"""


def one(sql, *args):
    return g.db.execute(sql, args).fetchone()


def rows(sql, *args):
    return g.db.execute(sql, args).fetchall()


def load_identity():
    g.member = None
    g.unread = 0
    g.actor = None
    if g.editor:
        g.actor = "admin"
    elif session.get("member"):
        g.member = one("SELECT id,name FROM members WHERE id=? AND version=? AND disabled=0",
                       session["member"], session.get("member_version"))
        if g.member:
            g.actor = f"m{g.member['id']}"
        else:
            session.clear()
            if request.method == "POST":
                abort(403)
    if g.actor:
        g.unread = one("""SELECT count(*) FROM inbox n JOIN visible_comments v
            ON v.id=n.comment_id WHERE n.recipient=? AND n.seen=0""", g.actor)[0]
        if g.member:
            g.unread += one("SELECT count(*) FROM alerts WHERE member_id=? AND seen=0",g.member["id"])[0]


def identity():
    return g.actor or session.setdefault("visitor", "v" + secrets.token_hex(16))


def clean_name(raw):
    name = unicodedata.normalize("NFKC", raw).strip()
    if not re.fullmatch(r"[\w-]{1,18}", name):
        return ""
    if re.search(r"admin|博主|站长|管理员|官方|版主|系统", name, re.I):
        return ""
    return name


def return_url():
    pid = request.values.get("post", type=int)
    return f"/post/{pid}#comments" if pid and pid > 0 else "/guestbook#comments"


social.add_url_rule("/register/code", "send_code", mail_signup.send_code, methods=["POST"])


@social.route("/register", methods=["GET", "POST"])
@social.route("/signin", methods=["GET", "POST"])
def signin():
    if g.actor:
        return redirect("/me")
    signup = request.path == "/register"
    error = ""
    name = ""
    address = ""
    if request.method == "POST":
        raw = request.form.get("name", "").strip()
        name = clean_name(raw)
        address = mail_signup.normalize(request.form.get("email", "") if signup else raw)
        password = request.form.get("password", "")
        if signup and not name:
            error = "请使用 1 至 18 个汉字、字母、数字、下划线或短横线，避开保留称谓。"
        elif not 10 <= len(password) <= 128 or not password.strip():
            error = "密码长度应为 10 至 128 位。"
        elif signup and request.form.get("repeat") != password:
            error = "两次输入的密码不一致。"
        elif signup:
            error = mail_signup.register(address, name, password, request.form.get("code","").strip())
        if not error:
            member = (one("SELECT * FROM members WHERE email=?", address) if address
                      else one("SELECT * FROM members WHERE lower(name)=lower(?) AND email IS NULL", name))
            if member and (signup or check_password_hash(member["password"], password)):
                if member["disabled"]:
                    return render_template("member_login.html", signup=False, name=raw,
                                           enabled=True, error="账号已停用，请联系博主。"), 403
                session.clear()
                session.permanent = True
                session.update(member=member["id"], member_version=member["version"])
                if "post" in request.args:
                    return redirect(return_url())
                return redirect("/me")
            error = "账号或密码有误。"
        if not signup:
            name = raw
    return render_template("member_login.html", signup=signup, name=name, email=address,
                           enabled=bool(mail_signup.settings()) if signup else True, error=error)


@social.post("/signout")
def signout():
    if g.member:
        with g.db:
            g.db.execute("UPDATE members SET version=? WHERE id=?",
                         (secrets.token_hex(16), g.member["id"]))
        session.clear()
    return redirect("/")


@social.post("/me/password")
def password():
    if not g.member:
        abort(403)
    new = request.form["password"]
    old = request.form["current"]
    if not 10 <= len(new) <= 128 or new == old or not new.strip() or new != request.form["repeat"]:
        flash("请确认新密码一致、至少 10 位，且与旧密码不同。")
    elif not check_password_hash(one("SELECT password FROM members WHERE id=?",
                                     g.member["id"])[0], old):
        flash("当前密码不正确。")
    else:
        with g.db:
            g.db.execute("UPDATE members SET password=?,version=? WHERE id=?",
                         (generate_password_hash(new), secrets.token_hex(16), g.member["id"]))
        session.clear()
        flash("密码已修改，请重新登录。")
        return redirect("/signin")
    return redirect("/me")


@social.get("/me")
def profile():
    if not g.actor:
        return redirect("/signin")
    page = min(100000,max(1,request.args.get("page",1,type=int)))
    mine_page = min(100000,max(1,request.args.get("mine",1,type=int)))
    kind = request.args.get("kind","all")
    if kind not in {"all","reply","alert"}:
        abort(400)
    messages = rows("""SELECT * FROM (
        SELECT v.id,'reply' AS kind,n.seen,v.created AS stamp,v.author AS sender,
               p.title,v.content AS message,'' AS link FROM inbox n
        JOIN visible_comments v ON v.id=n.comment_id LEFT JOIN posts p ON v.post_id=p.id
        WHERE recipient=?
        UNION ALL
        SELECT id,'alert',seen,stamp,'',NULL,message,link FROM alerts WHERE member_id=?
        ) AS messages WHERE (?='all' OR kind=?) ORDER BY stamp DESC,id DESC,kind LIMIT 21 OFFSET ?""",
        g.actor,g.member["id"] if g.member else 0,kind,kind,(page-1)*20)
    mine = rows("""SELECT c.*,p.title,v.id AS visible FROM comments c
        LEFT JOIN posts p ON c.post_id=p.id LEFT JOIN visible_comments v ON c.id=v.id
        WHERE (c.post_id IS NULL OR p.published=1)
        AND (c.member_id=? OR (c.blogger=1 AND ?=1)) ORDER BY c.id DESC LIMIT 21 OFFSET ?""",
                g.member["id"] if g.member else None, int(g.editor),(mine_page-1)*20)
    profile = one("SELECT bio FROM profiles WHERE member_id=?",g.member["id"]) if g.member else None
    favorites = rows("""SELECT p.id,p.title FROM posts p JOIN favorites f ON p.id=f.post_id
        WHERE f.member_id=? AND p.published=1 ORDER BY p.id DESC""",g.member["id"]) if g.member else []
    return render_template("profile.html", mine=mine[:20],more_mine=len(mine)>20,mine_page=mine_page,
                           messages=messages[:20], more=len(messages)>20,page=page,kind=kind,
                           profile=profile,favorites=favorites)


@social.post("/me/read")
def mark_read():
    if not g.actor:
        abort(403)
    with g.db:
        for key in request.form.getlist("message")[:20]:
            kind,_,number = key.partition("-")
            if not number.isdecimal() or len(number)>15:
                abort(400)
            if kind=="reply":
                g.db.execute("UPDATE inbox SET seen=1 WHERE recipient=? AND comment_id=?", (g.actor,int(number)))
            elif kind=="alert" and g.member:
                g.db.execute("UPDATE alerts SET seen=1 WHERE member_id=? AND id=?",(g.member["id"],int(number)))
    return redirect(url_for("social.profile",page=request.form.get("page",1,type=int),
                            kind=request.form.get("kind","all"),_anchor="messages"))


def comment_rows(condition, args, direction, limit, offset):
    return rows(f"""SELECT c.*,t.author AS target, EXISTS(SELECT 1 FROM profiles pr WHERE pr.member_id=c.member_id AND avatar IS NOT NULL) AS has_avatar,
        (SELECT count(*) FROM reactions WHERE comment_id=c.id) AS likes,
        EXISTS(SELECT 1 FROM reactions WHERE comment_id=c.id AND actor=?) AS liked
        FROM visible_comments c LEFT JOIN visible_comments t ON c.reply_to_id=t.id
        WHERE {condition} ORDER BY c.id {direction} LIMIT ? OFFSET ?""",
        identity(), *args, limit, offset)


def reply_batch(root, offset):
    found = comment_rows("c.root_id=?", (root,), "ASC", 5, offset)
    return dict(root=root, replies=found[:4], start=offset, more=len(found)>4)


@social.get("/comments/<int:root>/replies")
def replies(root):
    if not one("SELECT 1 FROM visible_comments WHERE id=? AND root_id IS NULL", root):
        abort(404)
    start = min(10000000,max(0,request.args.get("start",0,type=int)))
    allowed = g.actor or one("SELECT guests FROM discussion_settings")[0]
    return render_template("reply_batch.html", batch=reply_batch(root,start), enabled=allowed)


def discussion(pid):
    page = min(1000000, max(1, request.args.get("page", 1, type=int)))
    focus = request.args.get("focus", 0, type=int)
    if not 0 < focus < 2**63:
        focus = 0
    selected = one("SELECT coalesce(root_id,id) FROM visible_comments WHERE post_id IS NOT DISTINCT FROM ? AND id=?",
                   pid, focus) if focus else None
    if selected:
        page = 1 + one("""SELECT count(*) FROM visible_comments
            WHERE post_id IS NOT DISTINCT FROM ? AND root_id IS NULL AND id>?""", pid, selected[0])[0] // PAGE
    total, roots = one("""SELECT count(*),count(*) FILTER(WHERE root_id IS NULL)
        FROM visible_comments WHERE post_id IS NOT DISTINCT FROM ?""", pid)
    pages = max(1, (roots + PAGE - 1) // PAGE)
    page = min(page, pages)
    top = comment_rows("c.post_id IS NOT DISTINCT FROM ? AND c.root_id IS NULL", (pid,), "DESC", PAGE, (page-1)*PAGE)
    threads = {}
    for root in top:
        start = 0
        if selected and selected[0] == root["id"]:
            start = one("SELECT count(*) FROM visible_comments WHERE root_id=? AND id<?",
                        root["id"], focus)[0] // 4 * 4
        threads[root["id"]] = (root, reply_batch(root["id"], start))
    return dict(pid=pid or 0, total=total, threads=list(threads.values()), page=page,
                pages=pages, focus=selected[0] if selected else None,
                settings=one("SELECT * FROM discussion_settings WHERE id=1"))


@social.get("/guestbook")
def guestbook():
    return render_template("guestbook.html", discussion=discussion(None))


@social.get("/comments/<int:cid>")
def locate(cid):
    comment = one("SELECT post_id FROM visible_comments WHERE id=?", cid)
    if not comment:
        abort(404)
    base = f"/post/{comment[0]}" if comment[0] else "/guestbook"
    return redirect(f"{base}?focus={cid}#c{cid}")


def review_reason(text, settings):
    text = unicodedata.normalize("NFKC", text).casefold()
    if settings["review_all"]:
        return "全量审核"
    if re.search(r"https?[:/]|www\.|[\w-]+\.(com|cn|net|org|io|xyz|top|me|cc)(?![a-z])|"
                 r"(?<!\d)1[3-9]\d{9}(?!\d)|[\w.+-]+@[\w.-]+\.\w+|<[/!a-z]|(.)\1{9}", text):
        return "含链接、联系方式、标签或重复字符"
    if any(w.strip().casefold() in text for w in settings["keywords"].splitlines() if w.strip()):
        return "命中关键词"
    return ""


def notify(cid):
    reply = one("""SELECT r.member_id,r.blogger,c.member_id,c.blogger FROM comments c
        JOIN comments r ON c.reply_to_id=r.id WHERE c.id=?""", cid)
    if not reply:
        return
    owner, blogger, sender, by_blog = reply
    if (blogger and not by_blog) or (owner and owner != sender):
        g.db.execute("INSERT INTO inbox(comment_id,recipient) VALUES(?,?) ON CONFLICT DO NOTHING",
                     (cid, "admin" if blogger else f"m{owner}"))


@social.post("/comments")
def publish():
    pid = request.form.get("post", type=int)
    reply = request.form.get("reply", 0, type=int)
    if pid is None or not 0 <= pid < 2**63 or not 0 <= reply < 2**63:
        abort(400)
    pid = pid or None
    body = request.form.get("content", "").strip()
    def problem(message):
        if request.accept_mimetypes.best == "application/json":
            return {"error": message}, 400
        flash(message)
        return redirect(return_url())
    if not 1 <= len(body) <= 1000:
        return problem("请输入 1 到 1000 字的内容。")
    with g.db:
        g.db.execute("BEGIN IMMEDIATE")
        if pid and not one("SELECT 1 FROM posts WHERE id=? AND published=1", pid):
            abort(404)
        settings = one("SELECT * FROM discussion_settings WHERE id=1")
        if g.editor:
            author = "博主"
        elif g.member:
            author = g.member["name"]
        else:
            if not settings["guests"]:
                return problem("请先登录再发表。")
            author = clean_name(request.form.get("nickname", ""))
            if not author or one("SELECT 1 FROM members WHERE lower(name)=lower(?)", author):
                return problem("请换一个游客昵称，使用汉字、字母、数字、下划线或短横线，避开注册名和保留称谓。")
            session["nickname"] = author
        root = None
        if reply:
            target = one("SELECT * FROM visible_comments WHERE id=? AND post_id IS NOT DISTINCT FROM ?", reply, pid)
            if not target:
                return problem("这条评论已不可回复，请刷新后重试。")
            root = target["root_id"] or reply
        now = datetime.now(timezone(timedelta(hours=8)))
        if one("""SELECT 1 FROM comments WHERE post_id IS NOT DISTINCT FROM ? AND author=? AND content=?
                AND reply_to_id IS NOT DISTINCT FROM ? AND created>?""", pid, author, body, reply or None,
               (now - timedelta(minutes=5)).isoformat(timespec="seconds")):
            return problem("这条内容已提交，请勿重复发送。")
        reason = "" if g.editor else review_reason(author + "\n" + body, settings)
        cid = g.db.execute("""INSERT INTO comments
            (post_id,root_id,reply_to_id,member_id,author,blogger,content,created,state,reason)
            VALUES(?,?,?,?,?,?,?,?,?,?) RETURNING id""", (pid, root, reply or None,
                g.member["id"] if g.member else None, author, int(g.editor), body,
                now.isoformat(timespec="seconds"), "pending" if reason else "live", reason)).fetchone()[0]
        if not reason:
            notify(cid)
    if reason:
        flash("已提交审核，通过后会显示在这里。")
    link = return_url() if reason else url_for("social.locate", cid=cid)
    if request.accept_mimetypes.best == "application/json":
        return {"location": link}
    return redirect(link)


@social.post("/comments/<int:cid>/like")
def like(cid):
    actor = identity()
    with g.db:
        g.db.execute("BEGIN IMMEDIATE")
        if not one("SELECT 1 FROM visible_comments WHERE id=?", cid):
            abort(404)
        liked = not g.db.execute("DELETE FROM reactions WHERE comment_id=? AND actor=?",
                                 (cid, actor)).rowcount
        if liked:
            g.db.execute("INSERT INTO reactions VALUES(?,?)", (cid, actor))
        count = one("SELECT count(*) FROM reactions WHERE comment_id=?", cid)[0]
    return {"liked": liked, "count": count}


@moderation.route("/admin/comments", methods=["GET", "POST"])
def review():
    if not g.editor:
        abort(403)
    state = request.args.get("state", "pending")
    if state not in ("pending", "live", "hidden"):
        abort(400)
    page = min(1000000, max(1, request.args.get("page", 1, type=int)))
    if request.method == "POST":
        action = request.form["action"]
        with g.db:
            if action == "settings":
                g.db.execute("""UPDATE discussion_settings SET guests=?,review_all=?,keywords=?
                    WHERE id=1""", (int("guests" in request.form), int("all" in request.form),
                                    request.form["keywords"][:3000]))
                flash("评论设置已保存。")
            elif action in {"live", "hidden"}:
                cid = request.form.get("id", type=int)
                g.db.execute("UPDATE comments SET state=? WHERE id=?", (action, cid))
                if action == "live":
                    notify(cid)
            else:
                abort(400)
        return redirect(url_for("moderation.review", state=state, page=page))
    counts = dict(rows("SELECT state,count(*) FROM comments GROUP BY state"))
    pages = max(1, (counts.get(state, 0) + 19) // 20)
    page = min(page, pages)
    items = rows("""SELECT c.*,p.title,t.author AS target,v.id AS visible
        FROM comments c LEFT JOIN posts p ON p.id=c.post_id
        LEFT JOIN comments t ON c.reply_to_id=t.id LEFT JOIN visible_comments v ON v.id=c.id
        WHERE c.state=? ORDER BY c.id DESC LIMIT 20 OFFSET ?""", state, (page-1)*20)
    return render_template("review.html", items=items, counts=counts, state=state,
                           page=page, pages=pages, settings=one("SELECT * FROM discussion_settings"))
