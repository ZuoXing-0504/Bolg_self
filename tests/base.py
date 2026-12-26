"""Run each test against a new, randomly named PostgreSQL database."""
import os
import secrets
import unittest
from unittest.mock import patch
import sqlalchemy as sa

import blog
import storage
from tests.sample import POSTS, SITE


class DatabaseTest(unittest.TestCase):
    def new_database(self):
        url = sa.engine.make_url(os.environ["FOLIO_TEST_URL"])
        if not url.database.startswith("folio_test"):
            raise RuntimeError("Use a dedicated folio_test maintenance database.")
        name = "folio_case_"+secrets.token_hex(8)
        owner = storage.engine(url)
        self.addCleanup(owner.dispose)
        def ddl(sql):
            with owner.connect().execution_options(isolation_level="AUTOCOMMIT") as con:
                con.exec_driver_sql(sql)
        ddl("CREATE DATABASE "+name)
        self.addCleanup(ddl,"DROP DATABASE "+name+" WITH (FORCE)")
        return url.set(database=name)

    def setUp(self):
        url = self.new_database()
        self.url = url
        env = patch.dict(os.environ,FOLIO_DATABASE_URL=url.render_as_string(hide_password=False))
        env.start()
        self.addCleanup(env.stop)
        storage.migrate(url)
        self.pool = storage.engine(url)
        self.addCleanup(self.pool.dispose)
        with self.pool.begin() as con:
            con.exec_driver_sql("UPDATE site SET name=%s,subtitle=%s,bio=%s",SITE)
            con.exec_driver_sql("""INSERT INTO posts(title,category,summary,body,created,cover,published)
                              VALUES(%s,%s,%s,%s,%s,%s,true)""",POSTS)
            con.exec_driver_sql("UPDATE posts SET updated_at=created,published_at=created")
        self.setup_case()

    def setup_case(self):
        pass

    def app_for(self,*args,**kwargs):
        app = blog.create_app(*args,**kwargs)
        self.addCleanup(app.extensions["folio_database"].dispose)
        return app

    def restore_copy(self,archive):
        import snapshots, subprocess
        url = self.new_database()
        subprocess.run(["pg_restore","-e","--no-owner","-d",url.database,str(archive)],
                       env=snapshots.pg_env(url),check=True)
        pool = storage.engine(url)
        self.addCleanup(pool.dispose)
        db = storage.Connection(pool)
        self.addCleanup(db.close)
        return db
