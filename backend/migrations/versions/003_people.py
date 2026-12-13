from alembic import op
import sqlalchemy as sa

revision = "003"
down_revision = "002"


def upgrade():
    op.create_table("characters", sa.Column("id", sa.String, primary_key=True))
    op.execute("INSERT INTO characters (id) VALUES ('sofia')")
    scores = ("mood", "energy", "stress", "trust", "self_esteem", "motivation")
    op.create_table("character_state",
        sa.Column("character_id", sa.String, sa.ForeignKey("characters.id"), primary_key=True),
        *(sa.Column(key, sa.Integer, sa.CheckConstraint(f"typeof({key})='integer' AND {key} BETWEEN 0 AND 100"),
                    nullable=False) for key in scores))
    # Preserve IDs and links while replacing the original anonymous unique constraint.
    op.rename_table("messages", "old_messages")
    op.rename_table("ai_requests", "old_requests")
    op.create_table("messages",
        sa.Column("id", sa.Integer, primary_key=True),
        sa.Column("character_id", sa.String, sa.ForeignKey("characters.id"), nullable=False),
        sa.Column("author", sa.String, nullable=False),
        sa.Column("text", sa.Text, nullable=False),
        sa.Column("created_at", sa.String, nullable=False),
        sa.Column("status", sa.String, nullable=False),
        sa.Column("client_message_id", sa.String, nullable=False),
        sa.Column("error", sa.String),
        sa.UniqueConstraint("character_id", "client_message_id", "author"))
    op.execute("""INSERT INTO messages
        SELECT id, 'sofia', author, text, created_at, status, client_message_id, error FROM old_messages""")
    op.create_index("ix_messages_chat", "messages", ["character_id", "id"])
    # Request ownership is derived from its mandatory message FK.
    with op.batch_alter_table("old_requests", recreate="always",
            naming_convention={"fk": "fk_%(table_name)s_%(column_0_name)s"}) as batch:
        batch.drop_constraint("fk_old_requests_message_id", type_="foreignkey")
        batch.create_foreign_key("fk_request_message", "messages", ["message_id"], ["id"])
    op.rename_table("old_requests", "ai_requests")
    op.create_index("ix_requests_message", "ai_requests", ["message_id"])
    op.drop_table("old_messages")


def downgrade():
    raise RuntimeError("Откат к одному диалогу требует восстановления резервной копии.")
