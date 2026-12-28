from tests.base import DatabaseTest
from tempfile import TemporaryDirectory


class Frontend(DatabaseTest):
    def setup_case(self):
        folder=TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.client=self.app_for(folder.name,web=True).test_client()

    def test_error_pages(self):
        for path in ["/post/987654","/static/missing.png"]:
            response=self.client.get(path)
            self.assertEqual(response.status_code,404)
            self.assertIn("没有找到这一页",response.text)
        self.assertEqual(self.client.post("/write",headers={"Accept":"application/json"}).status_code,403)
        self.assertIn("文章归档 ·",self.client.get("/archive").text)


    def test_search_and_profile(self):
        from reading import social_links
        self.assertEqual(social_links('[主页](https://example.com "首页")'),[("主页","https://example.com")])
        self.assertFalse(social_links("[普通链接](https://example.com)"))
        self.assertNotIn('<img onerror=',self.client.get('/?q=<img onerror=x>').text)
        self.assertIn('RSS 订阅',self.client.get("/").text)


    def test_sharing(self):
        self.assertEqual(self.client.get("/post/1/qr.png").mimetype,"image/png")
        self.assertEqual(self.client.get("/post/999999/qr.png").status_code,404)
        self.assertIn("沉浸阅读",self.client.get("/post/1").text)


    def test_library_batch(self):
        from io import BytesIO
        from pathlib import Path
        with TemporaryDirectory() as tmp:
            editor=self.app_for(tmp,editor=True).test_client()
            editor.get("/write")
            with editor.session_transaction() as session:
                csrf=session["csrf"]
            def upload():
                return editor.post("/upload",data=dict(csrf=csrf,purpose="cover",
                    image=(BytesIO(Path("static/lake.webp").read_bytes()),"lake.webp"))).json["url"]
            url=upload()
            self.assertEqual(url,upload())
            key=url.split("/")[-1]
            editor.post("/studio/media",data=dict(keys=key,action="label",csrf=csrf,label="风景"))
            self.assertIn("lake.webp",editor.get("/studio/files?q=风景").text)
            editor.post("/studio/media",data=dict(keys=key,action="remove",csrf=csrf))
            self.assertEqual(editor.get(url).status_code,404)
