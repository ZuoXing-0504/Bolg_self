"""One queue over the original moderation tables, never copy article bodies into audit logs."""
import re
from hashlib import sha256
from flask import g,request,render_template,redirect,abort,flash
from community import one,rows,notify
from network import alert,decide_entry


PENDING = """
SELECT 'comment' AS kind,c.id,c.member_id,c.created AS stamp,c.content AS body,
    c.author,c.reason,coalesce(p.title,'留言板') AS title,t.content AS parent,false AS photo
    FROM comments c LEFT JOIN posts p ON p.id=c.post_id LEFT JOIN comments t ON t.id=c.reply_to_id
    WHERE c.state='pending'
UNION ALL SELECT CASE WHEN e.title='' THEN 'note' ELSE 'article' END,e.id,e.member_id,e.stamp,
    e.content,m.name,CASE WHEN e.title<>'' THEN '会员投稿' ELSE '动态审核' END,e.title,NULL,
    EXISTS(SELECT 1 FROM note_photos n WHERE n.entry_id=e.id)
    FROM entries e JOIN members m ON m.id=e.member_id WHERE e.state='pending'
UNION ALL SELECT 'reply',r.id,r.member_id,r.stamp,r.content,m.name,'动态评论','',e.content,false
    FROM note_comments r JOIN entries e ON e.id=r.entry_id JOIN members m ON m.id=r.member_id
    WHERE r.state='pending'
UNION ALL SELECT 'bio',b.id,b.member_id,b.stamp,b.bio,m.name,'个人简介','',NULL,false
    FROM pending_bios b JOIN members m ON b.member_id=m.id
UNION ALL SELECT 'name',n.id,n.member_id,n.stamp,n.proposed,m.name,'新昵称','',NULL,false
    FROM pending_names n JOIN members m ON n.member_id=m.id
"""


def token(item):
    data = repr(tuple(item)).encode()
    return f"{item['kind']}:{item['id']}:"+sha256(data).hexdigest()[:24]


def verify_version(table,key):
    """A stale review page must never publish a newer submission."""
    if table not in ("comments","entries","note_comments"):
        raise ValueError(table)
    version = request.form.get("revision")
    if version is None and not one("SELECT review_all FROM discussion_settings WHERE id=1")[0]:
        return
    current = one(f"SELECT xmin::text FROM {table} WHERE id=%s FOR UPDATE",key)
    if not current or version!=current[0]:
        abort(409)


def decide(item,approved):
    kind,key,uid = item["kind"],item["id"],item["member_id"]
    state = "live" if approved else "hidden"
    if kind in ("note","article"):
        decide_entry(one("SELECT * FROM entries WHERE id=%s",key),approved)
        return
    if kind=="name":
        if approved:
            if one("SELECT 1 FROM nickname_labels WHERE member_id=%s",uid):
                abort(409)
            g.db.execute("UPDATE members SET name=%s WHERE id=%s",(item["body"],uid))
            g.db.execute("UPDATE comments SET author=%s WHERE member_id=%s",(item["body"],uid))
        g.db.execute("DELETE FROM pending_names WHERE id=%s",(key,))
        label = "昵称"
    elif kind=="bio":
        g.db.execute("DELETE FROM pending_bios WHERE id=%s",(key,))
        if approved:
            g.db.execute("UPDATE profiles SET bio=%s WHERE member_id=%s",(item["body"],uid))
        label = "个人简介"
    elif kind=="comment":
        g.db.execute("UPDATE comments SET state=%s WHERE id=%s",(state,key))
        if approved:
            notify(key)
        label = "评论或留言"
    else:
        g.db.execute("UPDATE note_comments SET state=%s WHERE id=%s",(state,key))
        if approved:
            parent = one("""SELECT e.id,e.member_id FROM entries e JOIN note_comments r
                ON r.entry_id=e.id WHERE r.id=%s""",key)
            if parent["member_id"]!=uid:
                alert(parent["member_id"]," 评论了你的动态",f"/notes/{parent['id']}",uid)
        label = "动态评论"
    if uid:
        alert(uid,label+("已通过审核" if approved else "未通过审核"),"/me")


def queue():
    from guard import engine
    if request.method=="POST":
        chosen = set(request.form.getlist("select"))
        action = request.form.get("action")
        if action not in ("approve","reject") or not 1<=len(chosen)<=20:
            abort(400)
        with g.db:
            g.db.lock()
            verified = []
            for value in chosen:
                if not re.fullmatch(r"[a-z]+:\d{1,10}:[a-f0-9]{24}",value):
                    abort(400)
                kind,key,_ = value.split(":")
                item = one("SELECT * FROM ("+PENDING+") q WHERE kind=%s AND id=%s",kind,int(key))
                if not item or token(item)!=value:
                    abort(409)
                verified.append(item)
            for item in verified:
                decide(item,action=="approve")
        flash(f"已处理 {len(chosen)} 条内容。")
        return redirect(request.path)
    page = min(100000,max(1,request.args.get("page",1,type=int)))
    items = rows("SELECT * FROM ("+PENDING+") q ORDER BY stamp,kind,id LIMIT 21 OFFSET %s",(page-1)*20)
    matcher = engine()[1]
    cards = []
    for item in items[:20]:
        value = (item["title"]+"\n" if item["kind"]=="article" else "")+item["body"]
        hits = matcher.match(item["kind"],value)[:10]
        if item["kind"]=="comment":
            hits += matcher.match("name",item["author"])[:5]
        words = [r["term"] for r in hits if r["kind"] in ("contains","exact")]
        parts = re.split("("+("|".join(map(re.escape,words)))+")",value,flags=re.I) if words else [value]
        cards.append((item,token(item),hits,parts))
    return render_template("queue.html",cards=cards,page=page,more=len(items)>20)


def overview():
    days = 30 if request.args.get("days")=="30" else 7
    start = one("SELECT current_date-%s",days-1)[0]
    trend = rows("""SELECT day::date AS day,count(DISTINCT coalesce(batch,id::text)) AS hits,
        count(DISTINCT coalesce(batch,id::text)) FILTER(WHERE decision='拦截') AS blocked
        FROM generate_series(%s::date,current_date,interval '1 day') day
        LEFT JOIN filter_events ON stamp>=day AND stamp<day+interval '1 day'
        GROUP BY day ORDER BY day DESC""",start)
    stats = one("""SELECT count(DISTINCT batch) FILTER(WHERE verdict='误判') AS false_hits,
        count(DISTINCT batch) FILTER(WHERE verdict IS NOT NULL) AS reviewed,
        (SELECT count(DISTINCT actor) FROM user_restrictions WHERE revoked IS NULL AND until_at>now()) AS muted
        FROM filter_events WHERE stamp>=%s""",start)
    pending = one("SELECT count(*),count(*) FILTER(WHERE stamp>=current_date) FROM ("+PENDING+") q")
    terms = rows("""SELECT r.term AS label,count(*) AS n FROM filter_events e JOIN filter_rules r ON r.id=e.rule_id
        WHERE e.stamp>=%s GROUP BY r.term ORDER BY n DESC LIMIT 10""",start)
    categories = rows("""SELECT category AS label,count(*) AS n FROM filter_events WHERE stamp>=%s
        GROUP BY category ORDER BY n DESC""",start)
    users = rows("""SELECT actor,count(*) AS n FROM violations WHERE stamp>=%s AND revoked IS NULL
        GROUP BY actor ORDER BY n DESC LIMIT 10""",start)
    return render_template("overview.html",days=days,trend=trend,stats=stats,users=users,pending=pending,
                           terms=terms,distribution=categories,peak=max(1,max(t["hits"] for t in trend)))
