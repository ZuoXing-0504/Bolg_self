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
