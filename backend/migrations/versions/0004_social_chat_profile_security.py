"""social follows, private chat uploads, profile media, and token revocation

Revision ID: 0004
Revises: c5d28ef34231
"""
from alembic import op
import sqlalchemy as sa


revision = "0004"
down_revision = "c5d28ef34231"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "follows",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("follower_id", sa.Integer(), nullable=False),
        sa.Column("followed_id", sa.Integer(), nullable=False),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.ForeignKeyConstraint(["follower_id"], ["users.id"]),
        sa.ForeignKeyConstraint(["followed_id"], ["users.id"]),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("follower_id", "followed_id"),
    )
    with op.batch_alter_table("follows") as batch_op:
        batch_op.create_index("ix_follows_follower_id", ["follower_id"])
        batch_op.create_index("ix_follows_followed_id", ["followed_id"])

    op.create_table(
        "chat_attachments",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("friendship_id", sa.Integer(), nullable=False),
        sa.Column("message_id", sa.Integer(), nullable=False),
        sa.Column("filename", sa.String(length=180), nullable=False),
        sa.Column("content_type", sa.String(length=40), nullable=False),
        sa.Column("data", sa.LargeBinary(), nullable=False),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.ForeignKeyConstraint(["friendship_id"], ["friendships.id"]),
        sa.ForeignKeyConstraint(["message_id"], ["messages.id"]),
        sa.PrimaryKeyConstraint("id"),
    )
    with op.batch_alter_table("chat_attachments") as batch_op:
        batch_op.create_index("ix_chat_attachments_friendship_id", ["friendship_id"])
        batch_op.create_index("ix_chat_attachments_message_id", ["message_id"], unique=True)

    with op.batch_alter_table("messages") as batch_op:
        batch_op.add_column(sa.Column("kind", sa.String(length=12), server_default="text", nullable=False))
        batch_op.add_column(sa.Column("latitude", sa.Float(), nullable=True))
        batch_op.add_column(sa.Column("longitude", sa.Float(), nullable=True))

    with op.batch_alter_table("users") as batch_op:
        batch_op.add_column(sa.Column("bio", sa.String(length=280), server_default="", nullable=False))
        batch_op.add_column(sa.Column("avatar_content_type", sa.String(length=40), nullable=True))
        batch_op.add_column(sa.Column("avatar_data", sa.LargeBinary(), nullable=True))
        batch_op.add_column(sa.Column("token_version", sa.Integer(), server_default="0", nullable=False))


def downgrade() -> None:
    with op.batch_alter_table("users") as batch_op:
        batch_op.drop_column("token_version")
        batch_op.drop_column("avatar_data")
        batch_op.drop_column("avatar_content_type")
        batch_op.drop_column("bio")

    with op.batch_alter_table("messages") as batch_op:
        batch_op.drop_column("longitude")
        batch_op.drop_column("latitude")
        batch_op.drop_column("kind")

    op.drop_table("chat_attachments")
    op.drop_table("follows")
