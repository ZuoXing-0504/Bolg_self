"""Native PostgreSQL archives. Secrets go to libpq via the child environment."""
from datetime import datetime
import os
from pathlib import Path
import subprocess
import tempfile
from sqlalchemy.engine import make_url
import storage

ROOT = Path(__file__).resolve().parent/"backups"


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
        import shutil
        stream = tempfile.TemporaryFile()
        with path.open("rb") as source:
            shutil.copyfileobj(source,stream)
        stream.seek(0)
        return stream


def create():
    ROOT.mkdir(mode=0o700,exist_ok=True)
    dest = ROOT / datetime.now().strftime("manual-%Y%m%d-%H%M%S.dump")
    dump(dest)
    return dest
