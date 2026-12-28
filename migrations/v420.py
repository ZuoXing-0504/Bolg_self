"""Frozen tables for community safety."""
import sqlalchemy as sa

metadata = sa.MetaData()


def table(name, *columns):
    return sa.Table(name, metadata, sa.Column("id",sa.Integer,primary_key=True), *columns)


def text(name):
    return sa.Column(name,sa.Text,nullable=False)


def flag(name,default="true"):
    return sa.Column(name,sa.Boolean,nullable=False,server_default=sa.text(default))


def stamp():
    return sa.Column("stamp",sa.DateTime(timezone=True),nullable=False,server_default=sa.func.now())


settings = table("filter_settings",flag("observe"),sa.Column("revision",sa.Integer,nullable=False,server_default="1"),
                 sa.CheckConstraint("id=1"))
categories = table("filter_categories",text("name"),flag("enabled"),sa.UniqueConstraint("name"))
rules = table("filter_rules",text("term"),text("scope"),text("kind"),flag("enabled"),
              sa.Column("level",sa.Integer,nullable=False),sa.CheckConstraint("level BETWEEN 1 AND 3"),
              sa.Column("category",sa.Integer,sa.ForeignKey("filter_categories.id"),nullable=False),
              sa.UniqueConstraint("term","scope","kind"))
events = table("filter_events",stamp(),text("actor"),text("scope"),text("decision"),
               sa.Column("rule_id",sa.Integer),text("category"),text("excerpt"),
               sa.Column("target",sa.Integer),sa.Column("verdict",sa.Text))
sa.Index("filter_by_actor",events.c.actor,events.c.stamp)
sa.Index("filter_by_rule",events.c.rule_id)
bios = table("pending_bios",sa.Column("member_id",sa.Integer,unique=True,nullable=False),
             text("bio"),stamp())
