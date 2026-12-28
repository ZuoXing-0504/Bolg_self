"""Member profiles, favorites and email password recovery."""
from member_images import picture
from sqlalchemy.exc import IntegrityError
from flask import Response, abort, flash, g, redirect, render_template, request
from community import social, clean_name, one, rows
import mail_signup


@social.get("/people/<int:uid>")
def person(uid):
    user = one("""SELECT m.id,m.name,p.bio,p.avatar IS NOT NULL AS has_avatar,
        EXISTS(SELECT 1 FROM profile_covers WHERE member_id=m.id) AS has_cover,
        (SELECT count(*) FROM entries e JOIN posts t ON t.id=e.post_id
            WHERE e.member_id=m.id AND e.state='live' AND t.published) AS articles,
        (SELECT count(*) FROM visible_comments WHERE member_id=m.id) AS comments,
        (SELECT count(*) FROM follows f JOIN members u ON u.id=f.author
            WHERE f.follower=m.id AND NOT u.disabled) AS following,
        (SELECT count(*) FROM follows f JOIN members u ON u.id=f.follower
            WHERE f.author=m.id AND NOT u.disabled) AS followers FROM public_members m
        LEFT JOIN profiles p ON p.member_id=m.id WHERE m.id=%s AND disabled=false""",uid)
    if not user:
        abort(404)
    comments = rows("SELECT id,content,created FROM visible_comments WHERE member_id=%s ORDER BY id DESC LIMIT 30",uid)
    following = g.member and one("SELECT 1 FROM follows WHERE follower=%s AND author=%s",g.member["id"],uid)
    updates = rows("""SELECT e.*,p.published FROM entries e LEFT JOIN posts p ON p.id=e.post_id
        WHERE e.member_id=%s AND e.state='live' AND (e.post_id IS NULL OR p.published=true)
        ORDER BY e.id DESC LIMIT 20""",uid)
    return render_template("person.html",person=user,comments=comments,following=following,updates=updates)


@social.get("/people/<int:uid>/cover.jpg")
def profile_cover(uid):
    row = one("""SELECT photo FROM profile_covers c JOIN members m ON m.id=c.member_id
                 WHERE m.id=%s AND NOT m.disabled""",uid)
    if not row:
        abort(404)
    return Response(row[0],mimetype="image/jpeg")


@social.get("/avatars/<int:uid>")
def avatar(uid):
    row = one("SELECT avatar FROM profiles WHERE member_id=%s",uid)
    if not row or not row[0]:
        abort(404)
    return Response(row[0],mimetype="image/jpeg")


@social.post("/me/profile")
def update_profile():
    if not g.member:
        abort(403)
    uid = g.member["id"]
    nickname = clean_name(request.form.get("name",""))
    bio = request.form["bio"].strip()
    if (not nickname and not g.member["mode"] and not (g.member["name"].startswith("会员·") and request.form.get("name")==g.member["name"])) or len(bio)>180:
        flash("请检查昵称与个人简介。")
        return redirect("/me")
    try:
        image = picture(request.files.get("avatar"), (192,192), crop=True)
        cover = picture(request.files.get("background"), (1280,400), crop=True)
    except ValueError as err:
        flash(str(err))
        return redirect("/me")
    try:
        with g.db:
            g.db.lock()
            strict = one("SELECT review_all FROM discussion_settings WHERE id=1")[0]
            original = one("SELECT name FROM members WHERE id=%s",uid)[0]
            queued = False
            if nickname and not one("SELECT 1 FROM nickname_labels WHERE member_id=%s",uid):
                if one("""SELECT 1 FROM members WHERE lower(name)=lower(%s) AND id<>%s
                          UNION ALL SELECT 1 FROM pending_names WHERE lower(proposed)=lower(%s) AND member_id<>%s""",
                       nickname,uid,nickname,uid):
                    flash("昵称已被使用。")
                    return redirect("/me")
                g.db.execute("DELETE FROM pending_names WHERE member_id=%s",(uid,))
                if nickname!=original:
                    if strict:
                        g.db.execute("INSERT INTO pending_names(member_id,proposed) VALUES(%s,%s)",(uid,nickname))
                        queued = True
                    else:
                        g.db.execute("UPDATE members SET name=%s WHERE id=%s",(nickname,uid))
                        g.db.execute("UPDATE comments SET author=%s WHERE member_id=%s",(nickname,uid))
            from guard import bind
            bind(uid)
            old = one("SELECT bio FROM profiles WHERE member_id=%s",uid)
            previous = old[0] if old else ""
            g.db.execute("DELETE FROM pending_bios WHERE member_id=%s",(uid,))
            if bio and bio!=previous and (strict or g.get("needs_review")):
                g.db.execute("INSERT INTO pending_bios(member_id,bio) VALUES(%s,%s)",(uid,bio))
                bio = previous
                queued = True
            g.db.execute("""INSERT INTO profiles(member_id,bio,avatar) VALUES(%s,%s,%s)
                ON CONFLICT(member_id) DO UPDATE SET bio=excluded.bio,
                avatar=coalesce(excluded.avatar,profiles.avatar)""",(uid,bio,image))
            if cover:
                g.db.execute("""INSERT INTO profile_covers(member_id,photo) VALUES(%s,%s)
                    ON CONFLICT(member_id) DO UPDATE SET photo=excluded.photo""",(uid,cover))
            elif request.form.get("remove_cover"):
                g.db.execute("DELETE FROM profile_covers WHERE member_id=%s",(uid,))
        flash("昵称或简介已送审，通过后公开。" if queued else "资料已更新。")
    except IntegrityError:
        flash("昵称已被使用。")
    return redirect("/me")


@social.post("/favorite/<int:pid>")
def favorite(pid):
    if not g.member:
        abort(403)
    if not one("SELECT 1 FROM posts WHERE id=%s AND published=true",pid):
        abort(404)
    pair = (g.member["id"],pid)
    with g.db:
        g.db.lock()
        action = request.form.get("action","toggle")
        if action == "move":
            folder = request.form.get("folder","").strip()
            if len(folder)>24:
                abort(400)
            if not g.db.execute("UPDATE favorites SET folder=%s WHERE member_id=%s AND post_id=%s",
                                (folder,*pair)).rowcount:
                abort(404)
            flash("已更新收藏分类。")
        elif action in {"toggle","remove"}:
            removed = g.db.execute("DELETE FROM favorites WHERE member_id=%s AND post_id=%s",pair).rowcount
            if removed or action=="remove":
                flash("已取消收藏。")
            else:
                g.db.execute("INSERT INTO favorites(member_id,post_id) VALUES(%s,%s)",pair)
                flash("已收藏，可在个人中心分类。")
        else:
            abort(400)
    return redirect(f"/post/{pid}" if action=="toggle" else "/me#favorites")


@social.route("/recover", methods=["GET","POST"])
def recover():
    if g.actor:
        return redirect("/me")
    error = ""
    if request.method == "POST":
        f = request.form
        if not 10 <= len(f["password"]) <= 128 or not f["password"].strip() or f["password"] != f["repeat"]:
            error = "请填写 10 至 128 位密码，两次输入须一致。"
        else:
            error = mail_signup.register(mail_signup.normalize(f["email"]), None, f["password"],
                                         f["code"].strip(), reset=True)
            if not error:
                flash("密码已重设，请重新登录。")
                return redirect("/signin")
    return render_template("member_login.html",signup=True,reset=True,email=request.form.get("email",""),
                           enabled=bool(mail_signup.settings()),error=error)
