from alembic import op
from migrations.v430 import metadata
revision = "430"
down_revision = "420"


def upgrade():
    metadata.create_all(op.get_bind(),checkfirst=False)
    op.execute("""INSERT INTO filter_rules(term,kind,category,scope,level) VALUES
        ('手机号','pattern',11,'all',2),('身份证号','pattern',10,'all',3),
        ('邮箱','pattern',11,'all',2),('重复字符','pattern',14,'all',2),
        ('外链','pattern',12,'all',2),('兼职+返现','combo',9,'all',2)""")


def downgrade():
    op.execute("DELETE FROM filter_rules WHERE kind NOT IN ('contains','exact')")
    metadata.drop_all(op.get_bind())
