"""Private QQ SMTP settings and short-lived signup challenges."""
import hmac
import json
import os
import re
import secrets
import smtplib
import sqlite3
import ssl
import tempfile
import time
from email.message import EmailMessage
from email.utils import formatdate, make_msgid

from flask import (abort, current_app, flash, g, redirect, render_template,
                   request, session)
from werkzeug.security import generate_password_hash


def initialize(db):
    if "email" not in {row[1] for row in db.execute("PRAGMA table_info(members)")}:
        db.execute("ALTER TABLE members ADD COLUMN email TEXT COLLATE NOCASE")
    db.executescript("""
        CREATE UNIQUE INDEX IF NOT EXISTS member_email ON members(email COLLATE NOCASE);
        CREATE TABLE IF NOT EXISTS signup_codes(
            owner TEXT PRIMARY KEY, recipient TEXT NOT NULL,
            digest TEXT NOT NULL, sent INTEGER NOT NULL, attempts INTEGER NOT NULL DEFAULT 0);
        CREATE TABLE IF NOT EXISTS mail_events(recipient TEXT NOT NULL, sent INTEGER NOT NULL);
    """)


def normalize(value):
    address = value.strip().lower()
    if len(address) > 254 or address.count("@") != 1:
        return ""
    user, domain = address.split("@")
    if not re.fullmatch(r"[a-z0-9_+.-]{1,64}", user) or ".." in user or user.startswith(".") or user.endswith("."):
        return ""
    if not re.fullmatch(r"(?:[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?\.)+[a-z]{2,63}", domain):
        return ""
    return address


def settings():
    path = current_app.config["SMTP_FILE"]
    if not path.is_file():
        return None
    return json.loads(path.read_text(encoding="utf-8"))


def deliver(config, recipient, code=None, reset=False):
    message = EmailMessage()
    message["From"] = config["sender"]
    message["To"] = recipient
    message["Date"] = formatdate(localtime=True)
    message["Message-ID"] = make_msgid(domain="qq.com")
    site = g.db.execute("SELECT name FROM site WHERE id=1").fetchone()[0]
    site = " ".join(site.split())[:30] or "博客"
    if code:
        purpose = "重设密码" if reset else "注册"
        message["Subject"] = f"【{site}】{purpose}验证码"
        message.set_content(f"你正在进行「{site}」的{purpose}操作。\n\n验证码为 {code}，10 分钟内有效。"
                            "\n请勿将验证码转发给他人。如果不是你本人操作，请忽略此邮件。")
    else:
        message["Subject"] = f"【{site}】发信测试"
        message.set_content("这是一封由博客管理后台发起的测试邮件。收到邮件说明发信通道已连通。")
    smtp = smtplib.SMTP_SSL("smtp.qq.com", 465, timeout=8, context=ssl.create_default_context())
    try:
        smtp.login(config["sender"], config["secret"])
        smtp.send_message(message)
    finally:
        # QQ may close the connection without a normal QUIT response after accepting mail.
        try:
            smtp.quit()
        except OSError:
            smtp.close()


def configure():
    if not g.editor:
        abort(403)
    config = settings()
    path = current_app.config["SMTP_FILE"]
    error = ""
    if request.method == "POST":
        if request.form.get("action") == "disable":
            path.unlink(missing_ok=True)
            with g.db:
                g.db.execute("DELETE FROM signup_codes")
            flash("已移除发件配置，暂停新注册。需要撤销授权时，请前往 QQ 邮箱。")
            return redirect("/admin/mail")
        sender = normalize(request.form.get("sender", ""))
        secret = request.form.get("secret", "").strip().replace(" ", "")
        if not sender.endswith(("@qq.com", "@foxmail.com")):
            error = "请填写完整的 QQ 邮箱或 Foxmail 地址。"
        elif not re.fullmatch(r"[A-Za-z0-9]{8,64}", secret):
            error = "请输入 QQ 邮箱生成的 SMTP 授权码。"
        else:
            new = dict(sender=sender, secret=secret)
            try:
                deliver(new, sender)
            except smtplib.SMTPAuthenticationError:
                error = "QQ 邮箱验证失败，请检查发件地址、SMTP 开关和授权码。"
            except OSError:
                error = "测试邮件未能发送，请稍后重试。原有配置未更改。"
            else:
                with tempfile.NamedTemporaryFile(mode="w", dir=path.parent, delete=False) as file:
                    json.dump(new, file)
                os.replace(file.name, path)
                flash("QQ 邮箱已接受测试邮件，邮箱注册已开启。请检查收件箱和垃圾邮件。")
                return redirect("/admin/mail")
    return render_template("mail.html", sender=config["sender"] if config else "", error=error)


def sign(text):
    return hmac.digest(current_app.secret_key, text.encode(), "sha256").hex()


def send_code():
    if g.actor:
        abort(403)
    config = settings()
    if not config:
        return {"error": "邮箱注册暂未开放。"}, 503
    address = normalize(request.form.get("email", ""))
    if not address:
        return {"error": "请填写有效的邮箱地址。"}, 400
    reset = request.form.get("purpose") == "recover"
    owner = session.setdefault("recovery" if reset else "signup", secrets.token_hex(24))
    recipient = sign(address)
    code = f"{secrets.randbelow(1000000):06d}"
    digest = sign(f"{owner}:{recipient}:{code}")
    now = int(time.time())
    db = g.db
    with db:
        db.execute("BEGIN IMMEDIATE")
        db.execute("DELETE FROM signup_codes WHERE sent<=?", (now-600,))
        db.execute("DELETE FROM mail_events WHERE sent<=?", (now-86400,))
        count, latest = db.execute("SELECT count(*),max(sent) FROM mail_events WHERE recipient=?",
                                   (recipient,)).fetchone()
        if (latest and latest > now-60) or count >= 6:
            return {"error": "发送过于频繁，每分钟限发一次，每个邮箱每天最多 6 次。"}, 429
        if db.execute("SELECT count(*) FROM mail_events").fetchone()[0] >= 100:
            return {"error": "今日发信额度已用完，请稍后再试。"}, 429
        db.execute("INSERT INTO mail_events VALUES(?,?)", (recipient, now))
        if bool(db.execute("SELECT 1 FROM members WHERE email=?", (address,)).fetchone()) != reset:
            return {"sent": True}
        db.execute("INSERT INTO signup_codes(owner,recipient,digest,sent) VALUES(?,?,?,?) ON CONFLICT(owner) DO UPDATE SET recipient=excluded.recipient,digest=excluded.digest,sent=excluded.sent,attempts=0",
                   (owner, recipient, digest, now))
    try:
        deliver(config, address, code, reset=reset)
    except OSError:
        with db:
            db.execute("DELETE FROM signup_codes WHERE owner=? AND digest=?", (owner, digest))
        return {"error": "邮件发送失败，请稍后重试或联系博主。"}, 503
    return {"sent": True}


def register(address, name, password, code, reset=False):
    owner = session.get("recovery" if reset else "signup")
    invalid = "验证码错误或已失效，请在获取验证码的浏览器中填写。"
    if not settings():
        return "邮箱注册暂未开放。"
    if not address:
        return "请填写有效的邮箱地址。"
    if not owner or not re.fullmatch("[0-9]{6}", code):
        return invalid
    recipient = sign(address)
    expected = sign(f"{owner}:{recipient}:{code}")
    db = g.db
    with db:
        db.execute("BEGIN IMMEDIATE")
        row = db.execute("SELECT * FROM signup_codes WHERE owner=? AND recipient=?",
                         (owner, recipient)).fetchone()
        if not row or row["sent"] <= time.time()-600 or row["attempts"] >= 5:
            return invalid
        if not hmac.compare_digest(row["digest"], expected):
            db.execute("UPDATE signup_codes SET attempts=attempts+1 WHERE owner=?", (owner,))
            return invalid
        if reset:
            db.execute("UPDATE members SET password=?,version=? WHERE email=?",
                       (generate_password_hash(password),secrets.token_hex(16),address))
            db.execute("DELETE FROM signup_codes WHERE recipient=?",(recipient,))
            return ""
        if db.execute("SELECT 1 FROM members WHERE lower(name)=lower(?)", (name,)).fetchone():
            return "昵称已被使用，请换一个。"
        try:
            db.execute("INSERT INTO members(name,email,password,version) VALUES(?,?,?,?)",
                       (name, address, generate_password_hash(password), secrets.token_hex(16)))
        except sqlite3.IntegrityError:
            return "昵称或邮箱已被使用。"
        db.execute("DELETE FROM signup_codes WHERE recipient=?", (recipient,))
    return ""
