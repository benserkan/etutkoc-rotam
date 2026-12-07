# -*- coding: utf-8 -*-
"""Maarif 10. sınıf — 5 soru bankasının katalog JSON'larını üretir (2026-12-07).

  Biyotik 10 Biyoloji · KafaDengi Extra 10 TDE · KafaDengi Extra 10 Kimya ·
  Kondisyon 10 Fizik · Aydın 10 Kimya

Kaynaklar: taranmış PDF'ler (Biyotik, KafaDengi TDE, Aydın Kimya — tüm sayfa
üst şeritleri test rozetleriyle doğrulandı) ve fliphtml5 içindekiler sayfaları
(KafaDengi Kimya, Kondisyon Fizik — yalnız içindekiler okundu).

  python scripts/build_maarif_10_ek_catalog.py
  PYTHONPATH=. python scripts/seed_book_catalog_json.py data/kitap-katalog/<dosya>.json --no-map
"""
from __future__ import annotations

import json
import math
from pathlib import Path

OUT = Path(__file__).resolve().parent.parent / "data" / "kitap-katalog"


def book(fname, name, publisher, subject, rows, warnings, evidence):
    labels = [r[0] for r in rows]
    assert len(labels) == len(set(labels)), [l for l in labels if labels.count(l) > 1]
    data = {
        "name": name,
        "publisher": publisher,
        "type": "soru_bankasi",
        "target_graduate": False,
        "target_grade_min": 10,
        "target_grade_max": 10,
        "curriculum_model": "maarif_lise",
        "subject": subject,
        "sections": [{"label": l, "test_count": n, "topic": t} for l, n, t in rows],
        "warnings": warnings,
        "evidence": evidence,
    }
    (OUT / fname).write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"{fname}: {len(rows)} bölüm · {sum(r[1] for r in rows)} test")


def half(a, b):
    """Sayfa aralığı a-b (dahil) → test sayısı (test = 2 sayfa; tek sayfa kalan = 1 test)."""
    return math.ceil((b - a + 1) / 2)


# ───────────────────────── Biyotik 10 Biyoloji ─────────────────────────
ATP = "Canlılıkta Enerji ve ATP"
FOT = "Fotosentez"
KEM = "Kemosentez"
SOL = "Hücresel Solunum (Oksijenli Solunum)"
FER = "Fermantasyon"
SIN = "Sindirim Sistemleri"
EKB = "Ekosistemin Bileşenleri"
KOM = "Komünite ve Popülasyon Ekolojisi"
MAD = "Madde Döngüleri ve Enerji Akışı"
SUR = "Ekolojik Sürdürülebilirlik ve Çevre Sorunları"
BIY = "Biyoçeşitliliğin Korunması"

book(
    "biyotik_10_biyoloji_maarif.json",
    "Biyotik 10. Sınıf Biyoloji Soru Bankası (Maarif)",
    "Biyotik Yayınları",
    "Biyoloji",
    [
        ("Canlılık İçin Enerjinin Önemi ve ATP", 3, ATP),
        ("Bölüm Değerlendirme — Canlılık İçin Enerjinin Önemi", 2, ATP),
        ("Fotosentez", 10, FOT),
        ("Fotosentez ve Kemosentez", 3, KEM),
        ("Bölüm Değerlendirme — Fotosentez ve Kemosentez", 4, ""),
        ("Canlılarda Sindirim ve Sindirim Yapıları", 4, SIN),
        ("İnsanda Sindirim", 7, SIN),
        ("Bölüm Değerlendirme — Canlılarda Sindirim", 5, SIN),
        ("Oksijenli Solunum", 7, SOL),
        ("Oksijenli Solunum ve Fermantasyon", 6, FER),
        ("Bölüm Değerlendirme — Hücresel Solunum ve Fermantasyon", 4, ""),
        ("Ekosistemin Bileşenleri: Cansız (Abiyotik) ve Canlı (Biyotik) Bileşenler", 3, EKB),
        ("Komünitelerde ve Popülasyonlarda Görülen Etkileşimler: Komünite", 5, KOM),
        ("Komünitelerde ve Popülasyonlarda Görülen Etkileşimler: Popülasyon", 4, KOM),
        ("Bölüm Değerlendirme — Ekosistemin Bileşenleri, Komüniteler ve Popülasyonlar", 4, ""),
        ("Ekosistemdeki Madde ve Enerji Akışı", 6, MAD),
        ("Ekosistemdeki Madde ve Enerji Akışı, Madde Döngüleri", 7, MAD),
        ("Bölüm Değerlendirme — Ekosistemdeki Madde ve Enerji Akışı", 4, MAD),
        ("Ekolojik Sürdürülebilirlik, Ekolojik Ayak İzi", 6, SUR),
        ("Doğal Kaynakların ve Biyoçeşitliliğin Korunması, Atık Yönetimi", 2, BIY),
        ("Bölüm Değerlendirme — Ekolojik Sürdürülebilirlik", 3, ""),
    ],
    [],
    "Taranmış PDF (224 s.). İçindekiler + tüm sayfaların üst şeridi (ANALİZ / SENTEZ "
    "test numaraları) okundu: her test 2 sayfa, numara bölüm içinde kesintisiz "
    "(ANALİZ konu testleri → SENTEZ bölüm değerlendirme). Zincirlerde boşluk yok; "
    "99 test × 2 sayfa = 198 sayfa.",
)

# ───────────────────────── KafaDengi Extra 10 TDE ─────────────────────────
TDE_ROWS = [
    # 1. Tema — Sözün Ezgisi
    ("Şiirde Ahenk", 1, ""),
    ("Sözlü Dönem Şiiri", 1, "Koşuk"),
    ("Halk Şiiri - I - II", 1, "Koşma"),
    ("Halk Şiiri - III", 1, ""),
    ("Masal", 1, "Masal"),
    ("1. Tema I. Bölüm Tarama Testi (Edebiyat)", 1, ""),
    ("İsimler", 2, ""),
    ("Sıfatlar", 2, ""),
    ("İsim Tamlamaları", 2, ""),
    ("Sıfat Tamlaması", 2, ""),
    ("Yazım Kuralları - I", 1, ""),
    ("Noktalama İşaretleri - I", 1, ""),
    ("Kelimede Anlam", 1, ""),
    ("1. Tema II. Bölüm Tarama Testleri (Dil Bilgisi, Yazım ve Noktalama)", 2, ""),
    ("1. Tema Tarama Testi — Sözün Ezgisi", 1, ""),
    ("Sarmal Deneme Sınavı - 1", 1, ""),
    # 2. Tema — Kelimelerin Ritmi
    ("Divan Şiiri", 4, "Gazel"),
    ("Saf (Öz) Şiir", 1, "Saf Şiir"),
    ("Sohbet - Podcast", 1, "Söyleşi"),
    ("Zamirler (Adıllar)", 1, ""),
    ("Edat - Bağlaç - Ünlem", 2, ""),
    ("Yazım Kuralları - II", 2, ""),
    ("Noktalama İşaretleri - II", 2, ""),
    ("Paragrafta Anlam", 1, ""),
    ("Anlatım Biçimleri - Düşünceyi Geliştirme Yolları", 1, ""),
    ("Cümlede Anlam - I", 2, ""),
    ("2. Tema Tarama Testleri — Kelimelerin Ritmi", 2, ""),
    ("Sarmal Deneme Sınavı - 2", 1, ""),
    # 3. Tema — Dünden Bugüne
    ("Destanlar", 2, "Destan"),
    ("Mesnevi", 1, "Mesnevi"),
    ("Halk Hikâyeleri", 1, "Halk Hikâyesi"),
    ("Fabl", 1, "Fabl"),
    ("Zarflar", 1, ""),
    ("Yazım Kuralları - III", 1, ""),
    ("Noktalama İşaretleri - III", 2, ""),
    ("Paragrafta Yapı (3. Tema)", 1, ""),
    ("Cümlede Anlam - II", 1, ""),
    ("3. Tema Bölüm Tarama Testi", 1, ""),
    ("3. Tema Tarama Testi — Dünden Bugüne", 1, ""),
    ("Sarmal Deneme Sınavı - 3", 1, ""),
    # 4. Tema — Nesillerin Mirası
    ("Türk Edebiyatının Tarihsel Gelişim Süreci ve Temel Nitelikleri", 1, ""),
    ("Dede Korkut Hikâyeleri", 1, "Dede Korkut Hikâyeleri"),
    ("Türk Edebiyatında Hikâyenin Tarihsel Süreci", 1, ""),
    ("Tanzimat Dönemi Şiiri", 1, "Tanzimat ve Servetifünun Edebiyatı"),
    ("Millî Edebiyat Dönemi Hikâyesi", 1, "Millî Edebiyat"),
    ("4. Tema I. Bölüm Tarama Testi (Edebiyat)", 1, ""),
    ("Fiiller", 2, ""),
    ("Yazım Kuralları - IV", 2, ""),
    ("Noktalama İşaretleri - IV", 2, ""),
    ("4. Tema II. Bölüm Tarama Testi (Dil Bilgisi, Yazım ve Noktalama)", 1, ""),
    ("Cümlede Anlam - III", 2, ""),
    ("Paragrafta Yapı (4. Tema)", 2, ""),
    ("4. Tema III. Bölüm Tarama Testi", 1, ""),
    ("4. Tema Tarama Testi — Nesillerin Mirası", 1, ""),
    ("Sarmal Deneme Sınavı - 4", 1, ""),
]
book(
    "kafadengi_10_tde_extra.json",
    "KafaDengi 10. Sınıf Extra Türk Dili ve Edebiyatı Soru Bankası",
    "KafaDengi Yayınları",
    "Türk Dili ve Edebiyatı",
    TDE_ROWS,
    [
        "Mensur Şiir ve Radyo Tiyatrosu bölümlerinde konu testi yok (yalnız Extra Bilgi + Etkinlik) — satır açılmadı.",
        "Extra Yazılı 1-4 (açık uçlu yazılı provaları), Extra Bilgi ve Extra Etkinlik sayfaları teste sayılmadı.",
        "Dil bilgisi / yazım / paragraf bölümlerinin Maarif TDE müfredatında alt başlığı yok — eşleştirmesiz bırakıldı.",
    ],
    "Taranmış PDF (256 s.). İçindekiler + tüm sayfaların üst şeridindeki test rozetleri okundu. "
    "Test sayısı = konu başına en büyük TEST numarası (bir test 1 ya da 2 sayfa; "
    "aralık n sayfa → ⌈n/2⌉ test kuralı her bölümde rozetlerle tuttu).",
)

# ───────────────────────── KafaDengi Extra 10 Kimya ─────────────────────────
K_OLU = "Kimyasal Tepkimelerin Oluşumu"
K_TUR = "Kimyasal Tepkime Türleri"
K_MOL = "Mol Kavramı"
K_STO = "Denklem Denkleştirme ve Stokiyometri"
K_GAZ = "Gazlar ve Gaz Yasaları"
K_IDE = "İdeal Gaz Yasası"
K_DIF = "Difüzyon ve Efüzyon"
K_COZ = "Çözünme Süreci ve Çözünürlük"
K_DER = "Derişim Birimleri (Molarite, ppm)"
K_ETK = "Çözünürlüğe Etki Eden Faktörler"
K_SIN = "Çözeltilerin Sınıflandırılması"
K_KOL = "Koligatif Özellikler"
K_YES = "Yeşil Kimya ve Atmosferdeki Tepkimeler"

book(
    "kafadengi_10_kimya_extra.json",
    "KafaDengi 10. Sınıf Extra Kimya Soru Bankası",
    "KafaDengi Yayınları",
    "Kimya",
    [
        ("Kimyasal Değişimler / Tepkimelerin Oluşumu", half(11, 15), K_OLU),
        ("Kimyasal Tepkime Türleri", half(19, 23), K_TUR),
        ("Bölüm Tarama — Tepkimelerin Oluşumu ve Tepkime Türleri", half(24, 27), ""),
        ("Mol Kavramı", half(31, 35), K_MOL),
        ("Mol Hesaplamaları", half(39, 43), K_MOL),
        ("Bölüm Tarama — Mol Kavramı ve Mol Hesaplamaları", half(44, 47), K_MOL),
        ("Kimyasal Tepkimeler (Denkleştirme)", half(51, 55), K_STO),
        ("Kimyasal Hesaplamalar", half(59, 63), K_STO),
        ("Bölüm Tarama — Kimyasal Tepkimeler ve Hesaplamalar", half(64, 67), K_STO),
        ("Gazların Özellikleri", half(71, 75), K_GAZ),
        ("Gazların Kinetik Moleküler Teorisi - Gaz Yasaları", half(79, 83), K_GAZ),
        ("Bölüm Tarama — Gazların Özellikleri ve Gaz Yasaları", half(84, 87), K_GAZ),
        ("İdeal Gaz Yasası", half(91, 95), K_IDE),
        ("Gazlarda Difüzyon ve Efüzyon", half(99, 103), K_DIF),
        ("Bölüm Tarama — İdeal Gaz Yasası, Difüzyon ve Efüzyon", half(104, 107), ""),
        ("1. Tema Tarama Testleri — Etkileşim", half(108, 113), ""),
        ("Sarmal Deneme Sınavı - 1", 1, ""),
        ("Çözünme Süreci", half(123, 127), K_COZ),
        ("Maddelerin Birbiri İçindeki Çözünebilirliği", half(131, 135), K_COZ),
        ("Bölüm Tarama — Çözünme Süreci ve Çözünebilirlik", half(136, 139), K_COZ),
        ("Çözünme Olayının Sınıflandırılması", half(143, 147), K_COZ),
        ("Çözünürlük", half(151, 155), K_COZ),
        ("Çözünürlüğe Etki Eden Faktörler", half(159, 163), K_ETK),
        ("Bölüm Tarama — Çözünürlük ve Etki Eden Faktörler", half(164, 167), ""),
        ("Çözeltilerin Sınıflandırılması", half(171, 175), K_SIN),
        ("Derişim Birimleri (Molarite, ppm)", half(179, 183), K_DER),
        ("Bölüm Tarama — Çözeltilerin Sınıflandırılması ve Derişim Birimleri", half(184, 187), ""),
        ("Koligatif Özellikler", half(191, 195), K_KOL),
        ("Bölüm Tarama — Koligatif Özellikler", half(196, 199), K_KOL),
        ("2. Tema Tarama Testleri — Çeşitlilik", half(200, 205), ""),
        ("Sarmal Deneme Sınavı - 2", 1, ""),
        ("Yeşil Kimya / Çevresel ve Ekolojik Sürdürülebilirlik", half(215, 217), K_YES),
        ("Atmosferdeki Tepkimeler / Küresel Sorunlar", half(221, 225), K_YES),
        ("Bölüm Tarama — Sürdürülebilirlik", half(226, 229), K_YES),
        ("3. Tema Tarama Testleri — Sürdürülebilirlik", half(230, 233), K_YES),
        ("Sarmal Deneme Sınavı - 3", 1, ""),
    ],
    [
        "Test sayıları içindekilerdeki sayfa aralıklarından hesaplandı (n sayfa → ⌈n/2⌉ test). "
        "Kural 5 açılışta test rozetleriyle doğrulandı (11-15 → 3 test, 24-27 → 2, 200-201 → Tema Tarama 1, "
        "215-217 → 2); tüm kitap sayfa sayfa taranmadı.",
        "Extra Yazılı 1-3, Extra Bilgi ve Extra Etkinlik sayfaları teste sayılmadı.",
    ],
    "fliphtml5 (online.fliphtml5.com/fxsej/thoy, 240 s.) — yalnız içindekiler sayfası ve 5 örnek açılışın "
    "üst başlığı okundu. Aynı serinin TDE kitabı (taranmış PDF) tüm sayfalarıyla aynı kuralı doğruladı.",
)

# ───────────────────────── Kondisyon 10 Fizik ─────────────────────────
F_SH = "Sabit Hızlı Hareket"
F_SI = "Sabit İvmeli Hareket"
F_SD = "Serbest Düşme"
F_IB = "İki Boyutta Hareket (Atışlar)"
F_IS = "İş, Enerji ve Güç"
F_EB = "Enerji Biçimleri"
F_ME = "Mekanik Enerji"
F_EK = "Enerji Kaynakları"
F_BD = "Basit Elektrik Devreleri"
F_EA = "Elektrik Akımı"
F_OH = "Ohm Yasası"
F_DB = "Dirençlerin Bağlanması"
F_UB = "Üreteçlerin Bağlanması"
F_DT = "Dalgaların Temel Kavramları"
F_DC = "Dalga Çeşitleri"
F_PH = "Periyodik Hareketler"
F_SU = "Su Dalgalarında Yansıma ve Kırılma"
F_RZ = "Rezonans ve Deprem"

book(
    "kondisyon_10_fizik_maarif.json",
    "Kondisyon 10. Sınıf Fizik Soru Bankası (Maarif Model)",
    "Kondisyon Yayınları",
    "Fizik",
    [
        ("Hareket (Temel Kavramlar)", 1, F_SH),
        ("Yatay Doğrultuda Sabit Hızlı Hareket", 7, F_SH),
        ("Yatay Doğrultuda Sabit İvmeli Hareket", 13, F_SI),
        ("Kuvvet ve Hareket — Ara Ölçme (Ölçme 22)", 1, ""),
        ("Sabit Düşme (İlk Hızsız)", 3, F_SD),
        ("Serbest Düşme (Aşağı Yönde Atış)", 3, F_SD),
        ("Serbest Düşme (Yukarı Yönde Atış)", 3, F_SD),
        ("İki Boyutta Sabit İvmeli Hareket", 7, F_IB),
        ("Kuvvet ve Hareket — Ünite Ölçmeleri (Ölçme 39-40)", 2, ""),
        ("İş", 3, F_IS),
        ("İş, Enerji ve Güç", 3, F_IS),
        ("Enerji Biçimleri", 3, F_EB),
        ("Mekanik Enerji (Potansiyel Enerji ve Kinetik Enerji)", 5, F_ME),
        ("Enerji Dönüşümleri", 1, F_ME),
        ("Mekanik Enerji Korunumu", 3, F_ME),
        ("Enerji Kaynakları", 3, F_EK),
        ("Enerji — Ünite Ölçmeleri (Ölçme 22-23)", 2, ""),
        ("Elektrik Akımı", 3, F_EA),
        ("Ohm Yasası", 3, F_OH),
        ("Dirençlerin Bağlanması", 4, F_DB),
        ("Üreteçlerin Bağlanması", 4, F_UB),
        ("Elektrik Akımının Oluşturabileceği Tehlikeler ve Topraklama", 3, F_BD),
        ("Elektrik — Ünite Ölçmeleri (Ölçme 18-20)", 3, ""),
        ("Dalgaların Temel Kavramları", 3, F_DT),
        ("Dalgaların Sınıflandırılması", 3, F_DC),
        ("Dalgaların Yayılma Süratini Etkileyen Etmenler", 3, F_DT),
        ("Periyodik Hareketler", 3, F_PH),
        ("Su Dalgalarında Yansıma ve Kırılma", 4, F_SU),
        ("Rezonans ve Deprem", 3, F_RZ),
        ("Dalgalar — Ünite Ölçmeleri (Ölçme 20-23)", 4, ""),
    ],
    [
        "Test (\"Ölçme\") sayıları içindekilerde basılı ölçme numara aralıklarından alındı; "
        "gövde sayfaları taranmadı. 106 ölçme ↔ 218 sayfa (s.6-223) ≈ 2 sayfa/ölçme ile tutarlı.",
    ],
    "fliphtml5 (online.fliphtml5.com/gpdgg/bgxx, 257 s.) — yalnız içindekiler sayfası okundu; "
    "her satırda ölçme aralığı yazılı (ör. 'Ölçme 9-Ölçme 21').",
)

# ───────────────────────── Aydın 10 Kimya ─────────────────────────
book(
    "aydin_10_kimya_maarif.json",
    "Aydın 10. Sınıf Kimya Soru Bankası (Maarif)",
    "Aydın Yayınları",
    "Kimya",
    [
        ("Kimyasal Değişimler", 1, K_OLU),
        ("Tepkime Türleri (Çökelme, İndirgenme-Yükseltgenme, Asit-Baz)", 3, K_TUR),
        ("Fark Attıran Sorular — Kimyasal Değişimler ve Tepkime Türleri", 1, ""),
        ("Mol - Tanecik İlişkisi", 3, K_MOL),
        ("Mol - Kütle İlişkisi", 2, K_MOL),
        ("Mol Hesaplamaları Farklı Problem Tipleri", 1, K_MOL),
        ("Fark Attıran Sorular — Mol Kavramı (Konu Tarama)", 8, K_MOL),
        ("Kimyasal Tepkime Denklemlerinin Denkleştirilmesi", 1, K_STO),
        ("Kimyasal (Stokiyometrik) Hesaplamalar", 2, K_STO),
        ("Artan Madde Problemleri", 2, K_STO),
        ("Yüzde Verim Problemleri", 2, K_STO),
        ("Fark Attıran Sorular — Kimyasal Hesaplamalar (Konu Tarama)", 4, K_STO),
        ("Gazların Özellikleri", 2, K_GAZ),
        ("Boyle Yasası", 3, K_GAZ),
        ("Charles Yasası", 2, K_GAZ),
        ("Gay Lussac Yasası", 2, K_GAZ),
        ("Avogadro Yasası (Avogadro Hipotezi)", 2, K_GAZ),
        ("Gazların Özellikleri ve İdeal Gaz Denklemi", 3, K_IDE),
        ("Gazların Yayılma Hızı", 1, K_DIF),
        ("Meraklısına — Gazların Yayılma Hızı", 1, K_DIF),
        ("Fark Attıran Sorular — Gazlar (Konu Tarama)", 6, ""),
        ("Çözünme Süreci, Çözünme Olayının Sınıflandırılması", 2, K_COZ),
        ("Derişim Birimleri", 1, K_DER),
        ("Çözeltilerin Deriştirilmesi ve Seyreltilmesi", 2, K_DER),
        ("Çözünürlük", 1, K_COZ),
        ("Çözünürlüğe Etki Eden Faktörler", 2, K_ETK),
        ("Çözeltilerin Sınıflandırılması / Çözünürlük Hesaplamaları", 2, K_SIN),
        ("Meraklısına — İyon Derişimi", 1, K_DER),
        ("Koligatif Özellikler", 2, K_KOL),
        ("Fark Attıran Sorular — Çözeltiler (Konu Tarama)", 6, ""),
        ("Yeşil Kimya, Çevresel ve Ekolojik Sürdürülebilirlik", 4, K_YES),
        ("Fark Attıran Sorular — Sürdürülebilirlik (Konu Tarama)", 2, K_YES),
    ],
    [
        "Konu Özeti ve Çözümlü Örnekler, 'Öğrenme Çıktısı – Öğrendiğini Uygula' etkinlikleri ve "
        "'Yazılıya Hazırlanalım' sayfaları teste sayılmadı (yalnız TEST rozetli sayfalar).",
        "'Meraklısına' testleri kitapta 'isteğe bağlı çözülecektir' notuyla basılı.",
    ],
    "Taranmış PDF (280 s.). İçindekiler + tüm sayfaların üst şeridi okundu: her test 2 sayfa, "
    "TEST numarası ana konu içinde kesintisiz (5 · 14 · 11 · 22 · 19 · 6 = 77 test), zincirlerde boşluk yok.",
)

# ───────────────────────── Palme 10 Enerji Biyoloji (2 fasikül) ─────────────────────────
def palme(ad, oh, st, tc, en, topic):
    return [
        (f"{ad} — Öğrenme Hedefleri", oh, topic),
        (f"{ad} — Stajyer Testler", st, topic),
        (f"{ad} — Tecrübe Testleri", tc, topic),
        (f"{ad} — Enerjik Testler", en, topic),
    ]


book(
    "palme_10_enerji_biyoloji_fasikul.json",
    "Palme 10. Sınıf Enerji Biyoloji Konu Özetli Soru Fasikülleri (2 Fasikül)",
    "Palme Yayınevi",
    "Biyoloji",
    palme("Fotosentez", 17, 4, 3, 3, FOT)
    + palme("Sindirim", 9, 3, 3, 3, SIN)
    + palme("Hücresel Solunum", 9, 3, 3, 3, SOL)
    + palme("Komünitelerde ve Popülasyonlarda Görülen Etkileşimler ve Değişimler", 10, 3, 3, 3, KOM)
    + palme("Ekosistem Ekolojisi", 9, 3, 3, 3, MAD)
    + palme("Ekolojik Sürdürülebilirliğin Önemi", 4, 2, 2, 2, SUR),
    [
        "Kullanıcı kararı (2026-12-07): 'Öğrenme Hedefi' sayfaları (konu özeti + kısa uygulama) da 1'er test sayıldı.",
        "'Yazılıya Hazırlık' bölümleri teste sayılmadı.",
        "Platform listesinde son bölümde bir satır 'Tecrübe Test 13' diye yanlış numaralı; sıraya göre 2 Tecrübe testi sayıldı.",
    ],
    "Palme Dijital video çözüm ağacı (dijital.palmeyayinevi.com, kitap 2853 = 1. fasikül, 2852 = 2. fasikül): "
    "bölüm başına Öğrenme Hedefi / Stajyer / Tecrübe / Enerjik test listesi. Kitap sayfaları görülmedi.",
)

# ───────────────────────── Bilgi Sarmal 10 Kimya ─────────────────────────
book(
    "bilgisarmal_10_kimya.json",
    "Bilgi Sarmal 10. Sınıf Kimya Soru Bankası",
    "Bilgi Sarmal Yayınları",
    "Kimya",
    [
        ("Kimyasal Değişimler", 2, K_OLU),
        ("Tepkime Türleri (Çökelme, İndirgenme-Yükseltgenme, Asit-Baz, Karma)", 4, K_TUR),
        ("Mol Kavramı", 12, K_MOL),
        ("Kimyasal Tepkimelerin Denkleştirilmesi", 2, K_STO),
        ("Kimyasal Hesaplamalar", 13, K_STO),
        ("Kimyasal Tepkimeler — Tema Testleri", 9, ""),
        ("Kimyasal Tepkimeler — Beceri Temelli Testler", 4, ""),
        ("Gazların Genel Özellikleri", 2, K_GAZ),
        ("Gaz Yasaları (Boyle, Charles, Gay Lussac, Avogadro, Karma)", 5, K_GAZ),
        ("İdeal Gaz Denklemi", 5, K_IDE),
        ("Graham Difüzyon ve Efüzyon Yasası", 2, K_DIF),
        ("Gazlar — Tema Testleri", 6, ""),
        ("Gazlar — Beceri Temelli Testler", 3, ""),
        ("Sarmal Testler I-II (1. Tema)", 2, ""),
        ("Çözünme Süreci (Maddelerin Birbiri İçerisindeki Çözünebilirliği)", 2, K_COZ),
        ("Çözünme Olayının Sınıflandırılması", 2, K_COZ),
        ("Molarite", 4, K_DER),
        ("Çözünürlük", 5, K_COZ),
        ("Çözeltilerin Sınıflandırılması", 3, K_SIN),
        ("Koligatif Özellikler", 3, K_KOL),
        ("Çözeltiler — Tema Testleri", 8, ""),
        ("Çözeltiler — Beceri Temelli Testler", 4, ""),
        ("Sarmal Test III (2. Tema)", 1, ""),
        ("Makro ve Mikro Ölçekli Deneyler", 1, K_YES),
        ("Atmosferdeki Tepkimeler ve Küresel Sorunlar", 1, K_YES),
        ("Yeşil Kimya — Tema Testleri", 2, K_YES),
    ],
    [
        "1. bölümün 33. öğrenme testinin adı videoda görünmedi (liste TEST-32 'Kimyasal Hesaplamalar XII'de kesiliyor); "
        "video çözüm sitesinde 33 öğrenme testi olduğu için Kimyasal Hesaplamalar 13 sayıldı.",
        "Etkinlik ve Yazılıya Hazırlık sayfaları teste sayılmadı.",
    ],
    "Yayınevinin tanıtım videosunda (YouTube H8JFix4RI50, 10:48-14:44) gösterilen içindekiler sayfaları + "
    "Bilgi Sarmal video çözüm sitesindeki test listesi (46 + 25 + 32 + 4 = 107) — iki kaynak birbirini tutuyor.",
)

# ───────────────── KafaDengi 10 Matematik Haftalık Süreç Uygulamaları ─────────────────
book(
    "kafadengi_10_matematik_haftalik_surec.json",
    "KafaDengi 10. Sınıf Matematik KOD Haftalık Süreç Uygulamaları",
    "Kafa Dengi Yayınları",
    "Matematik",
    [(f"Hafta {i}", 1, "") for i in range(1, 31)],
    [
        "İçindekiler yayınlanmamış; kapaktaki '30 haftalık uygulama' bilgisine göre her hafta 1 test sayıldı (koç kararı).",
        "Haftaların konuları bilinmediği için müfredat bağı kurulmadı.",
    ],
    "Kapak görseli (30 haftalık uygulama · tam 790 soru · Maarif modeli); içindekiler sayfası görülmedi.",
)

# ───────────────────────── Bilgi Sarmal 10 Fizik ─────────────────────────
book(
    "bilgisarmal_10_fizik.json",
    "Bilgi Sarmal 10. Sınıf Fizik Soru Bankası",
    "Bilgi Sarmal Yayınları",
    "Fizik",
    [
        ("Sabit Hızlı Hareket (grafikler dahil)", 6, "Sabit Hızlı Hareket"),
        ("Bir Boyutta Sabit İvmeli Hareket (grafikler dahil)", 10, "Sabit İvmeli Hareket"),
        ("Serbest Düşme", 4, "Serbest Düşme"),
        ("İki Boyutta Sabit İvmeli Hareket", 8, "İki Boyutta Hareket (Atışlar)"),
        ("Kuvvet ve Hareket — Ünite Testleri", 3, ""),
        ("Kuvvet ve Hareket — Beceri Temelli Test", 1, ""),
        ("İş, Enerji ve Güç", 4, "İş, Enerji ve Güç"),
        ("Mekanik Enerji", 6, "Mekanik Enerji"),
        ("Enerji Kaynakları", 1, "Enerji Kaynakları"),
        ("Enerji — Ünite Testleri", 2, ""),
        ("Enerji — Beceri Temelli Test", 1, ""),
        ("Sarmal Test 1", 1, ""),
        ("Akım, Potansiyel Fark ve Direnç", 3, "Elektrik Akımı"),
        ("Ohm Yasası", 2, "Ohm Yasası"),
        ("Dirençlerin Bağlanması", 6, "Dirençlerin Bağlanması"),
        ("Devre Elemanları", 5, "Basit Elektrik Devreleri"),
        ("Üreteçler", 4, "Üreteçlerin Bağlanması"),
        ("Elektrik Kazalarından Korunma ve Topraklama", 2, "Basit Elektrik Devreleri"),
        ("Elektrik — Ünite Testleri", 4, ""),
        ("Elektrik — Beceri Temelli Test", 1, ""),
        ("Sarmal Test 2", 1, ""),
        ("Dalgaların Temel Kavramları", 2, "Dalgaların Temel Kavramları"),
        ("Dalgaların Sınıflandırılması", 2, "Dalga Çeşitleri"),
        ("Dalgaların Yayılma Hızı", 2, "Dalgaların Temel Kavramları"),
        ("Periyodik Hareketler", 2, "Periyodik Hareketler"),
        ("Su Dalgalarında Yansıma", 2, "Su Dalgalarında Yansıma ve Kırılma"),
        ("Su Dalgalarında Kırılma", 2, "Su Dalgalarında Yansıma ve Kırılma"),
        ("Ses ve Deprem Dalgaları", 2, "Rezonans ve Deprem"),
        ("Dalgalar — Ünite Testleri", 4, ""),
        ("Dalgalar — Beceri Temelli Test", 1, ""),
        ("Sarmal Test 3", 1, ""),
    ],
    [
        "İçindekilerde 4. ünitenin başlığı yanlışlıkla 'Enerji' basılmış; konular Dalgalar ünitesine ait.",
        "Bilgi Alanı, Köprü Kurma, Etkinlik ve Yazılıya Hazırlık sayfaları teste sayılmadı.",
    ],
    "PDF içindekiler sayfaları (s.4-6): 32 + 15 + 28 + 20 = 95 test, her satır tek tek okundu.",
)

# ───────────────────────── Bilgi Sarmal 10 Biyoloji ─────────────────────────
book(
    "bilgisarmal_10_biyoloji.json",
    "Bilgi Sarmal 10. Sınıf Biyoloji Soru Bankası",
    "Bilgi Sarmal Yayınları",
    "Biyoloji",
    [
        ("Canlıların Yaşamını Devam Ettirmesi İçin Enerjinin Gerekliliği", 2, "Canlılıkta Enerji ve ATP"),
        ("Fotosentez Reaksiyonları, Kullanılan ve Üretilen Maddeler", 7, "Fotosentez"),
        ("Enerji — Tema Testleri 1-5", 5, ""),
        ("Sarmal Test 1", 1, ""),
        ("Canlılarda Sindirim Çeşitleri ve Yapılarının Sınıflandırılması", 4, "Sindirim Sistemleri"),
        ("İnsanda Sindirim, Emilim ve Taşıma", 3, "Sindirim Sistemleri"),
        ("Enerji — Tema Testleri 6-9", 4, ""),
        ("Sarmal Test 2", 1, ""),
        ("Hücresel Solunum Reaksiyonları", 4, "Hücresel Solunum (Oksijenli Solunum)"),
        ("Fermantasyon", 3, "Fermantasyon"),
        ("Enerji — Tema Testleri 10-14", 5, ""),
        ("Enerji — Beceri Temelli Testler", 5, ""),
        ("Sarmal Test 3", 1, ""),
        ("Ekosistemin Cansız ve Canlı Bileşenleri Arasındaki İlişkiler", 3, "Ekosistemin Bileşenleri"),
        ("Tür İçi ve Türler Arası Etkileşimler", 3, "Komünite ve Popülasyon Ekolojisi"),
        ("Komünite Ekolojisi (Süksesyon)", 1, "Komünite ve Popülasyon Ekolojisi"),
        ("Popülasyon Ekolojisi", 2, "Komünite ve Popülasyon Ekolojisi"),
        ("Ekoloji — Tema Testleri 1-5", 5, ""),
        ("Ekosistemde Enerji Akışı ve Ekolojik Piramitler", 2, "Madde Döngüleri ve Enerji Akışı"),
        ("Madde Döngüleri", 2, "Madde Döngüleri ve Enerji Akışı"),
        ("Ekoloji — Tema Testleri 6-8", 3, ""),
        ("Sarmal Test 4", 1, ""),
        ("Ekolojik Sürdürülebilirliğin Önemi ve Kısıtlayan Durumlar", 5, "Ekolojik Sürdürülebilirlik ve Çevre Sorunları"),
        ("Ekolojik Ayak İzini Küçültebilme Yolları", 1, "Ekolojik Sürdürülebilirlik ve Çevre Sorunları"),
        ("Doğal Kaynakların ve Biyoçeşitliliğin Korunması", 1, "Biyoçeşitliliğin Korunması"),
        ("Atık Yönetimi", 1, "Ekolojik Sürdürülebilirlik ve Çevre Sorunları"),
        ("Ekoloji — Tema Testleri 9-10", 2, ""),
        ("Ekoloji — Beceri Temelli Testler", 5, ""),
        ("Sarmal Test 5", 1, ""),
    ],
    ["Etkinlik ve Yazılıya Hazırlık sayfaları teste sayılmadı."],
    "PDF içindekiler sayfaları (s.4-6): 1. Tema 45 + 2. Tema 38 = 83 test, her satır tek tek okundu.",
)
