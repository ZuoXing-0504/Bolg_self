from concurrent.futures import ThreadPoolExecutor
from threading import Barrier
from pathlib import Path
from tempfile import TemporaryDirectory
from sqlalchemy.exc import IntegrityError
import storage
from tests.base import DatabaseTest


class Transactions(DatabaseTest):
    def test_rollback(self):
        db = storage.Connection(self.pool)
        self.addCleanup(db.close)
        with self.assertRaises(IntegrityError):
            with db:
                db.execute("UPDATE site SET name='rollback' WHERE id=1")
                db.execute("INSERT INTO site(id) VALUES(1)")
        self.assertNotEqual(db.execute("SELECT name FROM site").fetchone()[0],"rollback")

    def test_simultaneous_writers(self):
        with TemporaryDirectory() as tmp:
            app = self.app_for(Path(tmp),editor=True)
            barrier = Barrier(2)
            def write(title):
                with app.test_client() as c:
                    c.get("/write/1")
                    with c.session_transaction() as session:
                        csrf = session["csrf"]
                    with self.pool.connect() as db:
                        base = db.exec_driver_sql("SELECT updated_at FROM posts WHERE id=1").scalar().isoformat()
                    barrier.wait(timeout=5)
                    return c.post("/write/1",data=dict(base=base,csrf=csrf,title=title,body="content",
                        action="publish",cover="lake",category="demo",summary="")).status_code
            with ThreadPoolExecutor(2) as workers:
                self.assertEqual(sorted(workers.map(write,["alpha","beta"])),[302,409])
            with self.pool.connect() as db:
                self.assertEqual(db.exec_driver_sql("SELECT count(*) FROM revisions").scalar(),1)
