from tempfile import TemporaryDirectory
import re
from tests.base import DatabaseTest
from werkzeug.security import generate_password_hash


class Safety(DatabaseTest):
    base = "/admin/safety"

    def setup_case(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.admin = self.app_for(temp.name,editor=True).test_client()
        app = self.app_for(temp.name,web=True)
        self.user = app.test_client()
        self.guest = app.test_client()
        with self.pool.begin() as db:
            db.exec_driver_sql("INSERT INTO members(name,password,version) VALUES('山风',%s,'v')",
                               (generate_password_hash("testing-only"),))
        self.post(self.user,"/signin",name="山风",password="testing-only")

    def post(self,client,url,**data):
        token = re.search('data-token="(.*?)"',client.get("/guestbook").text)[1]
        return client.post(url,data=dict(csrf=token,**data))

    def active(self):
        self.assertEqual(self.post(self.admin,self.base,action="observe",mode="active").status_code,302)

    def test_rules(self):
        self.assertIn("观察模式",self.admin.get(self.base).text)
        self.assertEqual(self.post(self.user,self.base,action="observe").status_code,403)
        self.post(self.user,"/submit",kind="note",content="垫付佣金测试")
        self.assertIn("垫付佣金测试",self.guest.get("/square").text)
        self.active()
        for client,path,data in [(self.guest,"/comments",dict(post=0,nickname="官方客服",content="好")),
                                 (self.user,"/submit",dict(title="垫付佣金",content="测试")),
                                 (self.user,"/notes/1",dict(action="reply",content="垫付佣金")),
                                 (self.user,"/me/profile",dict(name="山风",bio="垫付佣金"))]:
            self.assertEqual(self.post(client,path,**data).status_code,422,path)
        self.post(self.user,"/me/profile",name="山风",bio="互粉互赞")
        self.assertNotIn("互粉互赞",self.guest.get("/people/1").text)
        self.assertIn("互粉互赞",self.admin.get(self.base+"/bios").text)
        self.post(self.admin,self.base+"/bios",id=1,action="accept")
        self.assertIn("互粉互赞",self.guest.get("/people/1").text)
        self.post(self.admin,self.base,action="save",term="测试规则",scope="comment",level=3,kind="contains",category=15)
        self.assertEqual(self.post(self.user,"/comments",post=0,content="测试规则").status_code,422)
        self.post(self.user,"/comments",post=0,content="晚安")
        self.assertEqual(self.post(self.user,"/mine/comment/1",action="edit",content="测试规则").status_code,422)
        self.assertIn("晚安",self.guest.get("/guestbook").text)


    def test_import(self):
        from io import BytesIO
        url = self.base+"/library"
        raw = "测试特殊\n测试特殊\n示例导入"
        preview = self.post(self.admin,url,action="preview",file=(BytesIO(raw.encode()),"demo.txt"),category=15)
        self.assertIn("新增 2 条",preview.text)
        self.post(self.admin,url,action="import",raw=raw,category=15)
        self.assertIn("示例导入",self.admin.get(self.base+"/export").text)
        report = self.post(self.admin,url,action="test",scope="comment",sample="測.試特\u200b殊")
        self.assertIn("测试特殊 · 审核",report.text.replace(" · 自定义",""))
        self.post(self.admin,url,action="allow",term="测试特殊用法",scope="comment",override="on")
        report = self.post(self.admin,url,action="test",scope="comment",sample="测试特殊用法")
        self.assertIn("无命中",report.text)
        self.post(self.admin,url,action="rollback",id=1)
        self.assertNotIn("示例导入",self.admin.get(self.base+"/export").text)
        self.assertEqual(self.admin.get(self.base+"/scan").status_code,200)


    def test_penalties(self):
        self.active()
        path = self.base+"/events"
        self.post(self.admin,path,action="limits",limits="1:10")
        self.post(self.user,"/submit",kind="note",content="刷单返利 垫付佣金")
        self.assertIn("会员 #1",self.admin.get(path).text)
        self.post(self.admin,path,action="review",id=1,verdict="违规")
        self.post(self.admin,path,action="review",id=2,verdict="违规")
        with self.pool.connect() as db:
            self.assertEqual(db.exec_driver_sql("SELECT count(*) FROM violations").scalar(),1)
        self.assertEqual(self.post(self.user,"/submit",kind="note",content="正常").status_code,422)
        self.post(self.admin,path,action="review",id=2,verdict="误判")
        self.assertEqual(self.post(self.user,"/submit",kind="note",content="正常").status_code,302)
        for i in range(7):
            result = self.post(self.guest,"/comments",post=0,nickname="小明",content="发言"+str(i))
        self.assertEqual(result.status_code,422)


    def test_queue(self):
        self.active()
        path = self.base+"/queue"
        self.post(self.user,"/submit",kind="note",content="正常")
        self.post(self.user,"/notes/1",action="reply",content="互粉互赞")
        self.post(self.user,"/submit",title="投稿标题",content="稿件正文")
        self.post(self.user,"/me/profile",name="山风",bio="互粉互赞")
        self.post(self.guest,"/comments",post=0,nickname="小明",content="互粉互赞")
        self.post(self.user,"/submit",kind="note",content="互粉互赞")
        self.assertEqual(self.admin.get(self.base+"/overview?days=30").status_code,200)
        self.assertEqual(self.guest.get(path).status_code,302)
        queue = self.admin.get(path)
        self.assertEqual(queue.status_code,200)
        keys = re.findall('name="select" type="checkbox" value="([^"]+)"',queue.text)
        self.assertEqual(len(keys),5)
        self.assertEqual(self.post(self.admin,path,action="approve",select=keys).status_code,302)
        self.assertIn("全部处理完毕",self.admin.get(path).text)
        self.assertIn("稿件正文",self.guest.get("/post/4").text)
        self.assertIn("互粉互赞",self.guest.get("/people/1").text)
        self.assertEqual(self.post(self.admin,path,action="approve",select=keys).status_code,409)
