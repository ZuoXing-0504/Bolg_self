"""Clock for scheduled posts and the daily snapshot."""
from datetime import datetime
import logging
from pathlib import Path
import time

import publish_due
import snapshots
import storage
import penalties

def main():
    pool = storage.engine()
    while True:
        now = datetime.now(snapshots.ZONE)
        try:
            count = publish_due.run(pool)
            if now.minute==20:
                penalties.cleanup(pool)
            if count:
                print("Published", count)
            Path("/tmp/scheduler-ok").touch()
        except Exception:
            logging.exception("Publishing failed")
        if snapshots.due(now):
            try:
                print("Backup", snapshots.daily(now))
            except Exception:
                logging.exception("Backup failed")
        time.sleep(60-time.time()%60)


if __name__=="__main__":
    main()
