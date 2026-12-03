"""AYT oturum serileri + birlesik ders ders gorunum (2026-12-03).

Calistir: PYTHONPATH=. python scripts/test_exam_ayt_sessions.py
"""
from __future__ import annotations

import json
import sys
from datetime import date, timedelta

from scripts import test_api_v2_pool_student as base
from app.database import SessionLocal
from app.models import User
from app.models.curriculum import ExamSection
from app.models.exam_result import ExamResult
from app.services import exam_scope
from app.services.exam_overview import build_exam_overview
from app.services.rate_limit import get_login_limiter

check = base.check
TODAY = date.today()


def _rows(*subs):
    out = []
    for name, c, w, b in subs:
        out.append({"name": name, "correct": c, "wrong": w, "blank": b, "net": round(c - w / 4, 2)})
    return out


def _mk(db, sid, ago, title, section, subs, source="pdf_import"):
    rows = _rows(*subs)
    c = sum(r["correct"] for r in rows); w = sum(r["wrong"] for r in rows); b = sum(r["blank"] for r in rows)
    e = ExamResult(student_id=sid, title=title, exam_date=TODAY - timedelta(days=ago), section=section,
                   total_correct=c, total_wrong=w, total_blank=b, net=round(c - w / 4, 2),
                   subject_nets=json.dumps(rows, ensure_ascii=False), import_source=source)
    db.add(e); db.flush()
    return e


FEN = lambda p, f, k, b: ((p + "Fizik", *f), (p + "Kimya", *k), (p + "Biyoloji", *b))  # noqa: E731


def main() -> int:
    get_login_limiter().reset()
    d = base.seed()
    sid = d["st"]
    print(f"\n=== AYT oturum serileri - {base.PFX} ===\n")
    try:
        with SessionLocal() as db:
            st = db.get(User, sid)
            mat1 = _mk(db, sid, 60, "KAL 12 Matematik AYT 1", ExamSection.GIS_12, (("AYT Matematik", 26, 4, 0), ("AYT Geometri", 9, 1, 0)))
            fen1 = _mk(db, sid, 53, "KAL Fen AYT 1", ExamSection.GIS_12, FEN("", (12, 2, 0), (9, 4, 0), (11, 2, 0)))
            full = _mk(db, sid, 41, "Ozdebir AYT-1", ExamSection.AYT_SAY,
                       (("AYT Matematik", 19, 8, 3), ("AYT Geometri", 7, 2, 1)) + FEN("AYT ", (10, 4, 0), (10, 2, 1), (11, 2, 0)))
            fen2 = _mk(db, sid, 32, "KAL AYT 2 Fen", ExamSection.AYT_SAY, FEN("AYT ", (13, 1, 0), (9, 4, 0), (9, 4, 0)))
            tyt = _mk(db, sid, 20, "TYT 1", ExamSection.TYT, (("TYT Türkçe", 30, 5, 5), ("TYT Matematik", 25, 5, 10), ("TYT Fizik", 5, 1, 1), ("TYT Tarih", 30, 5, 3)))
            fiz = _mk(db, sid, 10, "AYT Fizik brans", ExamSection.AYT_SAY, (("AYT Fizik", 10, 2, 2),))
            eds = _mk(db, sid, 9, "AYT Edebiyat Sosyal 1", ExamSection.AYT_EA, (("AYT Edebiyat", 18, 4, 2), ("AYT Tarih-1", 7, 2, 1), ("AYT Coğrafya-1", 4, 1, 1)))
            sos = _mk(db, sid, 8, "AYT Sosyal 2", ExamSection.AYT_SOZ, (("AYT Tarih-2", 8, 2, 1), ("AYT Coğrafya-2", 7, 3, 1), ("AYT Felsefe Grubu", 9, 2, 1), ("AYT Din Kültürü", 4, 1, 1)))
            prog = _mk(db, sid, 7, "Fen programdan", ExamSection.AYT_SAY, FEN("AYT ", (10, 2, 2), (9, 2, 2), (9, 2, 2)), source="task")
            db.commit()
            sk = exam_scope.series_key
            check("1 iki fen oturumu (Gelisim Izleme + AYT Sayisal etiketli) AYNI seride", sk(fen1) == sk(fen2) == "ayt~fen", f"{sk(fen1)} {sk(fen2)}")
            check("2 seri adi 'AYT Fen Bilimleri oturumu'", exam_scope.exam_scope(fen2).series_label == "AYT Fen Bilimleri oturumu")
            check("3 matematik + geometri = matematik oturumu", sk(mat1) == "ayt~mat")
            check("4 tam AYT genel seride kalir", sk(full) == "ayt_say" and exam_scope.classify(full) == "genel")
            check("5 oturum genel sayilmaz (hedef net / puan tahmini disi)", exam_scope.classify(fen1) == "brans" and exam_scope.classify(mat1) == "brans")
            check("6 tek ders (Fizik) brans kalir", sk(fiz) == "ayt_say~fizik", sk(fiz))
            check("7 esit agirlik: Edebiyat-Sosyal 1 oturumu", sk(eds) == "ayt~edsos1", sk(eds))
            check("8 sozel: Sosyal Bilimler 2 oturumu", sk(sos) == "ayt~sos2", sk(sos))
            check("9 TYT etkilenmez", sk(tyt) == "tyt")
            check("10 programdan gelen deneme oturum sayilmaz (kendi serisi)", not sk(prog).startswith("ayt~"), sk(prog))
            check("11 primary genel seri hesaplanir", exam_scope.primary_general_key([mat1, fen1, full, fen2, tyt]) in ("tyt", "ayt_say"))

            opts = exam_scope.series_options([mat1, fen1, full, fen2, tyt, fiz])
            vals = [o["value"] for o in opts]
            check("12 seceneklerde birlesik gorunum var, genel serilerden sonra", "ayt~tum" in vals and vals.index("ayt~tum") == sum(1 for o in opts if o["kind"] == "genel"), str(vals))
            allo = next(o for o in opts if o["value"] == "ayt~tum")
            check("13 birlesik gorunum tum AYT denemelerini sayar (5)", allo["count"] == 5, str(allo))
            check("14 tek AYT serisi varsa birlesik gorunum cikmaz", "ayt~tum" not in [o["value"] for o in exam_scope.series_options([full, tyt])])

            ov = build_exam_overview(db, st, series="ayt~fen", period="all")
            check("15 fen oturumu genel bakis: 2 deneme, 30 -> 28.75", ov["count"] == 2 and ov["trend"]["first_net"] == 30 and ov["trend"]["last_net"] == 28.75 and not ov["mixed"], f"{ov['count']}")
            ov = build_exam_overview(db, st, series="ayt~tum", period="all")
            names = {r["name"]: r for r in ov["subjects"]}
            fz = [c["net"] if c else None for c in names["Fizik"]["cells"]]
            check("16 birlesik: Fizik tum AYT denemelerinden (ad birlesir: 'Fizik' + 'AYT Fizik')", ov["mixed"] and [x for x in fz if x is not None][:3] == [11.5, 9.0, 12.75], str(fz))
            mt = [c["net"] if c else None for c in names["Matematik"]["cells"]]
            check("17 birlesik: Matematik 2 noktada, digerlerinde bos", [x for x in mt if x is not None] == [25.0, 17.0], str(mt))
            check("18 birlesik gorunum genel degil (puan tahmini yok)", not ov["is_general"] and ov["score"] is None)

        t = base.login(f"{base.PFX}_t@test.invalid")
        r = t.get(f"/api/v2/teacher/students/{sid}/exam-overview?series=ayt~tum&period=all")
        check("19 uc 200 + mixed alani", r.status_code == 200 and r.json().get("mixed") is True, r.text[:200])
        r = t.get(f"/api/v2/teacher/students/{sid}/exam-progress?section=ayt~fen&period=all")
        check("20 gelisim raporu oturum serisinde calisir, hedef kapali", r.status_code == 200 and r.json().get("target_allowed") is False, r.text[:200])
        r = t.get(f"/api/v2/teacher/students/{sid}/exam-topic-analysis?section=ayt~tum&period=all")
        check("21 konu analizi birlesik seride hata vermez", r.status_code == 200, r.text[:200])
    finally:
        with SessionLocal() as db:
            db.query(ExamResult).filter(ExamResult.student_id == sid).delete(synchronize_session=False)
            db.commit()
        base.cleanup()
    print(f"\n{base.passed}/{base.passed + len(base.failed)} gecti")
    if base.failed:
        print("Basarisiz:", base.failed)
    return 0 if not base.failed else 1


if __name__ == "__main__":
    sys.exit(main())
