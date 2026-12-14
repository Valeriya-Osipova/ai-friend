from alembic import op

revision = "007"
down_revision = "006"


def upgrade():
    op.execute("""CREATE TABLE game_clock (
        character_id TEXT PRIMARY KEY REFERENCES characters(id),
        started TEXT NOT NULL, hours INTEGER NOT NULL DEFAULT 0)""")
    op.execute("""CREATE TABLE time_steps (
        character_id TEXT REFERENCES characters(id), request_id TEXT, hours INTEGER NOT NULL,
        PRIMARY KEY(character_id, request_id))""")
    op.execute("""CREATE TABLE life_events (
        character_id TEXT REFERENCES characters(id), event_id TEXT, story TEXT NOT NULL,
        game_at TEXT NOT NULL, description TEXT NOT NULL, friends TEXT NOT NULL,
        PRIMARY KEY(character_id, event_id))""")
