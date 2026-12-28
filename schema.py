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

sa.Table("nickname_rules", metadata,
    sa.Column("id", sa.Integer, primary_key=True),
    sa.Column("member_id", sa.Integer, sa.ForeignKey("members.id", ondelete="CASCADE"), unique=True),
    sa.Column("guest_key", sa.Text, unique=True),
    sa.Column("mode", sa.Text, nullable=False),
    sa.CheckConstraint("num_nonnulls(member_id,guest_key)=1"),
    sa.CheckConstraint("mode IN ('normal','hidden','violation')"))
metadata.tables["alerts"].append_column(sa.Column("sender_id", sa.Integer, sa.ForeignKey("members.id", ondelete="SET NULL")))

from migrations.v420 import metadata as safety_tables
for table in safety_tables.sorted_tables:
    table.to_metadata(metadata)

from migrations.v430 import metadata as library_tables
for table in library_tables.sorted_tables:
    table.to_metadata(metadata)

from migrations.v440 import metadata as penalty_tables
for table in penalty_tables.sorted_tables:
    table.to_metadata(metadata)
metadata.tables["filter_events"].append_column(sa.Column("batch",sa.Text))
metadata.tables["filter_settings"].append_column(sa.Column("limits",sa.Text,nullable=False,server_default="3:10,5:60,8:1440"))

pending_names = sa.Table("pending_names",metadata,
        sa.Column("id",sa.Integer,primary_key=True),
        sa.Column("member_id",sa.Integer,sa.ForeignKey("members.id",ondelete="CASCADE"),unique=True,nullable=False),
        sa.Column("proposed",sa.Text,nullable=False),
        sa.Column("stamp",sa.DateTime(timezone=True),nullable=False,server_default=sa.func.now()))
sa.Index("pending_names_folded",sa.func.lower(pending_names.c.proposed),unique=True)
