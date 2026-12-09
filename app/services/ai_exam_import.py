"""AI deneme içe aktarma — deneme sonuç PDF'ini Gemini ile okuma.

FORMAT-BAĞIMSIZ okuma sözleşmesi: hangi yayınevi/okul yazılımı olursa olsun,
belgeden çıkarılacak ZORUNLU çekirdek "ders → konu → sonuç (doğru/yanlış/boş)"
üçlüsüdür; DC/ÖC, soru no, ders özet tablosu, puan/sıralama OPSİYONEL
zenginliktir (belge veriyorsa alınır). Belirli bir sayfa düzeni varsayılmaz.

Uydurma önleme (exam_import_service ile birlikte 3 katman):
  1. ÇİFT OKUMA — bu modül iki bağımsız Gemini çağrısı yapar; servis katmanı
     hücre-hücre karşılaştırıp uyuşmayanları "şüpheli" işaretler.
  2. Deterministik iç tutarlılık (servis katmanında).
  3. Kapalı-küme konu normalizasyonu (servis katmanında).

KVKK: belge öğrenci adı/okul/sıralama içerir → personal_data=True (ÜCRETLİ
anahtar, no-training). PDF bellekte işlenir; saklama kararı servis katmanında
(kanıt olarak ExamResult'a bağlanır).
"""
from __future__ import annotations

import logging
from typing import Any

from app.services import gemini
from app.services.ai_book_template import AIInvalidResponse  # reuse (hata eşlemesi korunur)

logger = logging.getLogger(__name__)

PDF_MIME = "application/pdf"

# 100-160 soru satırı + özet ~6-8K token; 2.5'in düşünme tokenı da bütçeden
# yediği için yüksek tutulur (yarım JSON = parse hatası).
_MAX_OUTPUT_TOKENS = 32768
# PROD ÖLÇÜMÜ (2026-09-09, 125 soruluk ÇAP Maarif karnesi, 2,2 MB):
# pro 126,7 sn · flash 79,9 sn (ikisi de 125 soruyu eksiksiz okudu). Eski 150 sn
# sınırı pro'nun HEMEN üstündeydi; üstelik çift okuma İKİ PRO'yu paralel
# çalıştırdığı için Gemini tarafında ikisi birden yavaşlayıp sınırı aşıyordu →
# "read operation timed out" → flash'a fallback (+80 sn) → istek 3-4 dakika.
_TIMEOUT = 240.0

_READ_PROMPT = """Sana bir DENEME SINAVI SONUÇ BELGESİ (PDF) veriyorum. Görevin belgedeki veriyi eksiksiz ve UYDURMADAN çıkarmak.

KURALLAR (çok önemli):
- Belge düzeni her yayınevinde farklıdır; düzeni değil İÇERİĞİ oku.
- ASLA satır uydurma: yalnız belgede gerçekten görünen soruları yaz. Okuyamadığın alanı null bırak.
- Konu adını belgede YAZILDIĞI GİBİ aynen kopyala (kısaltılmışsa kısaltılmış haliyle, örn. "Paragrafta Yardımcı Düşü…"). Düzeltme/uzatma yapma.
- Soru satırlarında ders, o sorunun ait olduğu ders başlığıdır (örn. Türkçe, Matematik, Fizik). Üst bölüm başlığı ile ders karışırsa en yakın ders başlığını kullan.
- Ders adını SADE yaz — bölüm kodu/eki EKLEME: "Edebiyat (EDE-SOS)" değil "Edebiyat"; "Tarih-1"/"Tarih SOS-2" değil "Tarih"; "Matematik AYT-MAT" değil "Matematik". Aynı ders belgede iki testte geçiyorsa da aynı sade adı kullan.
- Cevap sütunları: doğru cevap (DC/CA/anahtar) ve öğrenci cevabı (ÖC/verilen). Öğrenci cevabı hücresi BOŞSA student_answer=null yaz (bu "boş bırakmış" demektir).
- Sonuç: belge +/- benzeri işaret veriyorsa onu kullan ("dogru"/"yanlis"); öğrenci cevabı boşsa "bos". İşaret yoksa doğru cevap ile öğrenci cevabını karşılaştır. Hiçbiri çıkarılamıyorsa null.
- Belgede ders bazlı ÖZET tablosu (soru/doğru/yanlış/boş/net) varsa "subjects" içine aynen yaz; yoksa boş liste.
- Puan/sıralama/katılımcı bilgisi varsa "score_info" içine yaz; yoksa null.
- GENEL ORTALAMA: özet tablosunda öğrencinin netinin yanında katılımcıların
  ortalaması (sütun adı "Genel", "Türkiye", "Genel Ort." vb.) yazıyorsa, o dersin
  GENEL ortalama NETİNİ "avg_net" alanına yaz. İl/ilçe/kurum/şube ortalamasını
  YAZMA — yalnız en geniş (genel/Türkiye) olanı. Toplam net için genel ortalama
  varsa "score_info.avg_net" içine yaz. Belgede yoksa null; ASLA tahmin etme.
- Sınav adı, tarihi, öğrencinin sınıfı (örn. "12-D" → 12) belgede varsa yaz.
- ÇOK ÖNEMLİ — BİRLEŞİK BELGELER: Bazı belgeler AYNI dosyada İKİ AYRI sınav
  oturumunun SORU SATIRLARINI içerir (örn. hem TYT hem AYT bölümleri olan "TG"
  kitapçıkları). YALNIZ böyle bir belgede her soruda "exam_part" alanına "tyt"
  veya "ayt" yaz (ders özetlerinde de "part"). Belge TEK sınavsa exam_part=null
  bırak. Oturumu ASLA tahmin etme — yalnız belgede açıkça yazıyorsa etiketle.
  TUZAKLARA DİKKAT:
  * Sınav ADINDA iki sınavın anılması (örn. "Sınav Adı: AYT: ÖZDEBİR TG AYT-4
    TYT: TYT-19") belgeyi birleşik YAPMAZ — okul o hafta iki sınav yapmıştır ama
    bu belge yalnız BİRİNİN sonucudur. Soru satırları tek sınava aitse tüm
    exam_part alanlarını null bırak.
  * AYT belgelerinde Edebiyat/Tarih/Coğrafya/Felsefe/Din Kültürü bölümleri
    (EDE-SOS, SOS-2 gibi kodlar) AYT'NİN PARÇASIDIR — bunları "tyt" olarak
    etiketleme. Matematik/Fizik/Kimya/Biyoloji bölümleri (AYT-MAT, AYT-FEN
    kodları) da AYT'dir — "tyt" etiketleme.
  * Gerçek bir TYT oturumunun işareti: "Türkçe" dersi ve TYT kodlu bölüm
    başlıklarının belgede AYRICA soru satırlarıyla bulunmasıdır.

YALNIZ şu JSON nesnesini döndür:
{
  "exam_title": "sınav adı" | null,
  "exam_date": "YYYY-MM-DD" | null,
  "grade_hint": 5-12 arası tam sayı | null,
  "type_hints": ["TYT","AYT","LGS","MSÜ","BRANŞ","OKUL", sınıf ibaresi vb. belgede geçen tür ipuçları],
  "subjects": [
    {"name": "ders adı", "part": "tyt"|"ayt"|null, "questions": int|null, "correct": int|null, "wrong": int|null, "blank": int|null, "net": float|null, "avg_net": float|null}
  ],
  "questions": [
    {"subject": "ders adı", "part": "tyt"|"ayt"|null, "no": int|null, "topic": "konu adı (aynen)", "correct_answer": "A-E"|null, "student_answer": "A-E"|null, "result": "dogru"|"yanlis"|"bos"|null}
  ],
  "score_info": {"score": float|null, "rank_overall": int|null, "participants": int|null, "avg_net": float|null, "extra": "diğer puan/sıralama notları"|null} | null
}"""


_TEXT_LAYER_MAX_CHARS = 60_000

_TEXT_LAYER_PROMPT = """

EK KAYNAK — BU PDF'İN METİN KATMANI (aşağıda). Belge bir web sayfasından
yazdırılmış; metin, sayfada yazan değerlerin BİREBİR kendisidir. Görüntüde satır
kayması, sayfa sonunda kaybolan/çift görünen satır olabilir — hücre değerlerini
(soru no, konu, doğru cevap, öğrenci cevabı) ve satır sayısını METİNDEN doğrula:
- Metinde bir soru satırı sırasıyla gelir: soru no → konu → doğru cevap →
  öğrenci cevabı. Öğrenci cevabı satırı YOKSA (bir sonraki satır yeni soru no'su
  ya da başlık ise) öğrenci o soruyu BOŞ bırakmıştır → student_answer=null.
  Boşluğu komşu satırın cevabıyla DOLDURMA.
- Küçük harfli öğrenci cevabı (örn. "a") yanlış cevaptır; harfi büyük yaz.
- Doğru cevap "X" ise soru iptal edilmiştir; correct_answer="X" yaz.
- Sayfa sonu bir soruyu bölmez; her (ders, soru no) çiftini YALNIZ BİR KEZ yaz,
  hiçbirini atlama. Ders başlıkları metinde tablonun önünde ya da arkasında
  görünebilir; soru numarasının 1'e dönmesi yeni ders demektir — ders sırasını
  ve soru sayılarını özet tablosundan al.

--- METİN KATMANI BAŞLANGICI ---
{text}
--- METİN KATMANI SONU ---"""


def pdf_text_layer(pdf_bytes: bytes) -> str | None:
    """PDF'in metin katmanı (web'den yazdırılmış karnelerde dolu). Taranmış
    belgede ya da okunamazsa None — okuma yalnız görüntüyle devam eder."""
    try:
        try:
            import pymupdf
        except ImportError:  # eski sürüm yalnız 'fitz' adını taşır
            import fitz as pymupdf
        doc = pymupdf.open(stream=pdf_bytes, filetype="pdf")
        text = "\n".join(p.get_text() for p in doc)
        doc.close()
    except Exception:
        return None
    text = "\n".join(line.strip() for line in text.splitlines() if line.strip())
    # anlamlı metin yoksa (taranmış / yalnız başlık) kullanılmaz
    if len(text) < 400 or sum(ch.isdigit() for ch in text) < 50:
        return None
    return text[:_TEXT_LAYER_MAX_CHARS]


def read_exam_pdf(pdf_base64: str, *, prefer_fast: bool = False) -> dict[str, Any]:
    """Tek Gemini okuması → yapılandırılmış dict.

    prefer_fast=True → AYNI ücretli anahtarla ÖNCE flash denenir (KVKK nötr;
    yalnız model sırası değişir). AIInvalidResponse/AIServiceUnavailable fırlatır.

    PDF'in metin katmanı varsa istemde EK KAYNAK olarak verilir (2026-10-01,
    Özdebir karnesi): yalnız görüntüden okunan tablolarda boş hücre komşu satıra
    kayıyor, sayfa sonundaki satır kayboluyordu; metin bu hataları ortadan kaldırır.
    """
    import base64

    prompt = _READ_PROMPT
    try:
        layer = pdf_text_layer(base64.b64decode(pdf_base64))
    except Exception:
        layer = None
    if layer:
        prompt = _READ_PROMPT + _TEXT_LAYER_PROMPT.replace("{text}", layer)
    raw = gemini.generate(
        [
            gemini.inline_part(pdf_base64, PDF_MIME),
            gemini.text_part(prompt),
        ],
        personal_data=True,
        json_mode=True,
        timeout=_TIMEOUT,
        max_output_tokens=_MAX_OUTPUT_TOKENS,
        prefer_fast=prefer_fast,
    )
    data = gemini.extract_json(raw)
    read = _normalize_read(data)
    if layer:
        # Konu yazımının metin katmanıyla tutma sayısı — iki okuma aynı etiketi
        # farklı harf sırasıyla yazarsa merge doğru yazımı buradan seçer.
        low = layer.casefold()
        for q in read.get("questions") or []:
            words = [w.strip(".,;:…()'\"").casefold() for w in (q.get("topic") or "").split()]
            q["_layer_hits"] = sum(1 for w in words if len(w) > 2 and w in low)
    return read


def read_exam_pdf_double(pdf_base64: str) -> tuple[dict[str, Any], dict[str, Any]]:
    """ÇİFT bağımsız okuma (uydurma önleme katmanı 1) — PARALEL, FARKLI MODEL.

    Okuma 1 = pro (en zeki), Okuma 2 = flash. Neden farklı model (2026-09-09):
      * İKİ PRO paralel çalışınca Gemini tarafında ikisi birden yavaşlıyor ve
        timeout'a takılıyordu (125 soruluk karnede pro tek başına 126,7 sn —
        sınırın dibinde). Şimdi duvar süresi ≈ tek pro okuması.
      * "Bağımsız iki okuma" ilkesi GÜÇLENİR: aynı modelin aynı hatayı iki kez
        yapma olasılığı, farklı modellerin aynı hatayı yapmasından yüksektir.
    Karşılaştırma/merge servis katmanında (uyuşmazlık → şüpheli hücre).
    """
    from concurrent.futures import ThreadPoolExecutor

    with ThreadPoolExecutor(max_workers=2) as pool:
        f1 = pool.submit(read_exam_pdf, pdf_base64)                    # pro
        f2 = pool.submit(read_exam_pdf, pdf_base64, prefer_fast=True)  # flash
        return f1.result(), f2.result()


def _clean_answer(v: Any) -> str | None:
    """Cevap hücresi: tek harf beklenir; gürültü (boş/'-'/None) → None."""
    if v is None:
        return None
    s = str(v).strip().upper()
    if not s or s in {"-", "—", "*", "BOŞ", "BOS", "NULL"}:
        return None
    return s[:8]


def _normalize_read(data: dict[str, Any]) -> dict[str, Any]:
    """Gemini çıktısını savunmacı normalize et (tip/alan varyasyonlarına dayanıklı)."""
    if not isinstance(data, dict):
        raise AIInvalidResponse("Belge okuması JSON nesnesi değil")

    out: dict[str, Any] = {
        "exam_title": (str(data.get("exam_title")).strip()[:200]
                       if data.get("exam_title") else None),
        "exam_date": (str(data.get("exam_date")).strip()[:10]
                      if data.get("exam_date") else None),
        "grade_hint": None,
        "type_hints": [],
        "subjects": [],
        "questions": [],
        "score_info": data.get("score_info") if isinstance(data.get("score_info"), dict) else None,
    }
    gh = data.get("grade_hint")
    if isinstance(gh, (int, float)) and 1 <= int(gh) <= 12:
        out["grade_hint"] = int(gh)
    th = data.get("type_hints")
    if isinstance(th, list):
        out["type_hints"] = [str(x).strip() for x in th if str(x).strip()][:10]

    def _part(v: Any) -> str | None:
        p = str(v).strip().lower() if v else None
        return p if p in ("tyt", "ayt") else None

    subs = data.get("subjects")
    if isinstance(subs, list):
        for s in subs:
            if not isinstance(s, dict) or not str(s.get("name") or "").strip():
                continue
            def _i(k: str) -> int | None:
                v = s.get(k)
                try:
                    return int(v) if v is not None else None
                except (TypeError, ValueError):
                    return None
            def _f(k: str) -> float | None:
                v = s.get(k)
                try:
                    # TR belgeleri ondalıkta virgül kullanır ("14,67")
                    if isinstance(v, str):
                        v = v.replace(",", ".")
                    return round(float(v), 2) if v is not None else None
                except (TypeError, ValueError):
                    return None
            net = _f("net")
            out["subjects"].append({
                "name": str(s["name"]).strip()[:120],
                "part": _part(s.get("part")),
                "questions": _i("questions"),
                "correct": _i("correct"),
                "wrong": _i("wrong"),
                "blank": _i("blank"),
                "net": net,
                "avg_net": _f("avg_net"),
            })

    qs = data.get("questions")
    if isinstance(qs, list):
        for q in qs:
            if not isinstance(q, dict):
                continue
            subject = str(q.get("subject") or "").strip()[:120]
            topic = str(q.get("topic") or "").strip()[:200]
            if not subject and not topic:
                continue  # tamamen boş satır — uydurma/gürültü
            no = q.get("no")
            try:
                no = int(no) if no is not None else None
            except (TypeError, ValueError):
                no = None
            res = q.get("result")
            res = str(res).strip().lower() if res else None
            if res not in ("dogru", "yanlis", "bos"):
                res = None
            out["questions"].append({
                "subject": subject,
                "part": _part(q.get("part")),
                "no": no,
                "topic": topic,
                "correct_answer": _clean_answer(q.get("correct_answer")),
                "student_answer": _clean_answer(q.get("student_answer")),
                "result": res,
            })

    if not out["questions"]:
        raise AIInvalidResponse(
            "Belgede soru-konu satırı bulunamadı. Bu bir deneme sonuç/analiz "
            "belgesi mi? (Konu analizi sayfası olmayan belgeler içe aktarılamaz.)"
        )
    return out
