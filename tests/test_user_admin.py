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
