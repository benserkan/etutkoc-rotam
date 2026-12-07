"""Gelişim kıyası — TEK MERKEZ (2026-12-07).

"İlk deneme → son deneme" kıyası tek bir uç değere bağlıdır: Emir'in 14 TYT denemesinde
ilk deneme aynı zamanda en iyisiydi (102,75); ekran "−7,50" derken son deneme (95,25)
olağan seviyesindeydi. Kural (koç onayı):

  · Kıyas DÖNEM ortalamalarıyla: ≥6 değerde ilk 3 ↔ son 3; 4–5 değerde ilk 2 ↔ son 2;
    ≤3 değerde kıyas YOK.
  · Yanında OLAĞAN ARALIK: değerlerin orta yarısı (çeyrekler arası; ≥4 değer).
    Son değerin konumu: altında / içinde / üstünde.
"""
from __future__ import annotations

import statistics


def phase_k(n: int) -> int:
    return 3 if n >= 6 else 2 if n >= 4 else 0


def phase_compare(values: list[float]) -> dict | None:
    """{"k", "start_avg", "recent_avg", "change"} ya da None (kıyas için az veri)."""
    vals = [float(v) for v in values if v is not None]
    k = phase_k(len(vals))
    if not k:
        return None
    a = sum(vals[:k]) / k
    b = sum(vals[-k:]) / k
    return {"k": k, "start_avg": round(a, 2), "recent_avg": round(b, 2), "change": round(b - a, 2)}


def normal_band(values: list[float]) -> dict | None:
    """Olağan aralık: {"low", "high", "median"} (≥4 değer)."""
    vals = [float(v) for v in values if v is not None]
    if len(vals) < 4:
        return None
    q = statistics.quantiles(vals, n=4, method="inclusive")
    return {"low": round(q[0], 2), "high": round(q[2], 2), "median": round(q[1], 2)}


def position(value: float | None, band: dict | None) -> str | None:
    if value is None or band is None:
        return None
    if value < band["low"]:
        return "below"
    if value > band["high"]:
        return "above"
    return "within"


POSITION_TR = {"below": "olağan aralığın altında", "within": "olağan aralıkta", "above": "olağan aralığın üstünde"}


def describe(values: list[float]) -> dict:
    """Bir serinin kıyas paketi (istemciye aynen gider)."""
    vals = [float(v) for v in values if v is not None]
    band = normal_band(vals)
    last = vals[-1] if vals else None
    return {
        "phase": phase_compare(vals),
        "band": band,
        "last_position": position(last, band),
    }
