"""Состояние игровых часов эмоций и интервалы реакций."""
from alembic import op

revision = "011"
down_revision = "010"


def upgrade():
    op.execute("""CREATE TABLE emotion_clock (
        character_id TEXT PRIMARY KEY REFERENCES characters(id),
        recovered_at TEXT NOT NULL, visual TEXT NOT NULL,
        reaction TEXT, started TEXT, ends TEXT, recovery_reason TEXT)""")
    op.execute("ALTER TABLE emotion_events ADD COLUMN reaction_start TEXT")
    op.execute("ALTER TABLE emotion_events ADD COLUMN reaction_end TEXT")
    # Существующие часы начинают восстановление в момент обновления схемы.
    op.execute("""INSERT INTO emotion_clock(character_id,recovered_at,visual)
        SELECT character_id, strftime('%Y-%m-%dT%H:%M:00+00:00','now','+'||hours||' hours'),
        COALESCE((SELECT visual_emotion FROM emotion_events e
                  WHERE e.character_id=game_clock.character_id ORDER BY id DESC LIMIT 1),'')
        FROM game_clock""")
