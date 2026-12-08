"""Hatalı / fazla genel otomatik (AI) deneme konu eşlemelerini düzeltir (2026-12-08).

Kuru çalışma varsayılan; --apply ile yazar. Kayıtlar canlı sözlük kimliğiyle
(exam_topic_aliases.id) hedeflenir. Her düzeltme:
  - sözlük kaydını doğru konuya çevirir, kaynağını 'coach' yapar (AI ezemesin),
  - aynı etiketle eski konuya bağlı, elle düzeltilmemiş deneme sorularını taşır
    (aynı ders içinde → netler değişmez).
Güvenlik: hedef konu aynı derste ve yaprak (alt konusu olmayan) olmalı; kayıt
zaten hedefteyse atlanır (yeniden çalıştırılabilir).
"""
from __future__ import annotations

import sys

from app.database import SessionLocal
from app.models import Topic
from app.models.exam_result import ExamResultQuestion, ExamTopicAlias
from app.services.curriculum_mapping import _label_key, normalize

PER = "Periyodik Problemler"
ISCI = "İşçi Problemleri"
MEV, IKL = "Mevsimlerin Oluşumu", "İklim ve Hava Hareketleri"
AVR = "Avrupa'daki Gelişmeler ve Osmanlı Devleti"
COC = "Mustafa Kemal'in Çocukluğu ve Öğrenim Hayatı"
FIK = "Mustafa Kemal'in Fikir Hayatı"
KISL = "Kareköklü İfadelerle İşlemler"
DOG = "Hz. Muhammed'in Doğruluğu, Merhameti ve Affediciliği"

FIXES: dict[int, str] = {
    # — Yanlış konu (TYT/AYT) —
    2977: PER, 3037: PER, 3831: PER, 1035: PER, 1089: PER,
    3948: ISCI, 3957: ISCI,
    2659: "Asal Sayılar",
    980: "Köklü Sayılar",
    375: "Hücresel Solunum ve Fermantasyon",
    206: "Mutlak Değer",
    207: "Üslü ve Köklü İfadeler",
    # — LGS 8: "(Karma)" → alt konu —
    # Din Kültürü
    25: "Din, Birey ve Toplum", 26: "Dinin Temel Gayesi",
    23: DOG, 24: DOG, 819: DOG,
    27: "Hz. Muhammed'in İstişareye ve İnsana Değer Vermesi",
    29: "Kader ve Kaza İnancı", 3168: "Kader ve Kaza İnancı", 814: "Kader ve Kaza İnancı",
    30: "Kaderle İlgili Kavramlar", 3261: "Kaderle İlgili Kavramlar", 3169: "Kaderle İlgili Kavramlar",
    2894: "İnsan İradesi ve Kader", 857: "İnsan İradesi ve Kader",
    31: "Zekât ve Sadaka", 815: "Hac ve Kurban",
    # Fen Bilimleri
    65: "Katı Basıncı", 66: "Sıvı Basıncı",
    63: "Adaptasyon (Çevreye Uyum)", 60: "DNA'nın Yapısı ve Eşlenmesi", 3415: "DNA'nın Yapısı ve Eşlenmesi",
    64: "Biyoteknoloji", 62: "Kalıtım (Çaprazlamalar)", 3257: "Kalıtım (Çaprazlamalar)",
    74: "Besin Zinciri ve Enerji Akışı", 76: "Solunum", 75: "Fotosentez", 837: "Sürdürülebilir Kalkınma",
    68: "Fiziksel ve Kimyasal Değişimler", 69: "Asitler ve Bazlar", 67: "Periyodik Sistem",
    70: "Maddenin Isı ile Etkileşimi (Hâl Değişimi)", 71: "Maddenin Isı ile Etkileşimi (Hâl Değişimi)",
    61: MEV, 3181: MEV, 884: MEV, 3183: MEV, 861: MEV, 3258: MEV, 2901: MEV,
    59: IKL, 881: IKL, 3180: IKL, 882: IKL, 3184: IKL, 880: IKL, 3182: IKL,
    # Matematik
    51: "Basit Olayların Olma Olasılığı", 48: "Olası Durumlar",
    56: "Cebirsel İfadeleri Çarpanlarına Ayırma", 50: "Cebirsel İfadelerle Çarpma",
    46: "Birinci Dereceden Bir Bilinmeyenli Denklemler", 58: "Eğim",
    49: KISL, 45: KISL, 47: KISL,
    52: "Ondalık Gösterimlerin Karekökü ve Gerçek Sayılar", 3418: "Karekök Tahmini (Yaklaşık Değer)",
    44: "Grafikler Arası Dönüşüm",
    42: "EBOB ve EKOK Problemleri", 54: "Aralarında Asal Sayılar",
    57: "Çarpanlar ve Asal Çarpanlara Ayırma", 3176: "Çarpanlar ve Asal Çarpanlara Ayırma",
    43: "Ondalık Gösterimlerin Çözümlenmesi",
    55: "Tam Sayıların Tam Sayı Kuvvetleri", 891: "Tam Sayıların Tam Sayı Kuvvetleri",
    53: "Üslü İfadelerle İşlemler", 3178: "Üslü İfadelerle İşlemler",
    2900: "Bilimsel Gösterim (Çok Büyük ve Çok Küçük Sayılar)",
    # İnkılap Tarihi
    22: "Atatürk İlkeleri ve Temel Esaslar", 21: "Eğitim ve Kültür Alanında İnkılaplar",
    20: "Ekonomik Alanda İnkılaplar",
    13: AVR, 874: AVR, 840: AVR, 856: AVR, 2892: AVR,
    14: COC, 3305: COC, 3166: COC, 2893: FIK, 873: FIK,
    3167: "Mustafa Kemal'in Askerlik Hayatı",
    16: "TBMM'ye Karşı Ayaklanmalar", 19: "Batı Cephesi (İnönü Savaşları)",
    17: "Maarif Kongresi ve Tekâlif-i Millîye",
    15: "Birinci Dünya Savaşı ve Osmanlı Devleti", 3306: "Birinci Dünya Savaşı ve Osmanlı Devleti",
    18: "Millî Mücadele Hazırlık Dönemi (Kongreler)",
}


def main() -> None:
    apply = "--apply" in sys.argv
    db = SessionLocal()
    n_a = n_skip = 0
    moved: set[int] = set()
    exams: set[int] = set()
    for aid, right in FIXES.items():
        a = db.get(ExamTopicAlias, aid)
        if a is None:
            print(f"! #{aid}: sözlük kaydı yok"); n_skip += 1; continue
        old = db.get(Topic, a.topic_id)
        cands = db.query(Topic).filter(Topic.subject_id == old.subject_id, Topic.name == right).all()
        cands = [t for t in cands if db.query(Topic).filter(Topic.parent_id == t.id).count() == 0]
        if len(cands) != 1:
            print(f"! #{aid}: hedef konu bulunamadı/çoklu: {right} ({len(cands)})"); n_skip += 1; continue
        new = cands[0]
        if new.id == old.id:
            n_skip += 1; continue
        key = a.label_key
        qs = []
        for q in db.query(ExamResultQuestion).filter(
                ExamResultQuestion.topic_id == old.id, ExamResultQuestion.manually_edited.is_(False)):
            # _label_key eş anlam uygular (etiket artık başka anahtara çözülebilir) →
            # ham normalize ile de karşılaştır.
            k = _label_key(q.topic_label_raw or "")
            n = normalize(q.topic_label_raw or "")
            if key in (k, n) or (len(key) >= 14 and (k.startswith(key) or n.startswith(key))):
                qs.append(q)
        print(f"#{aid} '{key[:60]}': {old.name} -> {new.name} | soru {len(qs)}")
        n_a += 1; moved |= {q.id for q in qs}; exams |= {q.exam_result_id for q in qs}
        if apply:
            a.topic_id = new.id; a.source = "coach"
            for q in qs:
                q.topic_id = new.id
    if apply:
        db.commit()
    print(f"TOPLAM sözlük {n_a} · soru {len(moved)} · deneme {len(exams)} · atlanan {n_skip} · "
          f"{'UYGULANDI' if apply else 'kuru çalışma (yazılmadı)'}")


if __name__ == "__main__":
    main()
