#!/bin/bash
set -eu
cd /opt/folio
if ! id -u folio >/dev/null 2>&1; then
    useradd --system --home-dir /opt/folio --shell /usr/sbin/nologin folio
fi
install -d -m 700 -o folio -g folio data
if [ -f data/blog.sqlite3 ]; then
    chown folio:folio data/blog.sqlite3
    chmod 600 data/blog.sqlite3
fi
python3 -m venv --without-pip venv
if [ -d wheels ]; then
    python3 -m pip --python venv install --no-index --find-links wheels -r requirements.txt
else
    python3 -m pip --python venv install -r requirements.txt
fi
runuser -u folio -- venv/bin/python -B -c "import blog; blog.initialize(blog.DATABASE)"
install -d -m 700 -o folio -g folio backups
install -m 644 deploy/folio-backup.* deploy/folio-publish.* deploy/folio.service deploy/folio-renew.* /etc/systemd/system/
systemctl daemon-reload
systemctl enable --now folio-backup.timer folio-publish.timer
systemctl enable folio
systemctl restart folio
