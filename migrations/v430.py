import sqlalchemy as sa
metadata = sa.MetaData()
sa.Table("filter_whitelist",metadata,sa.Column("id",sa.Integer,primary_key=True),
    sa.Column("term",sa.Text,nullable=False),sa.Column("scope",sa.Text,nullable=False),
    sa.Column("domain",sa.Boolean,nullable=False),sa.UniqueConstraint("term","scope","domain"))
sa.Table("filter_versions",metadata,sa.Column("id",sa.Integer,primary_key=True),
    sa.Column("stamp",sa.DateTime(timezone=True),server_default=sa.func.now()),
    sa.Column("data",sa.JSON,nullable=False))
