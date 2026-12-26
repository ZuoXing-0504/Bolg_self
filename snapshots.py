"""Native PostgreSQL archives. Secrets go to libpq via the child environment."""
from datetime import datetime, timedelta, time
from zoneinfo import ZoneInfo
import shutil
import os
from pathlib import Path
import subprocess
import tempfile
from sqlalchemy.engine import make_url
import storage

ROOT = Path(os.getenv("FOLIO_BACKUPS",Path(__file__).resolve().parent/"backups"))
ZONE = ZoneInfo("Asia/Shanghai")


def pg_env(target=None):
    url = make_url(target or storage.database_url())
    env = os.environ.copy()
    for key,value in dict(PGHOST=url.host,PGPORT=url.port,PGUSER=url.username,
                          PGPASSWORD=url.password,PGDATABASE=url.database).items():
        if value is not None:
            env[key] = str(value)
    return env


def dump(dest,target=None,redact=False):
    args = ["pg_dump","-Fc","--no-owner","--no-acl","--no-password","--file",str(dest)]
    if redact:
        args += ["--exclude-table-data=public."+t for t in ("admin","signup_codes","mail_events")]
    subprocess.run(args,env=pg_env(target),check=True)
    subprocess.run(["pg_restore","--list",str(dest)],stdout=subprocess.DEVNULL,check=True)


def download(target):
    with tempfile.TemporaryDirectory() as folder:
        path = Path(folder)/"download.dump"
        dump(path,target,True)
        stream = tempfile.TemporaryFile()
        with path.open("rb") as source:
            shutil.copyfileobj(source,stream)
        stream.seek(0)
        return stream



def restore(archive,target):
    dest = make_url(target)
    if not dest.database or not dest.database.replace("_","").isalnum():
        raise ValueError("Specify a dedicated empty database")
    pool = storage.engine(dest)
    try:
        with pool.connect() as conn:
            if conn.exec_driver_sql("SELECT count(*) FROM pg_class WHERE relnamespace='public'::regnamespace").scalar():
                raise ValueError("Refusing to restore over existing objects")
        subprocess.run(["pg_restore","--no-password","--no-owner","--no-acl","--single-transaction",
                        "-d",dest.database,str(archive)],env=pg_env(dest),check=True)
        with pool.connect() as conn:
            if conn.exec_driver_sql("SELECT count(*) FROM site").scalar()!=1:
                raise ValueError("Invalid site data")
    finally:
        pool.dispose()


def prune(folder,today):
    # Newest snapshot per seven-day window after the first seven days.
    weeks = set()
    for path in sorted(folder.glob("daily-????????.dump"),reverse=True):
        try:
            age = (today-datetime.strptime(path.stem,"daily-%Y%m%d").date()).days
        except ValueError:
            continue
        if age<7:
            continue
        week = age//7
        if week>4 or week in weeks:
            path.unlink()
        else:
            weeks.add(week)


def write_archive(folder,name,source=None):
    folder.mkdir(mode=0o700,parents=True,exist_ok=True)
    if shutil.disk_usage(folder).free < max(256*1024**2,2*source.stat().st_size if source else 0):
        raise OSError("Insufficient free space for backup")
    with tempfile.TemporaryDirectory(dir=folder) as tmp:
        dest = Path(tmp)/name
        if source:
            shutil.copyfile(source,dest)
            import filecmp
            if not filecmp.cmp(source,dest,shallow=False):
                raise OSError("Backup copy verification failed")
        else:
            dump(dest)
        dest.chmod(0o600)
        dest.replace(folder/name)
    return folder/name


def create():
    return write_archive(ROOT,datetime.now(ZONE).strftime("manual-%Y%m%d-%H%M%S-%f.dump"))


def daily(stamp=None,folder=ROOT):
    stamp = stamp or datetime.now(ZONE)
    marker = folder/"failed"
    folder.mkdir(mode=0o700,parents=True,exist_ok=True)
    try:
        archive = write_archive(folder,stamp.strftime("daily-%Y%m%d.dump"))
        if os.getenv("FOLIO_OFFSITE"):
            offsite = Path(os.environ["FOLIO_OFFSITE"])
            if not offsite.is_dir() or not (offsite/".folio-target").is_file():
                raise OSError("Backup mount is missing")
            write_archive(offsite,archive.name,archive)
            prune(offsite,stamp.date())
        prune(folder,stamp.date())
        marker.unlink(missing_ok=True)
        return archive
    except Exception as error:
        marker.write_text(stamp.isoformat()+" "+type(error).__name__)
        raise


def due(stamp,folder=ROOT):
    return stamp.time()>=time(3,15) and (
        (folder/"failed").exists() or not (folder/stamp.strftime("daily-%Y%m%d.dump")).exists())


if __name__=="__main__":
    import sys
    if sys.argv[1:] == ["daily"]:
        print(daily())
    elif len(sys.argv)==3 and sys.argv[1]=="restore":
        restore(Path(sys.argv[2]),storage.database_url())
    else:
        raise SystemExit("Use daily or restore FILE")
