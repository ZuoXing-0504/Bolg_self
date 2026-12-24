"""Publishing metadata, scheduled release and Markdown exchange."""
import json
import assets
import re
from datetime import datetime, timedelta, timezone
from pathlib import Path
from flask import abort, redirect, g, request, Response, flash
from community import one, rows

ZONE = timezone(timedelta(hours=8))


def split_tags(text):
    labels = list(dict.fromkeys(re.split(r"[,，\s]+",text.strip())))
    labels = [s for s in labels if s]
    if len(labels)>10 or any(len(s)>20 for s in labels):
        raise ValueError("最多 10 个标签，每个不超过 20 字")
    return labels


def labels_for(pid):
    return [r[0] for r in rows("SELECT label FROM tags WHERE post_id=? ORDER BY label",pid)]


def options(pid,token):
    saved = one("SELECT * FROM workspace_options WHERE token=?",token) if token else None
    meta = one("SELECT * FROM publishing WHERE post_id=?",pid)
    return dict(labels=saved["labels"] if saved else " ".join(labels_for(pid)),
                pinned=saved["pinned"] if saved else meta and meta["pinned"],
                due=saved["due"] if saved else (meta["due"][:16] if meta and meta["due"] else ""),
                categories=rows("SELECT DISTINCT category FROM posts WHERE trashed IS NULL ORDER BY category"))


def save_options(pid,labels,pinned,due):
    g.db.execute("""INSERT INTO publishing(post_id,pinned,due) VALUES(?,?,?)
        ON CONFLICT(post_id) DO UPDATE SET pinned=excluded.pinned,due=excluded.due""",(pid,pinned,due))
    g.db.execute("DELETE FROM tags WHERE post_id=?",(pid,))
    for label in labels:
        g.db.execute("INSERT INTO tags VALUES(?,?)",(pid,label))


def scheduled_time(value):
    due = datetime.strptime(value,"%Y-%m-%dT%H:%M").replace(tzinfo=ZONE)
    if due<=datetime.now(ZONE):
        raise ValueError("请选择将来的时间")
    return due.isoformat(timespec="seconds")


def release_due(db,stamp):
    with db:
        db.execute("BEGIN IMMEDIATE")
        jobs = db.execute("""SELECT post_id,due FROM publishing JOIN posts ON posts.id=post_id
            WHERE due<=? AND published=0 AND trashed IS NULL ORDER BY due,post_id""",(stamp,)).fetchall()
        for pid,due in jobs:
            db.execute("UPDATE posts SET published=1,published_at=?,updated_at=? WHERE id=?",(due,stamp,pid))
            db.execute("UPDATE publishing SET due=NULL WHERE post_id=?",(pid,))
            db.execute("INSERT INTO activity(stamp,operation,path) VALUES(?,?,?)",
                       (stamp,"定时发布",f"/post/{pid}"))
        return len(jobs)


def parse_file(upload):
    if not upload.filename or not upload.filename.lower().endswith((".md",".markdown")):
        raise ValueError
    raw = upload.read(1024*1024+1)
    if len(raw)>1024*1024:
        raise ValueError
    text = raw.decode("utf-8-sig").replace("\r\n","\n").strip()
    meta = {}
    if text.startswith("<!-- folio "):
        header,sep,text = text.partition("\n")
        if not sep or not header.endswith(" -->"):
            raise ValueError
        meta = json.loads(header[11:-4])
        if not isinstance(meta,dict) or not all(isinstance(v,str) for v in meta.values()):
            raise ValueError
        text = text.strip()
    title = meta.get("title",text.split("\n")[0][2:] if text.startswith("# ") else Path(upload.filename).stem)
    category = meta.get("category","随笔").strip()
    summary = meta.get("summary",text[:64]).strip()
    cover = meta.get("cover","forest")
    tags = meta.get("tags","")
    for s in (title,category,summary,cover,tags,text):
        if "\0" in s:
            raise ValueError
        s.encode("utf-8")
    if (not text or not 1<=len(title.strip())<=120 or not 1<=len(category)<=18 or
            len(summary)>150 or (cover not in assets.BUILTINS and not assets.MEDIA.fullmatch(cover))):
        raise ValueError
    return (title.strip(),category,summary,text,cover),split_tags(tags)


def register(app,find_post):
    @app.get("/studio/export/<int:pid>.md")
    def export_markdown(pid):
        post = find_post(pid)
        meta = {k:post[k] for k in ("title","category","summary","cover")}
        meta["tags"] = " ".join(labels_for(pid))
        header = json.dumps(meta,ensure_ascii=False).replace(">",r"\u003e")
        return Response(f"<!-- folio {header} -->\n\n{post['body']}\n",mimetype="text/markdown",
                        headers={"Content-Disposition":f"attachment; filename=post-{pid}.md"})

    @app.post("/studio/import")
    def import_markdown():
        try:
            fields,labels = parse_file(request.files["source"])
        except (ValueError,RecursionError):
            flash("导入失败，请检查文件内容、标题和标签。仅支持 1 MB 以内的 UTF-8 Markdown 文件。")
            return redirect("/studio")
        stamp = datetime.now(ZONE).isoformat()
        with g.db:
            g.db.execute("BEGIN IMMEDIATE")
            if not assets.exists(fields[-1]):
                fields = (*fields[:-1],"forest")
                flash("原封面不在本站素材库中，已改用松林。")
            pid = g.db.execute("""INSERT INTO posts(title,category,summary,body,cover,created,updated_at,published)
                VALUES(?,?,?,?,?,?,?,0) RETURNING id""",(*fields,stamp,stamp)).fetchone()[0]
            save_options(pid,labels,0,None)
        flash("已导入为新草稿，请检查图片链接后发布。")
        return redirect(f"/write/{pid}")

    @app.post("/studio/category")
    def rename_category():
        source = request.form["source"].strip()
        target = request.form["target"].strip()
        if not source or not 1<=len(target)<=18:
            abort(400)
        with g.db:
            g.db.execute("BEGIN IMMEDIATE")
            result = g.db.execute("""UPDATE posts SET category=?,updated_at=?
                WHERE category=? AND trashed IS NULL""",(target,datetime.now(ZONE).isoformat(),source))
        flash(f"已更新 {result.rowcount} 篇文章的分类。")
        return redirect("/studio#articles")
