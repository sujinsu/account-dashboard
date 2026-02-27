"""add article embedding vector column

Revision ID: 20260220_0003
Revises: 20260219_0002
Create Date: 2026-02-20 00:30:00
"""

from collections.abc import Sequence

import sqlalchemy as sa
from pgvector.sqlalchemy import Vector

from alembic import op

# revision identifiers, used by Alembic.
revision: str = "20260220_0003"
down_revision: str | None = "20260219_0002"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.execute("CREATE EXTENSION IF NOT EXISTS vector")
    op.add_column("articles", sa.Column("embedding", Vector(768), nullable=True))


def downgrade() -> None:
    op.drop_column("articles", "embedding")
