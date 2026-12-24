import tempfile
import unittest
from pathlib import Path
import blog


class Upgrades(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.path = Path(tmp.name)/"blog.sqlite3"
        self.app = blog.create_app(self.path,editor=True)
        self.app.testing = True
        self.client = self.app.test_client()
        self.client.get("/studio")
        with self.client.session_transaction() as s:
            self.csrf = s["csrf"]
        self.db = blog.connect(self.path)
        self.addCleanup(self.db.close)

    def post(self,url,**data):
        return self.client.post(url,data=dict(csrf=self.csrf,**data))

    def test_dates_key_and_replies(self):
        self.assertEqual(blog.create_app(self.path).secret_key,self.app.secret_key)
        old = self.db.execute("SELECT published_at FROM posts WHERE id=1").fetchone()[0]
        for action in ("draft","publish"):
            self.post("/write/1",action=action,title="title",category="a",cover="lake",body="a",summary="b")
        self.assertEqual(self.db.execute("SELECT published_at FROM posts WHERE id=1").fetchone()[0],old)
        for i in range(11):
            self.post("/comments",post=0,reply=int(i>0),content=f"comment-{i}")
        self.assertNotIn("comment-5",self.client.get("/guestbook").text)
        self.assertIn("comment-5",self.client.get("/comments/1/replies?start=4").text)
        self.assertIn("comment-10",self.client.get("/comments/11",follow_redirects=True).text)


    def test_versions(self):
        data = dict(title="自动保存",body="## 草稿",category="技术",cover="lake",summary="概要")
        self.assertTrue(self.post("/write/autosave/1",**data).json["ok"])
        self.assertIn("自动保存",self.client.get("/write/1?recover=1").text)
        self.assertIn("<h2>",self.post("/write/preview",**data).json["html"])
        self.post("/write/1",action="publish",**data)
        self.assertIn("历史版本",self.client.get("/write/1").text)
        self.post("/write/1",action="delete")
        self.assertIn("自动保存",self.client.get("/studio/trash").text)
        self.post("/studio/restore/1")
        self.assertEqual(self.db.execute("SELECT published FROM posts WHERE id=1").fetchone()[0],0)
