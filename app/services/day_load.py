"""Günlük yük ve kalanlar — aynı program haftasında önceki günlerden açık kalan görevler (2026-12-19).

Soru: bir günün görevleri HANGİ GÜN kapatıldı ve o günün gerçek yükü ne oldu?
Ölçü İŞARETLEME anıdır (görevin yapıldığı an bilinmez) → arayüz "yaptı" değil "işaretledi" der.

  - 05:00'ten önceki işaret önceki günün devamıdır (haftalık ilerlemenin "gününde" tanımı).
  - Alışkanlık olarak ertesi gün işaretleyen öğrencide ertesi gün 13:00'ten önceki işaret
    gecikme sayılmaz: görev kendi gününde kapanmış sayılır, "ertesi sabah" olarak ayrıca söylenir.
  - Yük = o günün görevleri + gün başında önceki günlerden açık olanlar (hafta dışına taşmaz).
"""
from __future__ import annotations

from datetime import date, datetime, timedelta, timezone

from app.models import Task
from app.services import gorev_stats

TR = timedelta(hours=3)
GRACE_H = 5
MORNING_END_H = 13
DAY_SHORT = ["Pzt", "Sal", "Çar", "Per", "Cum", "Cmt", "Paz"]
DAY_LONG = ["Pazartesi", "Salı", "Çarşamba", "Perşembe", "Cuma", "Cumartesi", "Pazar"]
MONTH_SHORT = ["Oca", "Şub", "Mar", "Nis", "May", "Haz", "Tem", "Ağu", "Eyl", "Eki", "Kas", "Ara"]


def _tr(dt: datetime | None) -> datetime | None:
    if dt is None:
        return None
    if dt.tzinfo is not None:
        dt = dt.astimezone(timezone.utc).replace(tzinfo=None)
    return dt + TR


def _label(d: date) -> str:
    return f"{DAY_SHORT[d.weekday()]} {d.day} {MONTH_SHORT[d.month - 1]}"


def _close(t: Task, nextday: bool) -> tuple[date | None, bool]:
    """(görevin kapandığı gün, ertesi sabah mı işaretlendi). Kapanmadıysa (None, False)."""
    if not gorev_stats.gorev_done(t):
        return None, False
    ts = _tr(t.completed_at)
    if ts is None:
        return t.date, False  # eski kayıt: işaret anı yok → gecikme iddia edilmez
    m = (ts - timedelta(hours=GRACE_H)).date()
    if nextday and m == t.date + timedelta(days=1) and ts.hour < MORNING_END_H:
        return t.date, True
    return max(m, t.date), False


def _times(ts: list[datetime]) -> str | None:
    if not ts:
        return None
    a, b = min(ts).strftime("%H:%M"), max(ts).strftime("%H:%M")
    return a if a == b else f"{a}–{b}"


def _names(ds: list[dict]) -> str:
    n = [x["day_long"] for x in ds]
    return n[0] if len(n) == 1 else ", ".join(n[:-1]) + " ve " + n[-1]


def _insights(days: list[dict]) -> list[str]:
    """Grafiği okumaya gerek bırakmayan en çok 3 cümle."""
    out: list[str] = []
    past = [x for x in days if x["state"] == "past" and not x["awaiting"]]
    silent = [x for x in past if x["planned"] + x["carried"] and not x["closed_from"]]
    if silent:
        out.append(f"{_names(silent)} günü hiç görev işaretlenmedi." if len(silent) == 1
                   else f"{_names(silent)} günleri hiç görev işaretlenmedi.")
    catch = max((x for x in days if x["carried_closed"]), key=lambda x: x["carried_closed"], default=None)
    if catch:
        by = {x["date"]: x["day_long"] for x in days}
        src = ", ".join(f"{by[s['date']]} {s['count']}" for s in catch["closed_from"] if not s["own"])
        out.append(f"En çok telafi {catch['day_long']} günü: önceki günlerden kalan "
                   f"{catch['carried_closed']} görev kapandı ({src}).")
    left = [x for x in past if x["own_open"]]
    if left:
        top = max(left, key=lambda x: len(x["own_open"]))
        if len(left) > 1 and len(top["own_open"]) > 1:
            out.append(f"Açık kalanların en çoğu {top['day_long']} gününden: {len(top['own_open'])} görev.")
    return out


def build_day_load(tasks: list[Task], start: date, end: date, today: date,
                   *, nextday: bool = False, awaiting: date | None = None) -> dict | None:
    """tasks = haftanın yayınlanmış görevleri. Geçmiş/bugün hiç gün yoksa None."""
    if start > today:
        return None
    ended = end < today
    rows = [(t, *_close(t, nextday)) for t in sorted(tasks, key=lambda t: (t.date, t.order or 0, t.id))]
    # Her sabah sahte birikim doğmasın: alışkanlıkla ertesi sabah işaretleyen öğrencinin hiç
    # işaretlenmemiş dünü, olağan saat gelene kadar "kalan" değil "işareti bekleniyor"dur.
    if awaiting is not None and any(c is not None for t, c, _m in rows if t.date == awaiting):
        awaiting = None

    def is_carry(t: Task, close: date | None, d: date) -> bool:
        """t, d gününün başında önceki günlerden açık mıydı?"""
        if t.date >= d or (close is not None and close < d):
            return False
        return not (d == today and t.date == awaiting)

    days = []
    for i in range((end - start).days + 1):
        d = start + timedelta(days=i)
        own = [r for r in rows if r[0].date == d]
        future = d > today
        carry = [] if future else [r for r in rows if is_carry(r[0], r[1], d)]
        own_closed = [r for r in own if r[1] == d]
        carry_closed = [r for r in carry if r[1] == d]

        # Bu günün görevleri ne zaman işaretlendi
        fate: dict[tuple[date, bool], list] = {}
        for r in own:
            if r[1] is not None:
                fate.setdefault((r[1], r[2]), []).append(r)
        own_groups = []
        for (cd, morning), rs in sorted(fate.items()):
            when = _times([x for x in (_tr(r[0].completed_at) for r in rs) if x])
            kind = "morning" if morning else "same" if cd == d else "late"
            own_groups.append({
                "kind": kind, "days_late": (cd - d).days,
                "day": DAY_SHORT[cd.weekday()],
                "day_long": DAY_LONG[cd.weekday()] if cd <= end else f"{cd.day} {MONTH_SHORT[cd.month - 1]}",
                "label": "ertesi sabah" if morning else "aynı gün" if cd == d else _label(cd),
                "time": when, "count": len(rs), "titles": [r[0].title for r in rs]})
        own_open = [r[0] for r in own if r[1] is None]

        # Bu gün işaretlenenler hangi günün göreviydi
        src: dict[date, list] = {}
        for r in own_closed + carry_closed:
            src.setdefault(r[0].date, []).append(r)
        closed_from = [{"date": sd.isoformat(), "label": "o günün" if sd == d else _label(sd),
                        "own": sd == d, "count": len(rs), "titles": [r[0].title for r in rs]}
                       for sd, rs in sorted(src.items(), reverse=True)]
        days.append({
            "date": d.isoformat(), "day": DAY_SHORT[d.weekday()], "day_long": DAY_LONG[d.weekday()],
            "label": f"{d.day} {MONTH_SHORT[d.month - 1]}",
            "state": "future" if future else "today" if d == today else "past",
            "awaiting": d == awaiting,
            "planned": len(own), "carried": len(carry),
            "own_closed": len(own_closed), "carried_closed": len(carry_closed),
            "open_end": len(own) - len(own_closed) + len(carry) - len(carry_closed),
            "own_groups": own_groups,
            "own_open": [{"title": t.title, "moved": t.carried_at is not None} for t in own_open],
            "closed_from": closed_from,
        })

    if not any(x["planned"] for x in days):
        return None
    open_now = sum(1 for t, c, _m in rows
                   if c is None and t.date <= min(today, end) and not (t.date == awaiting and not ended))
    cur = next((x for x in days if x["state"] == "today"), None)
    late = sum(1 for t, c, _m in rows if c is not None and c > t.date)
    if cur is not None:
        carried_open = cur["carried"] - cur["carried_closed"]
        today_open = cur["planned"] - cur["own_closed"]
        if carried_open:
            text = (f"Bugünden {today_open}, önceki günlerden {carried_open} görev açık: "
                    f"toplam {today_open + carried_open} görev bekliyor.")
        elif today_open:
            text = f"Önceki günlerden kalan görev yok; bugünden {today_open} görev açık."
        else:
            text = "Açık görev yok."
        waiting = len([1 for t, c, _m in rows if t.date == awaiting and c is None])
        if waiting:
            text += f" Dünün {waiting} görevinin işaretlenmesi bekleniyor."
    else:
        carried_open, today_open = open_now, 0
        text = f"Hafta {open_now} açık görevle bitti." if open_now else "Haftada açık kalan görev yok."
    peak = max((x for x in days if x["state"] != "future"), key=lambda x: x["planned"] + x["carried"])
    return {
        "text": text, "insights": _insights(days), "has_backlog": any(x["carried"] for x in days),
        "carried_open": carried_open, "today_open": today_open, "late_closed": late,
        "peak_day": peak["date"], "marks_next_day": nextday, "days": days,
    }
