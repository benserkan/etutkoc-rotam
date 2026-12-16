"""Veli bildirim saatleri (2026-12-16).

- `daily_summary` (boş gün uyarısı): 21:00 UTC (TR gece yarısı) → 09:00 UTC (TR 12:00);
  iş artık DÜNE kadar olan günlere bakar ve göndermeden önce yeniden kontrol eder.
- `drop_alert` KAPATILIR: kıyas, program raporunun içinde (önceki programa göre) veriliyor.

Revision ID: i9k2p5q6p11l
Revises: h8j1o4p5o00k
"""
from alembic import op
import sqlalchemy as sa

revision = "i9k2p5q6p11l"
down_revision = "h8j1o4p5o00k"
branch_labels = None
depends_on = None


def _set(key, hour, enabled, desc) -> None:
    op.get_bind().execute(sa.text(
        "UPDATE cron_schedules SET hour = :h, minute = 0, enabled = :e, description = :d WHERE job_key = :k"),
        {"h": hour, "e": enabled, "d": desc, "k": key})


def upgrade() -> None:
    _set("daily_summary", 9, True, "Her gün 09:00 UTC (TR 12:00) — düne kadar 3+ gün üst üste boş geçen öğrencinin velisine uyarı")
    _set("drop_alert", 6, False, "KAPALI (2026-12-16) — kıyas program raporunda veriliyor")


def downgrade() -> None:
    _set("daily_summary", 21, True, "Her akşam 21:00 UTC — günlük özet + boş gün uyarısı")
    _set("drop_alert", 6, True, "Pazartesi 06:00 UTC — geçen haftaya göre %30+ düşüş")
