"""Shared image library for the editor and public article covers."""
from datetime import datetime, timezone
from io import BytesIO
import re
import secrets

from flask import abort, g, url_for
from PIL import Image, ImageOps

BUILTINS = {"forest":"松林", "sunset":"落日", "lake":"湖泊"}
MEDIA = re.compile(r"/media/([a-f0-9]{32})")


def cover_url(cover, external=False):
    if cover in BUILTINS:
        return url_for("static", filename=cover+".webp", _external=external)
    match = MEDIA.fullmatch(cover or "")
    if match:
        return url_for("image", key=match[1], _external=external)
    return url_for("static", filename="forest.webp", _external=external)


def exists(cover):
    if cover in BUILTINS:
        return True
    match = MEDIA.fullmatch(cover)
    return bool(match and g.db.execute("SELECT 1 FROM images WHERE key=%s", (match[1],)).fetchone())


def lock_cover(cover):
    g.db.lock()
    if not exists(cover):
        abort(400, "封面不存在，请重新选择。")


def save_image(upload, optimize):
    raw = upload.read()
    with Image.open(BytesIO(raw), formats=("JPEG","PNG","WEBP")) as source:
        if source.width * source.height > 24000000 or getattr(source,"is_animated",False):
            raise ValueError("仅支持 2400 万像素以内的静态图片。")
        source.load()
        width,height = source.size
        mime = Image.MIME[source.format]
        if optimize:
            photo = ImageOps.exif_transpose(source)
            photo.thumbnail((2048,2048), Image.Resampling.LANCZOS)
            photo = photo.convert("RGBA" if photo.has_transparency_data else "RGB")
            width,height = photo.size
            buffer = BytesIO()
            photo.save(buffer,format="WEBP",quality=86)
            raw,mime = buffer.getvalue(),"image/webp"
    key = secrets.token_hex(16)
    filename = re.split(r"[/\\]",upload.filename or "")[-1].replace("\x00","")[:120] or "图片"
    with g.db:
        g.db.lock()
        present=g.db.execute("SELECT key FROM images WHERE content=%s LIMIT 1",(raw,)).fetchone()
        if present:
            return url_for("image",key=present[0])
        g.db.execute("INSERT INTO images VALUES(%s,%s,%s)",(key,mime,raw))
        g.db.execute("INSERT INTO image_info VALUES(%s,%s,%s,%s,%s)",
                     (key,filename,width,height,datetime.now(timezone.utc).isoformat()))
    return url_for("image",key=key)
