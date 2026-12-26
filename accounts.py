"""Member profiles, favorites and email password recovery."""
from io import BytesIO
from sqlalchemy.exc import IntegrityError
from PIL import Image, ImageOps
from flask import Response, abort, flash, g, redirect, render_template, request
from community import social, clean_name, one, rows
import mail_signup


@social.get("/people/<int:uid>")
def person(uid):
    user = one("""SELECT m.id,m.name,p.bio,p.avatar IS NOT NULL AS has_avatar FROM members m
        LEFT JOIN profiles p ON p.member_id=m.id WHERE m.id=%s AND disabled=false""",uid)
    if not user:
        abort(404)
    comments = rows("SELECT id,content,created FROM visible_comments WHERE member_id=%s ORDER BY id DESC LIMIT 30",uid)
    following = g.member and one("SELECT 1 FROM follows WHERE follower=%s AND author=%s",g.member["id"],uid)
    updates = rows("""SELECT e.*,p.published FROM entries e LEFT JOIN posts p ON p.id=e.post_id
        WHERE e.member_id=%s AND e.state='live' AND (e.post_id IS NULL OR p.published=true)
        ORDER BY e.id DESC LIMIT 20""",uid)
    return render_template("person.html",person=user,comments=comments,following=following,updates=updates)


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
    nickname = clean_name(request.form["name"])
    bio = request.form["bio"].strip()
    if not nickname or len(bio)>180:
        flash("请检查昵称与个人简介。")
        return redirect("/me")
    file = request.files.get("avatar")
    image = None
    if file:
        try:
            with Image.open(file,formats=["JPEG","PNG","WEBP"]) as im:
                if im.width * im.height > 12000000:
                    raise ValueError()
                out = BytesIO()
                ImageOps.fit(ImageOps.exif_transpose(im).convert("RGB"),(192,192)).save(out,"JPEG",quality=87)
                image = out.getvalue()
        except (ValueError,OSError,Image.DecompressionBombError):
            flash("请选择不超过 1200 万像素的 JPG、PNG 或 WebP 头像。")
            return redirect("/me")
    try:
        with g.db:
            g.db.execute("UPDATE members SET name=%s WHERE id=%s",(nickname,uid))
            g.db.execute("UPDATE comments SET author=%s WHERE member_id=%s",(nickname,uid))
            g.db.execute("""INSERT INTO profiles(member_id,bio,avatar) VALUES(%s,%s,%s)
                ON CONFLICT(member_id) DO UPDATE SET bio=excluded.bio,
                avatar=coalesce(excluded.avatar,profiles.avatar)""",(uid,bio,image))
        flash("资料已更新。")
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
        if not g.db.execute("DELETE FROM favorites WHERE member_id=%s AND post_id=%s",pair).rowcount:
            g.db.execute("INSERT INTO favorites VALUES(%s,%s)",pair)
    return redirect(f"/post/{pid}")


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
