"""Separate nickname visibility from identity and comment moderation."""
from alembic import op
import sqlalchemy as sa

revision = "410"
down_revision = "400"


def upgrade():
    op.create_table("nickname_rules",
        sa.Column("id", sa.Integer, primary_key=True),
        sa.Column("member_id", sa.Integer, sa.ForeignKey("members.id", ondelete="CASCADE"), unique=True),
        sa.Column("guest_key", sa.Text, unique=True),
        sa.Column("mode", sa.Text, nullable=False),
        sa.CheckConstraint("num_nonnulls(member_id,guest_key)=1"),
        sa.CheckConstraint("mode IN ('normal','hidden','violation')"))
    op.add_column("alerts", sa.Column("sender_id", sa.Integer, sa.ForeignKey("members.id", ondelete="SET NULL")))
    # Older follow alerts identify the sender by URL. For note replies use
    # the originating note, time and author together, never just a nickname.
    op.execute("""UPDATE alerts a SET sender_id=m.id FROM members m
        WHERE a.link='/people/'||m.id AND a.message LIKE '% 关注了你'""")
    op.execute("""UPDATE alerts a SET sender_id=m.id FROM note_comments c
        JOIN members m ON m.id=c.member_id WHERE a.link='/notes/'||c.entry_id
        AND a.stamp=c.stamp AND a.message=m.name||' 评论了你的动态'""")
    op.execute("""CREATE VIEW nickname_labels AS
        SELECT member_id,guest_key,mode,CASE WHEN mode='hidden' THEN
            CASE WHEN member_id IS NULL THEN '匿名游客' ELSE '匿名用户' END
            ELSE '违规昵称-'||lpad(id::text,greatest(3,length(id::text)),'0') END AS label
        FROM nickname_rules WHERE mode<>'normal'""")
    op.execute("""CREATE VIEW public_members AS
        SELECT m.id,coalesce(n.label,m.name) AS name,m.disabled,n.mode
        FROM members m LEFT JOIN nickname_labels n ON n.member_id=m.id""")
    op.execute("""CREATE OR REPLACE VIEW visible_comments AS
        SELECT c.id,c.post_id,c.root_id,c.reply_to_id,c.member_id,
            coalesce(m.name,n.label,c.author) AS author,c.blogger,c.content,c.created,c.state,c.reason
        FROM comments c LEFT JOIN posts p ON c.post_id=p.id
        LEFT JOIN comments r ON c.root_id=r.id
        LEFT JOIN public_members m ON m.id=c.member_id
        LEFT JOIN nickname_labels n ON c.member_id IS NULL AND NOT c.blogger
            AND c.reason<>'removed' AND n.guest_key=lower(c.author)
        WHERE c.state='live' AND (c.post_id IS NULL OR p.published)
        AND (c.root_id IS NULL OR r.state='live')""")


def downgrade():
    op.execute("""CREATE OR REPLACE VIEW visible_comments AS SELECT c.* FROM comments c
        LEFT JOIN posts p ON c.post_id=p.id LEFT JOIN comments r ON c.root_id=r.id
        WHERE c.state='live' AND (c.post_id IS NULL OR p.published)
        AND (c.root_id IS NULL OR r.state='live')""")
    op.execute("DROP VIEW public_members")
    op.execute("DROP VIEW nickname_labels")
    op.drop_column("alerts","sender_id")
    op.drop_table("nickname_rules")
