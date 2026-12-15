"""Снимки контекста ответов."""
from alembic import op

revision = "012"
down_revision = "011"


def upgrade():
    op.execute("""CREATE TABLE reply_context (
        answer_id INTEGER PRIMARY KEY REFERENCES messages(id) ON DELETE CASCADE,
        snapshot TEXT NOT NULL)""")
    # Удаление воспоминания каскадно удаляет и его подпись.
    op.execute("""CREATE TABLE reply_memory (
        answer_id INTEGER REFERENCES reply_context(answer_id) ON DELETE CASCADE,
        memory_id INTEGER REFERENCES memories(id) ON DELETE CASCADE,
        label TEXT NOT NULL, PRIMARY KEY(answer_id,memory_id))""")
    op.execute("CREATE INDEX reply_memory_fact ON reply_memory(memory_id)")
