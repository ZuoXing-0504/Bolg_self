"""Shared administration views, image references and activity counters."""
from urllib.parse import urlsplit
from datetime import date, timedelta
from flask import Blueprint, abort, g, request, flash, redirect, render_template

panel = Blueprint("panel", __name__)

EVENTS = {
    "moderation.reports":"处理举报和动态评论", "import_markdown":"导入草稿", "rename_category":"批量修改分类",
    "moderation.entries_admin": "审核社区内容", "write": "保存文章", "studio": "修改站点", "restore": "恢复文章",
    "upload": "上传图片", "moderation.review": "处理评论", "users.change_status": "更新用户状态",
    "change_password": "修改密码", "download_backup": "下载备份", "logout": "退出登录",
    "mail_settings": "修改发信设置", "login": "管理登录", "panel.remove": "清理图片",
}


def record(response,stamp):
    if not hasattr(g, "db") or response.status_code >= 400:
        return
    if request.method=="GET" and request.endpoint in {"home","article","about","archive","social.guestbook"} and not g.editor:
        with g.db:
            g.db.execute("""INSERT INTO visits VALUES(%s,1)
                ON CONFLICT(day) DO UPDATE SET hits=visits.hits+1""",(stamp[:10],))
            try:
                host=urlsplit(request.referrer or "").hostname
            except ValueError:
                host=None
            source="直接或未知" if not host else "站内" if host==request.host.split(":")[0] else "外部链接"
            g.db.execute("""INSERT INTO traffic VALUES(%s,%s,1)
                ON CONFLICT(day,source) DO UPDATE SET hits=traffic.hits+1""",(stamp[:10],source))
            if request.endpoint=="article":
                g.db.execute("""INSERT INTO post_views VALUES(%s,1)
                    ON CONFLICT(post_id) DO UPDATE SET hits=post_views.hits+1""",(request.view_args["pid"],))
    elif request.method=="POST" and request.endpoint in EVENTS:
        if response.status_code == 200 and request.endpoint not in {"upload","download_backup"}:
            return
        label = EVENTS[request.endpoint]
        if request.endpoint=="write" and request.form.get("action")=="delete":
            label = "文章移入回收站"
        with g.db:
            g.db.execute("INSERT INTO activity(stamp,operation,path) VALUES(%s,%s,%s)",
                         (stamp,label,request.path))


def stats(today):
    hits = dict(g.db.execute("SELECT day,hits FROM visits ORDER BY day DESC LIMIT 14").fetchall())
    days = [str(date.fromisoformat(today)-timedelta(days=i)) for i in reversed(range(14))]
    series = [(day,hits.get(day,0)) for day in days]
    metrics = [("今日浏览",series[-1][1])]
    for title,source in [("已发布","posts WHERE published=true"),("注册用户","members"),("公开评论","visible_comments")]:
        metrics.append((title,g.db.execute("SELECT count(*) FROM "+source).fetchone()[0]))
    top=g.db.execute("""SELECT p.id,p.title,v.hits FROM post_views v JOIN posts p ON p.id=v.post_id
        WHERE published ORDER BY hits DESC LIMIT 5""").fetchall()
    sources=g.db.execute("SELECT source,sum(hits) FROM traffic WHERE day>=%s GROUP BY source ORDER BY 2 DESC",(days[0],)).fetchall()
    queue=[]
    for label,link,table in [("评论","/admin/comments","comments"),("投稿与动态","/admin/entries","entries"),
                             ("举报","/admin/reports","reports"),("动态评论","/admin/reports","note_comments")]:
        queue.append((label,link,g.db.execute(f"SELECT count(*) FROM {table} WHERE state='pending'").fetchone()[0]))
    new_users=g.db.execute("SELECT count(*) FROM members WHERE joined>=%s",(days[0],)).fetchone()[0]
    return dict(top=top,sources=sources,new_users=new_users,queue=queue,metrics=metrics,series=series,peak=max(1,max(v for _,v in series)))


@panel.get("/studio/logs")
def logs():
    items = g.db.execute("SELECT * FROM activity ORDER BY id DESC LIMIT 200").fetchall()
    return render_template("logs.html",items=items)


REFERENCED = """EXISTS(SELECT 1 FROM posts WHERE cover='/media/'||images.key OR strpos(body,'/media/'||images.key)>0)
    OR EXISTS(SELECT 1 FROM revisions WHERE cover='/media/'||images.key OR strpos(body,'/media/'||images.key)>0)
    OR EXISTS(SELECT 1 FROM autosaves WHERE cover='/media/'||images.key OR strpos(body,'/media/'||images.key)>0)
    OR EXISTS(SELECT 1 FROM workspaces WHERE cover='/media/'||images.key OR strpos(body,'/media/'||images.key)>0)
    OR EXISTS(SELECT 1 FROM site WHERE strpos(bio,'/media/'||images.key)>0)"""


@panel.get("/studio/files")
def files():
    page = min(1000000,max(1,request.args.get("page",1,type=int)))
    q = request.args.get("q","").strip()[:120]
    items = g.db.execute(f"""SELECT images.key,mime,length(content) AS size,
        coalesce(filename,images.key) AS name,width,height,coalesce(l.label,'') AS label,
        (SELECT string_agg(title,'、') FROM posts WHERE cover='/media/'||images.key OR strpos(body,'/media/'||images.key)>0) AS titles,({REFERENCED}) AS used
        FROM images LEFT JOIN image_info ON images.key=image_info.image_key LEFT JOIN media_labels l ON images.key=l.image_key
        WHERE strpos(lower(coalesce(filename,images.key)||' '||coalesce(l.label,'')),lower(%s))>0
        ORDER BY added DESC NULLS LAST,images.key LIMIT 25 OFFSET %s""",(q,(page-1)*24)).fetchall()
    if request.args.get("pick")=="1":
        return {"items":[{"url":"/media/"+r["key"],"name":r["name"]} for r in items[:24]],
                "more":len(items)>24}
    return render_template("files.html",items=items[:24],page=page,more=len(items)>24,q=q)


@panel.post("/studio/files/<key>/remove")
def remove(key):
    with g.db:
        g.db.lock()
        result = g.db.execute(f"DELETE FROM images WHERE key=%s AND NOT ({REFERENCED})",(key,))
        if not result.rowcount:
            abort(409)
    flash("已删除未引用图片。")
    return redirect("/studio/files")


@panel.post("/studio/media")
def media_action():
    keys=list(dict.fromkeys(request.form.getlist("keys")))
    action=request.form.get("action")
    if not 1<=len(keys)<=24 or action not in ("remove","label"):
        abort(400)
    affected=0
    with g.db:
        g.db.lock()
        for key in keys:
            if action=="remove":
                affected+=g.db.execute(f"DELETE FROM images WHERE key=%s AND NOT ({REFERENCED})",(key,)).rowcount
            else:
                affected+=g.db.execute("""INSERT INTO media_labels SELECT key,%s FROM images WHERE key=%s
                    ON CONFLICT(image_key) DO UPDATE SET label=excluded.label""",
                    (request.form.get("label","").strip()[:40],key)).rowcount
    flash(f"已处理 {affected} 张，删除时自动跳过已引用图片。")
    return redirect("/studio/files")


@panel.post("/studio/discard")
def discard():
    with g.db:
        g.db.execute("DELETE FROM workspaces WHERE token=%s",(request.form["token"],))
    flash("已移除自动草稿。")
    return redirect("/write/"+str(request.form.get("pid",type=int)) if request.form.get("pid",type=int) else "/write")


@panel.get("/studio/compare/<int:rid>")
def compare(rid):
    import difflib
    item=g.db.execute("""SELECT r.body AS previous,p.body,p.id FROM revisions r JOIN posts p ON p.id=r.post_id
        WHERE r.id=%s""",(rid,)).fetchone()
    if not item:
        abort(404)
    diff=difflib.unified_diff(item["previous"].splitlines(),item["body"].splitlines(),
                              fromfile="历史正文",tofile="当前正文",lineterm="")
    return render_template("compare.html",pid=item["id"],rid=rid,diff=diff)
