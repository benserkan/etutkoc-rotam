# -*- coding: utf-8 -*-
"""Maarif 9-10-11 Matematik: Orijinal (3 soru bankası + 9. sınıf ODF) ve
Bilgi Sarmal 10 katalog JSON'larını üretir (2026-12-05).

Kaynak: taranmış PDF'ler (metin katmanı yok). Yapı içindekiler sayfalarından
okundu; Orijinal 9 SB'de tüm sayfa başlıkları, Orijinal 10 SB'de ilk iki tema
başlıklarla karşılaştırıldı. ODF'de içindekiler yok — tüm sayfa başlıkları
tarandı.

  python scripts/build_maarif_orijinal_bs_catalog.py
  PYTHONPATH=. python scripts/seed_book_catalog_json.py data/kitap-katalog/<dosya>.json --no-map
"""
from __future__ import annotations

import json
import math
from pathlib import Path

OUT = Path(__file__).resolve().parent.parent / "data" / "kitap-katalog"

# --- Maarif Matematik konu adları (curriculum_data ile birebir) ---
UK = "Üslü ve Köklü İfadeler"
AR = "Gerçek Sayı Aralıkları"
SK = "Sayı Kümeleri ve İşlem Özellikleri"
OZ = "İki Kare Farkı ve Tam Kare Özdeşlikleri"
DF = "Doğrusal Fonksiyonlar ve Mutlak Değer Fonksiyonu"
DE = "Doğrusal Denklem ve Eşitsizlikler"
AL = "Algoritma Temelli Problemler"
MB = "Mantık Bağlaçları ve Niceleyiciler"
UA = "Üçgende Açı Özellikleri"
UKN = "Üçgende Kenar Özellikleri"
GD = "Geometrik Dönüşümler (Yansıma, Öteleme, Dönme)"
EB = "Üçgenlerde Eşlik ve Benzerlik (Tales, Öklid, Pisagor)"
IS9 = "Tek Değişkenli Veri Analizi (Histogram, Kutu Grafiği, Standart Sapma)"
OL9 = "Deneysel ve Teorik Olasılık"

TRO = "Dik Üçgende Trigonometrik Oranlar"
TRZ = "Trigonometrik Özdeşlikler"
YE = "Üçgende Yardımcı Elemanlar"
UAL = "Üçgende Alan"
SKT = "Sinüs ve Kosinüs Teoremleri"
IS10 = "İki Kategorik Değişken (İki Yönlü Tablo, Koşullu Sıklık)"
BOL = "Bölünebilme, Asal Çarpanlar, OBEB ve OKEK"
KAR = "Karesel Fonksiyonlar"
KKR = "Karekök ve Rasyonel Fonksiyonlar"
TERS = "Fonksiyonların Tersi"
IDE = "İlgili Denklem ve Eşitsizlikler"
SAY = "Sayma Stratejileri"
CAY = "Cebirsel İşlemlerin Algoritmik Yapısı"
NOK = "Noktanın Analitiği"
DOG = "Doğrunun Analitiği"
INU = "İki Nokta Arası Uzaklık"
KOS = "Koşullu Olasılık"
BBO = "Bağımlı ve Bağımsız Olaylar"
BAY = "Bayes Teoremi"

TRF = "Trigonometrik Fonksiyonlar"
ULF = "Üstel ve Logaritmik Fonksiyonlar"
BIL = "Fonksiyonlarla İşlemler ve Bileşke Fonksiyon"
DRT = "Dörtgenler ve Özel Dörtgenler"
COK = "Çokgenler"
IS11 = "İki Nicel Değişken (Serpme Diyagramı, Korelasyon)"


def book(fname, name, publisher, grade, rows, warnings, evidence, btype="soru_bankasi"):
    labels = [r[0] for r in rows]
    assert len(labels) == len(set(labels)), [l for l in labels if labels.count(l) > 1]
    data = {
        "name": name,
        "publisher": publisher,
        "type": btype,
        "target_graduate": False,
        "target_grade_min": grade,
        "target_grade_max": grade,
        "curriculum_model": "maarif_lise",
        "subject": "Matematik",
        "sections": [{"label": l, "test_count": n, "topic": t} for l, n, t in rows],
        "warnings": warnings,
        "evidence": evidence,
    }
    (OUT / fname).write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"{fname}: {len(rows)} bölüm · {sum(r[1] for r in rows)} test")


# ---------------------------------------------------------------- Orijinal 9
o9 = [
    ("Temel Kabul Soruları — Sayılar", 1, ""),
    ("Gerçek Sayıların Üslü Gösterimi", 10, UK),
    ("Gerçek Sayıların Köklü Gösterimi", 9, UK),
    ("Gerçek Sayılarda Küme", 3, AR),
    ("Gerçek Sayılarda Sayı Aralıkları", 2, AR),
    ("Gerçek Sayılarda Mutlak Değerli Aralıklar", 5, AR),
    ("Sayı Kümelerinde Sıralama", 4, SK),
    ("Önerme ve Mantık Bağlaçları (Sayılar)", 2, SK),
    ("Gerçek Sayılarda İşlem Özellikleri", 2, SK),
    ("Özdeşlikler", 2, OZ),
    ("Üslü Denklemler, İç İçe Kökler ve Sayılar Tema Testleri", 8, UK),
    ("Temel Kabul Soruları — Nicelikler ve Değişimler", 1, ""),
    ("Doğrusal Fonksiyonlar", 4, DF),
    ("Parçalı Fonksiyon ve Sabit Fonksiyon", 6, DF),
    ("Fonksiyonlarda Dönüşümler", 3, DF),
    ("Mutlak Değerli Fonksiyonlar", 5, DF),
    ("Fonksiyonlarda Eşitsizlikler", 7, DE),
    ("Temel Kabul Soruları — Geometrik Şekiller", 1, ""),
    ("Üçgende Açılar", 10, UA),
    ("Üçgende Açı-Kenar Bağıntıları", 5, UKN),
    ("Dönüşüm Geometrisi", 1, GD),
    ("Eş Üçgenler", 2, EB),
    ("Benzer Üçgenler", 13, EB),
    ("Öklid Bağıntısı", 3, EB),
    ("Pisagor Bağıntısı", 8, EB),
    ("Açı-Kenar Bağıntıları (Pisagor ile)", 2, UKN),
    ("İkizkenar-Eşkenar Üçgende Öklid ve Pisagor", 6, EB),
    ("Temel Kabul Soruları — Algoritma ve Bilişim", 1, ""),
    ("Algoritma Temelli Yaklaşımlarla Problem Çözme", 6, AL),
    ("Çizge Kuramı", 3, AL),
    ("Algoritmik Yapılar İçerisindeki Mantık Bağlaçları ve Niceleyiciler", 8, MB),
    ("Temel Kabul Soruları — İstatistiksel Araştırma Süreci", 1, ""),
    ("İstatistiksel Araştırma Süreci", 24, IS9),
    ("Temel Kabul Soruları — Veriden Olasılığa", 1, ""),
    ("Olayların Olasılığını Gözleme Dayalı Tahmin Etme", 9, OL9),
]
book(
    "orijinal_9_matematik.json",
    "Orijinal 9. Sınıf Matematik Soru Bankası",
    "Orijinal Yayınları", 9, o9,
    [
        "Bu kitapta test kısadır: çoğu test 1-2 sayfa. Test numarası TEMA içinde 1'den başlar "
        "(Sayılar 1-47 · Nicelikler 1-25 · Geometrik Şekiller 1-15 · Eşlik-Benzerlik 1-35 · "
        "Algoritma 1-17 · İstatistik 1-24 · Olasılık 1-9 = 172 test).",
        "İçindekiler iki yerde bir test eksik yazıyor (Üçgende Açılar 1-9, Açı-Kenar 10-14); "
        "sayfa başlıklarında Test 10 Üçgende Açı, Test 15 Açı-Kenar Bağıntıları — başlıklar esas alındı.",
        "Her temanın başındaki 'Temel Kabul Soruları' (2 sayfa, ön bilgi) 1 test sayıldı, konuya bağlanmadı. "
        "'Etkinlik' sayfaları sayılmadı.",
        "Konu satırlarındaki son testler 'Beceri Temelli Tema Testi'dir; ayrı satır yapılmadı "
        "(kitap aynı sayaçla numaralıyor).",
    ],
    "Taranmış PDF (337 s.). İçindekiler (s.3) test aralıkları + tüm sayfaların üst başlığı "
    "(SÜREÇ KONTROL TESTİ / BECERİ TEMELLİ TEMA TESTİ + konu + TEST n) gözle tarandı; "
    "tema başına son test numaraları 47/25/15/35/17/24/9.",
)

# --------------------------------------------------------------- Orijinal 10
o10 = [
    ("Temel Kabul Testi — Geometrik Şekiller", 1, ""),
    ("Dik Üçgende Trigonometri", 7, TRO),
    ("Trigonometrik Özdeşlikler", 1, TRZ),
    ("Birim Çemberi Tanıyalım", 2, TRO),
    ("Yönlü Açıyı Tanıyalım", 1, TRO),
    ("Trigonometrik Özdeşlikler ve Oranlar", 6, TRZ),
    ("Üçgende İç Açıortay Teoremi", 1, YE),
    ("Üçgende Dış Açıortay Teoremi", 1, YE),
    ("Açıortaydan Kollara Çizilen Dikler", 1, YE),
    ("Üçgende İç Teğet ve Dış Teğet Çemberin Merkezleri", 1, YE),
    ("Üçgende Açıortay", 10, YE),
    ("Üçgende Kenarortay", 7, YE),
    ("Üçgende Kenarorta Dikme Doğrusu", 1, YE),
    ("Üçgenin Yüksekliklerinin Kesim Noktası", 1, YE),
    ("Üçgenin Alanı", 14, UAL),
    ("Sinüs ve Kosinüs Teoremi", 9, SKT),
    ("Temel Kabul Testi — İstatistiksel Araştırma Süreci", 1, ""),
    ("İstatistiksel Araştırma Süreci", 2, IS10),
    ("İki Kategorik Değişken: İstatistiksel Problemi Oluşturma", 2, IS10),
    ("İki Kategorik Değişken: Verileri Toplama", 2, IS10),
    ("İki Kategorik Değişken: Verileri Analize Hazır Hale Getirme", 2, IS10),
    ("İki Kategorik Değişkenli İstatistiksel Araştırma Süreci", 4, IS10),
    ("Temel Kabul Testi — Sayılar", 1, ""),
    ("Asal Sayılar ve Bir Sayının Asal Çarpanları", 2, BOL),
    ("Bir Sayının Bölenlerinin Sayısı", 4, BOL),
    ("EBOB-EKOK", 6, BOL),
    ("Bölme ve Bölünebilme", 6, BOL),
    ("Temel Kabul Testi — Nicelikler ve Değişimler", 1, ""),
    ("Fonksiyonların Tanım ve Görüntü Kümeleri", 3, ""),
    ("Fonksiyonların Nitel Özellikleri (Test 4-6)", 3, ""),
    ("Tek-Çift Fonksiyonlar ve Grafikler", 2, ""),
    ("Fonksiyonların Nitel Özellikleri (Test 9-10)", 2, ""),
    ("Karesel Referans Fonksiyonlar ve Nitel Özellikleri", 8, KAR),
    ("Parabolün Tepe Noktası", 1, KAR),
    ("Parabolün En Büyük ve En Küçük Değeri", 1, KAR),
    ("Parabolün Simetri Ekseni", 1, KAR),
    ("Karesel Fonksiyonların Grafikleri", 1, KAR),
    ("Karesel Fonksiyonların Nitel Özellikleri", 8, KAR),
    ("Karekök Referans Fonksiyonu ve Nitel Özellikleri", 9, KKR),
    ("Rasyonel Referans Fonksiyonu ve Nitel Özellikleri", 9, KKR),
    ("Doğrusal Referans Fonksiyondan Türetilen Fonksiyonların Tersi", 1, TERS),
    ("Rasyonel Referans Fonksiyondan Türetilen Fonksiyonların Tersi", 1, TERS),
    ("Karesel Referans Fonksiyondan Türetilen Fonksiyonların Tersi", 1, TERS),
    ("Karekök Referans Fonksiyondan Türetilen Fonksiyonların Tersi", 1, TERS),
    ("Fonksiyonların Tersi", 3, TERS),
    ("Fonksiyonlarla İfade Edilen Denklem ve Eşitsizlik Problemleri", 5, IDE),
    ("Temel Kabul Testi — Sayma, Algoritma ve Bilişim", 1, ""),
    ("Sayma", 1, SAY),
    ("Toplama ve Çarpma Yoluyla Sayma", 2, SAY),
    ("Rakam ve Harf Problemleri", 1, SAY),
    ("Faktöriyel (Çarpansal)", 2, SAY),
    ("Nesnelerin Sıralanışı", 1, SAY),
    ("n Farklı Nesneden r Tanesinin Sıralama Sayısı", 1, SAY),
    ("İçinde Özdeş Nesneler Bulunan Topluluğun Sıralanması", 5, SAY),
    ("n Farklı Nesneden r Tanesinin Seçim Sayısı", 4, SAY),
    ("Güvercin Yuvası İlkesi ve Eşit Elemanlı İsimsiz Gruplama", 5, SAY),
    ("Mantık Bağlaçları ve Döngü İçeren Algoritmalar", 7, CAY),
    ("Nesnelerin Sıralanma Sayısını Hesaplayan Algoritmalar", 1, CAY),
    ("Temel Kabul Testi — Analitik İnceleme", 1, ""),
    ("Dik Koordinat Sisteminde İki Nokta Arası Uzaklık", 3, INU),
    ("Bir Doğru Parçasını Oranlı Bölen Noktanın Koordinatları", 4, NOK),
    ("Doğrunun Grafiğinin Çizilmesi", 1, DOG),
    ("Paralel ve Dik Doğruların Eğimleri Arasındaki İlişki", 1, DOG),
    ("Doğruların Birbirlerine Göre Durumları", 1, DOG),
    ("Doğru Denklemi Yazma", 1, DOG),
    ("Doğrunun Analitik İncelenmesi ve Gerçek Yaşam Problemleri", 9, DOG),
    ("Temel Kabul Testi — Veriden Olasılığa", 1, ""),
    ("Koşullu Olasılık", 3, KOS),
    ("Bağımlı ve Bağımsız Olayların Olasılıkları", 2, BBO),
    ("Bileşik Olayların Olasılıkları", 4, BBO),
    ("Bayes Teoremi", 2, BAY),
]
book(
    "orijinal_10_matematik.json",
    "Orijinal 10. Sınıf Matematik Soru Bankası",
    "Orijinal Yayınları", 10, o10,
    [
        "Test kısadır (çoğu 1-2 sayfa). Test numarası her ALT ÜNİTEDE 1'den başlar "
        "(ör. Trigonometri 1-17, Açıortay 1-14, Kenarortay 1-8, Alan 1-15, Sinüs-Kosinüs 1-9).",
        "Her temanın başındaki 'Temel Kabul Testi' (2 sayfa) 1 test sayıldı, konuya bağlanmadı.",
        "Genel fonksiyon başlıkları (tanım-görüntü kümesi, nitel özellikler, tek-çift) 10. sınıf "
        "konu listesinde ayrı başlık olmadığı için konuya bağlanmadı.",
    ],
    "Taranmış PDF (401 s.). İçindekiler (s.3-4) test aralıklarından; Tema 1 ve Tema 2 (s.7-133) "
    "sayfa başlıklarıyla karşılaştırıldı, birebir tuttu (17/14/8/15/9 ve 12).",
)

# --------------------------------------------------------------- Orijinal 11
o11 = [
    ("Temel Kabul Testi — İstatistiksel Araştırma Süreçleri", 1, ""),
    ("İstatistiksel Araştırma Süreci", 6, IS11),
    ("Beceri Temelli Tema Testleri — İstatistik", 5, IS11),
    ("Bağlam Temelli Tema Testleri — İstatistik", 2, IS11),
    ("Temel Kabul Testi — Dörtgenler", 1, ""),
    ("Dörtgende Açı Özellikleri", 16, DRT),
    ("Dörtgende Köşegen Özellikleri", 11, DRT),
    ("Dörtgende Alan Özellikleri", 12, DRT),
    ("Çokgenlerin Açı, Kenar, Köşegen, Simetri ve Alan Özellikleri", 8, COK),
    ("Temel Kabul Testi — Trigonometri", 1, ""),
    ("Birim Çember", 1, TRF),
    ("Yönlü Açılar", 1, TRF),
    ("Açı Ölçü Birimleri", 1, TRF),
    ("Esas Ölçü", 2, TRF),
    ("Trigonometrik Referans Fonksiyonlar", 2, TRF),
    ("Trigonometrik Özdeşlikler - 1", 5, TRF),
    ("Periyodik Fonksiyonlar", 1, TRF),
    ("Trigonometrik Fonksiyonların Grafikleri", 1, TRF),
    ("Trigonometrik Fonksiyonların Nitel Özellikleri", 5, TRF),
    ("Trigonometrik Özdeşlikler - 2 ve 3", 2, TRF),
    ("Trigonometrik Denklemler", 3, TRF),
    ("Beceri Temelli Tema Testleri — Trigonometri", 11, TRF),
    ("Bağlam Temelli Tema Testi — Trigonometri", 1, TRF),
    ("Temel Kabul Testi — Üstel ve Logaritmik Fonksiyonlar", 1, ""),
    ("Üstel Referans Fonksiyonu", 1, ULF),
    ("Üstel Fonksiyonların Nitel Özellikleri", 7, ULF),
    ("Beceri Temelli Tema Testleri — Üstel Fonksiyonlar", 4, ULF),
    ("Logaritmik Referans Fonksiyonu ve Nitel Özellikleri", 7, ULF),
    ("Logaritma Fonksiyonunun İşlem Özellikleri", 3, ULF),
    ("Üstel ve Logaritmik Denklemler", 1, ULF),
    ("Logaritmik Eşitsizlikler", 1, ULF),
    ("Bilgi Temelli Tema Testleri — Üstel ve Logaritma", 2, ULF),
    ("Beceri Temelli Tema Testleri — Üstel ve Logaritma", 3, ULF),
    ("Bağlam Temelli Tema Testleri — Üstel ve Logaritma", 2, ULF),
    ("Temel Kabul Testi — Fonksiyonlarla İşlemler", 1, ""),
    ("Bileşke Fonksiyonun Tanım Kümesi", 1, BIL),
    ("Bileşke Fonksiyonun Cebirsel Temsili", 2, BIL),
    ("Bileşke Fonksiyonda Değer Bulma", 3, BIL),
    ("Bileşke Fonksiyonun Görüntü Kümesi", 1, BIL),
    ("Bileşke Fonksiyon ile Modellenen Günlük Yaşam Problemleri", 1, BIL),
    ("Bileşke Fonksiyonun Nitel Özellikleri", 1, BIL),
    ("Beceri Temelli Tema Testleri — Bileşke Fonksiyon", 6, BIL),
    ("Bağlam Temelli Tema Testi — Bileşke Fonksiyon", 1, BIL),
    ("Fonksiyonlarda Dört İşlem", 4, BIL),
    ("Fonksiyonlarda Dört İşlem Günlük Yaşam Problemleri", 1, BIL),
    ("Beceri Temelli Tema Testleri — Fonksiyonlarda Dört İşlem", 3, BIL),
    ("Bağlam Temelli Tema Testi — Fonksiyonlarda Dört İşlem", 1, BIL),
]
book(
    "orijinal_11_matematik.json",
    "Orijinal 11. Sınıf Matematik Soru Bankası",
    "Orijinal Yayınları", 11, o11,
    [
        "Test kısadır (çoğu 1-2 sayfa). Test numarası TEMA içinde 1'den başlar; "
        "tema toplamları 14 / 48 / 37 / 32 / 26 = 157 test.",
        "Dörtgenler temasında içindekiler 'Test 40, 41, 42, 43, 44, 45, 45, 46, 47' yazıyor "
        "(45 iki kez) — aralık 40-47 kabul edildi, 8 test.",
        "Tema başındaki 'Temel Kabul Testi' kitabın kendi sayacında Test 1'dir; ayrı satır, konuya bağlanmadı "
        "(Dörtgenler temasında numarasız, yine 1 test sayıldı).",
        "Tema adları içindekilerde boş basılmış; satır adlarındaki tema adı içerikten yazıldı.",
    ],
    "Taranmış PDF (289 s.). Yapı içindekilerden (s.3-4) test aralıklarıyla alındı.",
)

# ---------------------------------------------------------- Bilgi Sarmal 10
def bs(kod, ad, oa, test, topic, uyg=0, testlabel="Tema Testleri, Yazılıya Hazırlık, Beceri Temelli Test"):
    rows = [(f"{kod} {ad} — Öğrenme Alanları", oa, topic)]
    if uyg:
        rows.append((f"{kod} {ad} — Uygulamalar", uyg, topic))
    if test:
        rows.append((f"{kod} {ad} — {testlabel}", test, topic))
    return rows


b10 = []
b10 += bs("1.1", "Dik Üçgende Trigonometrik Oranlar ve Özdeşlikler", 14, 6, TRO)
b10 += bs("1.2", "Üçgende Yardımcı Elemanlar", 8, 5, YE)
b10 += bs("1.3", "Üçgende Alan", 6, 6, UAL)
b10 += bs("1.4", "Sinüs ve Kosinüs Teoremleri", 2, 4, SKT)
b10 += bs("2.1-2.2", "İki Kategorik Değişkenli İstatistiksel Araştırma", 5, 5, IS10)
b10 += [("Sarmal Test 1 (Tema 1-2)", 1, "")]
b10 += bs("3.1", "Asal Çarpanlar ve Bölenler", 2, 5, BOL)
b10 += bs("3.2", "En Büyük Ortak Bölen - En Küçük Ortak Kat", 3, 5, BOL)
b10 += bs("3.3", "Bölünebilme Kuralları", 3, 4, BOL)
b10 += bs("4.1", "Fonksiyonların Nitel Özellikleri", 4, 5, "")
b10 += bs("4.2", "Karesel Fonksiyonlar ve Nitel Özellikleri", 4, 5, KAR)
b10 += bs("4.3", "Karekök Fonksiyonlar ve Nitel Özellikleri", 3, 5, KKR)
b10 += bs("4.4", "Rasyonel Fonksiyonlar ve Nitel Özellikleri", 3, 5, KKR)
b10 += bs("4.5", "Referans Fonksiyonların Ters Fonksiyonları", 3, 5, TERS)
b10 += bs("4.6", "Fonksiyonlarla Denklem ve Eşitsizlik Problemleri", 3, 5, IDE)
b10 += [("Sarmal Test 2 (Tema 3-4)", 1, "")]
b10 += bs("5.1", "Sayma Stratejileri", 7, 6, SAY)
b10 += bs("5.2", "Cebirsel ve Fonksiyonel İşlemlerin Algoritmik Yapısı", 2, 0, CAY, uyg=11)
b10 += bs("6.1", "İki Nokta Arası Uzaklık ve Bölen Nokta", 4, 3, INU)
b10 += bs("6.2", "Doğrunun Özellikleri ve Doğru Problemleri", 6, 6, DOG)
b10 += [("Sarmal Test 3 (Tema 5-6)", 1, "")]
b10 += bs("7.1", "Koşullu Olasılık, Bağımlı ve Bağımsız Olaylar", 2, 6, KOS,
          testlabel="Tema Testleri, Beceri Temelli Testler")
b10 += bs("7.2", "Bayes Teoremi ve Uygulamaları", 1, 3, BAY)
book(
    "bilgisarmal_10_matematik.json",
    "Bilgi Sarmal 10. Sınıf Matematik Soru Bankası",
    "Bilgi Sarmal Yayınları", 10, b10,
    [
        "Birim = içindekilerdeki bir satır (çoğu 2 sayfa). 'Öğrenme Alanı' konu özeti + açık uçlu "
        "sorulardan oluşan çalışma sayfasıdır; test değildir ama öğrenci çözer, bu yüzden ayrı satırda sayıldı.",
        "Test satırı = Tema Testleri + Yazılıya Hazırlık (2 sayfa = 2 birim) + Beceri Temelli Test. "
        "'Etkinlik' sayfaları sayılmadı.",
        "5.2'de test yok; 35 uygulama 11 sayfada (s.318-328), sayfa başına 1 birim sayıldı.",
        "4.1 genel fonksiyon özellikleri ve 3 Sarmal Test konuya bağlanmadı.",
    ],
    "Taranmış PDF (416 s.). İçindekiler (s.3-7) satır satır okundu: 85 öğrenme alanı + 11 uygulama "
    "sayfası + 94 test/yazılıya hazırlık + 3 sarmal test = 193 birim; s.10-399 ≈ 390 sayfa (2 sayfa/birim).",
)

# ------------------------------------------------------------ Orijinal ODF 9
def odf(ad, sayfa, test, topic):
    return [
        (f"{ad} — Konu Föyü ({sayfa} sayfa)", math.ceil(sayfa / 2), topic),
        (f"{ad} — Ödev Testleri", test, topic),
    ]


f9 = []
f9 += odf("Üslü Sayılar", 13, 3, UK)
f9 += odf("Köklü Sayılar", 13, 3, UK)
f9 += odf("Gerçek Sayı Aralıkları ve Küme İşlemleri", 6, 1, AR)
f9 += odf("Mutlak Değer", 5, 2, AR)
f9 += odf("Sayı Kümelerinin Özellikleri", 7, 2, SK)
f9 += odf("Gerçek Sayıların İşlem Özellikleri, Önermeler ve Özdeşlikler", 11, 3, SK)
f9 += odf("Doğrusal Fonksiyonlar", 14, 3, DF)
f9 += odf("Doğrusal Fonksiyonlarda Dönüşümler", 14, 3, DF)
f9 += odf("Doğrusal Fonksiyonlarda Denklem ve Eşitsizlikler", 10, 2, DE)
f9 += odf("Üçgende Açılar", 13, 3, UA)
f9 += odf("Üçgende Açı-Kenar Bağıntıları", 3, 2, UKN)
f9 += odf("Dönüşümler (Yansıma, Öteleme)", 3, 1, GD)
f9 += odf("Eş Üçgenler", 5, 3, EB)
f9 += odf("Benzerlik", 8, 2, EB)
f9 += odf("Temel Benzerlik", 3, 2, EB)
f9 += odf("Öklid ve Pisagor Bağıntıları", 12, 4, EB)
f9 += odf("Algoritma Temelli Problemler ve Çizge Kuramı", 16, 2, AL)
f9 += odf("Önerme, Mantık Bağlaçları ve Niceleyiciler", 6, 2, MB)
f9 += odf("İstatistiksel Temel Bilgiler", 6, 2, IS9)
f9 += odf("Tek Nicel Değişkenli Veri Dağılımları", 19, 4, IS9)
f9 += odf("Deneysel Olasılık", 15, 3, OL9)
book(
    "orijinal_9_matematik_odf.json",
    "Orijinal 9. Sınıf Matematik ODF (Orijinal Ders Föyleri)",
    "Orijinal Yayınları", 9, f9,
    [
        "Ders föyü: konu anlatımı + örnekler, ardından 'Süreç Ödev Testi' ve 'Beceri Temelli Tema Ödev Testi'. "
        "İçindekiler sayfası yok; yapı tüm sayfa başlıkları taranarak çıkarıldı.",
        "Konu föyü satırlarında birim VARSAYIMDIR: 2 föy sayfası = 1 birim (sayfa sayısı satır adında yazılı). "
        "Ödev testi satırlarında birim kitabın kendi testidir (çoğu 2 sayfa): 52 ödev testi.",
        "Tarama dağınık: Eşlik ve Benzerlik temasında s.202 'Süreç Ödev Testi-4' etiketli ama ilk test konumunda; "
        "Algoritma temasında cevap anahtarından sonra 2 föy sayfası (s.300-301) var. Sayım test bloklarına göre yapıldı.",
        "'Mutlak Değer' ve 'Öklid ve Pisagor' satır adları sayfa başlığında yazmıyor; içerikten ve aynı yayınevinin "
        "9. sınıf soru bankasındaki konu sırasından adlandırıldı.",
        "Temel Kabul Soruları, Etkinlik ve cevap anahtarı sayfaları sayılmadı.",
    ],
    "Taranmış PDF (373 s., 7 tema). Tüm sayfa üst başlıkları gözle tarandı; konu adları her konu grubunun "
    "ilk föy sayfasının başlığından okundu. Tema başına ödev testi: 14 / 8 / 5 / 12 / 4 / 6 / 3.",
    btype="konu_anlatimli",
)
