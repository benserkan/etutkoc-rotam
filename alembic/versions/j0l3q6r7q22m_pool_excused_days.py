"""Havuz mazeretli gün tablosu (2026-12-19).

Rehber bir günü "teknik sorun / hastalık" diye işaretler; o gün boş gün, düzenlilik ve sessizlik
uyarısına girmez. Yalnız yeni tablo (additive).

Revision ID: j0l3q6r7q22m
Revises: i9k2p5q6p11l
"""
from alembic import op
import sqlalchemy as sa

revision = "j0l3q6r7q22m"
down_revision = "i9k2p5q6p11l"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "pool_excused_days",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("student_id", sa.Integer(), sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False),
        sa.Column("day", sa.Date(), nullable=False),
        sa.Column("reason", sa.String(20), nullable=False, server_default="teknik"),
        sa.Column("note", sa.String(300), nullable=True),
        sa.Column("created_by_id", sa.Integer(), sa.ForeignKey("users.id", ondelete="SET NULL"), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.UniqueConstraint("student_id", "day", name="uq_pool_excused_days_student_day"),
    )
    op.create_index("ix_pool_excused_days_student_id", "pool_excused_days", ["student_id"])


def downgrade() -> None:
    op.drop_index("ix_pool_excused_days_student_id", table_name="pool_excused_days")
    op.drop_table("pool_excused_days")
