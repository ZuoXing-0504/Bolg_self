"""Shared administration views, image references and activity counters."""
from datetime import date, timedelta
from flask import Blueprint, abort, g, request, flash, redirect, render_template

panel = Blueprint("panel", __name__)
SCHEMA = """
CREATE TABLE IF NOT EXISTS visits(day TEXT PRIMARY KEY, hits INTEGER NOT NULL);
CREATE TABLE IF NOT EXISTS activity(
    id INTEGER PRIMARY KEY AUTOINCREMENT, stamp TEXT NOT NULL, operation TEXT NOT NULL,
    path TEXT NOT NULL);
"""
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
            g.db.execute("""INSERT INTO visits VALUES(?,1)
                ON CONFLICT(day) DO UPDATE SET hits=visits.hits+1""",(stamp[:10],))
            if request.endpoint=="article":
                g.db.execute("""INSERT INTO post_views VALUES(?,1)
                    ON CONFLICT(post_id) DO UPDATE SET hits=post_views.hits+1""",(request.view_args["pid"],))
    elif request.method=="POST" and request.endpoint in EVENTS:
        if response.status_code == 200 and request.endpoint not in {"upload","download_backup"}:
            return
        label = EVENTS[request.endpoint]
        if request.endpoint=="write" and request.form.get("action")=="delete":
            label = "文章移入回收站"
        with g.db:
            g.db.execute("INSERT INTO activity(stamp,operation,path) VALUES(?,?,?)",
                         (stamp,label,request.path))


def stats(today):
    hits = dict(g.db.execute("SELECT day,hits FROM visits ORDER BY day DESC LIMIT 14").fetchall())
    days = [str(date.fromisoformat(today)-timedelta(days=i)) for i in reversed(range(14))]
    series = [(day,hits.get(day,0)) for day in days]
    metrics = [("今日浏览",series[-1][1])]
    for title,source in [("已发布","posts WHERE published=1"),("注册用户","members"),("公开评论","visible_comments")]:
        metrics.append((title,g.db.execute("SELECT count(*) FROM "+source).fetchone()[0]))
    return dict(metrics=metrics,series=series,peak=max(1,max(v for _,v in series)))


@panel.get("/studio/logs")
def logs():
    items = g.db.execute("SELECT * FROM activity ORDER BY id DESC LIMIT 200").fetchall()
    return render_template("logs.html",items=items)


REFERENCED = """EXISTS(SELECT 1 FROM posts WHERE cover='/media/'||images.key OR instr(body,'/media/'||images.key)>0)
    OR EXISTS(SELECT 1 FROM revisions WHERE cover='/media/'||images.key OR instr(body,'/media/'||images.key)>0)
    OR EXISTS(SELECT 1 FROM autosaves WHERE cover='/media/'||images.key OR instr(body,'/media/'||images.key)>0)
    OR EXISTS(SELECT 1 FROM workspaces WHERE cover='/media/'||images.key OR instr(body,'/media/'||images.key)>0)
    OR EXISTS(SELECT 1 FROM site WHERE instr(bio,'/media/'||images.key)>0)"""


@panel.get("/studio/files")
def files():
    page = min(1000000,max(1,request.args.get("page",1,type=int)))
    q = request.args.get("q","").strip()[:120]
    items = g.db.execute(f"""SELECT images.key,mime,length(content) AS size,
        coalesce(filename,images.key) AS name,width,height,({REFERENCED}) AS used
        FROM images LEFT JOIN image_info ON images.key=image_key
        WHERE instr(lower(coalesce(filename,images.key)),lower(?))>0
        ORDER BY coalesce(added,'') DESC,images.key LIMIT 25 OFFSET ?""",(q,(page-1)*24)).fetchall()
    if request.args.get("pick")=="1":
        return {"items":[{"url":"/media/"+r["key"],"name":r["name"]} for r in items[:24]],
                "more":len(items)>24}
    return render_template("files.html",items=items[:24],page=page,more=len(items)>24,q=q)


@panel.post("/studio/files/<key>/remove")
def remove(key):
    with g.db:
        g.db.execute("BEGIN IMMEDIATE")
        result = g.db.execute(f"DELETE FROM images WHERE key=? AND NOT ({REFERENCED})",(key,))
        if not result.rowcount:
            abort(409)
    flash("已删除未引用图片。")
    return redirect("/studio/files")
