"""Initial PostgreSQL schema."""
from alembic import op
from migrations.v300 import metadata

revision = "300"
down_revision = None


def upgrade():
    metadata.create_all(op.get_bind(), checkfirst=False)
    op.execute("""CREATE VIEW visible_comments AS SELECT c.* FROM comments c
        LEFT JOIN posts p ON c.post_id=p.id LEFT JOIN comments r ON c.root_id=r.id
        WHERE c.state='live' AND (c.post_id IS NULL OR p.published)
        AND (c.root_id IS NULL OR r.state='live')""")
    op.execute("INSERT INTO site VALUES (1,'云盼雨','写代码，也记录山野与日常。','')")
    op.execute("""INSERT INTO discussion_settings VALUES
        (1,true,false,E'代开发票\\n加微信\\n刷单\\n博彩\\n返利')""")


def downgrade():
    raise RuntimeError("Restore a verified pre-upgrade backup instead of deleting data.")
