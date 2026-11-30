"""Server media, message/moment attachments and idempotent sending."""
from alembic import op
import sqlalchemy as sa

revision = "fc9486d21a70"
down_revision = "0cc63fa78065"
branch_labels = None
depends_on = None


def upgrade():
    op.add_column("messages", sa.Column("client_id", sa.String(36), nullable=True))
    op.create_unique_constraint("uq_messages_sender_client", "messages", ["sender_id", "client_id"])
    op.create_table("media_files",
        sa.Column("id", sa.String(32), primary_key=True),
        sa.Column("uploader_id", sa.Integer(), sa.ForeignKey("users.id"), nullable=False),
        sa.Column("chat_id", sa.Integer(), sa.ForeignKey("chats.id"), nullable=False),
        sa.Column("storage_key", sa.String(80), nullable=False, unique=True),
        sa.Column("kind", sa.String(12), nullable=False),
        sa.Column("name", sa.String(255), nullable=False),
        sa.Column("mime", sa.String(128), nullable=False),
        sa.Column("size", sa.BigInteger(), nullable=False),
        sa.Column("duration", sa.Float(), nullable=True),
        sa.Column("width", sa.Integer(), nullable=True), sa.Column("height", sa.Integer(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.CheckConstraint("kind IN ('photo','file','voice','video','circle')", name="ck_media_files_kind"),
    )
    for column in ("uploader_id", "chat_id"):
        op.create_index(f"ix_media_files_{column}", "media_files", [column])
    op.create_table("message_attachments",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("message_id", sa.Integer(), sa.ForeignKey("messages.id"), nullable=False),
        sa.Column("media_id", sa.String(32), sa.ForeignKey("media_files.id"), nullable=False),
        sa.Column("position", sa.Integer(), nullable=False),
        sa.UniqueConstraint("message_id", "position", name="uq_message_attachment_position"),
        sa.UniqueConstraint("message_id", "media_id", name="uq_message_attachment_media"),
    )
    op.create_table("moment_attachments",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("copy_id", sa.Integer(), sa.ForeignKey("messagesformoments.id"), nullable=False),
        sa.Column("media_id", sa.String(32), sa.ForeignKey("media_files.id"), nullable=False),
        sa.Column("position", sa.Integer(), nullable=False),
        sa.UniqueConstraint("copy_id", "position", name="uq_moment_attachment_position"),
    )
    for table, columns in (("message_attachments", ("message_id", "media_id")), ("moment_attachments", ("copy_id", "media_id"))):
        for column in columns:
            op.create_index(f"ix_{table}_{column}", table, [column])


def downgrade():
    op.drop_table("moment_attachments")
    op.drop_table("message_attachments")
    op.drop_table("media_files")
    op.drop_constraint("uq_messages_sender_client", "messages", type_="unique")
    op.drop_column("messages", "client_id")
