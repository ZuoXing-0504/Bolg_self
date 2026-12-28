"""Public text only. No passwords, email fields, verification codes or private drafts."""
import re
import unicodedata
from threading import Lock
from flask import Blueprint, g, request, abort, render_template, flash, redirect, current_app
from community import one, rows, identity, social

panel = Blueprint("safety",__name__,url_prefix="/admin/safety")
SCOPES = dict(all="全站",name="昵称",bio="简介",comment="评论与留言",reply="动态评论",note="动态",article="投稿")
LEVELS = {1:"提醒",2:"审核",3:"拦截"}
KINDS = dict(contains="包含",exact="完全匹配")
lock = Lock()


def normalize(value):
    return unicodedata.normalize("NFKC",value).casefold().strip()


class Engine:
    def __init__(self, rules):
        self.rules = rules

    def match(self, scope, value):
        value = normalize(value)
        return [r for r in self.rules if r["scope"] in ("all",scope)
                and (r["term"]==value if r["kind"]=="exact" else r["term"] in value)]


def engine():
    settings = one("SELECT * FROM filter_settings WHERE id=1")
    with lock:
        cached = current_app.extensions.get("filter_engine")
        if not cached or cached[0]!=settings["revision"]:
            rules = rows("""SELECT r.*,c.name FROM filter_rules r JOIN filter_categories c ON c.id=r.category
                WHERE r.enabled AND c.enabled ORDER BY r.level DESC,r.id""")
            cached = (settings["revision"],Engine(rules))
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
    actor = identity()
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
                elif request.path!="/register" and not request.form.get("confirm_text"):
                    warn = True
            for rule in hits[:10]:
                excerpt = redact(value)[:100]
                event = one("""INSERT INTO filter_events(actor,scope,decision,rule_id,category,excerpt)
                    VALUES(%s,%s,%s,%s,%s,%s) RETURNING id""",actor,scope,decision,rule["id"],rule["name"],excerpt)
                g.filter_ids.append(event[0])
    if request.path=="/register" and not settings["observe"] and g.filter_ids and not blocked:
        flash("昵称可能引起误解，建议调整。")
    if blocked and request.path=="/register":
        import mail_signup
        return render_template("member_login.html",signup=True,enabled=bool(mail_signup.settings()),
            name=request.form.get("name",""),email=request.form.get("email",""),
            error="该昵称不符合社区规范，请修改后再提交。"),422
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
    return dict(scopes=SCOPES,levels=LEVELS,kinds=KINDS,
                categories=rows("SELECT * FROM filter_categories ORDER BY id"),
                config=one("SELECT * FROM filter_settings WHERE id=1"))


def rule_values(f):
    term = normalize(f.get("term",""))
    kind,scope = f.get("kind"),f.get("scope")
    level,category = f.get("level",""),f.get("category","")
    if (not 1<=len(term)<=100 or not term.isprintable() or kind not in KINDS or scope not in SCOPES
            or level not in ("1","2","3") or not re.fullmatch("[0-9]{1,9}",category)
            or not one("SELECT id FROM filter_categories WHERE id=%s",int(category))):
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
