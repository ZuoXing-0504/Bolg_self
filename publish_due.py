"""Run once a minute via folio-publish.timer."""
import blog
import publishing
import storage


if __name__=="__main__":
    url = blog.database_url()
    if not url and not blog.DATABASE.is_file():
        raise FileNotFoundError(blog.DATABASE)
    db = storage.backend(blog.DATABASE,url)()
    try:
        print("Published", publishing.release_due(db,blog.now()))
    finally:
        db.close()
        if url:
            db.pool.dispose()
