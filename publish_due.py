import blog
import storage
import publishing


def run(pool):
    db = storage.Connection(pool)
    try:
        return publishing.release_due(db,blog.now())
    finally:
        db.close()


if __name__ == "__main__":
    print("Published",run(storage.engine()))
