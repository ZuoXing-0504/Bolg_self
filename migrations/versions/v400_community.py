"""Member backgrounds, moderated photos and favorite folders."""
from alembic import op
import sqlalchemy as sa

revision = "400"
down_revision = "390"


def upgrade():
    op.add_column("favorites", sa.Column("folder",sa.String(24),nullable=False,server_default=""))
    op.create_table("note_photos",
        sa.Column("entry_id",sa.Integer,sa.ForeignKey("entries.id",ondelete="CASCADE"),primary_key=True),
        sa.Column("photo",sa.LargeBinary,nullable=False))
    op.create_table("profile_covers",
        sa.Column("member_id",sa.Integer,sa.ForeignKey("members.id",ondelete="CASCADE"),primary_key=True),
        sa.Column("photo",sa.LargeBinary,nullable=False))


def downgrade():
    op.drop_table("profile_covers")
    op.drop_table("note_photos")
    op.drop_column("favorites", "folder")
