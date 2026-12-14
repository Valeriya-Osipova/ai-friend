from alembic import op

revision = "008"
down_revision = "007"


def upgrade():
    op.execute("""CREATE TABLE social (
        character_id TEXT PRIMARY KEY REFERENCES characters(id),
        level INTEGER DEFAULT 0, turns INTEGER DEFAULT 0,
        demo INTEGER DEFAULT 0, openai INTEGER DEFAULT 0, last_step INTEGER, typing_until REAL DEFAULT 0)""")
    op.execute("""CREATE TABLE relationship_changes (
        message_id INTEGER PRIMARY KEY REFERENCES messages(id) ON DELETE CASCADE,
        character_id TEXT REFERENCES characters(id), previous INTEGER, current INTEGER,
        trust REAL, turns INTEGER, created_at TEXT)""")
    op.execute("""CREATE TABLE initiatives (
        character_id TEXT REFERENCES characters(id), source TEXT, started REAL, mode TEXT,
        message_id INTEGER REFERENCES messages(id) ON DELETE SET NULL, unread INTEGER DEFAULT 0,
        attempt TEXT, PRIMARY KEY(character_id,source))""")
    op.execute("CREATE INDEX ix_initiatives ON initiatives(character_id,started)")
