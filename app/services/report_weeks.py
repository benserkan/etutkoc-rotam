"""Veli raporunun haftası — TEK MERKEZ (2026-12-16, kullanıcı kararı).

Veli raporu artık Pazartesi–Pazar takvim haftası değil, öğrencinin PROGRAM haftasıdır
(1–14 gün; ör. 9–12 Aralık). Koçun öğrenci sayfasındaki "haftalık ilerleme" ile AYNI hafta
listesi kullanılır (`weekly_progress._weeks`): program haftaları + havuz dönemleri + programa
düşmeyen görev günleri için Pazartesi–Pazar haftası. Böylece koçun ekranı, veli ekranı,
e-posta, bağlantı ve PDF aynı günleri anlatır.

Yalnız YAYINLANMIŞ görevi olan haftalar rapor haftasıdır (kayıt öncesi / boş / taslak hafta yok).
"""
from __future__ import annotations

from datetime import date, timedelta

from sqlalchemy.orm import Session

from app.models import Task, User
from app.services.weekly_progress import Week, _weeks

#: E-posta: program bittikten sonraki akşam; iş kaçtıysa en çok bu kadar gün geriden telafi
MAIL_CATCHUP_DAYS = 3
#: Programsız (takvim) parçası bundan kısaysa tek başına e-posta konusu değil
MIN_CALENDAR_MAIL_DAYS = 3

#: Metinlerdeki dönem sözcükleri — programı olana "program", olmayana "hafta" denir
_TERMS = {
    "program": {"this": "bu programda", "prev": "önceki programda", "vs_prev": "önceki programa göre",
                "this_label": "Bu program", "prev_label": "Önceki program", "next_label": "Sıradaki program",
                "streak": "iki programdır", "noun": "program haftası"},
    "takvim": {"this": "bu hafta", "prev": "geçen hafta", "vs_prev": "geçen haftaya göre",
               "this_label": "Bu hafta", "prev_label": "Geçen hafta", "next_label": "Gelecek hafta",
               "streak": "iki haftadır", "noun": "haftası"},
    "donem": {"this": "bu dönemde", "prev": "önceki dönemde", "vs_prev": "önceki döneme göre",
              "this_label": "Bu dönem", "prev_label": "Önceki dönem", "next_label": "Sıradaki dönem",
              "streak": "iki dönemdir", "noun": "çalışma dönemi"},
}


def terms(kind: str | None) -> dict[str, str]:
    return _TERMS.get(kind or "takvim", _TERMS["takvim"])


def _monday(d: date) -> date:
    return d - timedelta(days=d.weekday())


def calendar_week(d: date) -> Week:
    mon = _monday(d)
    return Week(-(mon.toordinal()), mon, mon + timedelta(days=6), kind="takvim")


def calendar_history(start: date, n: int = 8) -> list[Week]:
    """Eski (takvim haftalı) bağlantılar için kıyas haftaları — gönderildiği günkü gibi kalsın."""
    return [calendar_week(start - timedelta(days=7 * i)) for i in range(n, 0, -1)]


def published_dates(db: Session, student_id: int) -> set[date]:
    return {d for (d,) in db.query(Task.date).filter(
        Task.student_id == student_id, Task.is_draft.is_(False)).distinct()}


def list_weeks(db: Session, student: User, today: date | None = None) -> list[Week]:
    """Yayınlanmış görevi olan haftalar, eskiden yeniye (gelecek programlar dahil)."""
    dates = published_dates(db, student.id)
    return [w for w in _weeks(db, student, today or date.today())
            if any(w.start <= d <= w.end for d in dates)]


def latest_ended(weeks: list[Week], today: date) -> Week | None:
    past = [w for w in weeks if w.end < today]
    return past[-1] if past else None


def current_or_last(weeks: list[Week], today: date) -> Week:
    """Bugünü içeren hafta; mola/program arasıysa son biten; hiç yoksa takvim haftası."""
    cur = next((w for w in reversed(weeks) if w.start <= today <= w.end), None)
    return cur or latest_ended(weeks, today) or calendar_week(today)


def default_week(weeks: list[Week], today: date) -> Week:
    """Rapor açılışı: son BİTEN program; hiç biten yoksa sürmekte olan; o da yoksa geçen takvim haftası."""
    return (latest_ended(weeks, today)
            or next((w for w in weeks if w.start <= today <= w.end), None)
            or calendar_week(today - timedelta(days=7)))


def resolve(weeks: list[Week], d: date) -> Week:
    """Tarihten hafta: içeren hafta; yoksa 6 gün içinde başlayan (eski Pazartesi tarihli
    bağlantılar doğru programa düşsün); o da yoksa takvim haftası (önceki haftanın bitişinden kırpılır)."""
    hit = next((w for w in weeks if w.start <= d <= w.end), None)
    if hit is not None:
        return hit
    soon = next((w for w in weeks if d < w.start <= d + timedelta(days=6)), None)
    if soon is not None:
        return soon
    cal = calendar_week(d)
    ends = [w.end for w in weeks if cal.start <= w.end < d]
    return Week(cal.program_id, max(ends) + timedelta(days=1), cal.end, kind="takvim") if ends else cal


def before(weeks: list[Week], w: Week) -> Week | None:
    prev = [x for x in weeks if x.end < w.start]
    return prev[-1] if prev else None


def after(weeks: list[Week], w: Week) -> Week | None:
    return next((x for x in weeks if x.start > w.end), None)


def share_options(weeks: list[Week], today: date, limit: int = 8) -> list[Week]:
    """Koçun veliye gönderebileceği haftalar, yeniden eskiye: bitenler + bugün biten."""
    return [w for w in reversed(weeks) if w.end <= today][:limit]


def mail_due(weeks: list[Week], today: date) -> Week | None:
    """Bugün e-postası gidecek hafta: dün (ya da iş kaçtıysa son 3 günde) biten program.
    Havuz dönemi girmez (velisine rehberin onayladığı seans özeti gider)."""
    w = latest_ended([x for x in weeks if x.kind != "donem"
                      and (x.kind != "takvim" or x.days >= MIN_CALENDAR_MAIL_DAYS)], today)
    return w if w is not None and (today - w.end).days <= MAIL_CATCHUP_DAYS else None


def already_mailed(week: Week, sent_ranges: list[tuple[str, str]]) -> bool:
    """Bu hafta zaten raporlandı mı? Aynı başlangıç (program sonradan uzatıldı) ya da bitişi
    kapsayan daha geç bir rapor (Pazartesi–Pazar döneminden kalan e-posta) → evet."""
    s, e = week.start.isoformat(), week.end.isoformat()
    return any(ws == s or (we and we >= e) for ws, we in sent_ranges)
