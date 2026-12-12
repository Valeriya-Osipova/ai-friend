from alembic import op
import sqlalchemy as sa

revision = "001"
down_revision = None


def upgrade():
    op.create_table("messages",
        sa.Column("id", sa.Integer, primary_key=True),
        sa.Column("author", sa.String, nullable=False),
        sa.Column("text", sa.Text, nullable=False),
        sa.Column("created_at", sa.String, nullable=False),
        sa.Column("status", sa.String, nullable=False),
        sa.Column("client_message_id", sa.String, nullable=False),
        sa.Column("error", sa.String),
        sa.UniqueConstraint("client_message_id", "author"),
    )


def downgrade():
    op.drop_table("messages")
