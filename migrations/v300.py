"""PostgreSQL schema for the first Folio migration."""
import sqlalchemy as sa
from sqlalchemy.dialects.postgresql import BYTEA, TIMESTAMP

metadata = sa.MetaData()

activity = sa.Table("activity", metadata,
    sa.Column("id", sa.Integer, primary_key=True),
    sa.Column("stamp", TIMESTAMP(timezone=True), nullable=False),
    sa.Column("operation", sa.Text, nullable=False),
    sa.Column("path", sa.Text, nullable=False),
)

admin = sa.Table("admin", metadata,
    sa.Column("id", sa.Integer, primary_key=True, autoincrement=False),
    sa.Column("password", sa.Text, nullable=False),
    sa.Column("version", sa.Text, nullable=False),
    sa.Column("initial", sa.Boolean, nullable=False),
    sa.CheckConstraint("id=1"),
)

alerts = sa.Table("alerts", metadata,
    sa.Column("id", sa.Integer, primary_key=True),
    sa.Column("member_id", sa.Integer, sa.ForeignKey("members.id", ondelete="NO ACTION"), nullable=False),
    sa.Column("stamp", TIMESTAMP(timezone=True), nullable=False),
    sa.Column("message", sa.Text, nullable=False),
    sa.Column("link", sa.Text, nullable=False),
    sa.Column("seen", sa.Boolean, nullable=False, server_default=sa.text("false")),
)
sa.Index("alerts_recipient", alerts.c.member_id, alerts.c.seen, alerts.c.id)

autosaves = sa.Table("autosaves", metadata,
    sa.Column("slot", sa.Integer, primary_key=True, autoincrement=False),
    sa.Column("title", sa.Text),
    sa.Column("category", sa.Text),
    sa.Column("summary", sa.Text),
    sa.Column("body", sa.Text),
    sa.Column("cover", sa.Text),
    sa.Column("saved", TIMESTAMP(timezone=True)),
)

comments = sa.Table("comments", metadata,
    sa.Column("id", sa.Integer, primary_key=True),
    sa.Column("post_id", sa.Integer, sa.ForeignKey("posts.id", ondelete="CASCADE")),
    sa.Column("root_id", sa.Integer, sa.ForeignKey("comments.id", ondelete="CASCADE")),
    sa.Column("reply_to_id", sa.Integer, sa.ForeignKey("comments.id", ondelete="SET NULL")),
    sa.Column("member_id", sa.Integer, sa.ForeignKey("members.id", ondelete="NO ACTION")),
    sa.Column("author", sa.Text, nullable=False),
    sa.Column("blogger", sa.Boolean, nullable=False),
    sa.Column("content", sa.Text, nullable=False),
    sa.Column("created", TIMESTAMP(timezone=True), nullable=False),
    sa.Column("state", sa.Text, nullable=False),
    sa.Column("reason", sa.Text, nullable=False, server_default=sa.text("''")),
    sa.CheckConstraint("state IN ('live','pending','hidden')"),
)
sa.Index("comments_status", comments.c.state, comments.c.id)
sa.Index("comments_member", comments.c.member_id, comments.c.id)
sa.Index("comments_topic", comments.c.post_id, comments.c.root_id, comments.c.state, comments.c.id)

discussion_settings = sa.Table("discussion_settings", metadata,
    sa.Column("id", sa.Integer, primary_key=True, autoincrement=False),
    sa.Column("guests", sa.Boolean, nullable=False),
    sa.Column("review_all", sa.Boolean, nullable=False),
    sa.Column("keywords", sa.Text, nullable=False),
    sa.CheckConstraint("id=1"),
)

entries = sa.Table("entries", metadata,
    sa.Column("id", sa.Integer, primary_key=True),
    sa.Column("member_id", sa.Integer, sa.ForeignKey("members.id", ondelete="NO ACTION"), nullable=False),
    sa.Column("title", sa.Text, nullable=False),
    sa.Column("content", sa.Text, nullable=False),
    sa.Column("stamp", TIMESTAMP(timezone=True), nullable=False),
    sa.Column("state", sa.Text, nullable=False),
    sa.Column("post_id", sa.Integer, sa.ForeignKey("posts.id", ondelete="NO ACTION")),
    sa.UniqueConstraint('post_id'),
)
sa.Index("entries_state", entries.c.state, entries.c.id)

favorites = sa.Table("favorites", metadata,
    sa.Column("member_id", sa.Integer, sa.ForeignKey("members.id", ondelete="CASCADE"), primary_key=True, autoincrement=False),
    sa.Column("post_id", sa.Integer, sa.ForeignKey("posts.id", ondelete="CASCADE"), primary_key=True, autoincrement=False),
)

follows = sa.Table("follows", metadata,
    sa.Column("follower", sa.Integer, sa.ForeignKey("members.id", ondelete="CASCADE"), primary_key=True, autoincrement=False),
    sa.Column("author", sa.Integer, sa.ForeignKey("members.id", ondelete="CASCADE"), primary_key=True, autoincrement=False),
    sa.CheckConstraint("follower<>author"),
)

image_info = sa.Table("image_info", metadata,
    sa.Column("image_key", sa.Text, sa.ForeignKey("images.key", ondelete="CASCADE"), primary_key=True),
    sa.Column("filename", sa.Text, nullable=False),
    sa.Column("width", sa.Integer, nullable=False),
    sa.Column("height", sa.Integer, nullable=False),
    sa.Column("added", TIMESTAMP(timezone=True), nullable=False),
)

images = sa.Table("images", metadata,
    sa.Column("key", sa.Text, primary_key=True),
    sa.Column("mime", sa.Text),
    sa.Column("content", BYTEA),
)

inbox = sa.Table("inbox", metadata,
    sa.Column("comment_id", sa.Integer, sa.ForeignKey("comments.id", ondelete="CASCADE"), primary_key=True, autoincrement=False),
    sa.Column("recipient", sa.Text, nullable=False),
    sa.Column("seen", sa.Boolean, nullable=False, server_default=sa.text("false")),
)
sa.Index("inbox_owner", inbox.c.recipient, inbox.c.seen)

mail_events = sa.Table("mail_events", metadata,
    sa.Column("recipient", sa.Text, nullable=False),
    sa.Column("sent", sa.BigInteger, nullable=False),
)

members = sa.Table("members", metadata,
    sa.Column("id", sa.Integer, primary_key=True),
    sa.Column("name", sa.Text, nullable=False),
    sa.Column("password", sa.Text, nullable=False),
    sa.Column("version", sa.Text, nullable=False),
    sa.Column("email", sa.Text),
    sa.Column("disabled", sa.Boolean, nullable=False, server_default=sa.text("false")),
    sa.Column("joined", TIMESTAMP(timezone=True), server_default=sa.text("now()")),
    sa.UniqueConstraint('name'),
)

note_comments = sa.Table("note_comments", metadata,
    sa.Column("id", sa.Integer, primary_key=True),
    sa.Column("entry_id", sa.Integer, sa.ForeignKey("entries.id", ondelete="CASCADE"), nullable=False),
    sa.Column("member_id", sa.Integer, sa.ForeignKey("members.id", ondelete="NO ACTION"), nullable=False),
    sa.Column("content", sa.Text, nullable=False),
    sa.Column("stamp", TIMESTAMP(timezone=True), nullable=False),
    sa.Column("state", sa.Text, nullable=False),
)
sa.Index("note_thread", note_comments.c.entry_id, note_comments.c.state, note_comments.c.id)

note_likes = sa.Table("note_likes", metadata,
    sa.Column("entry_id", sa.Integer, sa.ForeignKey("entries.id", ondelete="CASCADE"), primary_key=True, autoincrement=False),
    sa.Column("member_id", sa.Integer, sa.ForeignKey("members.id", ondelete="CASCADE"), primary_key=True, autoincrement=False),
)

post_views = sa.Table("post_views", metadata,
    sa.Column("post_id", sa.Integer, sa.ForeignKey("posts.id", ondelete="CASCADE"), primary_key=True, autoincrement=False),
    sa.Column("hits", sa.Integer, nullable=False),
)

posts = sa.Table("posts", metadata,
    sa.Column("id", sa.Integer, primary_key=True),
    sa.Column("title", sa.Text),
    sa.Column("category", sa.Text),
    sa.Column("summary", sa.Text),
    sa.Column("body", sa.Text),
    sa.Column("published", sa.Boolean),
    sa.Column("created", TIMESTAMP(timezone=True)),
    sa.Column("cover", sa.Text),
    sa.Column("published_at", TIMESTAMP(timezone=True)),
    sa.Column("updated_at", TIMESTAMP(timezone=True)),
    sa.Column("trashed", TIMESTAMP(timezone=True)),
)

profiles = sa.Table("profiles", metadata,
    sa.Column("member_id", sa.Integer, sa.ForeignKey("members.id", ondelete="CASCADE"), primary_key=True, autoincrement=False),
    sa.Column("bio", sa.Text, nullable=False),
    sa.Column("avatar", BYTEA),
)

publishing = sa.Table("publishing", metadata,
    sa.Column("post_id", sa.Integer, sa.ForeignKey("posts.id", ondelete="CASCADE"), primary_key=True, autoincrement=False),
    sa.Column("pinned", sa.Boolean, nullable=False, server_default=sa.text("false")),
    sa.Column("due", TIMESTAMP(timezone=True)),
)
sa.Index("publishing_due", publishing.c.due)

reactions = sa.Table("reactions", metadata,
    sa.Column("comment_id", sa.Integer, sa.ForeignKey("comments.id", ondelete="CASCADE"), primary_key=True, autoincrement=False),
    sa.Column("actor", sa.Text, primary_key=True),
)

reports = sa.Table("reports", metadata,
    sa.Column("id", sa.Integer, primary_key=True),
    sa.Column("kind", sa.Text, nullable=False),
    sa.Column("target", sa.Integer, nullable=False),
    sa.Column("reporter", sa.Integer, sa.ForeignKey("members.id", ondelete="NO ACTION"), nullable=False),
    sa.Column("reason", sa.Text, nullable=False),
    sa.Column("stamp", TIMESTAMP(timezone=True), nullable=False),
    sa.Column("state", sa.Text, nullable=False),
    sa.UniqueConstraint('kind', 'target', 'reporter'),
)

revisions = sa.Table("revisions", metadata,
    sa.Column("id", sa.Integer, primary_key=True),
    sa.Column("post_id", sa.Integer, sa.ForeignKey("posts.id", ondelete="CASCADE")),
    sa.Column("title", sa.Text),
    sa.Column("category", sa.Text),
    sa.Column("summary", sa.Text),
    sa.Column("body", sa.Text),
    sa.Column("cover", sa.Text),
    sa.Column("saved", TIMESTAMP(timezone=True)),
)

signup_codes = sa.Table("signup_codes", metadata,
    sa.Column("owner", sa.Text, primary_key=True),
    sa.Column("recipient", sa.Text, nullable=False),
    sa.Column("digest", sa.Text, nullable=False),
    sa.Column("sent", sa.BigInteger, nullable=False),
    sa.Column("attempts", sa.Integer, nullable=False, server_default=sa.text("0")),
)

site = sa.Table("site", metadata,
    sa.Column("id", sa.Integer, primary_key=True, autoincrement=False),
    sa.Column("name", sa.Text),
    sa.Column("subtitle", sa.Text),
    sa.Column("bio", sa.Text),
)

tags = sa.Table("tags", metadata,
    sa.Column("post_id", sa.Integer, sa.ForeignKey("posts.id", ondelete="CASCADE"), primary_key=True, autoincrement=False),
    sa.Column("label", sa.Text, primary_key=True),
)
sa.Index("tag_names", tags.c.label, tags.c.post_id)

visits = sa.Table("visits", metadata,
    sa.Column("day", sa.Date, primary_key=True),
    sa.Column("hits", sa.Integer, nullable=False),
)

workspace_options = sa.Table("workspace_options", metadata,
    sa.Column("token", sa.Text, sa.ForeignKey("workspaces.token", ondelete="CASCADE"), primary_key=True),
    sa.Column("labels", sa.Text),
    sa.Column("pinned", sa.Boolean),
    sa.Column("due", sa.Text),
)

workspaces = sa.Table("workspaces", metadata,
    sa.Column("token", sa.Text, primary_key=True),
    sa.Column("pid", sa.Integer, nullable=False),
    sa.Column("title", sa.Text),
    sa.Column("category", sa.Text),
    sa.Column("summary", sa.Text),
    sa.Column("body", sa.Text),
    sa.Column("cover", sa.Text),
    sa.Column("saved", TIMESTAMP(timezone=True)),
)

sa.Index("members_folded", sa.func.lower(members.c.name), unique=True)
sa.Index("member_email", sa.func.lower(members.c.email), unique=True)
