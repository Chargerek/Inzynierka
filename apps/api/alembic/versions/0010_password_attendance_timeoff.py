"""password change/reset, attendance, doctor time-off

Revision ID: 0010_password_attendance_timeoff
Revises: 0009_guest_appointments
Create Date: 2026-11-24

"""

import sqlalchemy as sa
from alembic import op

revision = "0010_password_attendance_timeoff"
down_revision = "0009_guest_appointments"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column(
        "users",
        sa.Column(
            "must_change_password",
            sa.Boolean(),
            server_default=sa.text("false"),
            nullable=False,
        ),
    )
    op.add_column("users", sa.Column("password_reset_token_hash", sa.String(length=64), nullable=True))
    op.add_column("users", sa.Column("password_reset_expires_at", sa.DateTime(timezone=True), nullable=True))

    attendance_status = sa.Enum("present", "absent", name="attendance_status")
    attendance_status.create(op.get_bind(), checkfirst=True)
    op.add_column("appointments", sa.Column("attendance", attendance_status, nullable=True))

    op.create_table(
        "doctor_time_off",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("doctor_id", sa.Integer(), sa.ForeignKey("doctor_profiles.id"), nullable=False),
        sa.Column("start_date", sa.Date(), nullable=False),
        sa.Column("end_date", sa.Date(), nullable=False),
        sa.Column("reason", sa.String(length=200), nullable=True),
    )


def downgrade() -> None:
    op.drop_table("doctor_time_off")
    op.drop_column("appointments", "attendance")
    sa.Enum(name="attendance_status").drop(op.get_bind(), checkfirst=True)
    op.drop_column("users", "password_reset_expires_at")
    op.drop_column("users", "password_reset_token_hash")
    op.drop_column("users", "must_change_password")
