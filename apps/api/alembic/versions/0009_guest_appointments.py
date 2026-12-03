"""guest appointments: nullable patient_id + guest_name

Revision ID: 0009_guest_appointments
Revises: 0008_user_role_receptionist
Create Date: 2026-11-24

"""

import sqlalchemy as sa
from alembic import op

revision = "0009_guest_appointments"
down_revision = "0008_user_role_receptionist"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.alter_column("appointments", "patient_id", existing_type=sa.Integer(), nullable=True)
    op.add_column("appointments", sa.Column("guest_name", sa.String(length=200), nullable=True))


def downgrade() -> None:
    op.drop_column("appointments", "guest_name")
    op.alter_column("appointments", "patient_id", existing_type=sa.Integer(), nullable=False)
