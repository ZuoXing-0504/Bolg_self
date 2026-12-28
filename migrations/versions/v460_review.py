"""Keep new public nicknames separate until approved."""
import sqlalchemy as sa
from alembic import op

revision = "460"
down_revision = "440"


def upgrade():
    op.create_table("pending_names",
        sa.Column("id",sa.Integer,primary_key=True),
        sa.Column("member_id",sa.Integer,sa.ForeignKey("members.id",ondelete="CASCADE"),unique=True,nullable=False),
        sa.Column("proposed",sa.Text,nullable=False),
        sa.Column("stamp",sa.DateTime(timezone=True),nullable=False,server_default=sa.func.now()))
    op.create_index("pending_names_folded","pending_names",[sa.text("lower(proposed)")],unique=True)
    # Review signals only. Match circumventions without treating a mention as a verdict.
    for category,words in [
        (6,["尼玛","你妈的","他妈的","操你妈","草泥马","傻逼","傻哔","煞笔","去死","废物","狗东西","你完蛋了","nmd","cnm","nmsl","tmd","sb"]),
        (1,["走资派","文革","政治迫害","颠覆政权","煽动暴乱","暴力革命","政治清洗"]),
        (5,["弄死你","杀了你","人肉你","开盒你"])]:
        for word in words:
            op.get_bind().execute(sa.text("""INSERT INTO filter_rules(term,kind,category,scope,level)
                VALUES(:term,'contains',:category,'all',2) ON CONFLICT DO NOTHING"""),
                dict(term=word,category=category))
    op.execute("UPDATE filter_settings SET revision=revision+1")


def downgrade():
    op.drop_table("pending_names")
