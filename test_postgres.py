"""Integration tests require a new empty PostgreSQL database per run."""
import os
import re
import tempfile
import unittest
from pathlib import Path
import blog
import postgres_store


@unittest.skipUnless(os.getenv("FOLIO_TEST_URL"),"requires an isolated PostgreSQL database")
class Migration(unittest.TestCase):
    def test_roundtrip(self):
        url = os.environ["FOLIO_TEST_URL"]
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder)/"source.db"
            blog.initialize(path)
            db = blog.connect(path)
            password = "local-only-demo-pass"
            hashed = blog.generate_password_hash(password)
            blog.set_password(db,hashed,False)
            with db:
                db.execute("INSERT INTO members(name,password,version) VALUES(?,?,?)",("小林",hashed,"test"))
                db.execute("UPDATE members SET joined=NULL WHERE name='小林'")
                db.execute("INSERT INTO images VALUES(?,?,?)",("demo","image/jpeg",b"pngdata"))
                db.execute("INSERT INTO comments(post_id,author,blogger,content,created,state) VALUES(1,'小林',0,'首发','2026-10-10','live')")
            db.close()
            counts = postgres_store.import_sqlite(path,url)
            self.assertEqual(counts["posts"],3)
            with self.assertRaises(RuntimeError):
                postgres_store.import_sqlite(path,url)
            app = blog.create_app(path,web=True,url=url)
            app.testing = True
            self.addCleanup(app.extensions["folio_database"].dispose)
            client = app.test_client()
            def post(link,**fields):
                page = client.get("/guestbook")
                token = re.search('data-token="(.*?)"',page.text)[1]
                return client.post(link,data=dict(csrf=token,**fields))
            for link in ("/","/feed.xml","/sitemap.xml","/about","/archive","/post/1","/guestbook"):
                self.assertEqual(client.get(link).status_code,200)
            self.assertEqual(post("/signin",name="小林",password=password).location,"/me")
            self.assertTrue(post("/favorite/1").location)
            self.assertTrue(post("/comments",post=1,reply=1,content="你好").location)
            self.assertTrue(post("/comments/2/like").json["liked"])
            self.assertEqual(client.get("/me").status_code,200)
            post("/submit",kind="note",content="test-note")
            self.assertIn("test-note",client.get("/square").text)
            post("/notes/1",action="like")
            post("/notes/1",action="reply",content="note-reply")
            self.assertIn("note-reply",client.get("/notes/1").text)
            post("/signout")
            post("/admin/login",username="admin",password=password)
            for link in ("/studio","/admin/reports","/studio/files","/admin/users","/admin/comments","/admin/users/1"):
                self.assertEqual(client.get(link).status_code,200)
            from io import BytesIO
            blob = Path("static/lake.webp").read_bytes()
            cover = post("/upload",image=(BytesIO(blob),"lake.webp"),purpose="cover").json["url"]
            self.assertEqual(client.get("/studio/files?pick=1").json["items"][0]["url"],cover)
            token = "a"*32
            self.assertEqual(post("/write/autosave/0",workspace=token,title="new",category="a",summary="s",
                                  body="content",tags="tag",cover=cover).status_code,200)
            self.assertIn('value="tag"',client.get("/write?workspace="+token).text)
            self.assertEqual(post("/write",workspace=token,title="new",category="a",summary="s",body="content",
                                  action="schedule",due="2099-01-01T12:00",cover=cover,
                                  pinned="1",tags="tag").location,"/studio#articles")
            import publishing
            connection = postgres_store.database(url)()
            try:
                self.assertEqual(publishing.release_due(connection,"2099-01-01T12:00:00+08:00"),1)
            finally:
                connection.close()
                connection.pool.dispose()
            self.assertIn("置顶",client.get("/?tag=tag").text)
            response = post("/admin/backup")
            dest = Path(folder)/"back.db"
            dest.write_bytes(response.data)
            response.close()
            db = blog.connect(dest)
            self.assertEqual(db.execute("PRAGMA integrity_check").fetchone()[0],"ok")
            self.assertEqual(db.execute("SELECT count(*) FROM posts").fetchone()[0],4)
            self.assertEqual(db.execute("SELECT content FROM images WHERE key='demo'").fetchone()[0],b"pngdata")
            self.assertEqual(db.execute("SELECT count(*) FROM admin").fetchone()[0],0)
            self.assertEqual(db.execute("SELECT count(*) FROM comments").fetchone()[0],2)
            self.assertIsNone(db.execute("SELECT joined FROM members WHERE name='小林'").fetchone()[0])
            with db:
                db.execute("INSERT INTO members(name,password,version) VALUES('新人',?,?)", (hashed,"new"))
                self.assertIsNotNone(db.execute("SELECT joined FROM members WHERE name='新人'").fetchone()[0])
            db.close()


            restored = blog.create_app(dest,web=True).test_client()
            self.assertIn("test-note",restored.get("/square").text)
            self.assertIn("new",restored.get("/post/4").text)
            self.assertIn(cover,restored.get("/").text)
            self.assertEqual(restored.get(cover).status_code,200)
