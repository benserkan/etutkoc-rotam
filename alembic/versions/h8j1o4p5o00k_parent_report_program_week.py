"""Veli haftalık raporu program haftasına bağlandı (2026-12-16).

- exam_parent_reports.week_end (NULL = eski Pazartesi–Pazar bağlantısı, içeriği değişmez)
- cron `parent_weekly_report`: yalnız Pazartesi → HER GÜN 16:00 UTC (TR 19:00);
  iş, bir gün önce biten programları raporlar.

Revision ID: h8j1o4p5o00k
Revises: g7i0n3o4n99j
"""
from alembic import op
import sqlalchemy as sa

revision = "h8j1o4p5o00k"
down_revision = "g7i0n3o4n99j"
branch_labels = None
depends_on = None


def _cron(dow, desc) -> None:
    op.get_bind().execute(sa.text(
        "UPDATE cron_schedules SET day_of_week = :dow, description = :d "
        "WHERE job_key = 'parent_weekly_report'"), {"dow": dow, "d": desc})


def upgrade() -> None:
    op.add_column("exam_parent_reports", sa.Column("week_end", sa.Date(), nullable=True))
    _cron(None, "Her gün 16:00 UTC (TR 19:00) — bir gün önce biten programın veli raporu")


def downgrade() -> None:
    _cron(0, "Her Pazartesi 16:00 UTC (TR 19:00) — velilere geçen Pzt–Paz haftasının raporu")
    with op.batch_alter_table("exam_parent_reports") as b:
        b.drop_column("week_end")
