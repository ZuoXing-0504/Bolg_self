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
