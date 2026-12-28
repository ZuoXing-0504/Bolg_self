"""Observation first, keep legacy review settings."""
from alembic import op
from migrations.v420 import metadata, categories, rules

revision = "420"
down_revision = "410"


def upgrade():
    metadata.create_all(op.get_bind(),checkfirst=False)
    op.execute("INSERT INTO filter_settings(id) VALUES(1)")
    names = "政治敏感 色情低俗 赌博博彩 毒品违禁品 暴力恐怖 辱骂攻击 仇恨歧视 广告营销 诈骗黑产 隐私泄露 联系方式 恶意链接 身份冒充 垃圾内容 自定义"
    op.bulk_insert(categories,[dict(name=name) for name in names.split()])
    seeds = [(8,2,"代开发票"),(8,2,"加微信"),(9,3,"刷单返利"),(9,3,"垫付佣金"),
             (3,3,"博彩开户链接"),(2,3,"色情招嫖"),(4,3,"毒品包邮"),(6,1,"滚出去"),
             (13,3,"官方客服"),(13,3,"系统通知"),(13,3,"云盼雨"),(14,2,"互粉互赞")]
    op.bulk_insert(rules,[dict(term=t,category=c,scope="name" if c==13 else "all",
                               level=l,kind="contains") for c,l,t in seeds])


def downgrade():
    metadata.drop_all(op.get_bind())
