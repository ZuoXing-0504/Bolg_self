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
