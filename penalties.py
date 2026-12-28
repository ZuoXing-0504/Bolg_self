"""Manual review, temporary restrictions and short-lived, per-visitor throttling."""
from hashlib import sha256
import hmac
import re
from flask import abort, current_app, g, request, render_template, flash, redirect
from community import one, rows
from network import alert


def alias(actor):
    return actor if actor.startswith("m") else "v"+sha256(actor.encode()).hexdigest()[:24]


def throttle(actor,values,observe):
    with g.db:
        g.db.lock()
        muted = one("""SELECT max(until_at) FROM user_restrictions
            WHERE actor=%s AND revoked IS NULL AND until_at>now()""",actor)[0]
        if muted:
            return "当前处于禁言期，截止时间 "+muted[:16].replace("T"," ")+"（北京时间）。"
        if not actor.startswith("v") or request.endpoint!="social.publish":
            return
        if observe and not one("SELECT review_all FROM discussion_settings WHERE id=1")[0]:
            return
        body = request.form.get("content","").strip().casefold()
        digest = hmac.new(current_app.secret_key.encode() if isinstance(current_app.secret_key,str)
                          else current_app.secret_key,body.encode(),"sha256").hexdigest()
        count,same = one("""SELECT count(*),count(*) FILTER (WHERE digest=%s)
            FROM posting_rates WHERE actor=%s AND stamp>now()-interval '1 minute'""",digest,actor)
        if count>=6 or same>=2:
            return "发言太频繁或内容重复，请一分钟后重试。"
        g.db.execute("INSERT INTO posting_rates(actor,digest) VALUES(%s,%s)",(actor,digest))


def restrict(actor,minutes,event=None):
    g.db.execute("""INSERT INTO user_restrictions(actor,until_at,event_id)
        VALUES(%s,now()+%s*interval '1 minute',%s)""",(actor,minutes,event))
    if actor.startswith("m"):
        alert(int(actor[1:]),f"因违反社区规范，暂时禁言 {minutes} 分钟。","/me")


def review_event(key,verdict):
    if verdict not in ("违规","误判"):
        abort(400)
    item = one("SELECT * FROM filter_events WHERE id=%s FOR UPDATE",key)
    if not item:
        abort(404)
    actor = item["actor"]
    root = one("SELECT min(id) FROM filter_events WHERE batch=%s OR id=%s",item["batch"],key)[0]
    g.db.execute("UPDATE filter_events SET verdict=%s WHERE batch=%s OR id=%s",(verdict,item["batch"],key))
    if verdict=="误判":
        g.db.execute("UPDATE violations SET revoked=now() WHERE event_id=%s AND revoked IS NULL",(root,))
        g.db.execute("UPDATE user_restrictions SET revoked=now() WHERE event_id=%s AND revoked IS NULL",(root,))
        return
    changed = g.db.execute("""INSERT INTO violations(actor,event_id) VALUES(%s,%s)
        ON CONFLICT(event_id) DO UPDATE SET revoked=NULL WHERE violations.revoked IS NOT NULL""",(actor,root))
    if not changed.rowcount:
        return
    count = one("""SELECT count(*) FROM violations WHERE actor=%s AND revoked IS NULL
                AND stamp>now()-interval '24 hours'""",actor)[0]
    config = one("SELECT * FROM filter_settings WHERE id=1")
    if config["observe"]:
        return
    if count==1 and actor.startswith("m"):
        alert(int(actor[1:]),"有一条发言经复核违反社区规范，请注意措辞。","/me")
    for pair in config["limits"].split(","):
        threshold,minutes = map(int,pair.split(":"))
        if count==threshold:
            restrict(actor,minutes,root)
    if count>=10:
        flash("该用户 24 小时内已有至少 10 次确认违规，请人工核查。")


def history(actor):
    return rows("""SELECT *,revoked IS NULL AND until_at>now() AS active
        FROM user_restrictions WHERE actor=%s ORDER BY id DESC LIMIT 20""",actor)


def events():
    if request.method=="POST":
        f = request.form
        action = f.get("action")
        actor = f.get("actor","")
        with g.db:
            g.db.lock()
            if action=="review":
                review_event(f.get("id",type=int),f.get("verdict"))
            elif action=="limits":
                limits = f.get("limits","").strip()
                if not re.fullmatch(r"[1-9]\d?:[1-9]\d{0,3}(,[1-9]\d?:[1-9]\d{0,3}){0,4}",limits):
                    abort(400)
                if len({x.split(":")[0] for x in limits.split(",")})!=len(limits.split(",")):
                    abort(400)
                g.db.execute("UPDATE filter_settings SET limits=%s WHERE id=1",(limits,))
            elif action in ("mute","release"):
                if re.fullmatch(r"m[1-9]\d{0,9}",actor):
                    if not one("SELECT id FROM members WHERE id=%s",int(actor[1:])):
                        abort(404)
                elif not actor.startswith("v") or not one("SELECT id FROM filter_events WHERE actor=%s",actor):
                    abort(400)
                if action=="mute":
                    minutes = f.get("minutes",type=int)
                    if not minutes or not 1<=minutes<=43200:
                        abort(400)
                    restrict(actor,minutes)
                else:
                    g.db.execute("""UPDATE user_restrictions SET revoked=now()
                        WHERE actor=%s AND until_at>now() AND revoked IS NULL""",(actor,))
            else:
                abort(400)
        flash("复核或限制设置已更新。")
        if actor.startswith("m") and action in ("mute","release"):
            return redirect("/admin/users/"+actor[1:])
        return redirect(request.path)
    page = max(1,min(100000,request.args.get("page",1,type=int)))
    actor = request.args.get("actor","")[:40]
    choice = request.args.get("show","")
    items = rows("""SELECT e.*,r.term FROM filter_events e LEFT JOIN filter_rules r ON r.id=e.rule_id
        WHERE (%s='' OR actor=%s) AND (%s='' OR decision=%s OR verdict=%s)
        ORDER BY e.id DESC LIMIT 31 OFFSET %s""",actor,actor,choice,choice,choice,(page-1)*30)
    return render_template("events.html",items=items[:30],more=len(items)>30,page=page,actor=actor,
                           restrictions=history(actor) if actor else [],choice=choice)


def cleanup(pool):
    with pool.begin() as conn:
        for name,age in (("posting_rates",1),("filter_events",90),("violations",180),("user_restrictions",180)):
            conn.exec_driver_sql(f"DELETE FROM {name} WHERE stamp<now()-interval '{age} days'")
