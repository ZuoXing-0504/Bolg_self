from datetime import datetime, timedelta
from pathlib import Path
import tempfile
from unittest.mock import patch
import os

import snapshots
from schema import metadata
from tests.base import DatabaseTest


class Recovery(DatabaseTest):
    def test_complete_restore(self):
        with tempfile.TemporaryDirectory() as temp:
            folder = Path(temp)
            offsite = folder/"external"
            offsite.mkdir()
            (offsite/".folio-target").touch()
            with self.pool.begin() as c:
                c.exec_driver_sql("INSERT INTO members(name,password,version) VALUES ('梅','hash','v1')")
                c.exec_driver_sql("INSERT INTO comments(post_id,member_id,author,blogger,content,created,state) VALUES(1,1,'梅',false,'你好',now(),'live')")
                c.exec_driver_sql("INSERT INTO images VALUES ('demo','image/webp',%s)",(Path("static/lake.webp").read_bytes(),))
                c.exec_driver_sql("INSERT INTO entries(member_id,title,content,state,stamp) VALUES(1,'','晴天','live',now())")
                c.exec_driver_sql("INSERT INTO nickname_rules(member_id,mode) VALUES(1,'violation')")
                c.exec_driver_sql("INSERT INTO favorites VALUES(1,1,'待读')")
                c.exec_driver_sql("INSERT INTO note_photos SELECT 1,content FROM images WHERE key='demo'")
                c.exec_driver_sql("INSERT INTO profile_covers SELECT 1,content FROM images WHERE key='demo'")
            now = datetime(2026,12,20,3,15,tzinfo=snapshots.ZONE)
            self.assertFalse(snapshots.due(now-timedelta(seconds=1),folder))
            self.assertTrue(snapshots.due(now,folder))
            with patch.dict(os.environ,FOLIO_OFFSITE=str(offsite)):
                path = snapshots.daily(now,folder)
            self.assertFalse(snapshots.due(now,folder))
            self.assertEqual(path.read_bytes(),(offsite/path.name).read_bytes())
            copy = self.restore_copy(path)
            with self.pool.connect() as original:
                for t in metadata.sorted_tables:
                    self.assertEqual(original.execute(t.select()).all(),copy.conn.execute(t.select()).all(),t.name)
            with self.assertRaises(ValueError):
                snapshots.restore(path,copy.pool.url)
            client = self.app_for(folder,web=True,url=copy.pool.url).test_client()
            self.assertIn("你好",client.get("/post/1").text)
            self.assertIn("违规昵称-001",client.get("/post/1").text)
            with patch("snapshots.shutil.disk_usage") as disk:
                disk.return_value.free = 10
                with self.assertRaises(OSError):
                    snapshots.daily(now,folder)
            self.assertTrue((folder/"failed").exists())
            for i in range(44):
                (folder/(now-timedelta(days=i)).strftime("daily-%Y%m%d.dump")).touch()
            snapshots.prune(folder,now.date())
            self.assertEqual(len(list(folder.glob("*.dump"))),11)


    def test_daily_rotation_keeps_four_weeks(self):
        with tempfile.TemporaryDirectory() as temp:
            folder = Path(temp)
            for day in range(90):
                stamp = datetime(2026,1,1)+timedelta(days=day)
                (folder/stamp.strftime("daily-%Y%m%d.dump")).touch()
                snapshots.prune(folder,stamp.date())
                if day >= 34:
                    ages = [(stamp-datetime.strptime(p.stem,"daily-%Y%m%d")).days
                            for p in folder.glob("daily-*.dump")]
                    self.assertEqual(sorted(a for a in ages if a<7), list(range(7)))
                    self.assertEqual(sorted(a//7 for a in ages if a>=7),[1,2,3,4])
