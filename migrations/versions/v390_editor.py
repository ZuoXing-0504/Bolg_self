"""Editor library and aggregated readership."""
from alembic import op
import sqlalchemy as sa
revision="390"
down_revision="300"


def upgrade():
    op.create_table("media_labels",
        sa.Column("image_key",sa.Text,sa.ForeignKey("images.key",ondelete="CASCADE"),primary_key=True),
        sa.Column("label",sa.Text,nullable=False))
    op.create_table("traffic",
        sa.Column("day",sa.Date,primary_key=True),
        sa.Column("source",sa.Text,primary_key=True),
        sa.Column("hits",sa.Integer,nullable=False))


def downgrade():
    op.drop_table("traffic")
    op.drop_table("media_labels")
