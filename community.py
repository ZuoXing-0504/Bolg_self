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
        g.member = one("SELECT m.id,p.name,p.mode FROM members m JOIN public_members p ON p.id=m.id WHERE m.id=%s AND m.version=%s AND NOT m.disabled",
                       session["member"], session.get("member_version"))
        if g.member:
            g.actor = f"m{g.member['id']}"
        else:
            session.clear()
            if request.method == "POST":
                abort(403)
    if g.actor:
        g.unread = one("""SELECT count(*) FROM inbox n JOIN visible_comments v
            ON v.id=n.comment_id WHERE n.recipient=%s AND n.seen=false""", g.actor)[0]
        if g.member:
            g.unread += one("SELECT count(*) FROM alerts WHERE member_id=%s AND seen=false",g.member["id"])[0]


def identity():
    return g.actor or session.setdefault("visitor", "v" + secrets.token_hex(16))


def clean_name(raw, *, login=False):
    name = unicodedata.normalize("NFKC", raw).strip()
    if not re.fullmatch(r"[\w-]{1,18}", name):
        return ""
    if re.search(r"admin|博主|站长|管理员|官方|版主|系统", name, re.I):
        return ""
    if not login and re.fullmatch(r"匿名游客|匿名用户|违规昵称-\d+", name):
        return ""
    return name


def login_destination():
    target = request.args.get("next","")
    path = target.partition("?")[0]
    if len(target)<=2048 and re.fullmatch(
            r"/(?:archive|square|guestbook|about|submit|post/[0-9]+|notes/[0-9]+|people/[0-9]+(?:/following|/followers)?)?", path):
        if target.isprintable():
            return target
    return "/me"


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
        name = clean_name(raw, login=not signup)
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
            member = (one("SELECT * FROM members WHERE email=%s", address) if address
                      else one("SELECT * FROM members WHERE lower(name)=lower(%s) AND email IS NULL", name))
            if member and (signup or check_password_hash(member["password"], password)):
                if member["disabled"]:
                    return render_template("member_login.html", signup=False, name=raw,
                                           enabled=True, error="账号已停用，请联系博主。"), 403
                session.clear()
                session.permanent = True
                session.update(member=member["id"], member_version=member["version"])
                if "post" in request.args:
                    return redirect(return_url())
                return redirect(login_destination())
            error = "账号或密码有误。"
        if not signup:
            name = raw
    return render_template("member_login.html", signup=signup, name=name, email=address,
                           enabled=bool(mail_signup.settings()) if signup else True, error=error)


@social.post("/signout")
def signout():
    if g.member:
        with g.db:
            g.db.execute("UPDATE members SET version=%s WHERE id=%s",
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
    elif not check_password_hash(one("SELECT password FROM members WHERE id=%s",
                                     g.member["id"])[0], old):
        flash("当前密码不正确。")
    else:
        with g.db:
            g.db.execute("UPDATE members SET password=%s,version=%s WHERE id=%s",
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
        WHERE recipient=%s
        UNION ALL
        SELECT a.id,'alert',a.seen,a.stamp,'',NULL,
            CASE WHEN a.link LIKE '/people/%%' AND a.message LIKE '%% 关注了你'
                    THEN coalesce(s.name,'有人')||' 关注了你'
                 WHEN a.link LIKE '/notes/%%' AND a.message LIKE '%% 评论了你的动态'
                    THEN coalesce(s.name,'有人')||' 评论了你的动态'
                 ELSE a.message END,a.link
        FROM alerts a LEFT JOIN public_members s ON s.id=a.sender_id WHERE a.member_id=%s
        ) AS messages WHERE (%s='all' OR kind=%s) ORDER BY stamp DESC,id DESC,kind LIMIT 21 OFFSET %s""",
        g.actor,g.member["id"] if g.member else 0,kind,kind,(page-1)*20)
    mine = rows("""SELECT c.*,p.title,v.id AS visible FROM comments c
        LEFT JOIN posts p ON c.post_id=p.id LEFT JOIN visible_comments v ON c.id=v.id
        WHERE (c.post_id IS NULL OR p.published=true)
        AND (c.member_id=%s OR (c.blogger=true AND %s=1)) ORDER BY c.id DESC LIMIT 21 OFFSET %s""",
                g.member["id"] if g.member else None, int(g.editor),(mine_page-1)*20)
    profile = one("""SELECT coalesce(b.bio,p.bio,'') AS bio,n.proposed,
        (b.id IS NOT NULL OR n.id IS NOT NULL) AS reviewing
        FROM members m LEFT JOIN profiles p ON p.member_id=m.id
        LEFT JOIN pending_names n ON n.member_id=m.id
        LEFT JOIN pending_bios b ON b.member_id=m.id WHERE m.id=%s""",g.member["id"]) if g.member else None
    favorites = rows("""SELECT p.id,p.title,f.folder FROM posts p JOIN favorites f ON p.id=f.post_id
        WHERE f.member_id=%s AND p.published=true ORDER BY f.folder,p.id DESC""",g.member["id"]) if g.member else []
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
                g.db.execute("UPDATE inbox SET seen=true WHERE recipient=%s AND comment_id=%s", (g.actor,int(number)))
            elif kind=="alert" and g.member:
                g.db.execute("UPDATE alerts SET seen=true WHERE member_id=%s AND id=%s",(g.member["id"],int(number)))
    return redirect(url_for("social.profile",page=request.form.get("page",1,type=int),
                            kind=request.form.get("kind","all"),_anchor="messages"))


def comment_rows(condition, args, direction, limit, offset):
    return rows(f"""SELECT c.*,t.author AS target, EXISTS(SELECT 1 FROM profiles pr WHERE pr.member_id=c.member_id AND avatar IS NOT NULL) AS has_avatar,
        (SELECT count(*) FROM reactions WHERE comment_id=c.id) AS likes,
        EXISTS(SELECT 1 FROM reactions WHERE comment_id=c.id AND actor=%s) AS liked
        FROM visible_comments c LEFT JOIN visible_comments t ON c.reply_to_id=t.id
        WHERE {condition} ORDER BY c.id {direction} LIMIT %s OFFSET %s""",
        identity(), *args, limit, offset)


def reply_batch(root, offset):
    found = comment_rows("c.root_id=%s", (root,), "ASC", 5, offset)
    return dict(root=root, replies=found[:4], start=offset, more=len(found)>4)


@social.get("/comments/<int:root>/replies")
def replies(root):
    if not one("SELECT 1 FROM visible_comments WHERE id=%s AND root_id IS NULL", root):
        abort(404)
    start = min(10000000,max(0,request.args.get("start",0,type=int)))
    allowed = g.actor or one("SELECT guests FROM discussion_settings")[0]
    return render_template("reply_batch.html", batch=reply_batch(root,start), enabled=allowed)


def discussion(pid):
    page = min(1000000, max(1, request.args.get("page", 1, type=int)))
    focus = request.args.get("focus", 0, type=int)
    if not 0 < focus < 2**63:
        focus = 0
    selected = one("SELECT coalesce(root_id,id) FROM visible_comments WHERE post_id IS NOT DISTINCT FROM %s AND id=%s",
                   pid, focus) if focus else None
    if selected:
        page = 1 + one("""SELECT count(*) FROM visible_comments
            WHERE post_id IS NOT DISTINCT FROM %s AND root_id IS NULL AND id>%s""", pid, selected[0])[0] // PAGE
    total, roots = one("""SELECT count(*),count(*) FILTER(WHERE root_id IS NULL)
        FROM visible_comments WHERE post_id IS NOT DISTINCT FROM %s""", pid)
    pages = max(1, (roots + PAGE - 1) // PAGE)
    page = min(page, pages)
    top = comment_rows("c.post_id IS NOT DISTINCT FROM %s AND c.root_id IS NULL", (pid,), "DESC", PAGE, (page-1)*PAGE)
    threads = {}
    for root in top:
        start = 0
        if selected and selected[0] == root["id"]:
            start = one("SELECT count(*) FROM visible_comments WHERE root_id=%s AND id<%s",
                        root["id"], focus)[0] // 4 * 4
        threads[root["id"]] = (root, reply_batch(root["id"], start))
    nickname = session.get("nickname","")
    if nickname and one("SELECT 1 FROM nickname_labels WHERE guest_key=lower(%s)",nickname):
        nickname = ""
    return dict(nickname=nickname,pid=pid or 0, total=total, threads=list(threads.values()), page=page,
                pages=pages, focus=selected[0] if selected else None,
                settings=one("SELECT * FROM discussion_settings WHERE id=1"))


@social.get("/guestbook")
def guestbook():
    return render_template("guestbook.html", discussion=discussion(None))


@social.get("/comments/<int:cid>")
def locate(cid):
    comment = one("SELECT post_id FROM visible_comments WHERE id=%s", cid)
    if not comment:
        abort(404)
    base = f"/post/{comment[0]}" if comment[0] else "/guestbook"
    return redirect(f"{base}?focus={cid}#c{cid}")


def review_reason(text, settings):
    if g.get("needs_review"):
        return "内容规则送审"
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
        JOIN comments r ON c.reply_to_id=r.id WHERE c.id=%s""", cid)
    if not reply:
        return
    owner, blogger, sender, by_blog = reply
    if (blogger and not by_blog) or (owner and owner != sender):
        g.db.execute("INSERT INTO inbox(comment_id,recipient) VALUES(%s,%s) ON CONFLICT DO NOTHING",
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
        g.db.lock()
        if pid and not one("SELECT 1 FROM posts WHERE id=%s AND published=true", pid):
            abort(404)
        settings = one("SELECT * FROM discussion_settings WHERE id=1")
        if g.editor:
            author = "博主"
        elif g.member:
            author = one("SELECT name FROM members WHERE id=%s",g.member["id"])[0]
        else:
            if not settings["guests"]:
                return problem("请先登录再发表。")
            author = clean_name(request.form.get("nickname", ""))
            if not author or one("SELECT 1 FROM members WHERE lower(name)=lower(%s)", author):
                return problem("请换一个游客昵称，使用汉字、字母、数字、下划线或短横线，避开注册名和保留称谓。")
            session["nickname"] = author
        root = None
        if reply:
            target = one("SELECT * FROM visible_comments WHERE id=%s AND post_id IS NOT DISTINCT FROM %s", reply, pid)
            if not target:
                return problem("这条评论已不可回复，请刷新后重试。")
            root = target["root_id"] or reply
        now = datetime.now(timezone(timedelta(hours=8)))
        if one("""SELECT 1 FROM comments WHERE post_id IS NOT DISTINCT FROM %s AND author=%s AND content=%s
                AND reply_to_id IS NOT DISTINCT FROM %s AND created>%s""", pid, author, body, reply or None,
               (now - timedelta(minutes=5)).isoformat(timespec="seconds")):
            return problem("这条内容已提交，请勿重复发送。")
        display = g.member["name"] if g.member else author
        reason = "" if g.editor else review_reason(display + "\n" + body, settings)
        cid = g.db.execute("""INSERT INTO comments
            (post_id,root_id,reply_to_id,member_id,author,blogger,content,created,state,reason)
            VALUES(%s,%s,%s,%s,%s,%s,%s,%s,%s,%s) RETURNING id""", (pid, root, reply or None,
                g.member["id"] if g.member else None, author, bool(g.editor), body,
                now.isoformat(timespec="seconds"), "pending" if reason else "live", reason)).fetchone()[0]
        from guard import bind
        bind(cid)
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
        g.db.lock()
        if not one("SELECT 1 FROM visible_comments WHERE id=%s", cid):
            abort(404)
        liked = not g.db.execute("DELETE FROM reactions WHERE comment_id=%s AND actor=%s",
                                 (cid, actor)).rowcount
        if liked:
            g.db.execute("INSERT INTO reactions VALUES(%s,%s)", (cid, actor))
        count = one("SELECT count(*) FROM reactions WHERE comment_id=%s", cid)[0]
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
            g.db.lock()
            if action == "settings":
                g.db.execute("""UPDATE discussion_settings SET guests=%s,review_all=%s,keywords=%s
                    WHERE id=1""", (bool("guests" in request.form), bool("all" in request.form),
                                    request.form["keywords"][:3000]))
                flash("评论设置已保存。")
            elif action in {"live", "hidden"}:
                cid = request.form.get("id", type=int)
                from safety_center import verify_version
                verify_version("comments",cid)
                g.db.execute("UPDATE comments SET state=%s WHERE id=%s", (action, cid))
                if action == "live":
                    notify(cid)
            else:
                abort(400)
        return redirect(url_for("moderation.review", state=state, page=page))
    counts = dict(rows("SELECT state,count(*) FROM comments GROUP BY state"))
    pages = max(1, (counts.get(state, 0) + 19) // 20)
    page = min(page, pages)
    items = rows("""SELECT c.*,c.xmin::text AS revision,p.title,t.author AS target,v.id AS visible,n.mode,n.label
        FROM comments c LEFT JOIN posts p ON p.id=c.post_id
        LEFT JOIN comments t ON c.reply_to_id=t.id LEFT JOIN visible_comments v ON v.id=c.id
        LEFT JOIN nickname_labels n ON n.guest_key=lower(c.author) AND c.member_id IS NULL AND NOT c.blogger
        WHERE c.state=%s ORDER BY c.id DESC LIMIT 20 OFFSET %s""", state, (page-1)*20)
    return render_template("review.html", items=items, counts=counts, state=state,
                           page=page, pages=pages, settings=one("SELECT * FROM discussion_settings"))
