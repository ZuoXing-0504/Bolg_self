"""Bound the decoded image and store only resized pixels, without EXIF."""
from io import BytesIO
from threading import Lock

from flask import abort
from PIL import Image, ImageOps

decode_lock = Lock()


def picture(file, size, *, crop=False):
    if not file:
        return None
    raw = file.read(4 * 1024 * 1024 + 1)
    if len(raw) > 4 * 1024 * 1024:
        abort(413)
    try:
        with decode_lock, Image.open(BytesIO(raw), formats=["JPEG","PNG","WEBP"]) as source:
            if source.width * source.height > 12_000_000:
                raise ValueError()
            source.thumbnail(size if not crop else (1600,1600))
            image = ImageOps.exif_transpose(source).convert("RGB")
            if crop:
                image = ImageOps.fit(image, size)
            out = BytesIO()
            image.save(out, "JPEG", quality=85)
            return out.getvalue()
    except (ValueError, OSError, SyntaxError, Image.DecompressionBombError):
        raise ValueError("请选择 1200 万像素以内的 JPG、PNG 或 WebP 图片。") from None
