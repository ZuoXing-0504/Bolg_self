"""Public text only. No passwords, email fields, verification codes or private drafts."""
import re
from lexicon import normalize, compact, Engine, PATTERNS
import penalties
import secrets
from threading import Lock
from flask import Blueprint, g, request, abort, render_template, flash, redirect, current_app
from community import one, rows, identity, social

panel = Blueprint("safety",__name__,url_prefix="/admin/safety")
SCOPES = dict(all="全站",name="昵称",bio="简介",comment="评论与留言",reply="动态评论",note="动态",article="投稿")
LEVELS = {1:"提醒",2:"审核",3:"拦截"}
KINDS = dict(contains="包含",exact="完全匹配",pattern="预设正则",combo="组合词",sound="拼音与谐音")
lock = Lock()


def engine():
    settings = one("SELECT * FROM filter_settings WHERE id=1")
    with lock:
        cached = current_app.extensions.get("filter_engine")
        if not cached or cached[0]!=settings["revision"]:
            rules = rows("""SELECT r.*,c.name FROM filter_rules r JOIN filter_categories c ON c.id=r.category
                WHERE r.enabled AND c.enabled ORDER BY r.level DESC,r.id""")
            cached = (settings["revision"],Engine(rules,rows("SELECT * FROM filter_whitelist")))
            current_app.extensions["filter_engine"] = cached
    return settings,cached[1]


def invalidate():
    g.db.execute("UPDATE filter_settings SET revision=revision+1 WHERE id=1")


def fields():
    f = request.form
    route = request.endpoint
    content = f.get("content","")
    if request.path=="/register" and not g.actor:
        yield "name",f.get("name","")
    elif route=="social.publish":
        if not g.member:
            yield "name",f.get("nickname","")
        yield "comment",content
    elif g.member:
        if route=="social.update_profile":
            if not g.member["mode"] and f.get("name")!=g.member["name"]:
                yield "name",f.get("name","")
            yield "bio",f.get("bio","")
        elif route=="social.submit":
            if f.get("kind")=="note":
                yield "note",content
            else:
                yield "article",f.get("title","")+"\n"+content
        elif route=="social.note" and f.get("action")=="reply":
            yield "reply",content
        elif route=="social.manage" and f.get("action")=="edit":
            kind = request.view_args["kind"]
            if kind=="note":
                yield "article",f.get("title","")+"\n"+content
            elif kind in ("comment","reply"):
                yield kind,content


def redact(value):
    return re.sub(r"[\w.+-]+@[\w.-]+|(?:\d[\s-]*){5,}|\b[a-zA-Z0-9_-]{24,}\b","[…]",value)


def reject(message,warn=False):
    if request.accept_mimetypes.best=="application/json":
        return dict(error=message,confirm=warn),422
    return render_template("revise.html",message=message,warn=warn),422


@social.before_request
def inspect_text():
    if request.method!="POST" or g.editor:
        return
    values = [(s,v) for s,v in fields() if v.strip()]
    if not values:
        return
    if any(len(v)>50121 or "\x00" in v for _,v in values):
        abort(400)
    settings,matcher = engine()
    actor = penalties.alias(identity())
    limited = penalties.throttle(actor,values,settings["observe"])
    if limited:
        return reject(limited)
    batch = secrets.token_hex(12)
    g.filter_ids = []
    blocked = warn = False
    with g.db:
        for scope,value in values:
            hits = matcher.match(scope,value)
            if not hits:
                continue
            level = hits[0]["level"]
            decision = "观察" if settings["observe"] else LEVELS[level]
            if not settings["observe"]:
                if level==3 or (scope=="name" and level==2):
                    blocked = True
                    decision = "拦截"
                elif level==2:
                    g.needs_review = True
                elif not request.form.get("confirm_text"):
                    warn = True
            excerpt = redact(value[:250])[:100]
            for rule in hits[:10]:
                event = one("""INSERT INTO filter_events(actor,scope,decision,rule_id,category,excerpt,batch)
                    VALUES(%s,%s,%s,%s,%s,%s,%s) RETURNING id""",actor,scope,decision,rule["id"],rule["name"],excerpt,batch)
                g.filter_ids.append(event[0])
    if (warn or blocked) and request.path=="/register":
        import mail_signup
        return render_template("member_login.html",signup=True,enabled=bool(mail_signup.settings()),
            name=request.form.get("name",""),email=request.form.get("email",""),
            confirm_name=warn and not blocked,
            error="该昵称不符合社区规范，请修改后再提交。" if blocked else "昵称可能引起误解，修改或确认后再注册。"),422
    if blocked:
        return reject("昵称或内容不符合社区规范，请修改后再提交。")
    if warn:
        return reject("内容可能引起误解，请检查措辞。确认无误后可以继续提交。",True)


def bind(key):
    if g.get("filter_ids"):
        g.db.execute("UPDATE filter_events SET target=%s WHERE id=ANY(%s)",(key,g.filter_ids))


@panel.before_request
def require_editor():
    if not g.editor:
        abort(403)


@panel.context_processor
def options():
    waiting = one("SELECT count(*) FROM ("+safety_center.PENDING+") q")[0]
    return dict(waiting=waiting,scopes=SCOPES,levels=LEVELS,kinds=KINDS,
                categories=rows("SELECT * FROM filter_categories ORDER BY id"),
                config=one("SELECT * FROM filter_settings WHERE id=1"))


def rule_values(f, valid_categories=None):
    term = normalize(f.get("term",""))
    kind,scope = f.get("kind"),f.get("scope")
    level,category = f.get("level",""),f.get("category","")
    if (not 1<=len(term)<=100 or not term.isprintable() or kind not in KINDS or scope not in SCOPES
            or level not in ("1","2","3") or not re.fullmatch("[0-9]{1,9}",category)
            or not (int(category) in valid_categories if valid_categories is not None else one("SELECT id FROM filter_categories WHERE id=%s",int(category)))):
        abort(400)
    if ((kind=="pattern" and term not in PATTERNS) or
        (kind=="combo" and (not 2<=len(term.split("+"))<=5 or not all(map(compact,term.split("+"))))) or
        (kind in ("contains","sound") and not compact(term))):
        abort(400)
    return term,kind,scope,int(level),int(category)


def change(f):
    action = f.get("action")
    key = f.get("id",type=int)
    if action=="observe":
        g.db.execute("UPDATE filter_settings SET observe=%s WHERE id=1",(f.get("mode")!="active",))
    elif action=="category":
        name = f.get("name","").strip()
        if not 1<=len(name)<=30 or not name.isprintable():
            abort(400)
        g.db.execute("INSERT INTO filter_categories(name) VALUES(%s) ON CONFLICT DO NOTHING",(name,))
    elif action=="toggle":
        g.db.execute("UPDATE filter_categories SET enabled=NOT enabled WHERE id=%s",(key,))
    elif action=="save":
        data = rule_values(f)
        if key:
            g.db.execute("UPDATE filter_rules SET term=%s,kind=%s,scope=%s,level=%s,category=%s WHERE id=%s",(*data,key))
        else:
            g.db.execute("INSERT INTO filter_rules(term,kind,scope,level,category) VALUES(%s,%s,%s,%s,%s)",data)
    elif action in ("on","off","delete"):
        ids = f.getlist("ids",type=int)
        if not ids:
            abort(400)
        if action=="delete":
            g.db.execute("DELETE FROM filter_rules WHERE id=ANY(%s)",(ids,))
        else:
            g.db.execute("UPDATE filter_rules SET enabled=%s WHERE id=ANY(%s)",(action=="on",ids))
    else:
        abort(400)
    invalidate()


@panel.route("",methods=["GET","POST"])
def index():
    from sqlalchemy.exc import IntegrityError
    if request.method=="POST":
        try:
            with g.db:
                g.db.lock()
                snapshot()
                change(request.form)
            flash("设置已保存。")
        except IntegrityError:
            flash("已有相同的规则，请编辑原规则。")
        return redirect("/admin/safety")
    page = max(1,min(10000,request.args.get("page",1,type=int)))
    q = normalize(request.args.get("q","")[:100])
    rules = rows("""SELECT r.*,c.name,(SELECT count(*) FROM filter_events e WHERE e.rule_id=r.id) AS hits
        FROM filter_rules r JOIN filter_categories c ON r.category=c.id
        WHERE strpos(r.term,%s)>0 OR strpos(c.name,%s)>0 ORDER BY r.id DESC LIMIT 31 OFFSET %s""",q,q,(page-1)*30)
    return render_template("safety.html",rules=rules[:30],more=len(rules)>30,page=page,q=q)


@panel.route("/bios",methods=["GET","POST"])
def bios():
    from network import alert
    if request.method=="POST":
        with g.db:
            g.db.lock()
            item = one("DELETE FROM pending_bios WHERE id=%s RETURNING *",request.form.get("id",type=int))
            if not item:
                abort(409)
            approved = request.form.get("action")=="accept"
            if approved:
                g.db.execute("UPDATE profiles SET bio=%s WHERE member_id=%s",(item["bio"],item["member_id"]))
            alert(item["member_id"],"个人简介已通过" if approved else "个人简介未通过","/me")
        return redirect("/admin/safety/bios")
    return render_template("safety_bios.html",items=rows("SELECT * FROM pending_bios ORDER BY id LIMIT 50"))


def snapshot():
    g.db.execute("""INSERT INTO filter_versions(data) SELECT coalesce(json_agg(r),'[]'::json) FROM filter_rules r""")
    g.db.execute("DELETE FROM filter_versions WHERE id IN (SELECT id FROM filter_versions ORDER BY id DESC OFFSET 12)")


def parse_import(raw,category):
    import csv, io
    reader = csv.reader(io.StringIO(raw))
    cats = {r[0] for r in rows("SELECT id FROM filter_categories")}
    existing = {tuple(r) for r in rows("SELECT term,kind,scope FROM filter_rules")}
    result = {}
    for i,line in enumerate(reader):
        if not line or (not i and line==["term","kind","scope","level","category"]):
            continue
        if i>10000 or len(line) not in (1,5):
            abort(400)
        if len(line)==5 and line[0].startswith(("'=","'+","'-","'@")):
            line[0] = line[0][1:]
        if len(line)==1:
            line += ["contains","all","2",category]
        data = rule_values(dict(zip(("term","kind","scope","level","category"),line)),cats)
        if data[:3] not in existing:
            result[data[:3]] = data
    return list(result.values())


@panel.get("/export")
def export():
    import csv,io
    from flask import Response
    out = io.StringIO()
    writer = csv.writer(out)
    writer.writerow(["term","kind","scope","level","category"])
    for row in rows("SELECT term,kind,scope,level,category FROM filter_rules ORDER BY id"):
        term = row[0]
        if term.startswith(("=","+","-","@")):
            term = "'"+term
        writer.writerow([term,*tuple(row)[1:]])
    return Response("\ufeff"+out.getvalue(),mimetype="text/csv",headers={"Content-Disposition":"attachment; filename=rules.csv"})


@panel.route("/library",methods=["GET","POST"])
def library():
    import csv
    f = request.form
    action = f.get("action")
    result = {}
    if request.method=="POST":
        scope = f.get("scope","all")
        if scope not in SCOPES:
            abort(400)
        if action=="test":
            result["matches"] = engine()[1].match(scope,f["sample"][:50121])
        elif action=="preview":
            try:
                raw = request.files["file"].read(750001).decode("utf-8-sig")
                if len(raw.encode())>750000:
                    abort(413)
                result.update(raw=raw,preview=parse_import(raw,f["category"]))
            except (UnicodeError,csv.Error):
                abort(400)
        else:
            with g.db:
                g.db.lock()
                if action=="allow":
                    term = normalize(f["term"])
                    domain = bool(f.get("domain"))
                    if not 2<=len(term)<=100 or not term.isprintable() or (domain and not re.fullmatch(r"[a-z0-9.-]+\.[a-z]+",term)):
                        abort(400)
                    if engine()[1].match(scope,term) and not f.get("override"):
                        flash("白名单与现有规则冲突，确认例外后再添加。")
                        return redirect(request.path)
                    g.db.execute("INSERT INTO filter_whitelist(term,scope,domain) VALUES(%s,%s,%s) ON CONFLICT DO NOTHING",(term,scope,domain))
                elif action=="remove":
                    g.db.execute("DELETE FROM filter_whitelist WHERE id=%s",(f.get("id",type=int),))
                elif action=="import":
                    snapshot()
                    values = parse_import(f["raw"],f["category"])
                    if values:
                        g.db.executemany("INSERT INTO filter_rules(term,kind,scope,level,category) VALUES(%s,%s,%s,%s,%s)",values)
                    flash(f"已导入 {len(values)} 条规则。")
                elif action=="rollback":
                    key = f.get("id",type=int)
                    if not one("SELECT id FROM filter_versions WHERE id=%s",key):
                        abort(404)
                    g.db.execute("DELETE FROM filter_rules")
                    g.db.execute("""INSERT INTO filter_rules SELECT r.* FROM filter_versions v,
                        json_populate_recordset(NULL::filter_rules,v.data) r WHERE v.id=%s""",(key,))
                else:
                    abort(400)
                invalidate()
            return redirect(request.path)
    return render_template("library.html",**result,allows=rows("SELECT * FROM filter_whitelist ORDER BY id DESC"),
        versions=rows("SELECT id,stamp FROM filter_versions ORDER BY id DESC"))


@panel.get("/scan")
def scan():
    page = min(100000,max(1,request.args.get("page",1,type=int)))
    batch = rows("""SELECT * FROM (
        SELECT 'name' AS scope,id,name AS body FROM members
        UNION ALL SELECT 'name',id,author FROM comments WHERE member_id IS NULL AND NOT blogger
        UNION ALL SELECT 'bio',member_id,bio FROM profiles
        UNION ALL SELECT 'comment',id,content FROM comments
        UNION ALL SELECT 'reply',id,content FROM note_comments
        UNION ALL SELECT CASE WHEN title='' THEN 'note' ELSE 'article' END,id,title||' '||content FROM entries
        UNION ALL SELECT 'article',id,title||' '||body FROM posts
        ) AS history ORDER BY scope,id,body LIMIT 51 OFFSET %s""",(page-1)*50)
    matcher = engine()[1]
    findings = []
    for item in batch[:50]:
        hits = matcher.match(item["scope"],item["body"] or "")
        if hits:
            findings.append((item,hits[:10]))
    return render_template("scan.html",findings=findings,page=page,more=len(batch)>50,count=len(batch[:50]))

panel.add_url_rule("/events","events",penalties.events,methods=["GET","POST"])

import safety_center
panel.add_url_rule("/queue","queue",safety_center.queue,methods=["GET","POST"])
panel.add_url_rule("/overview","overview",safety_center.overview)
