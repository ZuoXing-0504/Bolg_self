import re
import io
from PIL import Image
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
import blog


class BlogTests(unittest.TestCase):
    def test_flow(self):
        with tempfile.TemporaryDirectory() as d, patch.object(blog, "ROOT", Path(d)):
            path = Path(d) / "test.db"
            client = blog.create_app(path, editor=True).test_client()
            reader = blog.create_app(path).test_client()
            self.assertEqual(reader.get("/studio").status_code, 404)
            self.assertEqual(client.post("/write").status_code, 403)
            token = re.search('name="csrf" value="(.*?)"', client.get("/write").text)[1]
            buf = io.BytesIO()
            Image.new("RGB",(30,20)).save(buf,"JPEG")
            raw = buf.getvalue()
            image = client.post("/upload", data=dict(csrf=token,
                image=(io.BytesIO(raw), "example.jpg"))).json["url"]
            data = dict(csrf=token,title="冬日",category="测试",summary="第一篇",
                        body=f"## 正文\n![]({image})\n<script>alert()</script>",cover="forest",action="draft")
            url = client.post("/write", data=data).location
            self.assertEqual(reader.get(url).status_code, 404)
            self.assertEqual(reader.get(image).status_code, 404)
            data["action"] = "publish"
            edit = url.replace("/post/", "/write/")
            client.post(edit, data=data)
            self.assertIn("冬日",reader.get("/?q=冬日").text)
            self.assertNotIn("<script>alert",reader.get(url).text)
            self.assertEqual(reader.get(image).status_code,200)
            copy = blog.backup(path)
            client.post(edit, data=dict(csrf=token, action="delete"))
            self.assertEqual(reader.get(url).status_code,404)
            restored = blog.create_app(copy).test_client()
            self.assertIn("冬日",restored.get(url).text)
            self.assertEqual(restored.get(image).data,raw)

    def test_admin(self):
        with tempfile.TemporaryDirectory() as d:
            path = Path(d) / "web.sqlite3"
            app = blog.create_app(path, web=True)
            db = blog.connect(path)
            first, second = "first-test-pass", "replacement-test-credential"
            blog.set_password(db, blog.generate_password_hash(first))
            db.close()
            client, guest = app.test_client(), app.test_client()
            def token(url):
                return re.search('name="csrf" value="(.*?)"', client.get(url).text)[1]
            self.assertEqual(guest.get('/write').location, '/admin/login')
            self.assertEqual(guest.post('/admin/backup').status_code, 403)
            login = dict(username='admin',password=first,csrf=token('/admin/login'))
            self.assertEqual(client.post('/admin/login',data=login).location,'/admin/password')
            self.assertEqual(client.get('/studio').location,'/admin/password')
            change = dict(current=first, password=second, repeat=second,csrf=token('/admin/password'))
            self.assertEqual(client.post('/admin/password',data=change).location,'/studio')
            csrf = token('/studio')
            self.assertEqual(client.post('/write').status_code,403)
            url = client.post('/write',data=dict(csrf=csrf, title='草稿',category='技术',
                summary='测试', body='仅管理员',cover='forest',action='draft')).location
            self.assertEqual(guest.get(url).status_code,404)
            self.assertIn('仅管理员',client.get(url).text)
            response = client.post('/admin/backup',data=dict(csrf=csrf))
            copy = Path(d) / 'download.sqlite3'
            copy.write_bytes(response.data)
            response.close()
            db = blog.connect(copy)
            self.assertFalse(db.execute('select * from admin').fetchall())
            self.assertEqual(db.execute('pragma integrity_check').fetchone()[0],'ok')
            db.close()
            client.post('/admin/logout',data=dict(csrf=csrf))
            self.assertEqual(client.get(url).status_code,404)
            login.update(csrf=token('/admin/login'))
            self.assertEqual(client.post('/admin/login',data=login).status_code,401)
            login.update(password=second)
            self.assertEqual(client.post('/admin/login',data=login).location,'/studio')
