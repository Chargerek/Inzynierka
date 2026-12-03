"""receptionist role in user_role enum

Revision ID: 0008_user_role_receptionist
Revises: 0007_user_sex
Create Date: 2026-10-28

"""

from alembic import op

revision = "0008_user_role_receptionist"
down_revision = "0007_user_sex"
branch_labels = None
depends_on = None


def upgrade() -> None:
    # PostgreSQL nie pozwala dodać wartości enum przez ALTER TABLE — trzeba ALTER TYPE.
    op.execute("ALTER TYPE user_role ADD VALUE IF NOT EXISTS 'receptionist'")


def downgrade() -> None:
    # PostgreSQL nie wspiera usuwania wartości z enuma — zostawiamy bez zmian.
    pass
