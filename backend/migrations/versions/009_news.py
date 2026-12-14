from alembic import op

revision = "009"
down_revision = "008"


def upgrade():
    op.execute("""CREATE TABLE news (
        id INTEGER PRIMARY KEY, character_id TEXT NOT NULL REFERENCES characters(id),
        title TEXT NOT NULL, summary TEXT NOT NULL, source TEXT NOT NULL, url TEXT NOT NULL,
        published TEXT NOT NULL, fetched TEXT NOT NULL, archive INTEGER NOT NULL DEFAULT 0,
        UNIQUE(character_id,url))""")
    op.execute("CREATE INDEX news_recent ON news(character_id,published DESC)")
    op.execute("""CREATE TABLE news_cache (
        character_id TEXT PRIMARY KEY REFERENCES characters(id), retry_at REAL NOT NULL)""")
    op.execute("ALTER TABLE messages ADD COLUMN news_id INTEGER REFERENCES news(id)")
    op.execute("CREATE INDEX ix_message_news ON messages(news_id)")
