import re
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import blog
import storage
from tests.base import DatabaseTest


class EmailTests(DatabaseTest):
    def setup_case(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        path = Path(folder.name)
        self.app = self.app_for(path, web=True)
        self.app.testing = True
        self.db = storage.Connection(self.pool)
        self.addCleanup(self.db.close)
        blog.set_password(self.db,blog.generate_password_hash("test-blog-admin"),False)
        self.admin = self.app.test_client()
        self.client = self.app.test_client()
        self.post(self.admin,"/admin/login",username="admin",password="test-blog-admin")
        fake = patch("mail_signup.smtplib.SMTP_SSL")
        self.smtp = fake.start().return_value
        self.addCleanup(fake.stop)
        self.address = "example@example.org"
        self.data = dict(name="风",email=self.address,password="demo-passphrase",repeat="demo-passphrase")

    def post(self, client, url, **data):
        token = re.search('data-token="(.*?)"',client.get("/guestbook").text)[1]
        return client.post(url,data=dict(csrf=token,**data))

    def issue(self):
        self.assertEqual(self.post(self.admin,"/admin/mail",sender="demo@qq.com",
                                   secret="demotestsecret").status_code,302)
        self.assertNotIn("demotestsecret",self.admin.get("/admin/mail").text)
        self.assertTrue(self.post(self.client,"/register/code",email=self.address).json["sent"])
        message = self.smtp.send_message.call_args.args[0]
        self.assertEqual(message["To"],self.address)
        return re.search(r"[0-9]{6}",message.get_content())[0]

    def test_register_and_login(self):
        self.assertEqual(self.client.get("/admin/mail").location,"/admin/login")
        self.assertEqual(self.post(self.client,"/register/code",email=self.address).status_code,503)
        code = self.issue()
        self.assertEqual(self.post(self.client,"/register/code",email=self.address).status_code,429)
        self.assertIn("失效",self.post(self.app.test_client(),"/register",code=code,**self.data).text)
        self.assertEqual(self.post(self.client,"/register",code=code,**self.data).location,"/me")
        self.assertEqual(self.db.execute("SELECT count(*) FROM signup_codes").fetchone()[0],0)
        self.post(self.client,"/signout")
        self.assertEqual(self.post(self.client,"/signin",name=self.address.upper(),
                                  password=self.data["password"]).location,"/me")
        self.assertIn("风",self.client.get("/me").text)
        self.assertEqual(self.post(self.client,"/admin/mail",action="disable").status_code,403)
        self.post(self.admin,"/admin/mail",action="disable")
        self.assertFalse(self.app.config["SMTP_FILE"].exists())

    def test_backup_and_expiry(self):
        code = self.issue()
        download = self.post(self.admin,"/admin/backup")
        path = self.app.config["SMTP_FILE"].parent / "download.dump"
        path.write_bytes(download.data)
        self.assertNotIn(b"demotestsecret",download.data)
        download.close()
        db = self.restore_copy(path)
        for table in ("signup_codes","mail_events","admin"):
            self.assertEqual(db.execute("SELECT count(*) FROM "+table).fetchone()[0],0)
        db.close()
        with self.db:
            self.db.execute("UPDATE signup_codes SET sent=sent-601")
        self.assertIn("失效",self.post(self.client,"/register",code=code,**self.data).text)

    def test_failed_setup(self):
        self.smtp.login.side_effect = OSError("test")
        self.assertIn("未能发送",self.post(self.admin,"/admin/mail",sender="demo@qq.com",
                                        secret="demotestsecret").text)
        self.assertFalse(self.app.config["SMTP_FILE"].exists())


    def test_recovery_and_profile(self):
        code = self.issue()
        self.post(self.client,"/register",code=code,**self.data)
        self.post(self.client,"/me/profile",name="春风",bio="散步")
        self.post(self.client,"/favorite/1")
        self.assertIn("春风",self.client.get("/me").text)
        self.assertNotIn(self.address,self.client.get("/people/1").text)
        visitor = self.app.test_client()
        with self.db:
            self.db.execute("DELETE FROM mail_events")
        self.assertTrue(self.post(visitor,"/register/code",email=self.address,purpose="recover").json["sent"])
        code = re.search(r"[0-9]{6}",self.smtp.send_message.call_args.args[0].get_content())[0]
        pwd = "replacement-phrase"
        self.assertEqual(self.post(visitor,"/recover",email=self.address,code=code,password=pwd,repeat=pwd).location,"/signin")
        self.assertEqual(self.client.get("/me").location,"/signin")
        self.assertEqual(self.post(visitor,"/signin",name=self.address,password=pwd).location,"/me")


    def test_strict_registration(self):
        code = self.issue()
        self.post(self.admin,"/admin/comments",action="settings",all="on",guests="on",keywords="")
        self.data["name"] = "新注册昵称"
        self.assertEqual(self.post(self.client,"/register",code=code,**self.data).location,"/me")
        visitor = self.app.test_client()
        self.assertNotIn("新注册昵称",visitor.get("/people/1").text)
        key = re.search('name="select" type="checkbox" value="(name:[^"]+)"',
                        self.admin.get("/admin/safety/queue").text)[1]
        self.post(self.admin,"/admin/safety/queue",action="approve",select=key)
        self.assertIn("新注册昵称",visitor.get("/people/1").text)
