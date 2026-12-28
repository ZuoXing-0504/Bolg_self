"""Current schema, independently copied from the original migration."""
import sqlalchemy as sa
from migrations.v300 import metadata as initial

metadata=sa.MetaData()
for table in initial.sorted_tables:
    table.to_metadata(metadata)

sa.Table("media_labels",metadata,
    sa.Column("image_key",sa.Text,sa.ForeignKey("images.key",ondelete="CASCADE"),primary_key=True),
    sa.Column("label",sa.Text,nullable=False))
sa.Table("traffic",metadata,
    sa.Column("day",sa.Date,primary_key=True),
    sa.Column("source",sa.Text,primary_key=True),
    sa.Column("hits",sa.Integer,nullable=False))

metadata.tables["favorites"].append_column(sa.Column("folder",sa.String(24),nullable=False,server_default=""))
sa.Table("note_photos",metadata,
    sa.Column("entry_id",sa.Integer,sa.ForeignKey("entries.id",ondelete="CASCADE"),primary_key=True),
    sa.Column("photo",sa.LargeBinary,nullable=False))
sa.Table("profile_covers",metadata,
    sa.Column("member_id",sa.Integer,sa.ForeignKey("members.id",ondelete="CASCADE"),primary_key=True),
    sa.Column("photo",sa.LargeBinary,nullable=False))
