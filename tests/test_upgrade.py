import tempfile
import unittest
from pathlib import Path
import blog
import storage
from tests.base import DatabaseTest


class Upgrades(DatabaseTest):
    def setup_case(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.path = Path(tmp.name)
        self.app = self.app_for(self.path,editor=True)
        self.app.testing = True
        self.client = self.app.test_client()
        self.client.get("/studio")
        with self.client.session_transaction() as s:
            self.csrf = s["csrf"]
        self.db = storage.Connection(self.pool)
        self.addCleanup(self.db.close)

    def post(self,url,**data):
        return self.client.post(url,data=dict(csrf=self.csrf,**data))

    def test_dates_key_and_replies(self):
        self.assertEqual(self.app_for(self.path).secret_key,self.app.secret_key)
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


    def test_panel(self):
        guest = self.app_for(self.path,web=True).test_client()
        guest.get("/")
        self.assertIn("今日浏览",self.client.get("/studio").text)
        self.assertEqual(self.db.execute("SELECT hits FROM visits").fetchone()[0],1)
        with self.db:
            self.db.execute("INSERT INTO images VALUES('abc','image/png',%s)",(b'blob',))
            self.db.execute("UPDATE site SET bio='/media/abc'")
        self.assertIn("已引用",self.client.get("/studio/files").text)
        self.assertEqual(self.post("/studio/files/abc/remove").status_code,409)
        self.post("/write/1",action="delete")
        self.assertIn("文章移入回收站",self.client.get("/studio/logs").text)


    def test_robots_and_public_sitemap(self):
        from urllib.robotparser import RobotFileParser
        from xml.etree import ElementTree
        reader = self.app_for(self.path, web=True).test_client()
        origin = "https://blog.example.org"
        response = reader.get("/robots.txt", base_url=origin)
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.mimetype, "text/plain")
        rules = RobotFileParser()
        rules.parse(response.text.splitlines())
        self.assertEqual(rules.site_maps(), [origin + "/sitemap.xml"])
        sitemap = reader.get("/sitemap.xml", base_url=origin)
        urls = [loc.text for loc in ElementTree.fromstring(sitemap.data).iterfind(".//{*}loc")]
        self.assertIn(origin + "/post/1", urls)
        for url in urls + [origin + p for p in ("/static/style.css", "/media/abc", "/feed.xml")]:
            self.assertTrue(rules.can_fetch("Googlebot", url), url)
        for path in ("/admin/login", "/studio", "/write/1", "/submit", "/report/note/1", "/me/profile"):
            self.assertFalse(rules.can_fetch("Baiduspider", origin + path), path)

    def test_feeds_and_reader(self):
        from xml.etree import ElementTree
        self.post("/write/1",action="draft",title="Private",category="a",cover="lake",body="a",summary="b")
        reader = self.app_for(self.path,web=True).test_client()
        for link in ["/sitemap.xml","/feed.xml"]:
            data = reader.get(link)
            ElementTree.fromstring(data.data)
            self.assertNotIn("/post/1",data.text)
        html,toc = blog.reading.article("## One\n\n```python\nprint(1)\n```")
        self.assertIn("section-1",html)
        self.assertIn("<span",html)
        self.assertEqual(len(toc),1)


    def test_draft_slots(self):
        data=dict(title="one",body="A",category="a",summary="a",cover="lake")
        for token in ["a"*32,"b"*32]:
            self.assertTrue(self.post("/write/autosave/0",workspace=token,**data).json["ok"])
        self.post("/write",workspace="a"*32,action="draft",**data)
        self.assertEqual(self.db.execute("SELECT token FROM workspaces").fetchone()[0],"b"*32)
        self.assertEqual(self.post("/write/1",base="old",**data).status_code,409)


    def test_cover_library(self):
        from io import BytesIO
        from PIL import Image
        guest = self.app_for(self.path,web=True).test_client()
        self.assertEqual(guest.get("/studio/files?pick=1").status_code,302)
        self.assertEqual(guest.post("/upload").status_code,403)
        self.assertEqual(self.post("/upload",purpose="cover",image=(BytesIO(b"bad"),"bad.jpg")).status_code,400)
        data = BytesIO()
        Image.new("RGB",(2200,1100),"navy").save(data,"PNG")
        data.seek(0)
        url = self.post("/upload",purpose="cover",image=(data,"松林.png")).json["url"]
        key = url.split("/")[-1]
        self.assertEqual(self.client.get(url).mimetype,"image/webp")
        self.assertIn("2048 × 1024",self.client.get("/studio/files").text)
        self.assertEqual(self.client.get("/studio/files?pick=1&q=松林").json["items"][0]["url"],url)
        self.assertEqual(guest.get(url).status_code,404)
        self.assertIn(url,self.client.get("/write?cover="+url).text)
        fields = dict(title="封面测试",body="正文",summary="摘",category="测试",cover=url)
        path = "/studio/files/"+key+"/remove"
        self.post("/write/autosave/0",workspace="b"*32,**fields)
        self.assertEqual(self.post(path).status_code,409)
        self.assertIn(url,self.client.get("/write?workspace="+"b"*32).text)
        self.post("/write",action="draft",workspace="b"*32,**fields)
        self.assertEqual(guest.get(url).status_code,404)
        self.post("/write/4",action="publish",**fields)
        self.assertEqual(guest.get(url).status_code,200)
        self.assertIn(url,guest.get("/").text)
        self.assertIn("http://localhost"+url,guest.get("/post/4").text)
        self.assertEqual(self.post(path).status_code,409)
        md = self.client.get("/studio/export/4.md").data
        self.post("/studio/import",source=(BytesIO(md),"file.md"))
        self.assertIn(url,self.client.get("/write/5").text)
        fields["cover"] = "lake"
        self.post("/write/4",action="publish",**fields)
        self.assertEqual(guest.get(url).status_code,404)
        self.post("/write/5",action="draft",**fields)
        self.assertEqual(self.post(path).status_code,409)
        fields["cover"] = "/media/"+"f"*32
        self.assertEqual(self.post("/write",action="publish",**fields).status_code,400)

    def test_library_removal(self):
        from io import BytesIO
        blob = Path("static/lake.webp").read_bytes()
        url = self.post("/upload",purpose="cover",image=(BytesIO(blob),"lake.webp")).json["url"]
        key = url.split("/")[-1]
        self.assertEqual(self.post(f"/studio/files/{key}/remove").status_code,302)
        self.assertEqual(self.client.get(url).status_code,404)
        self.assertEqual(self.db.execute("SELECT count(*) FROM image_info").fetchone()[0],0)
