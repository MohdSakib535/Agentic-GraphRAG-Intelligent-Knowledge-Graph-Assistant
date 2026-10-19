"""email verification and session revocation

Revision ID: 0003_account_security
Revises: 0002_features
Create Date: 2026-10-19 09:00:00.000000
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0003_account_security"
down_revision: str | None = "0002_features"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column("users", sa.Column("email_verified", sa.Boolean(), server_default=sa.false(), nullable=False))
    op.add_column("users", sa.Column("sessions_revoked_at", sa.DateTime(timezone=True), nullable=True))
    op.add_column("users", sa.Column("google_hd", sa.String(length=253), nullable=True))
    # Existing accounts predate verification: grandfather them so nobody is locked out by the upgrade.
    op.execute("UPDATE users SET email_verified = true")


def downgrade() -> None:
    op.drop_column("users", "google_hd")
    op.drop_column("users", "sessions_revoked_at")
    op.drop_column("users", "email_verified")
