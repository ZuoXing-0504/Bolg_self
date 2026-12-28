import sqlalchemy as sa

metadata = sa.MetaData()
clock = sa.DateTime(timezone=True)


def log(name,*fields):
    t = sa.Table(name,metadata,sa.Column("id",sa.Integer,primary_key=True),
        sa.Column("actor",sa.Text,nullable=False),sa.Column("stamp",clock,server_default=sa.func.now()),*fields)
    sa.Index(name+"_recent",t.c.actor,t.c.stamp)


log("violations",sa.Column("event_id",sa.Integer,unique=True,nullable=False),sa.Column("revoked",clock))
log("user_restrictions",sa.Column("until_at",clock,nullable=False),sa.Column("revoked",clock),
    sa.Column("event_id",sa.Integer))
log("posting_rates",sa.Column("digest",sa.Text,nullable=False))
