from alembic import op

revision = "010"
down_revision = "009"


def upgrade():
    op.execute("""CREATE TABLE adaptation (
        character_id TEXT PRIMARY KEY REFERENCES characters(id),
        generation INTEGER NOT NULL, settings TEXT NOT NULL)""")
    op.execute("""CREATE TABLE adaptation_inputs (
        id INTEGER PRIMARY KEY, character_id TEXT NOT NULL REFERENCES characters(id),
        generation INTEGER NOT NULL, source TEXT NOT NULL, parameter TEXT,
        amount REAL NOT NULL, message_id INTEGER REFERENCES messages(id) ON DELETE SET NULL,
        rating INTEGER, reason TEXT, active INTEGER NOT NULL DEFAULT 1,
        created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP)""")
    op.execute("""CREATE UNIQUE INDEX one_rating ON adaptation_inputs(message_id)
        WHERE source='feedback' AND active=1""")
    op.execute("""CREATE UNIQUE INDEX one_signal ON adaptation_inputs(message_id,parameter)
        WHERE source IN ('explicit','interest')""")
    op.execute("""CREATE INDEX adaptation_period ON adaptation_inputs(character_id,generation,active)""")
    op.execute("""CREATE TABLE adaptation_history (
        id INTEGER PRIMARY KEY, character_id TEXT NOT NULL REFERENCES characters(id),
        generation INTEGER NOT NULL, parameter TEXT NOT NULL, source TEXT NOT NULL,
        previous REAL NOT NULL, current REAL NOT NULL, reason TEXT NOT NULL,
        message_id INTEGER REFERENCES messages(id) ON DELETE SET NULL,
        created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP)""")
