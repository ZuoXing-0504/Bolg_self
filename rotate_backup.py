"""Daily SQLite snapshots. Only this job's own files are rotated."""
import os
from pathlib import Path
from datetime import datetime, timedelta
import shutil
import blog


def rotate(folder, stamp):
    keep = set()
    for path in sorted(folder.glob("daily-????????.sqlite3"), reverse=True):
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
    file = blog.backup(url=os.getenv('FOLIO_DATABASE_URL'))
    stamp = datetime.now()
    daily = file.with_name(stamp.strftime("daily-%Y%m%d.sqlite3"))
    file.replace(daily)
    if destination := os.getenv("FOLIO_BACKUP_MOUNT"):
        folder = Path(destination)
        if not folder.is_mount():
            raise RuntimeError("备份目标必须是已挂载的独立文件系统")
        temp = folder / (daily.name + ".part")
        shutil.copyfile(daily, temp)
        temp.replace(folder / daily.name)
    rotate(daily.parent, stamp)


if __name__ == "__main__":
    run()
