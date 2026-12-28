import re
import tempfile
import unittest
from pathlib import Path

import blog
import storage
from tests.base import DatabaseTest


class CommunityTests(DatabaseTest):
    def setup_case(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        path = Path(folder.name)
        self.app = self.app_for(path, web=True)
        self.app.testing = True
        self.db = storage.Connection(self.pool)
        self.addCleanup(self.db.close)
        self.guest = self.app.test_client()
        self.member = self.app.test_client()
        self.admin = self.app_for(path, editor=True).test_client()
        self.pwd = "passphrase-for-test"
        with self.db:
            self.db.execute("INSERT INTO members(name,password,version) VALUES(%s,%s,%s)",
                            ("枫",blog.generate_password_hash(self.pwd),"legacy"))
        self.post(self.member, "/signin", name="枫", password=self.pwd)

    def post(self, client, url, **data):
        token = re.search('data-token="(.*?)"',client.get("/guestbook").text)[1]
        return client.post(url, data=dict(csrf=token, **data))

    def comment(self, client, body, reply=0, pid=0):
        return self.post(client, "/comments", post=pid, content=body, reply=reply, nickname="远山")

    def test_thread(self):
        self.comment(self.member,"早上好")
        self.comment(self.guest,"你好",1)
        self.comment(self.admin,"欢迎",2)
        self.comment(self.member,"谢谢",3)
        self.assertEqual([tuple(x) for x in self.db.execute(
            "SELECT root_id,reply_to_id FROM comments ORDER BY id")],
            [(None,None),(1,1),(1,2),(1,3)])
        self.assertIn("回复 @远山",self.guest.get("/guestbook").text)
        self.assertIn("你好",self.member.get("/me").text)
        self.assertIn("谢谢",self.admin.get("/me").text)
        self.assertEqual(self.post(self.member,"/comments/2/like").json["count"],1)
        self.assertEqual(self.post(self.member,"/comments/2/like").json["count"],0)
        for i in range(13):
            self.comment(self.admin,f"新帖{i}")
        self.assertIn("早上好",self.guest.get("/comments/4",follow_redirects=True).text)
        self.post(self.admin,"/admin/comments",action="hidden",id=1)
        self.assertEqual(self.guest.get("/comments/4").status_code,404)
        self.assertNotIn("你好",self.member.get("/me").text)
        self.post(self.admin,"/admin/comments",action="live",id=1)
        self.assertIn("你好",self.member.get("/me").text)

    def test_review(self):
        self.comment(self.member,"第一条",pid=1)
        self.comment(self.guest,"参考 https://example.com",1,1)
        self.assertNotIn("example.com",self.guest.get("/post/1").text)
        self.assertNotIn("example.com",self.member.get("/me").text)
        self.assertIn("example.com",self.admin.get("/admin/comments").text)
        self.assertEqual(self.post(self.member,"/admin/comments",action="live",id=2).status_code,403)
        self.post(self.admin,"/admin/comments",action="live",id=2)
        self.assertIn("example.com",self.member.get("/me").text)
        self.assertIn("example.com",self.guest.get("/post/1").text)
        self.comment(self.guest,"跨主题",1,2)
        self.assertNotIn("跨主题",self.guest.get("/post/2").text)
        with self.db:
            self.db.execute("UPDATE posts SET published=false WHERE id=1")
        self.assertEqual(self.comment(self.guest,"草稿",pid=1).status_code,404)
        self.assertNotIn("example.com",self.member.get("/me").text)
        self.assertEqual(self.guest.get("/comments/1").status_code,404)
        with self.db:
            self.db.execute("DELETE FROM posts WHERE id=1")
        self.assertEqual(self.db.execute("SELECT count(*) FROM comments").fetchone()[0],0)

    def test_user(self):
        self.assertIn("枫", self.member.get("/me").text)
        self.post(self.member,"/signout")
        self.assertEqual(self.member.get("/me").status_code,302)
        self.post(self.member,"/signin",name="枫",password=self.pwd)
        self.assertIn("枫", self.member.get("/me").text)
        self.post(self.admin,"/admin/comments",action="settings",keywords="广告",all="on")
        self.comment(self.guest,"访客留言")
        self.comment(self.member,"成员留言")
        self.assertNotIn("成员留言",self.guest.get("/guestbook").text)
        self.assertEqual(self.db.execute("SELECT count(*) FROM comments").fetchone()[0],1)
        self.assertIn("成员留言",self.admin.get("/admin/comments").text)
        self.assertEqual(self.guest.post("/comments").status_code,403)


    def test_square_and_approval(self):
        self.post(self.member,"/submit",title="春游",content="山林游记")
        self.assertNotIn("春游",self.guest.get("/square").text)
        self.assertIn("春游",self.admin.get("/admin/entries").text)
        self.assertEqual(self.post(self.member,"/admin/entries",id=1,action="accept").status_code,403)
        self.post(self.admin,"/admin/entries",id=1,action="accept")
        self.assertIn("春游",self.guest.get("/square").text)
        self.assertIn("作者 · 枫",self.guest.get("/post/4").text)
        self.assertIn("已发布",self.member.get("/me").text)
        self.post(self.member,"/submit",kind="note",content="今天出门了")
        self.post(self.member,"/submit",kind="note",content="广告 https://example.com")
        self.assertIn("今天出门了",self.guest.get("/square").text)
        self.assertNotIn("example.com",self.guest.get("/square").text)
        with self.db:
            self.db.execute("INSERT INTO members(name,password,version) VALUES(%s,%s,%s)",
                            ("林",blog.generate_password_hash(self.pwd),"fresh"))
        self.post(self.guest,"/signin",name="林",password=self.pwd)
        self.assertNotIn("今天出门了",self.guest.get("/square?feed=following").text)
        self.post(self.guest,"/people/1/follow",action="follow")
        self.assertIn("今天出门了",self.guest.get("/square?feed=following").text)
        self.assertIn("林 关注了你",self.member.get("/me").text)
        self.post(self.guest,"/people/1/follow",action="unfollow")
        self.assertNotIn("今天出门了",self.guest.get("/square?feed=following").text)


    def test_message_pages(self):
        with self.db:
            self.db.executemany("INSERT INTO alerts(member_id,stamp,message,link) VALUES(1,'2026-01-01',%s,'/me')",
                                [(f"notice-{i:03}",) for i in range(55)])
        self.assertIn("notice-000",self.member.get("/me?page=3").text)
        self.post(self.member,"/me/read",message=[f"alert-{i}" for i in range(36,56)])
        self.assertEqual(self.db.execute("SELECT sum(seen::int) FROM alerts").fetchone()[0],20)


    def test_manage_content(self):
        self.comment(self.member,"旧内容")
        self.comment(self.guest,"保留对话",1)
        self.assertEqual(self.post(self.member,"/mine/comment/2",action="delete").status_code,404)
        self.post(self.member,"/mine/comment/1",action="edit",content="新内容")
        self.assertIn("新内容",self.guest.get("/guestbook").text)
        self.post(self.member,"/mine/comment/1",action="delete")
        self.assertIn("保留对话",self.guest.get("/guestbook").text)
        self.assertNotIn("新内容",self.guest.get("/guestbook").text)
        self.post(self.member,"/submit",title="待审",content="第一版")
        self.post(self.member,"/mine/note/1",action="edit",title="新版",content="修改正文")
        self.assertIn("修改正文",self.member.get("/submit").text)
        self.post(self.member,"/mine/note/1",action="delete")
        self.assertNotIn("修改正文",self.admin.get("/admin/entries").text)

    def test_reports_and_notes(self):
        self.comment(self.guest,"待处理")
        self.post(self.member,"/report/comment/1",reason="无关广告")
        self.assertIn("无关广告",self.admin.get("/admin/reports").text)
        self.post(self.admin,"/admin/reports",action="hide",id=1)
        self.assertNotIn("待处理",self.guest.get("/guestbook").text)
        self.post(self.member,"/submit",kind="note",content="短动态")
        self.post(self.member,"/notes/1",action="reply",content="https://example.com")
        self.assertNotIn("example.com",self.guest.get("/notes/1").text)
        self.post(self.admin,"/admin/reports",id=1,action="live")
        self.assertIn("example.com",self.guest.get("/notes/1").text)
        self.assertIn("粉丝列表",self.guest.get("/people/1/followers").text)
        self.post(self.member,"/mine/note/1",action="delete")
        self.assertEqual(self.guest.get("/notes/1").status_code,404)


    def test_reading(self):
        with self.db:
            self.db.execute("UPDATE posts SET published=false,title='隐藏草稿' WHERE id=2")
            for i in range(9):
                self.db.execute("""INSERT INTO posts(title,body,summary,category,created,updated_at,published_at,published,cover)
                    VALUES(%s,'text','sum','随笔','2026-01-01','2026-01-01','2026-01-01',true,'forest')""",(f"分页{i}",))
        home = self.guest.get("/?q=分页")
        self.assertIn("下一页",home.text)
        self.assertEqual(home.text.count('class="card"'),7)
        self.assertEqual(self.guest.get("/?q=分页&page=2").text.count('class="card"'),2)
        self.assertNotIn("隐藏草稿",self.guest.get("/post/1").text)
        self.assertIn("1 次阅读",self.guest.get("/post/1").text)


    def test_schedule_tags_and_exchange(self):
        import io
        from publishing import release_due
        fields = dict(title="待定时",category="音乐",summary="简述",cover="lake",body="正文备份",
                      tags="林木，标签 林木",pinned="1",due="2099-08-10T12:10",action="schedule")
        self.assertEqual(self.post(self.admin,"/write",**fields).status_code,302)
        self.assertIn("2099-08-10 12:10",self.admin.get("/studio").text)
        self.assertNotIn("林木",self.guest.get("/").text)
        self.assertNotIn("待定时",self.guest.get("/feed.xml").text)
        self.assertEqual(self.guest.get("/post/4").status_code,404)
        self.assertEqual(release_due(self.db,"2099-08-10T12:09:59+08:00"),0)
        for count in [1,0]:
            self.assertEqual(release_due(self.db,"2099-08-10T12:10:00+08:00"),count)
        self.assertIn("置顶",self.guest.get("/?tag=标签").text)
        self.assertEqual(self.guest.get("/?tag=林木").text.count('class="card"'),1)
        self.assertNotIn("待定时",self.guest.get("/?tag=无").text)
        path = "/studio/export/4.md"
        self.assertEqual(self.guest.get(path).status_code,302)
        exported = self.admin.get(path)
        self.assertEqual(exported.status_code,200)
        dest = self.post(self.admin,"/studio/import",source=(io.BytesIO(exported.data),"new.md"))
        self.assertEqual(dest.location,"/write/5")
        edit = self.admin.get(dest.location).text
        for s in ["林木","待定时","正文备份","音乐"]:
            self.assertIn(s,edit)
        self.assertEqual(self.guest.get("/post/5").status_code,404)
        self.post(self.admin,"/studio/category",source="音乐",target="乐曲")
        self.assertIn("乐曲",self.guest.get("/post/4").text)
        self.assertIn("乐曲",self.admin.get("/write/5").text)

    def test_schedule_cancellation(self):
        from publishing import release_due
        fields = dict(title="排期",category="文章",summary="摘要",cover="lake",body="正文")
        self.assertEqual(self.post(self.admin,"/write",**fields,action="schedule",due="2001-10-10T10:00").status_code,400)
        for pid in [4,5]:
            self.post(self.admin,"/write",**fields,action="schedule",due="2099-10-10T10:00")
            self.post(self.admin,f"/write/{pid}",**fields,action="draft" if pid==4 else "delete")
        self.post(self.admin,"/studio/restore/5")
        self.assertEqual(release_due(self.db,"2100-01-01T00:00:00+08:00"),0)
        self.assertNotIn("排期",self.guest.get("/").text)


    def test_note_photos(self):
        from io import BytesIO
        url = "/notes/1/photo.jpg"
        self.post(self.member,"/submit",kind="note",content="山景",photo=(BytesIO(b"invalid"),"x.jpg"))
        self.assertNotIn("山景",self.member.get("/submit").text)
        self.post(self.member,"/submit",kind="note",content="山景",
                  photo=(BytesIO(Path("static/lake.webp").read_bytes()),"lake.webp"))
        self.assertIn(url,self.admin.get("/admin/entries").text)
        self.assertIn(url,self.member.get("/submit").text)
        self.assertEqual(self.guest.get(url).status_code,404)
        self.assertEqual(self.admin.get(url).mimetype,"image/jpeg")
        self.post(self.admin,"/admin/entries",action="accept",id=1)
        self.assertIn(url,self.guest.get("/square").text)
        self.assertIn(url,self.guest.get("/notes/1").text)
        self.assertEqual(self.guest.get(url).mimetype,"image/jpeg")
        self.post(self.admin,"/admin/entries",action="reject",id=1)
        self.assertEqual(self.guest.get(url).status_code,404)
        self.post(self.member,"/mine/note/1",action="delete")
        self.assertEqual(self.admin.get(url).status_code,404)

    def test_member_profile_and_folders(self):
        from io import BytesIO
        self.post(self.member,"/me/profile",name="枫",bio="",
                  background=(BytesIO(Path("static/lake.webp").read_bytes()),"lake.webp"))
        self.assertIn("/people/1/cover.jpg",self.guest.get("/people/1").text)
        self.assertEqual(self.guest.get("/people/1/cover.jpg").mimetype,"image/jpeg")
        self.post(self.member,"/me/profile",name="枫",bio="",remove_cover="on")
        self.assertEqual(self.guest.get("/people/1/cover.jpg").status_code,404)
        self.post(self.member,"/favorite/1")
        self.post(self.member,"/favorite/1",action="move",folder="风景")
        self.assertIn("风景 · 1",self.member.get("/me").text)
        self.post(self.member,"/favorite/1",action="remove")
        self.assertNotIn("风景 · 1",self.member.get("/me").text)

    def test_login_destination(self):
        for dest,expected in [("/square?page=2","/square?page=2"),("/notes/3","/notes/3"),
                              ("//example.org","/me"),("/admin","/me")]:
            response=self.post(self.app.test_client(),"/signin?next="+dest,name="枫",password=self.pwd)
            self.assertEqual(response.location,expected)
