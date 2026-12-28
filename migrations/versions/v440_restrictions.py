from alembic import op
import sqlalchemy as sa
from migrations.v440 import metadata

revision = "440"
down_revision = "430"


def upgrade():
    metadata.create_all(op.get_bind(),checkfirst=False)
    op.add_column("filter_settings",sa.Column("limits",sa.Text,nullable=False,server_default="3:10,5:60,8:1440"))
    op.add_column("filter_events",sa.Column("batch",sa.Text))
    op.create_index("filter_batch","filter_events",["batch"])


def downgrade():
    op.drop_column("filter_events","batch")
    op.drop_column("filter_settings","limits")
    metadata.drop_all(op.get_bind())
