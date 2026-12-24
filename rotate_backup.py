"""Daily SQLite snapshots. Only this job's own files are rotated."""
import os
import subprocess
from pathlib import Path
from datetime import datetime, timedelta
import shutil
import blog


def rotate(folder, stamp, suffix=".sqlite3"):
    keep = set()
    for path in sorted(folder.glob("daily-????????"+suffix), reverse=True):
        day = datetime.strptime(path.stem[6:], "%Y%m%d")
        week = day.isocalendar()[:2]
        if day >= stamp - timedelta(days=7):
            continue
        if day >= stamp - timedelta(weeks=5) and week not in keep:
            keep.add(week)
        else:
            path.unlink()


def run():
    os.umask(0o077)
    url = blog.database_url()
    file = blog.backup(url=url)
    stamp = datetime.now()
    daily = file.with_name(stamp.strftime("daily-%Y%m%d.sqlite3"))
    file.replace(daily)
    outputs = [daily]
    if url:
        from sqlalchemy.engine import make_url
        db = make_url(url)
        env = os.environ.copy()
        for key, value in [("PGUSER",db.username),("PGPASSWORD",db.password),("PGHOST",db.host),("PGPORT",db.port)]:
            if value:
                env[key] = str(value)
        native = daily.with_suffix(".dump")
        tmp = native.with_suffix(".dump.part")
        subprocess.run(["pg_dump","-Fc","-f",str(tmp),db.database],env=env,check=True)
        subprocess.run(["pg_restore","--list",str(tmp)],stdout=subprocess.DEVNULL,check=True)
        tmp.replace(native)
        outputs.append(native)
    if destination := os.getenv("FOLIO_BACKUP_MOUNT"):
        folder = Path(destination)
        if not folder.is_mount():
            raise RuntimeError("备份目标必须是已挂载的独立文件系统")
        for output in outputs:
            temp = folder / (output.name + ".part")
            shutil.copyfile(output, temp)
            temp.replace(folder / output.name)
    for output in outputs:
        rotate(daily.parent,stamp,output.suffix)


if __name__ == "__main__":
    marker = blog.ROOT/"backups"/"failed"
    marker.parent.mkdir(exist_ok=True)
    try:
        run()
        marker.unlink(missing_ok=True)
    except Exception:
        marker.touch()
        raise
