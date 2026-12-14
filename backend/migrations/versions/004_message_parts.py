"""Keep one row per turn. NULL means a legacy response or user text."""
import sqlalchemy as sa
from alembic import op

revision = "004"
down_revision = "003"


def upgrade():
    op.add_column("messages", sa.Column("parts", sa.JSON(), nullable=True))


def downgrade():
    # The complete text also remains in messages.text.
    op.drop_column("messages", "parts")
