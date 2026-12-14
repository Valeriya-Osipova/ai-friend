"""Persistent per-character memory and context attribution."""
from alembic import op
import sqlalchemy as sa

revision = "005"
down_revision = "004"


def upgrade():
    op.add_column("characters", sa.Column("history_floor", sa.Integer, nullable=False, server_default="0"))
    op.create_table("memories",
        sa.Column("id", sa.Integer, primary_key=True),
        sa.Column("character_id", sa.String, sa.ForeignKey("characters.id"), nullable=False),
        sa.Column("subject", sa.String, nullable=False),
        sa.Column("category", sa.String, nullable=False),
        sa.Column("entity_id", sa.String, nullable=False),
        sa.Column("memory_key", sa.String, nullable=False),
        sa.Column("value", sa.Text, nullable=False),
        sa.Column("importance", sa.Integer, nullable=False),
        sa.Column("source_message_id", sa.Integer, sa.ForeignKey("messages.id", ondelete="SET NULL")),
        sa.Column("source_type", sa.String, nullable=False),
        sa.Column("created_at", sa.String, nullable=False),
        sa.Column("updated_at", sa.String, nullable=False),
        sa.Column("event_at", sa.String),
        sa.Column("last_used_at", sa.String),
        sa.Column("status", sa.String, nullable=False),
        sa.Column("superseded_by", sa.Integer, sa.ForeignKey("memories.id", ondelete="SET NULL")),
        sa.CheckConstraint("importance BETWEEN 0 AND 100"),
        sa.CheckConstraint("subject IN ('user','character','shared','third_party')"),
        sa.CheckConstraint("category IN ('personal','career','interest','preference','relationship','event','plan','emotional_event','shared_memory','promise')"),
        sa.CheckConstraint("status IN ('active','superseded','cancelled','completed')"),
        sa.CheckConstraint("length(trim(value)) BETWEEN 1 AND 300"),
        sqlite_autoincrement=True)
    op.create_index("ix_mem_scope", "memories", ["character_id","status","category","subject","id"])
    op.create_index("uq_mem_current", "memories", ["character_id","subject","entity_id","memory_key"],
                    unique=True, sqlite_where=sa.text("status='active'"))
    op.create_index("ix_mem_source", "memories", ["source_message_id"])
    op.create_table("memory_usage",
        sa.Column("answer_id", sa.Integer, sa.ForeignKey("messages.id", ondelete="CASCADE"), primary_key=True),
        sa.Column("memory_id", sa.Integer, sa.ForeignKey("memories.id", ondelete="CASCADE"), primary_key=True),
        *(sa.Column(field, sa.Float, nullable=False) for field in
          ("relevance","importance","context_match","score")))
    op.create_index("ix_mem_usage", "memory_usage", ["memory_id"])


def downgrade():
    op.drop_table("memory_usage")
    op.drop_table("memories")
    op.drop_column("characters", "history_floor")
