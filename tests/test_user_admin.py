import re
import tempfile
import unittest
from pathlib import Path

import blog
import storage
from tests.base import DatabaseTest


class UserAdminTests(DatabaseTest):
    def setup_case(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        path = Path(tmp.name)
        self.app = self.app_for(path, web=True)
        self.app.testing = True
        db = storage.Connection(self.pool)
        self.addCleanup(db.close)
        self.password = "local-testing-only"
        hashed = blog.generate_password_hash(self.password)
        blog.set_password(db, hashed, False)
        with db:
            db.executemany("INSERT INTO members(name,email,password,version) VALUES(%s,%s,%s,%s)",
                           [("山雀","bird@example.org",hashed,"one"),("小河",None,hashed,"two")])
        self.admin = self.app.test_client()
        self.member = self.app.test_client()
        self.post(self.admin, "/admin/login", username="admin", password=self.password)
        self.post(self.member, "/signin", name="bird@example.org", password=self.password)

    def post(self, client, url, **data):
        csrf = re.search('data-token="(.*?)"',client.get("/guestbook").text)[1]
        return client.post(url,data=dict(csrf=csrf,**data))

    def test_login_and_list(self):
        client = self.app.test_client()
        html = client.get("/admin/login").text
        self.assertNotIn('value="admin"',html)
        self.assertIn('type="text" name="username"',html)
        self.assertIn('type="password" name="password"',html)
        self.assertEqual(client.get("/admin/users").location, "/admin/login")
        self.assertEqual(self.member.get("/admin/users/1").location, "/admin/login")
        self.assertEqual(self.post(self.member,"/admin/users/1/status",action="disable").status_code,403)
        self.assertEqual(self.admin.post("/admin/users/1/status",data={"action":"disable"}).status_code,403)
        self.assertIn("小河",self.admin.get("/admin/users").text)
        search = self.post(self.admin,"/admin/users",q="BIRD@").text
        self.assertIn("山雀",search)
        self.assertNotIn("小河",search)

    def test_status_and_history(self):
        self.post(self.member,"/comments",post=0,reply=0,content="山里有风")
        self.assertIn("山里有风", self.admin.get("/admin/users/1").text)
        self.assertEqual(self.post(self.admin,"/admin/users/1/status",action="disable").status_code,302)
        self.assertEqual(self.member.get("/me").location, "/signin")
        self.assertIn("山里有风", self.member.get("/guestbook").text)
        self.assertEqual(self.post(self.member,"/signin",name="bird@example.org",
                                   password=self.password).status_code,403)
        self.assertIn("山雀", self.admin.get("/admin/users?state=disabled").text)
        self.post(self.admin,"/admin/users/1/status",action="enable")
        self.assertEqual(self.post(self.member,"/signin",name="bird@example.org",
                                   password=self.password).location,"/me")


    def test_guest_nicknames(self):
        visitor = self.app.test_client()
        self.post(visitor,"/comments",post=0,nickname="River",content="一条留言")
        self.post(self.member,"/comments",post=0,reply=1,content="回复一下")
        path = "/admin/users/nickname/guest/1"
        self.assertIn("River",self.admin.get("/admin/users/guests").text)
        self.assertEqual(self.post(self.member,path,mode="hidden").status_code,403)
        self.assertEqual(self.post(self.admin,path,mode="wrong").status_code,400)
        self.assertEqual(self.post(self.admin,path[:-1]+"2",mode="hidden").status_code,404)
        self.assertEqual(self.post(self.admin,path,mode="violation").status_code,302)
        self.post(visitor,"/comments",post=1,nickname="river",content="后续留言")
        for url in ["/guestbook","/post/1"]:
            page = visitor.get(url).text
            self.assertIn("违规昵称-001",page)
            self.assertNotIn("river",page.lower())
        self.assertIn("回复 @违规昵称-001",visitor.get("/guestbook").text)
        self.assertIn("River",self.admin.get("/admin/comments?state=live").text)
        self.assertIn("违规昵称-001",self.post(self.admin,"/admin/users/guests",q="001").text)
        self.post(self.admin,path,mode="hidden")
        self.assertIn("匿名游客",visitor.get("/guestbook").text)
        self.post(self.admin,path,mode="normal")
        self.assertIn("回复 @River",visitor.get("/guestbook").text)
        self.post(self.admin,path,mode="violation")
        self.assertIn("违规昵称-001",visitor.get("/guestbook").text)
        self.post(visitor,"/comments",post=0,nickname="违规昵称-009",content="不应出现")
        self.assertNotIn("不应出现",visitor.get("/guestbook").text)

    def test_member_nicknames(self):
        other = self.app.test_client()
        self.post(other,"/signin",name="小河",password=self.password)
        self.post(other,"/submit",kind="note",content="山中小记")
        self.post(self.member,"/notes/1",action="reply",content="晴朗")
        self.post(self.member,"/people/2/follow")
        self.post(self.member,"/comments",post=0,content="第一条")
        self.post(self.member,"/submit",kind="note",content="清晨")
        self.post(self.member,"/submit",title="投稿",content="示例文章")
        self.post(self.admin,"/admin/entries",action="accept",id=3)
        path = "/admin/users/nickname/member/1"
        self.assertEqual(self.post(self.admin,path,mode="hidden").status_code,302)
        self.assertIn("匿名用户",other.get("/guestbook").text)
        self.post(self.admin,path,mode="violation")
        self.post(self.member,"/me/profile",name="新昵称",bio="你好")
        self.post(self.member,"/comments",post=1,content="第二条")
        for url in ["/me","/people/1","/people/2/followers","/square","/notes/1","/guestbook","/post/1","/post/4"]:
            page = other.get(url).text
            self.assertIn("违规昵称-001",page,url)
            self.assertNotIn("山雀",page,url)
        self.assertIn("违规昵称-001 评论了你的动态",other.get("/me").text)
        self.assertIn("违规昵称-001 关注了你",other.get("/me").text)
        self.assertIn("山雀",self.post(self.admin,"/admin/users",q="违规昵称-001").text)
        self.post(self.admin,path,mode="normal")
        self.assertIn("山雀",other.get("/post/1").text)
        self.assertIn("山雀",other.get("/me").text)
