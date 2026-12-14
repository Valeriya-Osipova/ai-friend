"""Keep state in character_state, allow sub-point changes."""
from alembic import op
import sqlalchemy as sa

revision = "006"
down_revision = "005"


def upgrade():
    scores = ("mood", "energy", "stress", "trust", "self_esteem", "motivation")
    op.rename_table("character_state", "state_005")
    op.create_table("character_state",
        sa.Column("character_id", sa.String, sa.ForeignKey("characters.id"), primary_key=True),
        *(sa.Column(key, sa.Float, sa.CheckConstraint(f"{key} BETWEEN 0 AND 100"),
                    nullable=False) for key in scores))
    columns = ", ".join(("character_id", *scores))
    op.execute(f"INSERT INTO character_state ({columns}) SELECT {columns} FROM state_005")
    op.drop_table("state_005")
    op.create_table("emotion_events",
        sa.Column("id", sa.Integer, primary_key=True),
        sa.Column("character_id", sa.String, sa.ForeignKey("characters.id"), nullable=False),
        sa.Column("source_message_id", sa.Integer, sa.ForeignKey("messages.id", ondelete="SET NULL")),
        *(sa.Column(k, sa.String, nullable=False) for k in (
            "source_type", "source_id", "event_type", "intensity", "previous_visual_emotion",
            "visual_emotion", "rules_version", "created_at")),
        sa.Column("immediate_reaction", sa.String),
        sa.Column("explanation", sa.String),
        *(sa.Column(k, sa.JSON, nullable=False) for k in (
            "previous_state", "applied_changes", "new_state", "applied_modifiers")),
        sa.UniqueConstraint("character_id", "source_type", "source_id"))
    op.create_index("ix_emotion_log", "emotion_events", ["character_id", "id"])
