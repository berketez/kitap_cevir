"""Kitap sözlüğü (KARAR 25, 5 Ekim 2026).

"Tek veya birkaç kitaba göre sözlük olmaz, tüm kitaplar için düşünmeliyiz":
sabit genel alan sözlüğü YOKTUR. Her kitap kendi terim sözlüğünü KAYNAK
DİLDE (en/de/fr/es/it/ru) çıkarır; dosya kitap klasöründe
``glossary_shared.tsv``'dir. Biçim "PDF'den TeX çıkar" yolunun
(CEVIRI_TALIMATI.md Adım 3) biçimiyle birebir aynıdır: UTF-8 (BOM'suz),
satır başına ``kaynak terim<TAB>Türkçe`` (isteğe bağlı üçüncü sütun: not),
başlık satırı yok, LF satır sonu. İki yol aynı dosyayı okur/yazar.

Bölümler:

1. Aday terim çıkarımı (:func:`aday_terimler`) — LaTeX gövdeden (matematik,
   komut ve atıf maskelenir) kaynak dilde; durak kelimeler
   ``core.lang_detect.frequent_words(dil)``; 1–4 sözcüklü, kenarı durak
   kelime olmayan öbekler + cümle içi büyük harfli terimler; sıklık eşiği;
   en çok :data:`ADAY_EN_COK` aday. Deterministik.
2. Terim çevirisi (:func:`terimleri_cevir`) — her aday BİR kez, ilk geçtiği
   cümleyle bağlamlı, seçili yerel motorun genel çeviri çağrısıyla
   (``BookTranslator.translate_batch_raw``; bütün arka uçlarda çalışır,
   koruma zinciri ve çeviri belleği YOK). İngilizce kitapta
   ``glossary/curated.json`` (elle doğrulanmış) başlangıçtır ve modelin
   önüne geçer.
3. Uygulama — (a) istem düzeyi: :meth:`KitapSozlugu.istem_bloku` segmentte
   geçen terimlerin karşılıklarını talimata ekler (HY-MT'nin resmî
   "terminology intervention" biçimi; VARSAYILAN AÇIK, bkz.
   :data:`ISTEM_TERIMLERI_VARSAYILAN`; kalıp karşılığın cümleye bölünmeden
   sığmayacağı geçişte terim verilmez); (b) :meth:`KitapSozlugu.verify_terms`
   yalnız çıktıda ÖZGÜN dilde kalmış terimi tam eşleşmeyle karşılığına
   çevirir (cümleyi bozacak değişikliği yapmaz) ve sözlük karşılığının
   büyük harf yazımını onarır ("Iyon" -> "İyon"); (c)
   :func:`tutarlilik_bulgulari` QC'ye "aynı kaynak terime farklı karşılık"
   UYARILARINI verir (otomatik değiştirme yok).

Modül yalnız standart kütüphaneye ve ``core.lang_detect``'e dayanır; model
yüklemez. Çevirmen nesnesi dışarıdan verilir (ördek tipleme:
``translate_batch_raw(metinler, max_length)``).
"""

from __future__ import annotations

import functools
import hashlib
import json
import logging
import math
import os
import re
import unicodedata
from collections import Counter, defaultdict
from dataclasses import dataclass
from pathlib import Path
from typing import (
    Callable, Dict, FrozenSet, Iterable, List, Mapping, Optional, Sequence,
    Set, Tuple,
)

logger = logging.getLogger(__name__)

# ---------------------------------------------------------------------------
# Sabitler — eşikler 6 dilli test korpusunda ölçüldü (G2c, 2026-10-05; ölçüm
# tablosu ve betiği iç denetim notunda).
# ---------------------------------------------------------------------------

#: Kitap klasöründeki sözlük dosyasının adı (TeX yoluyla ortak).
SOZLUK_DOSYA_ADI = "glossary_shared.tsv"

#: Desteklenen kaynak diller (TeX yolu ile aynı altı dil).
KAYNAK_DILLER: Tuple[str, ...] = ("en", "de", "fr", "es", "it", "ru")

#: En çok aday terim sayısı (K). CEVIRI_TALIMATI.md Adım 3: "50–100 terim
#: yeter"; her aday bir model çağrısı demek (çeviri süresi).
ADAY_EN_COK = 100

#: Bir öbekteki en çok sözcük.
OBEK_EN_COK_SOZCUK = 4

#: Çok sözcüklü öbeğin aday olması için en az geçiş sayısı.
OBEK_EN_AZ_SIKLIK = 2

#: Tek sözcüklü adayın en az geçiş sayısı (tek sözcükte genel söz
#: gürültüsü öbekten fazla; eşik daha yüksek).
TEK_SOZCUK_EN_AZ_SIKLIK = 3

#: Küçük harfle yazılan tek sözcüklü adayın en az harf sayısı. Genel dil
#: sözcükleri (time, way, people; tiempo, cosa) kısa; teknik terimler
#: (eccentricity, anomaly, perihelion) uzun olma eğiliminde.
TEK_SOZCUK_EN_AZ_HARF = 7

#: Almancada her ad büyük harfle başlar: tek sözcüklü Almanca adın aday
#: olması için en az harf (Zeit, Jahr, Teil gibi genel adlar elenir;
#: Wärmeleitung, Grenzschicht gibi bileşik terimler kalır).
ALMANCA_TEK_AD_EN_AZ_HARF = 9

#: Öbek kenarındaki (ilk/son) sözcüğün en az harf sayısı.
KENAR_SOZCUK_EN_AZ_HARF = 3

#: İlk geçtiği cümlenin (bağlamın) en çok karakteri; uzun cümlede terimin
#: çevresinden bu kadarlık pencere alınır.
BAGLAM_EN_COK_KARAKTER = 320

# ---------------------------------------------------------------------------
# Belirteçleme
# ---------------------------------------------------------------------------

# Harf dizisi; iç kısa çizgi ve kesme işareti sözcüğün parçası
# ("Gun-Club", "semi-latus", "Kepler's", "l'orbite" -> aşağıda bölünür).
_SOZCUK_RE = re.compile(r"[^\W\d_]+(?:[-‐'’][^\W\d_]+)*")

# Fransızca / İtalyanca eksiltme önekleri: "l'orbite" -> "l'" + "orbite".
_ELISION_RE = re.compile(
    r"^(l|d|j|m|n|s|t|c|qu|jusqu|lorsqu|puisqu|quoiqu|dell|all|nell|sull"
    r"|dall|coll|un|quell|bell|sant|tutt|po)['’](.+)$",
    re.IGNORECASE,
)

# Öbek sınırı: noktalama, parantez, süslü/köşeli ayraç, tırnaklar, tireler.
_OBEK_SINIRI_RE = re.compile(r"[,;:()\[\]{}\"“”„«»‹›?!.…–—/\\|<>=+*&%#~^_$]")

# Cümle sonu: nokta/ünlem/soru (+ kapanış tırnağı/parantezi) ve boşluk.
_CUMLE_SONU_RE = re.compile(r"(?<=[.!?…])[\"”»’)]*\s+")

# Paragraf ayırıcı (boş satır).
_PARAGRAF_RE = re.compile(r"\n[ \t]*\n")


# Başlık komutları (aday çıkarımında atlanır): başlıklar Title Case yazılır
# ("Energy of the Orbit", "Circular Orbits"); büyük harf orada özel ad
# kanıtı değildir ve başlık cümle değildir (bağlam olamaz). Başlıktaki terim
# gövdede de geçer, sayımı oradan gelir.
_BASLIK_RE = re.compile(
    r"\\(?:part|chapter|section|subsection|subsubsection|paragraph"
    r"|subparagraph)\*?\s*(?:\[[^\]\n]*\])?\s*\{[^{}\n]*\}"
)

# Satır içi biçim komutları (argümanı düzyazıdır; süslüsü öbek sınırı değil).
_VURGU_RE = re.compile(
    r"\\(?:emph|textbf|textit|textsl|textsc|textup|textmd|textrm|textsf"
    r"|texttt|underline|uline)\*?\{([^{}\n]*)\}"
)


def _durak_kelimeler(dil: str) -> frozenset:
    """Dilin durak kelimeleri: ``core.lang_detect.frequent_words(dil)``."""
    try:
        from core.lang_detect import frequent_words
    except Exception:  # pragma: no cover - core her zaman var
        return frozenset()
    return frozenset(w.lower() for w in frequent_words(dil))


def govdeyi_temizle(latex: str) -> str:
    """LaTeX gövdeden düzyazıyı ayıkla (satır hizası korunur).

    ``core.lang_detect.clean_latex_for_detection`` kullanılır: matematik,
    kod, yorum, URL ve argümanı düzyazı olmayan komutlar (``\\label``,
    ``\\ref``, ``\\cite``, ``\\includegraphics`` …) silinir; komut adları
    silinir, metin argümanları (``\\textbf{…}``, ``\\footnote{…}``,
    ``\\section{…}``) kalır.
    """
    if not latex:
        return ""
    from core.lang_detect import clean_latex_for_detection
    # Vurgu/biçim komutları açılır (GLS-13): "\\emph{gradient descent}"
    # süslüsü öbek sınırı sayılırsa önündeki belirleyici ("The") kaybolur.
    latex = _VURGU_RE.sub(r"\1", latex)
    temiz = clean_latex_for_detection(latex)
    # Marker'ın HTML kalıntıları (<sup>, <span ...>) sözcük sayılmasın.
    temiz = re.sub(r"<[^>\n]{0,80}>", " ", temiz)
    return temiz


def _cumleler(temiz: str) -> List[str]:
    """Temiz metni cümlelere böl (paragraf sınırı cümle sınırıdır)."""
    out: List[str] = []
    for paragraf in _PARAGRAF_RE.split(temiz):
        tek = re.sub(r"\s+", " ", paragraf).strip()
        if not tek:
            continue
        for cumle in _CUMLE_SONU_RE.split(tek):
            cumle = cumle.strip()
            if cumle:
                out.append(cumle)
    return out


def _belirtec_araliklari(parca: str) -> List[Tuple[str, int]]:
    """Sözcükler ve parça içindeki BİTİŞ konumları (eksiltme önekleri ayrılır)."""
    out: List[Tuple[str, int]] = []
    for m in _SOZCUK_RE.finditer(parca):
        tok = m.group(0)
        em = _ELISION_RE.match(tok)
        if em:
            out.append((em.group(1) + "'", m.start() + len(em.group(1)) + 1))
            tok = em.group(2)
        out.append((tok, m.end()))
    return out


def _belirtecler(parca: str) -> List[str]:
    """Bir öbek parçasının sözcükleri (eksiltme önekleri ayrılır)."""
    return [t for t, _son in _belirtec_araliklari(parca)]


# ---------------------------------------------------------------------------
# Hafif biçim birleştirme ve sözlük biçimi (C2, 2026-11-11; bulgu B-18)
# ---------------------------------------------------------------------------
# Aynı terimin çekimli biçimleri (Almanca çoğul ve hâl, Rusça hâl ekleri,
# İtalyanca tekil/çoğul) sıklığı bölmesin diye sayım anahtarı kaba bir kök
# kullanır. Sözlüğe yazılan biçim SÖZLÜK BİÇİMİDİR (yalın tekil): kitapta
# geçiyorsa oradan seçilir; geçmiyorsa yalnız kuralı kesin olan durumda
# üretilir (:func:`_ru_ad_yalini`), aksi hâlde en sık yüzey biçim kalır ve
# aday "yalın değil" diye işaretlenir. Biçimbilim kütüphanesi yoktur (yeni
# bağımlılık eklenmez); kurallar dilbilgisi sabitleridir, sözlük değildir.

#: Rusça ad ve sıfat çekim ekleri (kök adayı üretimi; hepsi denenir).
_RU_EKLER = (
    "иями", "иях", "иям", "ией", "ием", "ами", "ями", "ого", "его", "ому",
    "ему", "ыми", "ими", "ия", "ие", "ии", "ий", "ию", "ах", "ях", "ой",
    "ей", "ом", "ем", "ую", "юю", "ая", "яя", "ое", "ее", "ые", "ый", "ов",
    "ев", "ам", "ям", "ых", "их", "ым", "им", "ью", "а", "я", "у", "ю", "е",
    "ы", "и", "о", "ь", "й",
)

#: Almanca ad çekim ekleri (çoğul ve hâl).
_DE_EKLER = ("ern", "en", "es", "er", "e", "n", "s")

#: Almanca çoğul ünlü değişimi (Wand / Wände) kök adayında geri alınır.
_DE_UMLAUT = str.maketrans("äöü", "aou")

#: Almancada adı (büyük harfli) sıfat ve eylemden ayıran kök öneki:
#: "Wärme" (ad) ile "warme" (sıfat) ünlü değişimi geri alınınca aynı harf
#: dizisine iner; önek ikisini ayrı tutar.
_DE_AD_ONEKI = "^"

#: Kök kesmede sözcükte en az kalacak harf (kısa sözcük kesilmez).
_KOK_EN_AZ_HARF = 4

_RU_UNLULER = "аеёиоуыэюя"

#: Rusçada kök en az üç harf kalır: kısa anahtar terimler ("сила", "тело")
#: bir harflik ekle çekilir; dört harf sınırı bunları biçimlerine bölüyordu.
_RU_KOK_EN_AZ_HARF = 3


#: Uçucu ünlü aranan sözcüğün en az harfi ("сон" gibi kısa sözcükler dışarıda).
_RU_UCUCU_EN_AZ_HARF = 5


def _ru_ucucu_unlusuz(duz: str) -> Optional[str]:
    """Sondaki iki ünsüzün arasındaki "о/е" atılmış biçim; kalıp yoksa None.

    Rusçada ek almayan biçimde kök sonundaki ünsüz kümesinin arasına ünlü
    girer (uçucu ünlü): eril yalın "скачок" (скачка, скачком), dişil ve nötr
    çoğul ilgi hâli "форсунок" (форсунка), "сопел" (сопло). Ünlüsüz biçim
    öteki çekimlerle ortak köktür.
    """
    if (len(duz) >= _RU_UCUCU_EN_AZ_HARF and duz[-2] in "ое"
            and duz[-1] not in _RU_UNLULER + "ьйъ"
            and duz[-3] not in _RU_UNLULER + "ьйъ"):
        return duz[:-2] + duz[-1]
    return None


def _sayim_koku(sozcuk: str, dil: str) -> str:
    """Sayım anahtarı için kaba kök (küçük harf; bağlamsız, tek değerli).

    Rusça ve Almancada kitap düzeyindeki birleştirme
    (:func:`_kitap_kokleri`) ve eşleşme (:func:`_kok_adaylari`) bunun
    yerine bütün kök adaylarını kullanır; bu işlev öteki dillerin ve QC
    çelişki denetiminin (:class:`KarsilikSecimleri`) anahtarıdır.
    """
    w = sozcuk.lower()
    if len(w) <= _KOK_EN_AZ_HARF:
        return w
    if dil == "ru":
        for ek in _RU_EKLER:
            if w.endswith(ek) and len(w) - len(ek) >= _KOK_EN_AZ_HARF:
                return w[: -len(ek)]
        return w
    if dil == "de":
        for ek in ("en", "es", "er", "n", "s", "e"):
            if w.endswith(ek) and len(w) - len(ek) >= _KOK_EN_AZ_HARF:
                return w[: -len(ek)]
        return w
    if dil == "it":
        if w[-1] in "aeio":
            return w[:-1]
        return w
    if dil in ("en", "fr", "es"):
        if w.endswith("ies") and dil == "en":
            return w[:-3] + "y"
        if w.endswith("es") and dil == "es" and len(w) - 2 >= _KOK_EN_AZ_HARF:
            return w[:-2]
        if w.endswith("s") and not w.endswith("ss"):
            return w[:-1]
        return w
    return w


@functools.lru_cache(maxsize=65536)
def _kok_adaylari(sozcuk: str, dil: str) -> FrozenSet[str]:
    """Sözcüğün olası kökleri (kendisi dahil).

    Rusça ve Almancada tek bir "en uzun ek" kesimi yanıltır: yalın biçimi ek
    gibi biten ad ("режим": -им, "нагрев": -ев, "Körper": -er) yanlış kesilir
    ve çekimli biçimiyle buluşmaz. Bu yüzden eşleşen HER ek bir aday üretir;
    iki sözcük ortak adayı varsa aynı sözcüğün biçimidir. Öteki dillerde tek
    aday: :func:`_sayim_koku`.
    """
    if dil == "ru":
        w = sozcuk.lower().replace("ё", "е")
        out = {w}
        for ek in _RU_EKLER:
            if w.endswith(ek) and len(w) - len(ek) >= _RU_KOK_EN_AZ_HARF:
                out.add(w[: -len(ek)])
        ucucusuz = _ru_ucucu_unlusuz(w)
        if ucucusuz:
            out.add(ucucusuz)              # "скачок" ~ "скачка", "форсунок"
        return frozenset(out)
    if dil == "de":
        onek = _DE_AD_ONEKI if sozcuk[:1].isupper() else ""
        w = sozcuk.lower().translate(_DE_UMLAUT)
        out = {onek + w}
        for ek in _DE_EKLER:
            if w.endswith(ek) and len(w) - len(ek) >= _KOK_EN_AZ_HARF:
                out.add(onek + w[: -len(ek)])
        return frozenset(out)
    return frozenset((_sayim_koku(sozcuk, dil),))


def _kitap_kokleri(sozcukler: Iterable[str], dil: str) -> Dict[str, str]:
    """Kitabın sözcüklerini köke bağla: ``{sözcük: kök}``.

    Rusça / Almanca: her sözcük, kök adayları içinden kitapta EN ÇOK sözcüğün
    paylaştığı adaya bağlanır (karşılıklı kanıt; eşitlikte uzun aday). Yalın
    "режим" ile "режима", "режиме" ortak adayda ("режим") buluşur; "реж"
    adayını başka sözcük paylaşmaz. Öteki diller: :func:`_sayim_koku`.
    """
    sozcukler = list(dict.fromkeys(sozcukler))
    if dil not in ("ru", "de"):
        return {w: _sayim_koku(w, dil) for w in sozcukler}
    adaylar = {w: _kok_adaylari(w, dil) for w in sozcukler}
    destek: Counter = Counter(k for ks in adaylar.values() for k in ks)
    return {w: max(ks, key=lambda k: (destek[k], len(k), k))
            for w, ks in adaylar.items()}


# --- Rusça: adın yalın biçimi ------------------------------------------------

#: Ad çekim sınıfları: (ad, yalın eki, kök "и" ile mi biter, çekim ekleri).
#: Sıra eşitlikte önceliktir (yaygın olan önce).
_RU_AD_SINIFLARI: Tuple[Tuple[str, str, bool, FrozenSet[str]], ...] = (
    ("eril", "", False, frozenset({"", "а", "у", "ом", "е", "ы", "и", "ов",
                                   "ам", "ами", "ах"})),
    ("eril-ь", "ь", False, frozenset({"ь", "я", "ю", "ем", "е", "и", "ей",
                                      "ям", "ями", "ях"})),
    ("dişil-ь", "ь", False, frozenset({"ь", "и", "ью", "ей", "ям", "ями",
                                       "ях"})),
    ("dişil-а", "а", False, frozenset({"а", "ы", "и", "е", "у", "ой", "ей",
                                       "", "ам", "ами", "ах"})),
    ("nötr-о", "о", False, frozenset({"о", "а", "у", "ом", "е", "", "ам",
                                      "ами", "ах"})),
    ("eril-й", "й", False, frozenset({"й", "я", "ю", "ем", "е", "и", "ев",
                                      "ям", "ями", "ях"})),
    ("dişil-я", "я", False, frozenset({"я", "и", "е", "ю", "ей", "ь", "й",
                                       "ям", "ями", "ях"})),
    ("nötr-е", "е", False, frozenset({"е", "я", "ю", "ем", "ей", "ям", "ями",
                                      "ях"})),
    ("nötr-ие", "е", True, frozenset({"е", "я", "ю", "ем", "и", "й", "ям",
                                      "ями", "ях"})),
    ("dişil-ия", "я", True, frozenset({"я", "и", "ю", "ей", "й", "ям", "ями",
                                       "ях"})),
    ("eril-ий", "й", True, frozenset({"й", "я", "ю", "ем", "и", "ев", "ям",
                                      "ями", "ях"})),
)

#: Sınıfın cinsiyeti (sıfat uyumu için).
_RU_SINIF_CINSI = {"eril": "e", "eril-ь": "e", "eril-й": "e", "eril-ий": "e",
                   "dişil-ь": "d", "dişil-а": "d", "dişil-я": "d",
                   "dişil-ия": "d", "nötr-о": "n", "nötr-е": "n",
                   "nötr-ие": "n"}

#: Yapım eki kuralında yapım ekinden önce kalması gereken en az harf (çok
#: kısa sözcükte son, yapım eki değil kökün parçasıdır).
_RU_YAPIM_ONCE_EN_AZ_HARF = 2
#: "-тели" geçmiş zaman eylemi de olabilir ("хотели", "летели"): "-тель"
#: kuralı için ekten önce en az dört harf ("двигателя", "носителя").
_RU_TEL_ONCE_EN_AZ_HARF = 4

#: Yapım eki kuralları: (biçimin sonu, kesilecek harf sayısı, eklenecek yalın
#: son, cinsiyet, sondan önce en az harf). Türetilmiş adın çekimi kesindir:
#: "-ость" dişildir (-ости, -остью, -остей), "-тель" erildir, "-ение/-ание"
#: nötrdür, "-ция" dişildir, "-ство" nötrdür. Uzun son önce denenir. Yalın
#: biçimin kendisi ("-ость", "-ение") listede YOK: o zaten yalındır.
_RU_YAPIM_KURALLARI: Tuple[Tuple[str, int, str, str, int], ...] = tuple(
    [("ост" + ek, len(ek), "ь", "d", _RU_YAPIM_ONCE_EN_AZ_HARF)
     for ek in ("ями", "ях", "ям", "ью", "ей", "и")]
    + [("тел" + ek, len(ek), "ь", "e", _RU_TEL_ONCE_EN_AZ_HARF)
       for ek in ("ями", "ях", "ям", "ем", "ей", "я", "ю", "е", "и")]
    + [(kok + ek, len(ek), "е", "n", _RU_YAPIM_ONCE_EN_AZ_HARF)
       for kok in ("ени", "ани", "яни")
       for ek in ("ями", "ях", "ям", "ем", "я", "ю", "и", "й")]
    + [("ци" + ek, len(ek), "я", "d", _RU_YAPIM_ONCE_EN_AZ_HARF)
       for ek in ("ями", "ях", "ям", "ей", "и", "ю", "й")]
    + [("ств" + ek, len(ek), "о", "n", _RU_YAPIM_ONCE_EN_AZ_HARF)
       for ek in ("ами", "ах", "ам", "ом", "а", "у", "е")]
)

#: Çekim sınıfı, ailedeki geçişlerin en az bu kadarını açıklamalıdır. Büyük
#: kitapta aileye yabancı biçim karışır ("тел-" ailesinde OCR kırpıntısı
#: "тель"; "част-" ailesinde belirteç "часто"); tam uyum aranırsa sık geçen
#: adların yalını bulunamaz. Ölçüm: 386 sayfalık Rusça kitapta yabancı
#: biçimin payı %3–13.
_RU_SINIF_EN_AZ_ACIKLAMA = 0.85

#: Eril / dişil-а ayrımında "erilin eki yok" çıkarımı için ailede görülmesi
#: gereken en az farklı ek sayısı (az hâlde yokluk kanıt değildir).
_RU_AYIRICI_EN_AZ_EK = 4

#: Önünde ünsüz varken eril yalında uçucu ünlü alabilen kök sonu ünsüzleri
#: ("скачок", "конец", "угол", "огонь", "ветер").
_RU_UCUCU_SON_UNSUZLER = "кцлнр"

#: "-ания / -ения" ile biten ama eylem adı OLMAYAN dişil adların kökleri
#: (yalını "-ия"): kural bunlara uygulanmaz.
_RU_DISIL_IYA_KOKLERI: Tuple[str, ...] = ("компани", "кампани", "мани")

#: Sıfatın (ortacın) eki: kesin olanlar (ad çekiminde bulunmayan) ve adla
#: ortak olanlar.
_RU_SIFAT_KESIN_EKLER: Tuple[str, ...] = (
    "ыми", "ими", "ого", "его", "ому", "ему", "ый", "ая", "яя", "ое", "ее",
    "ые", "ую", "юю", "ых",
)
_RU_SIFAT_ORTAK_EKLER: Tuple[str, ...] = ("ий", "ой", "ие", "ей", "ом", "ем",
                                          "ым", "им", "их")
#: Sıfat ailesinde görülebilen sıfat dışı biçimlerin ekleri: karşılaştırma
#: ("больше", "длиннее") ve belirteç / kısa biçim ("высоко").
_RU_SIFAT_YAN_EKLER: Tuple[str, ...] = ("е", "о")
#: Ortaç kökünün sonu ("окружающ-", "текущ-", "движущ-"): ekiyle birlikte
#: her zaman sıfat görevindedir.
_RU_ORTAC_KOK_SONLARI: Tuple[str, ...] = ("ющ", "ущ", "ащ", "ящ", "вш")

#: Sıfatın yalın eki -> uyduğu adın cinsiyeti; cinsiyet -> yalın ekler.
_RU_SIFAT_YALIN = {"e": ("ый", "ий", "ой"), "d": ("ая", "яя"),
                   "n": ("ое", "ее")}
#: Adın cinsiyetine kanıt olan sıfat ekleri -> adın olabileceği cinsiyetler
#: ("d" dişil, "e" eril, "n" nötr). "-ей" yalnız dişil çekimde görülür
#: ("окружающей среды"); "-ого/-ому/-ом/-ем" eril ya da nötrdür.
_RU_CINS_KANITI = {"ая": "d", "яя": "d", "ую": "d", "юю": "d", "ей": "d",
                   "ый": "e", "ое": "n", "ее": "n", "ого": "en", "его": "en",
                   "ому": "en", "ему": "en", "ом": "en", "ем": "en"}
#: Yumuşak çekimin kesin ekleri (kök "н" ile bitiyorsa yalını "-ий/-яя/-ее").
_RU_YUMUSAK_EKLER: Tuple[str, ...] = ("его", "ему", "яя", "юю", "ими", "их",
                                      "им", "ие")
_RU_ISLIKLILER = "жшщч"
_RU_ARTDAMAKLAR = "кгх"


def _ru_duz(sozcuk: str) -> str:
    return sozcuk.lower().replace("ё", "е")


def _ru_yapim_yalini(bicim: str, aile: Iterable[str] = ()
                     ) -> Optional[Tuple[str, str]]:
    """Yapım eki kuralıyla ``(yalın, cinsiyet)``; kural yoksa None.

    *aile*: aynı kökün kitaptaki öteki biçimleri. "-ани-/-ени-" kökünde
    dişil çekimin kesin eki ("-ией") görülüyorsa ad eylem adı değildir
    ("компанией"): kural uygulanmaz.
    """
    duz = _ru_duz(bicim)
    for son, kes, ek, cins, once in _RU_YAPIM_KURALLARI:
        if not duz.endswith(son) or len(duz) - len(son) < once:
            continue
        kok = duz[: len(duz) - kes]
        if ek == "е" and cins == "n":
            if kok.endswith(_RU_DISIL_IYA_KOKLERI):
                return None
            if any(_ru_duz(b) == kok + "ей" for b in aile):
                return None
        return bicim[: len(bicim) - kes] + ek, cins
    return None


def _ru_ad_yalini(bicimler: Mapping[str, int], cins_kaniti: str = ""
                  ) -> Tuple[Optional[str], str]:
    """Bir adın kitapta görülen biçimlerinden yalın tekili: ``(yalın, cins)``.

    *bicimler*: biçim -> geçiş sayısı (aynı kökün biçimleri). *cins_kaniti*:
    önündeki sıfatlardan gelen, adın OLABİLECEĞİ cinsiyetler ("d", "e", "n",
    "en"; "" = bilinmiyor). Bulunamazsa ``(None, "")`` — çağıran yüzey biçimi
    korur ("yalın değil" işaretiyle).

    Sıra: (1) yapım eki kuralı (kesin); (2) iki ve daha çok biçim: çekim
    sınıfı uydurma — görülen eklerin HEPSİNİ açıklayan sınıflardan yalını
    kitapta geçen seçilir; yalın geçmiyorsa ve ekleri tek bir sınıf
    açıklıyorsa yalın üretilir; (3) tek biçim: sonu yalın olabilen biçim
    ("-о", ünsüz, "-ь", "-й", "-ие") kendisidir, öteki çözülmez.
    """
    if not bicimler:
        return None, ""
    oylar: Counter = Counter()
    for b, n in bicimler.items():
        y = _ru_yapim_yalini(b, bicimler)
        if y:
            oylar[y] += n
    if oylar:
        (yalin, cins), _n = sorted(oylar.items(),
                                   key=lambda kv: (-kv[1], kv[0]))[0]
        return yalin, cins
    liste = sorted(bicimler)
    if len(liste) == 1:
        b = liste[0]
        duz = _ru_duz(b)
        if duz.endswith("ие") or duz[-1] == "о":
            return b, "n"
        if duz[-1] == "й":
            return b, "e"
        if duz[-1] == "ь":
            return b, (cins_kaniti if len(cins_kaniti) == 1 else "")
        if duz[-1] not in _RU_UNLULER and not duz.endswith(("ов", "ев")):
            # "-ов/-ев" yalın da olabilir ("остров") çoğul ilgi hâli de
            # ("продуктов"): tek biçimle çözülmez.
            return b, "e"
        return None, ""
    # Uçucu ünlülü eksiz biçim ("скачок", "форсунок"): öteki biçimler
    # ünlüsüz kökten türüyorsa o biçim "eksiz" sayılır.
    duzler: Dict[str, str] = {}
    eksiz_bicim: Dict[str, str] = {}
    for b in liste:
        d = _ru_duz(b)
        u = _ru_ucucu_unlusuz(d)
        if u and any(_ru_duz(o) != d and _ru_duz(o).startswith(u)
                     for o in liste):
            eksiz_bicim[u] = b
            d = u
        duzler.setdefault(d, b)
    # Ortak kök: biçimlerin en uzun ortak öneki (ailenin biçimleri aynı kök
    # adayını paylaştığı için önek köktür; aileye karışmış yabancı biçim —
    # OCR kırpıntısı, eşsesli sözcük — yalnız açıklanmayan bir ek üretir).
    toplam = sum(bicimler.values())
    ortak = os.path.commonprefix(list(duzler))
    if len(ortak) < _RU_KOK_EN_AZ_HARF:
        return None, ""
    ekler: Dict[str, int] = {}
    for d, b in duzler.items():
        ekler[d[len(ortak):]] = ekler.get(d[len(ortak):], 0) + bicimler[b]
    i_kok = ortak.endswith("и")
    uyanlar: List[Tuple[int, int, str, str]] = []  # (açıklanan, sıra, ad, ek)
    for sira, (ad, yalin_eki, i_sinifi, sinif_ekleri) in enumerate(
            _RU_AD_SINIFLARI):
        if i_sinifi != i_kok:
            continue
        if cins_kaniti and _RU_SINIF_CINSI[ad] not in cins_kaniti:
            continue
        aciklanan = sum(n for e, n in ekler.items() if e in sinif_ekleri)
        if aciklanan < _RU_SINIF_EN_AZ_ACIKLAMA * toplam:
            continue
        uyanlar.append((aciklanan, sira, ad, yalin_eki))
    gecenler = [u for u in uyanlar if u[3] in ekler]

    def _bicim(yalin_eki: str) -> str:
        if not yalin_eki and ortak in eksiz_bicim:
            return eksiz_bicim[ortak]      # uçucu ünlülü yalın ("скачок")
        return duzler[ortak + yalin_eki]

    if gecenler:
        # Sıra: daha çok geçişi açıklayan sınıf; eşitlikte tablo sırası.
        # Eril (yalın: eksiz) ile dişil-а (yalın: -а) aynı ekleri paylaşır
        # ("режим, режима, режиме" / "ракета, ракеты, ракет"): eksiz biçim
        # erilde yalın, dişilde çoğul ilgi hâlidir. Cinsiyet kanıtı yoksa
        # ayırıcı erilin kendi ekleridir ("-ом", "-ов"): çok hâli görülen
        # (en az _RU_AYIRICI_EN_AZ_EK ek) ailede bunlar hiç yoksa ad dişildir.
        disil_once = (len(ekler) >= _RU_AYIRICI_EN_AZ_EK
                      and not {"ом", "ов"} & set(ekler))
        _a, _sira, ad, yalin_eki = min(
            gecenler, key=lambda u: (-u[0], 0 if (u[2] == "dişil-а"
                                                  and disil_once) else 1, u[1]))
        if (not yalin_eki and ortak in eksiz_bicim and not cins_kaniti
                and not {"ом", "ов"} & set(ekler)):
            # Uçucu ünlülü eksiz biçim eril yalın da olabilir ("скачок"),
            # dişil adın çoğul ilgi hâli de ("форсунок"). Erilin kendi eki ya
            # da cinsiyet kanıtı yok: dişil çekim daha çok geçişi açıklıyorsa
            # (dişilin kendi eki "-ой" var) ad dişildir, yalını üretilir;
            # yoksa çözülmez.
            disil = [u for u in uyanlar if u[2] == "dişil-а" and u[0] > _a]
            if disil:
                ornek = next(b for d, b in sorted(duzler.items())
                             if d not in eksiz_bicim)
                return ornek[: len(ortak)] + "а", "d"
            return None, ""
        return _bicim(yalin_eki), _RU_SINIF_CINSI[ad]
    cinsler = {_RU_SINIF_CINSI[ad] for _a, _s, ad, _e in uyanlar}
    yalin_ekleri = {e for _a, _s, _ad, e in uyanlar}
    if len(yalin_ekleri) == 1 and len(cinsler) == 1 and set(ekler) <= set(
            next(se for ad2, _y, _i, se in _RU_AD_SINIFLARI
                 if ad2 == uyanlar[0][2])):
        yalin_eki = next(iter(yalin_ekleri))
        if (not yalin_eki and len(ortak) >= 2
                and ortak[-1] in _RU_UCUCU_SON_UNSUZLER
                and ortak[-2] not in _RU_UNLULER):
            # Ünsüz kümesiyle biten kökte eril yalın uçucu ünlü alabilir
            # ("скачк-" -> "скачок"): kitapta geçmiyorsa üretilmez.
            return None, ""
        ornek = next(b for d, b in sorted(duzler.items())
                     if d not in eksiz_bicim)
        return ornek[: len(ortak)] + yalin_eki, next(iter(cinsler))
    return None, ""


def _ru_sifat_koku(sozcuk: str) -> Tuple[str, str]:
    """Sıfat ekini ayır: ``(kök, ek)``; sıfat eki yoksa ``("", "")``."""
    duz = _ru_duz(sozcuk)
    for ek in sorted(_RU_SIFAT_KESIN_EKLER + _RU_SIFAT_ORTAK_EKLER,
                     key=lambda e: (-len(e), e)):
        if duz.endswith(ek) and len(duz) - len(ek) >= _RU_KOK_EN_AZ_HARF:
            return duz[: -len(ek)], ek
    return "", ""


def _ru_sifat_mi(sozcuk: str, aile: Mapping[str, int]) -> bool:
    """Sözcük sıfat (ortaç) biçimi mi?

    Eki sıfat eki olmalı ve ya kökü ortaç köküdür ("окружающ-") ya da
    kitaptaki BÜTÜN biçimleri sıfat çekimidir ve en az biri KESİN sıfat
    eklidir. Adla ortak ek ("-ом", "-ей", "-им") tek başına kanıt değildir;
    ad çekimi gösteren aile ("батарея, батареи, батарее") sıfat sayılmaz.
    """
    kok, ek = _ru_sifat_koku(sozcuk)
    if not kok:
        return False
    if kok.endswith(_RU_ORTAC_KOK_SONLARI):
        return True
    tum_ekler = (_RU_SIFAT_KESIN_EKLER + _RU_SIFAT_ORTAK_EKLER
                 + _RU_SIFAT_YAN_EKLER)
    kesin = ek in _RU_SIFAT_KESIN_EKLER
    toplam = sifat = 0
    for b, n in aile.items():
        d = _ru_duz(b)
        toplam += n
        if d.startswith(kok) and d[len(kok):] in tum_ekler:
            sifat += n
            kesin = kesin or d[len(kok):] in _RU_SIFAT_KESIN_EKLER
    # Aileye karışmış tek tük yabancı biçim kararı bozmaz (bkz.
    # _RU_SINIF_EN_AZ_ACIKLAMA).
    return kesin and sifat >= _RU_SINIF_EN_AZ_ACIKLAMA * max(1, toplam)


def _ru_sifat_ailesi_mi(aile: Mapping[str, int]) -> bool:
    """Aile bir sıfatın çekimi mi? En sık biçim belirteç olsa da
    ("относительно", "необходимо") kesin sıfat ekli bir biçimden bakılır."""
    for b in sorted(aile, key=lambda x: (-aile[x], x)):
        _kok, ek = _ru_sifat_koku(b)
        if ek in _RU_SIFAT_KESIN_EKLER:
            return _ru_sifat_mi(b, aile)
    return False


#: Çekimli eylemin (3. kişi geniş zaman, mastar) sonları. Kitap boyunca TEK
#: biçimde geçen ve böyle biten sözcük eylemdir ("зависит", "следует"); ad
#: en az iki hâlde görülür.
_RU_EYLEM_SONLARI: Tuple[str, ...] = (
    "ет", "ит", "ут", "ют", "ат", "ят", "ать", "ять", "ить", "еть", "уть",
    "ыть", "уя", "ея",          # ulaç: "используя", "имея"
)


#: Yalın biçimi de yapım ekiyle tanınan adlar ("давление", "скорость",
#: "двигатель", "функция", "свойство"): sonu sıfat ekine benzese de addır.
_RU_AD_YALIN_SONLARI: Tuple[str, ...] = ("ение", "ание", "яние", "ость",
                                         "тель", "ция", "ство")


def _ru_ad_kaniti(aile: Mapping[str, int], cins_kaniti: str = "") -> bool:
    """Aile ad çekimi gösteriyor mu? Yapım eki (yalın ya da çekimli) ya da
    iki ve daha çok biçimle uyan bir çekim sınıfı."""
    if any(_ru_duz(b).endswith(_RU_AD_YALIN_SONLARI)
           or _ru_yapim_yalini(b, aile) for b in aile):
        return True
    return len(aile) >= 2 and _ru_ad_yalini(aile, cins_kaniti)[0] is not None


def _ru_sifat_yalini(sozcuk: str, aile: Mapping[str, int], cins: str
                     ) -> Optional[str]:
    """Sıfatı, *cins* cinsiyetindeki adın yalın tekiline uydur."""
    kok_duz, _ek = _ru_sifat_koku(sozcuk)
    if not kok_duz or cins not in _RU_SIFAT_YALIN:
        return None
    kok = sozcuk[: len(kok_duz)]
    # Kitapta geçen yalın biçim önceliklidir (vurgulu "-ой" dahil). "-ой"
    # dişil çekim eki de olabilir ("ракетной"): "-ый/-ий" yazımı görüldüyse
    # daha seyrek olsa da yalın biçim odur.
    for b in sorted(aile, key=lambda x: (_ru_duz(x).endswith("ой"),
                                         -aile[x], x)):
        d = _ru_duz(b)
        if any(d == kok_duz + y for y in _RU_SIFAT_YALIN[cins]):
            return b
    yumusak = (kok_duz[-1] == "н" and any(
        _ru_duz(b) == kok_duz + ek for b in aile for ek in _RU_YUMUSAK_EKLER))
    son = kok_duz[-1]
    if cins == "e":
        ek = "ий" if (yumusak or son in _RU_ARTDAMAKLAR
                      or son in _RU_ISLIKLILER) else "ый"
    elif cins == "d":
        ek = "яя" if yumusak else "ая"
    else:
        ek = "ее" if (yumusak or son in _RU_ISLIKLILER) else "ое"
    return kok + ek


def _ru_obek_yalini(belirtecler: Sequence[str],
                    aileler: Sequence[Mapping[str, int]],
                    cins_kanitlari: Sequence[str]
                    ) -> Tuple[Optional[str], bool]:
    """Rusça öbeğin sözlük biçimi: ``(biçim, tekil mi)`` ya da ``(None, False)``.

    Ad öbeğinde baş ad, sıfatlarından sonra ve ilgi hâlindeki bağımlılarından
    önce gelir: baştaki sıfatlar baş adın cinsiyetinde yalına çekilir, baş ad
    yalın tekile iner, sonraki sözcükler (ilgi hâli tamlayanı) DEĞİŞMEZ
    ("срез сопла", "скорость истечения").
    """
    bas = 0
    while (bas < len(belirtecler) - 1
           and _ru_sifat_mi(belirtecler[bas], aileler[bas])):
        bas += 1
    if _ru_sifat_mi(belirtecler[bas], aileler[bas]):
        return None, False                 # baş ad yok (yalnız sıfatlar)
    # Cinsiyet kanıtı: öbekteki sıfatların eki, yoksa kitaptaki kanıt.
    kanit = ""
    for t in belirtecler[:bas]:
        _kok, ek = _ru_sifat_koku(t)
        kanit = _RU_CINS_KANITI.get(ek, kanit)
    yalin, cins = _ru_ad_yalini(aileler[bas], kanit or cins_kanitlari[bas])
    if yalin is None:
        return None, False
    if bas and not cins:
        cins = kanit if len(kanit) == 1 else ""
        if not cins:
            return None, False             # "-ь" adının cinsiyeti bilinmiyor
    sifatlar: List[str] = []
    for t, aile in zip(belirtecler[:bas], aileler[:bas]):
        s_yalin = _ru_sifat_yalini(t, aile, cins)
        if s_yalin is None:
            return None, False
        sifatlar.append(s_yalin)
    return " ".join(sifatlar + [yalin] + list(belirtecler[bas + 1:])), True


# --- Öteki diller: gözlenen biçimler arasından sözlük biçimi -------------------

#: İtalyanca tekil sonlar çoğul sonlardan önce gelir (-o/-a tekil, -e iki
#: yönlü, -i çoğul).
_IT_SON_SIRASI = {"o": 0, "a": 0, "e": 1, "i": 2}

#: Sonu "-s" olduğu hâlde tekil olan İngilizce son ekler ("mass", "radius",
#: "axis", "dynamics").
_EN_TEKIL_S_SONLARI = ("ss", "us", "is", "ics")


def _tekil_gorunumlu(yuzey: str, dil: str) -> bool:
    """Yüzey biçim tekil mi? (karşılıktaki çoğul ekini atmak için kanıt;
    emin olunamayan durumda False — çoğul eki korunur)."""
    sozcukler = yuzey.lower().split()
    if not sozcukler:
        return False
    if dil == "en":
        son = sozcukler[-1]
        return not son.endswith("s") or son.endswith(_EN_TEKIL_S_SONLARI)
    if dil in ("fr", "es"):
        return not any(w.endswith(("s", "x")) for w in sozcukler)
    return False


def _gozlenen_sozluk_bicimi(yuzeyler: Mapping[str, int], dil: str) -> str:
    """Gözlenen yüzey biçimlerden sözlük biçimine en yakın olanı (en / fr /
    es / it): tamamı büyük harfli olmayan, en KISA (tekil çoğuldan kısadır:
    "pressure vessel" / "pressure vessels"), eşitlikte sık olan; İtalyancada
    tekil son (:data:`_IT_SON_SIRASI`) önce."""
    adaylar = [y for y in yuzeyler if not _tumu_buyuk(y)] or list(yuzeyler)
    def anahtar(y: str):
        it_sira = _IT_SON_SIRASI.get(y[-1:].lower(), 1) if dil == "it" else 0
        return (it_sira, len(y), -yuzeyler[y], y)
    return sorted(adaylar, key=anahtar)[0]


def _de_ad_yalini(bicimler: Mapping[str, int]) -> Tuple[str, bool]:
    """Almanca adın kitapta görülen biçimlerinden yalın tekili: ``(biçim,
    tekil olduğu biliniyor mu)``. En kısa biçim (çoğul ve hâl ek alır),
    eşitlikte ünlü değişimi olmayan, sonra sık olan."""
    liste = sorted(bicimler, key=lambda b: (
        len(b), sum(b.count(c) for c in "äöüÄÖÜ"), -bicimler[b], b))
    return liste[0], len(liste) > 1 and len(liste[0]) < len(liste[-1])


# ---------------------------------------------------------------------------
# Aday terim çıkarımı
# ---------------------------------------------------------------------------
# Dilbilgisi sabitleri (sözlük DEĞİL — terim karşılığı taşımazlar): ad
# öbeğini işlev sözcüğü dizisinden ayırmak için belirleyiciler (tanımlık,
# iyelik, gösterme) ve öbek içinde izin verilen bağlayıcı edatlar.
# Korpus ölçümü (RAPOR §1): yalnız durak kelime listesiyle "quelques",
# "nuestro", "tuttavia", "obtained" gibi işlev/genel sözcükler ilk 30'a
# giriyordu; belirleyici oranı bunları eler, adları ("the velocity",
# "le mortier", "il telescopio") tutar.

_BELIRLEYICILER: Dict[str, frozenset] = {
    "en": frozenset({
        "the", "a", "an", "this", "that", "these", "those", "its", "their",
        "his", "her", "our", "each", "every", "any", "no", "whose",
    }),
    "fr": frozenset({
        "le", "la", "les", "l'", "un", "une", "des", "du", "au", "aux", "ce",
        "cet", "cette", "ces", "son", "sa", "ses", "leur", "leurs", "notre",
        "nos", "votre", "vos", "mon", "ma", "mes", "d'",
    }),
    "es": frozenset({
        "el", "la", "los", "las", "un", "una", "unos", "unas", "del", "al",
        "este", "esta", "estos", "estas", "ese", "esa", "esos", "esas",
        "aquel", "aquella", "su", "sus", "nuestro", "nuestra", "nuestros",
        "nuestras", "lo",
    }),
    "it": frozenset({
        "il", "lo", "la", "i", "gli", "le", "l'", "un", "uno", "una", "un'",
        "del", "dello", "della", "dei", "degli", "delle", "dell'", "al",
        "allo", "alla", "ai", "agli", "alle", "all'", "nel", "nello",
        "nella", "nei", "negli", "nelle", "nell'", "sul", "sulla", "sui",
        "questo", "questa", "questi", "queste", "quel", "quella", "suo",
        "sua", "suoi", "sue", "loro", "dal", "dalla", "dai", "dalle",
    }),
    "de": frozenset({
        "der", "die", "das", "den", "dem", "des", "ein", "eine", "einen",
        "einem", "einer", "eines", "dieser", "diese", "dieses", "diesen",
        "diesem", "sein", "seine", "seinen", "seinem", "seiner", "ihr",
        "ihre", "ihren", "ihrem", "ihrer", "unser", "unsere", "jeder",
        "jede", "jedes", "zum", "zur", "im", "am", "vom", "beim",
    }),
    "ru": frozenset(),  # Rusçada tanımlık yok: aşağıdaki sıfat eki kuralı
}

#: Öbeğin İÇİNDE (kenarda değil) izin verilen bağlayıcı edatlar (en çok
#: bir tane): "equation of motion", "armes à feu", "velocidad de escape",
#: "pluralità dei mondi". Bağlaç ("und", "and", "et") öbek kurmaz.
_IC_BAGLAYICILAR: Dict[str, frozenset] = {
    "en": frozenset({"of"}),
    "fr": frozenset({"de", "du", "des", "d'", "à", "en"}),
    "es": frozenset({"de", "del", "en"}),
    "it": frozenset({"di", "del", "dei", "degli", "della", "delle", "dello",
                     "d'", "dell'", "a", "da"}),
    "de": frozenset(),
    "ru": frozenset(),
}

#: Rusça sıfat ekleri: tek başına sıfat ("удельный", "рабочего") terim
#: değil, çok sözcüklü terimin parçasıdır ("удельный импульс").
_RU_SIFAT_EKLERI: Tuple[str, ...] = (
    "ый", "ий", "ой", "ая", "яя", "ое", "ее", "ые", "ие", "ого", "его",
    "ому", "ему", "ым", "им", "ых", "их", "ую", "юю", "ыми", "ими",
)

#: Rusça dönüşlü fiil/ortaç ekleri: terim adı öbeğinde fiil olmaz
#: ("является", "меняется", "остаётся" cümle parçası kurar).
_RU_DONUSLU_EKLER: Tuple[str, ...] = ("ся", "сь")

#: Dönüştürme artığı belirteçler (EPUB/HTML kalıntısı); aday olamaz.
_ARTIK_BELIRTECLER = frozenset({"xhtml", "html", "htm", "http", "https", "www"}
                               | {
    # Şekil/tablo/denklem atıf etiketleri (V2 bulgusu Y5, 5 Ekim: saat
    # kitabında "Fig" 1. aday çıkıyordu). Altı kaynak dil, kısaltmalar dahil.
    "fig", "figs", "figure", "figures", "tab", "table", "tables", "eq", "eqs",
    "equation", "equations", "abb", "abbildung", "tabelle", "gl", "gleichung",
    "bild", "tableau", "équation", "tabla", "ecuación", "tabella", "equazione",
    "рис", "рисунок", "табл", "таблица", "ур",
})

#: Belirleyici oranı eşiği: büyük harfli olmayan adayın geçişlerinin en az
#: bu kadarında hemen önünde bir belirleyici bulunmalı (ad öbeği sinyali).
#: Ölçüm: terimlerde 0,35–0,90; işlev/genel sözcüklerde 0,00–0,15.
BELIRLEYICI_EN_AZ_ORAN = 0.25

#: Ad öbeğinin sonunda bitme oranı: küçük harfli tek sözcüklü adayın
#: geçişlerinin en az bu kadarında ardından içerik sözcüğü GELMEMELİ (öbek
#: sonu, durak kelime ya da noktalama). Ad önü sıfatlar ("specific",
#: "initial", "gravitational", "nouveau", "grandes", "semplice") hemen
#: hep bir adın önünde durur: ölçümde 0,00–0,17; adlar 0,25–1,00
#: (RAPOR §1). Almanca (ad büyük harfli) ve Rusça (sıfat eki kuralı) dışı.
OBEK_SONU_EN_AZ_ORAN = 0.25

#: Geçişlerinin bu oranından fazlasında hemen ardından sayı gelen tek
#: sözcük atıf etiketidir ("Figure 3", "Abbildung 2", "Таблица 1"); aday
#: olamaz (başlık/altyazı çevirisi kendi boru hattında).
RAKAM_ONU_EN_COK_ORAN = 0.5


#: Öbek kuramayan sözcükler: durak kelime listesinde olmayan karşılaştırma,
#: nicelik, gösterme, zamir ve belirteç sözcükleri (C2, 2026-11-11; B-18).
#: Dilbilgisi sabitidir, terim karşılığı taşımaz. Kenarında ya da içinde
#: bunlardan biri olan dizi cümle parçasıdır ("daha büyük hız", "aşağıdaki
#: bağıntı"), terim değildir. Rusçada tanımlık olmadığı için ad öbeğini
#: işlev sözcüğü dizisinden ayıran tek liste budur.
_OBEK_DISI: Dict[str, frozenset] = {
    "ru": frozenset("""
        больше меньше менее выше ниже лучше хуже дальше ближе раньше позже
        очень весьма слишком достаточно почти примерно приблизительно около
        тоже ещё еще уже лишь даже именно просто здесь там тут тогда теперь
        сейчас затем далее сначала вначале всегда иногда часто редко обычно
        вместе например потому причём причем чтобы хотя пока либо ведь вот
        эту этим этими этих тот та те той тому тем тех ту
        такой такая такое такие такого таким таких такую такими такому
        весь вся всё всего всей всю всем всеми
        каждый каждая каждое каждого каждой каждому каждую каждым каждом
        любой любая любое любого другой другая другое другие других другим
        другого сам сама само сами один одна одно одни одного одной одному
        одним одном одну два две двух двум три трёх трех четыре пять
        несколько нескольких много мало немного столько сколько
        наш наша наше наши нашего свой своя своё свое свои своего своей
        своим своих свою её ее об обо со во ко изо перед вдоль вокруг против
        вместо кроме среди ради вследствие благодаря согласно какой какая
        какое какие чей нет да ни ли бы уж вы мы он она оно они нас нам них
        ним ней нём нем него нею будут
    """.split()),
    "en": frozenset("""
        greater larger smaller higher lower lesser fewer better best worse
        worst further following previous above below several various many
        much few less least every another either neither here now again
        always often usually already almost quite rather just even still yet
        too
    """.split()),
    "de": frozenset("""
        größer größere größeren größerer kleiner kleinere kleineren höher
        höhere höheren niedriger niedrigere weniger wenig wenige viel viele
        vielen mehrere mehreren einige einigen alle allen aller jede jeder
        jedes jeden jedem solche solcher solchen folgende folgenden
        folgender folgendes obige obigen dort jetzt immer oft meist sehr
        etwa fast bereits wieder zwei drei vier beide beiden andere anderen
        anderer anderes keine keinen kein keiner
    """.split()),
    "fr": frozenset("""
        moins meilleur meilleure plusieurs certains certaines suivant
        suivante suivants suivantes précédent précédente autre autres tel
        telle tels telles toutes deux trois quatre ici là alors toujours
        souvent déjà trop assez peu beaucoup quelques quelque aucun aucune
        votre vos
    """.split()),
    "es": frozenset("""
        mayor menor mejor peor varios varias siguiente siguientes anterior
        anteriores cierto cierta ciertos ciertas otros otras tal tales todo
        toda todos todas dos tres cuatro aquí allí ahora siempre ya poco
        poca pocos pocas mucho mucha muchos muchas algún alguna algunos
        algunas ningún ninguna
    """.split()),
    "it": frozenset("""
        maggiore maggiori maggior minore minori migliore migliori peggiore
        peggiori seguente seguenti precedente
        precedenti diversi diverse vari varie alcuni alcune altro altra
        altri altre tale tali tutto tutta tutti tutte due tre quattro qui
        qua ora sempre spesso già poco poca pochi poche troppo nessun
        nessuno nessuna qualche
    """.split()),
}

#: Bir öbeğin geçişlerinin bu oranı (ve fazlası) kendisini kapsayan TEK bir
#: aday terimin içindeyse öbek aday değildir (kesik öbek).
KAPSANMA_EN_COK_ORAN = 0.9

#: Kısa anahtar terim kuralının uygulandığı diller. Rusçada tanımlık yok;
#: küçük harfli tek sözcükte tek süzgeç harf sayısıydı ve kitabın temel
#: terimleri ("тяга", "сопло": 4–5 harf) sözlüğe giremiyordu. Öteki dillerde
#: kısa sözcükte genel dil gürültüsü ("time", "case") ölçülmeden kural
#: açılmaz (gerçek modelle ölçüm gerekir).
KISA_ANAHTAR_DILLER: Tuple[str, ...] = ("ru",)
#: Kısa anahtar terimin en az harf sayısı.
KISA_ANAHTAR_EN_AZ_HARF = 4
#: Kısa anahtar terimin (çekim biçimleri birleşince) en az geçiş sayısı.
KISA_ANAHTAR_EN_AZ_SIKLIK = 5
#: Kısa anahtar terim, kitabın en sık bu kadar tek sözcüklü adı arasında
#: olmalıdır (anahtar terim = kitabın en sık içerik sözcükleri).
KISA_ANAHTAR_UST_SIRA = 15

#: Genel ya da çok anlamlı adlar: tek karşılığa bağlanması metni bozar
#: ("работа": iş / çalışma; "вид": tür / görünüm). Tek başlarına sözlüğe
#: GİRMEZLER (öbek içinde serbesttirler: "работа расширения").
_GENEL_ADLAR: Dict[str, Tuple[str, ...]] = {
    "ru": ("время", "времени", "случай", "вид", "образ", "часть", "раз",
           "год", "место",
           "дело", "сторона", "конец", "начало", "пример", "глава", "раздел",
           "пункт", "вопрос", "способ", "цель", "роль", "ход", "путь", "счёт",
           "смысл", "слово", "человек", "день", "работа", "очередь"),
}


#: Özel ad adayı çıkarılan diller (C2, 2026-11-11): Kiril yazılı özel adın
#: Latin harfli yazımı modelden alınıp sözlük girişi yapılır; başlıkta ve
#: tabloda adın Kiril kalmasını önler. Latin alfabeli dillerde ad zaten
#: olduğu gibi kalır, girişe gerek yoktur.
OZEL_AD_DILLERI: Tuple[str, ...] = ("ru",)
#: Özel ad adayının en az geçiş sayısı (cümle içi + başlık içi). Kaynakçada
#: bir kez geçen yazar adları aday olmaz.
OZEL_AD_EN_AZ_SIKLIK = 2
#: En çok özel ad adayı (her biri bir model çağrısı; terim adaylarının
#: :data:`ADAY_EN_COK` sınırına dahil DEĞİL, onların ardından gelir).
OZEL_AD_EN_COK = 20
#: Özel ad adayının en az harf sayısı (ad baş harfleri "К.", "Э." elenir).
OZEL_AD_EN_AZ_HARF = 3

#: Sıfat soylu Rusça soyadının çekim sonu -> yalın sonu ("Циолковского" ->
#: "Циолковский").
_RU_SOYADI_SONLARI: Tuple[Tuple[str, str], ...] = tuple(
    (govde + ek, govde + "ий")
    for govde in ("ск", "цк") for ek in ("ого", "ому", "им", "ом"))

# Cümle başı sayılan yerler (C2, B-12): madde, dipnot ve altyazı metninin
# başı ile tablo hücresi. Buradaki büyük harf cümle başı büyük harfidir,
# özel ad kanıtı DEĞİLDİR ("Kerosene & 3,3", "\item Impeller blades ...").
_CUMLE_BASI_KOMUT_RE = re.compile(
    r"\\(?:item\b|footnote(?:\[[^\]\n]*\])?\s*\{"
    r"|caption\*?(?:\[[^\]\n]*\])?\s*\{)")
_TABLO_AYIRICI_RE = re.compile(r"(?<!\\)&|\\\\(?:\[[^\]\n]*\])?")


def _cumle_baslarini_ayir(latex: str) -> str:
    """Madde, dipnot, altyazı ve tablo hücresi başına paragraf sınırı koy
    (aday çıkarımının çalışma kopyasında; satır hizası gerekmez)."""
    latex = _TABLO_AYIRICI_RE.sub("\n\n", latex)
    return _CUMLE_BASI_KOMUT_RE.sub(lambda m: "\n\n" + m.group(0), latex)


@dataclass
class TerimAdayi:
    """Kitaptan çıkarılan aday terim (kaynak dilde)."""

    terim: str                  # sözlük biçimi (yalın tekil; bulunamadıysa
    #                             kitapta en sık geçen yüzey biçimi)
    siklik: int                 # (kök anahtarıyla) geçiş sayısı
    sozcuk_sayisi: int
    ilk_cumle: str              # ilk geçtiği cümle (bağlam)
    buyuk_harfli: bool = False  # cümle içinde büyük harfle geçiyor
    puan: float = 0.0           # sıralama puanı (C-değeri benzeri)
    # --- C2 (2026-11-11) ---
    #: Kitapta geçen yüzey biçimleri ve sayıları (sık olan önce).
    yuzeyler: Tuple[Tuple[str, int], ...] = ()
    #: ``terim`` yalın (sözlük) biçimde mi? False: yalın biçim kitapta
    #: geçmiyor ve güvenle üretilemedi (çekimli biçim kaldı).
    yalin: bool = True
    #: ``terim`` tekil mi (karşılıktaki çoğul eki için kanıt)?
    tekil: bool = False
    #: Terimdeki özel ad sözcükleri (cümle İÇİNDE büyük harfle yazılanlar;
    #: Almancada kanıt olmadığı için boş).
    ozel_sozcukler: Tuple[str, ...] = ()
    #: Tek başına özel ad adayı (Kiril yazılı ad: karşılığı Latin yazımıdır).
    ozel_ad: bool = False


def _buyuk_harf(sozcuk: str) -> bool:
    return bool(sozcuk) and sozcuk[0].isupper()


def _baglam_penceresi(cumle: str, terim: str) -> str:
    """Uzun cümlede terimin çevresinden :data:`BAGLAM_EN_COK_KARAKTER`."""
    if len(cumle) <= BAGLAM_EN_COK_KARAKTER:
        return cumle
    i = cumle.lower().find(terim.lower())
    if i < 0:
        return cumle[:BAGLAM_EN_COK_KARAKTER].rstrip()
    yari = (BAGLAM_EN_COK_KARAKTER - len(terim)) // 2
    bas = max(0, i - yari)
    son = min(len(cumle), bas + BAGLAM_EN_COK_KARAKTER)
    bas = max(0, son - BAGLAM_EN_COK_KARAKTER)
    # Sözcük ortasından başlamasın / bitmesin.
    if bas > 0:
        bosluk = cumle.find(" ", bas)
        if 0 <= bosluk < i:
            bas = bosluk + 1
    if son < len(cumle):
        bosluk = cumle.rfind(" ", i + len(terim), son)
        if bosluk > 0:
            son = bosluk
    return cumle[bas:son].strip()


def _obek_gecerli(toks: Sequence[str], alt: Sequence[str], i: int, j: int,
                  durak: frozenset, baglayici: frozenset, dil: str) -> bool:
    """``toks[i:j]`` aday öbek olabilir mi (kenar + iç sözcük kuralları)."""
    ilk, son = alt[i], alt[j - 1]
    if ilk in durak or son in durak:
        return False
    if (len(toks[i]) < KENAR_SOZCUK_EN_AZ_HARF
            or len(toks[j - 1]) < KENAR_SOZCUK_EN_AZ_HARF
            or toks[i].endswith("'") or toks[j - 1].endswith("'")):
        return False
    if any(t in _ARTIK_BELIRTECLER for t in alt[i:j]):
        return False
    ic_durak = [t for t in alt[i + 1:j - 1] if t in durak or t.endswith("'")]
    if ic_durak and (len(ic_durak) > 1 or ic_durak[0] not in baglayici):
        return False
    if dil == "de" and j - i > 1 and not _buyuk_harf(toks[j - 1]):
        # Almanca ad öbeğinin başı (son sözcük) addır: büyük harf.
        return False
    if dil == "ru" and any(t.endswith(_RU_DONUSLU_EKLER)
                           or not _KIRIL_RE.search(t) for t in alt[i:j]):
        # Dönüşlü eylem cümle parçası kurar; Latin harfli dizi (yabancı ad,
        # OCR kırpıntısı) Rusça terim değildir ve olduğu gibi kalır.
        return False
    return True


def _kucuk_ilk_harf(sozcuk: str) -> str:
    return sozcuk[:1].lower() + sozcuk[1:]


def _de_sifat_sirasi(sozcuk: str) -> int:
    """Almanca sıfat ekinin yalın hâle uygunluğu (küçük olan önce)."""
    return 1 if sozcuk.lower().endswith(("en", "em")) else 0


def _ru_ozel_ad_yalini(yuzeyler: Mapping[str, int]) -> Tuple[str, bool]:
    """Kiril özel adın yalın biçimi: ``(biçim, yalın mı)``. Sıfat soylu
    soyadı kuralla ("-ского" -> "-ский"), öteki adlar kitapta görülen
    biçimlerden (:func:`_ru_ad_yalini`); çözülemezse en sık biçim kalır."""
    en_sik = sorted(yuzeyler, key=lambda y: (-yuzeyler[y], y))[0]
    duz = _ru_duz(en_sik)
    for son, yalin_son in _RU_SOYADI_SONLARI:
        if duz.endswith(son):
            return en_sik[: len(en_sik) - len(son)] + yalin_son, True
    if len(yuzeyler) >= 2:
        yalin, _cins = _ru_ad_yalini({y.lower(): n for y, n in yuzeyler.items()})
        # "-а/-я" ile biten sonuç eril soyadının ilgi hâli de olabilir
        # ("Лапласа, Лапласу"): en az üç biçimle doğrulanmadıkça çözülmedi.
        if yalin and (yalin[-1] not in "ая" or len(yuzeyler) >= 3):
            return yalin[:1].upper() + yalin[1:], True
    son = duz[-1]
    return en_sik, (son not in _RU_UNLULER or son == "й") or son == "ь"


def _aday_sozluk_bicimi(anahtar: Tuple[str, ...], yuzeyler: Counter,
                        dil: str, soz_bicimleri: Mapping[str, Counter],
                        cins_kaniti: Mapping[str, str], buyuk: bool
                        ) -> Tuple[str, bool, bool]:
    """Adayın sözlük biçimi: ``(terim, yalın mı, tekil mi)`` (B-18).

    Rusça: :func:`_ru_obek_yalini` (kitapta geçen yalın biçim ya da kesin
    kuralla üretilen); çözülemezse en sık yüzey biçim, ``yalın=False``.
    Almanca: baş adın en kısa biçimi (çoğul ve hâl ek alır). Öteki diller:
    gözlenen biçimlerin en kısası (:func:`_gozlenen_sozluk_bicimi`).
    """
    taban = _en_sik_yuzey(yuzeyler)
    if dil == "ru":
        if buyuk and len(anahtar) == 1:
            return taban, True, False      # özel ad: çekimi ayrı ele alınır
        toks = taban.split(" ")
        bicim, tekil = _ru_obek_yalini(
            toks, [soz_bicimleri.get(k, Counter()) for k in anahtar],
            [cins_kaniti.get(k, "") for k in anahtar])
        if bicim is None:
            return taban, False, False
        return bicim, True, tekil
    if dil == "de":
        bas_kok = anahtar[-1]
        bas, tekil = _de_ad_yalini(soz_bicimleri.get(bas_kok)
                                   or Counter({taban.split(" ")[-1]: 1}))
        if len(anahtar) == 1:
            return bas, True, tekil
        # Öbek: yalnız GÖZLENEN yüzeyler arasından (sıfat-ad uyumu üretilmez);
        # baş adı yalın olan, sıfatı yalın hâle uygun olan, sonra sık olan.
        secilen = sorted(yuzeyler, key=lambda y: (
            y.split(" ")[-1] != bas,
            max(_de_sifat_sirasi(w) for w in y.split(" ")[:-1]),
            -yuzeyler[y], y))[0]
        yalin = secilen.split(" ")[-1] == bas
        return secilen, yalin, yalin and tekil
    secilen = _gozlenen_sozluk_bicimi(yuzeyler, dil)
    return secilen, True, _tekil_gorunumlu(secilen, dil)


def _baslik_sozcukleri(latex_govde: str) -> List[List[str]]:
    """Başlıkların sözcük dizileri (öbek sınırında bölünmüş; özgün yazım)."""
    out: List[List[str]] = []
    for bm in _BASLIK_RE.finditer(latex_govde or ""):
        icerik = bm.group(0)[bm.group(0).rindex("{") + 1:-1]
        for parca in _OBEK_SINIRI_RE.split(govdeyi_temizle(icerik)):
            toks = _belirtecler(parca)
            if toks:
                out.append(toks)
    return out


def aday_terimler(latex_govde: str, kaynak_dil: str,
                  en_cok: int = ADAY_EN_COK) -> List[TerimAdayi]:
    """LaTeX gövdeden kaynak dilde aday terimleri çıkar (deterministik).

    Kurallar (eşikler modül başındaki adlı sabitler):

    * Gövde :func:`govdeyi_temizle` ile düzyazıya indirgenir (matematik,
      komut, atıf maskelenir; başlık komutları atlanır — Title Case özel ad
      kanıtı değildir); cümlelere, cümleler noktalamada öbek parçalarına
      bölünür. Madde, dipnot, altyazı ve tablo hücresi başı cümle başıdır.
    * 1–:data:`OBEK_EN_COK_SOZCUK` sözcüklü n-gram'lar; ilk ve son sözcük
      durak kelime (``core.lang_detect.frequent_words`` + :data:`_OBEK_DISI`)
      olamaz ve en az :data:`KENAR_SOZCUK_EN_AZ_HARF` harflidir; içeride en
      çok bir bağlayıcı edat olabilir ("speed of light", "armes à feu").
    * Çekim biçimleri tek adayda birleşir (:func:`_kitap_kokleri`) ve
      sıklıkları toplanır; aday SÖZLÜK BİÇİMİNDE (yalın tekil) verilir
      (:func:`_aday_sozluk_bicimi`), kitapta geçen biçimler ``yuzeyler``'de.
    * Çok sözcüklü öbek :data:`OBEK_EN_AZ_SIKLIK`, tek sözcük
      :data:`TEK_SOZCUK_EN_AZ_SIKLIK` kez geçmeli.
    * Cümle içinde büyük harfle geçen aday (özel ad, adlandırılmış terim,
      kısaltma) doğrudan kabul edilir. Küçük harfli adayda (en/fr/es/it/de)
      geçişlerin en az :data:`BELIRLEYICI_EN_AZ_ORAN` kadarının önünde
      belirleyici olmalı (ad öbeği sinyali); Almancada tek sözcüklü ad en
      az :data:`ALMANCA_TEK_AD_EN_AZ_HARF` harfli, öbeğin son sözcüğü
      büyük harfli; Rusçada tek başına sıfat aday olamaz. Küçük harfli tek
      sözcük en az :data:`TEK_SOZCUK_EN_AZ_HARF` harflidir ve (en/fr/es/
      it) geçişlerinin en az :data:`OBEK_SONU_EN_AZ_ORAN` kadarında ad
      öbeğini bitirir (ad önü sıfat elenir). Rusçada daha kısa sözcük,
      kitabın en sık adları arasındaysa adaydır (kısa anahtar terim:
      :data:`KISA_ANAHTAR_UST_SIRA`).
    * Ardından çoğunlukla sayı gelen tek sözcük atıf etiketidir ("Figure
      3"), aday olamaz.
    * Puan C-değeri benzeridir: ``log2(n+1) * (sıklık - kapsayan uzun
      öbeklerin ortalama sıklığı)``.
    * Sıralama ``(-puan, -sıklık, anahtar)``: aynı girdi her zaman aynı
      listeyi verir.
    """
    dil = (kaynak_dil or "en").lower()
    if dil not in KAYNAK_DILLER:
        # Durak kelime / dilbilgisi listesi yok: aday listesi çöp olurdu.
        logger.warning("Kitap sözlüğü: '%s' desteklenen kaynak dil değil; "
                       "aday çıkarılmadı.", dil)
        return []
    durak = _durak_kelimeler(dil) | _OBEK_DISI.get(dil, frozenset())
    belirleyici = _BELIRLEYICILER.get(dil, frozenset())
    baglayici = _IC_BAGLAYICILAR.get(dil, frozenset())
    temiz = govdeyi_temizle(_cumle_baslarini_ayir(
        _BASLIK_RE.sub(" ", latex_govde or "")))
    if not temiz.strip():
        return []

    # --- 1. geçiş: belirteçle, kitabın sözcük dağarcığını çıkar ---
    parca_re = re.compile(r"[^" + _OBEK_SINIRI_RE.pattern[1:-1] + r"]+")
    belge: List[Tuple[str, List[Tuple[int, List[Tuple[str, int]]]]]] = []
    dagarcik: Counter = Counter()                     # sözcük -> geçiş
    for cumle in _cumleler(temiz):
        parcalar = []
        for pm in parca_re.finditer(cumle):
            araliklar = _belirtec_araliklari(pm.group(0))
            if araliklar:
                parcalar.append((pm.start(), araliklar))
                for t, _son in araliklar:
                    dagarcik[t] += 1
        if parcalar:
            belge.append((cumle, parcalar))
    # Başlıklar (yalnız özel ad dillerinde): Rusça başlık cümle düzeninde
    # yazılır, başlığın İÇİNDEKİ büyük harf özel ad kanıtıdır.
    basliklar: List[List[str]] = []
    if dil in OZEL_AD_DILLERI:
        for bm in _BASLIK_RE.finditer(latex_govde or ""):
            icerik = bm.group(0)[bm.group(0).rindex("{") + 1:-1]
            toks = [t for pm in parca_re.finditer(govdeyi_temizle(icerik))
                    for t, _son in _belirtec_araliklari(pm.group(0))]
            if toks:
                basliklar.append(toks)
                for t in toks:
                    dagarcik[t] += 0       # dağarcığa girer, sayılmaz

    def _bicim(tok: str) -> str:
        """Sayım biçimi: öteki dillerde küçük harf. Almancada büyük harf adı
        gösterir: sözcüğün iki yazımından (büyük / küçük harfle başlayan)
        kitapta SIK olanı geçerlidir — cümle başındaki sıfat küçük harfli
        biçimine, bir kez küçük yazılmış ad (satır sonu bölünmesi, OCR)
        büyük harfli biçimine iner."""
        if dil != "de":
            return tok.lower()
        oteki = (tok.lower() if tok[:1].isupper()
                 else tok[:1].upper() + tok[1:])
        return oteki if dagarcik.get(oteki, 0) > dagarcik.get(tok, 0) else tok

    kok_haritasi = _kitap_kokleri((_bicim(t) for t in dagarcik), dil)

    siklik: Counter = Counter()                       # anahtar -> geçiş
    yuzeyler: Dict[Tuple[str, ...], Counter] = defaultdict(Counter)
    ilk_cumle: Dict[Tuple[str, ...], str] = {}
    yuzey_cumlesi: Dict[Tuple[str, ...], Dict[str, str]] = defaultdict(dict)
    ici_buyuk: Counter = Counter()                    # cümle içi büyük harf
    ici_toplam: Counter = Counter()                   # cümle içi geçiş
    belirleyicili: Counter = Counter()                # önünde belirleyici
    rakam_onu: Counter = Counter()                    # ardından sayı
    obek_sonu: Counter = Counter()                    # ardından içerik yok
    soz_bicimleri: Dict[str, Counter] = defaultdict(Counter)   # kök -> biçimler
    soz_ici_buyuk: Counter = Counter()                # sözcük: cümle içi büyük
    soz_ici_toplam: Counter = Counter()
    cins_sayaci: Dict[str, Counter] = defaultdict(Counter)
    ozel_yuzeyler: Dict[str, Counter] = defaultdict(Counter)   # büyük harfli
    ozel_cumlesi: Dict[str, str] = {}

    # --- 2. geçiş: say ---
    for cumle, parcalar in belge:
        cumle_basi = True
        for bas, araliklar in parcalar:
            toks = [t for t, _son in araliklar]
            kokler = [kok_haritasi[_bicim(t)] for t in toks]
            alt = [t.lower() for t in toks]
            for i, (t, k) in enumerate(zip(toks, kokler)):
                soz_bicimleri[k][_bicim(t)] += 1
                if not (cumle_basi and i == 0):
                    soz_ici_toplam[k] += 1
                    if _buyuk_harf(t):
                        soz_ici_buyuk[k] += 1
                        ozel_yuzeyler[k][t] += 1
                        ozel_cumlesi.setdefault(k, cumle)
            # Sözcüğün hemen ardından sayı mı geliyor? ("Figure 3", "Abb. 2")
            rakam_sonra = [
                bool(cumle[bas + son:bas + son + 4]
                     .lstrip(" .~\u00a0")[:1].isdigit())
                for _t, son in araliklar
            ]
            for i in range(len(toks)):
                for n in range(1, OBEK_EN_COK_SOZCUK + 1):
                    j = i + n
                    if j > len(toks):
                        break
                    if not _obek_gecerli(toks, alt, i, j, durak, baglayici,
                                         dil):
                        continue
                    anahtar = tuple(kokler[i:j])
                    yuzey = " ".join(toks[i:j])
                    siklik[anahtar] += 1
                    yuzeyler[anahtar][yuzey] += 1
                    if anahtar not in ilk_cumle:
                        ilk_cumle[anahtar] = cumle
                    yuzey_cumlesi[anahtar].setdefault(yuzey.lower(), cumle)
                    if i > 0 and alt[i - 1] in belirleyici:
                        belirleyicili[anahtar] += 1
                    if (j == len(toks) or alt[j] in durak
                            or toks[j].endswith("'")):
                        obek_sonu[anahtar] += 1
                    if rakam_sonra[j - 1]:
                        rakam_onu[anahtar] += 1
                    if not (cumle_basi and i == 0):
                        ici_toplam[anahtar] += 1
                        if all(_buyuk_harf(t) for t in toks[i:j]
                               if t.lower() not in durak):
                            ici_buyuk[anahtar] += 1
            cumle_basi = False

    for toks in basliklar:
        for t in toks[1:]:                 # başlığın ilk sözcüğü cümle başıdır
            k = kok_haritasi[_bicim(t)]
            soz_ici_toplam[k] += 1
            if _buyuk_harf(t):
                soz_ici_buyuk[k] += 1
                ozel_yuzeyler[k][t] += 1
                ozel_cumlesi.setdefault(k, " ".join(toks))

    # Rusça: adın cinsiyetine kitaptaki sıfatlardan kanıt (hemen önündeki
    # sıfatın eki: "d", "e", "n" ya da "en"; en sık görülen kanıt geçerli).
    cins_kaniti: Dict[str, str] = {}
    if dil == "ru":
        for _cumle, parcalar in belge:
            for _bas, araliklar in parcalar:
                toks = [t for t, _son in araliklar]
                for onceki, sonraki in zip(toks, toks[1:]):
                    _kok, ek = _ru_sifat_koku(onceki)
                    cins = _RU_CINS_KANITI.get(ek, "")
                    if not cins:
                        continue
                    ok = kok_haritasi[_bicim(onceki)]
                    if _ru_sifat_mi(onceki, soz_bicimleri[ok]):
                        cins_sayaci[kok_haritasi[_bicim(sonraki)]][cins] += 1
        for k, sayac in cins_sayaci.items():
            cins_kaniti[k] = sorted(sayac.items(),
                                    key=lambda kv: (-kv[1], kv[0]))[0][0]

    def _ozel(kok: str) -> bool:
        """Sözcük cümle İÇİNDE çoğunlukla büyük harfle mi yazılıyor?
        (Almancada her ad büyük harflidir: kanıt değil.)"""
        return (dil != "de" and soz_ici_toplam[kok] > 0
                and soz_ici_buyuk[kok] * 2 >= soz_ici_toplam[kok])

    # Kısa anahtar terim eşiği: kitabın en sık tek sözcüklü adlarının
    # KISA_ANAHTAR_UST_SIRA'ncısının sıklığı.
    kisa_esik = None
    genel_kokler = {k for g in _GENEL_ADLAR.get(dil, ())
                    for k in _kok_adaylari(g, dil)}
    if dil in KISA_ANAHTAR_DILLER:
        tekler = sorted((f for a, f in siklik.items()
                         if len(a) == 1 and f >= TEK_SOZCUK_EN_AZ_SIKLIK),
                        reverse=True)
        sirali_esik = (tekler[KISA_ANAHTAR_UST_SIRA - 1]
                       if len(tekler) >= KISA_ANAHTAR_UST_SIRA else 0)
        kisa_esik = max(KISA_ANAHTAR_EN_AZ_SIKLIK, sirali_esik)

    # --- Aday süzgeci ---
    adaylar: Dict[Tuple[str, ...], TerimAdayi] = {}
    for anahtar, f in siklik.items():
        n = len(anahtar)
        yuzey = _en_sik_yuzey(yuzeyler[anahtar])
        buyuk = (ici_toplam[anahtar] > 0
                 and ici_buyuk[anahtar] * 2 >= ici_toplam[anahtar])
        if f < (TEK_SOZCUK_EN_AZ_SIKLIK if n == 1 else OBEK_EN_AZ_SIKLIK):
            continue
        if n == 1 and rakam_onu[anahtar] > RAKAM_ONU_EN_COK_ORAN * f:
            continue
        if n == 1 and dil == "en" and yuzey.lower().endswith(("'s", "’s")):
            continue  # iyelik tek başına terim değil ("Kepler's"); öbek kalır
        oran = belirleyicili[anahtar] / f
        terim = yalin = tekil = None
        if (dil in OZEL_AD_DILLERI and n == 1
                and soz_ici_toplam[anahtar[0]] > 0
                and soz_ici_buyuk[anahtar[0]] == soz_ici_toplam[anahtar[0]]):
            continue        # özel ad: aşağıda, Latin yazımı için ayrı aday
        if dil == "de":
            if n == 1:
                if not buyuk or len(yuzey) < ALMANCA_TEK_AD_EN_AZ_HARF:
                    continue
            elif not buyuk and oran < BELIRLEYICI_EN_AZ_ORAN:
                continue
        elif dil == "ru":
            if n == 1 and not buyuk:
                aile = soz_bicimleri[anahtar[0]]
                # Tek başına sıfat (ya da onun belirteci) terim değildir.
                # Sonu sıfat ekine benzeyen ad ("давление", "критерий") ad
                # çekimi gösteriyorsa kalır.
                if (_ru_sifat_mi(yuzey, aile) or _ru_sifat_ailesi_mi(aile)
                        or (yuzey.lower().endswith(_RU_SIFAT_EKLERI)
                            and not _ru_ad_kaniti(
                                aile, cins_kaniti.get(anahtar[0], "")))):
                    continue
                # Tek biçimde geçen çekimli eylem ("зависит") terim değildir.
                if len(aile) == 1 and _ru_duz(yuzey).endswith(_RU_EYLEM_SONLARI):
                    continue
                # Genel ya da çok anlamlı ad tek başına sözlüğe girmez.
                if any(_kok_adaylari(b, dil) & genel_kokler for b in aile):
                    continue
                if len(yuzey) < TEK_SOZCUK_EN_AZ_HARF:
                    # Kısa anahtar terim: sık, ad çekimi gösteren (yalını
                    # çözülen), genel ad olmayan sözcük.
                    if (kisa_esik is None or f < kisa_esik
                            or len(yuzey) < KISA_ANAHTAR_EN_AZ_HARF
                            or len(aile) < 2):
                        continue
                    terim, yalin, tekil = _aday_sozluk_bicimi(
                        anahtar, yuzeyler[anahtar], dil, soz_bicimleri,
                        cins_kaniti, buyuk)
                    if not yalin:
                        continue
        elif not buyuk:
            if n == 1 and len(yuzey) < TEK_SOZCUK_EN_AZ_HARF:
                continue
            if belirleyici and oran < BELIRLEYICI_EN_AZ_ORAN:
                continue
            if n == 1 and obek_sonu[anahtar] < OBEK_SONU_EN_AZ_ORAN * f:
                continue
        if terim is None:
            terim, yalin, tekil = _aday_sozluk_bicimi(
                anahtar, yuzeyler[anahtar], dil, soz_bicimleri, cins_kaniti,
                buyuk)
        sozcukler = terim.split(" ")
        ozel: Tuple[str, ...] = ()
        if dil != "de" and len(sozcukler) == n:
            # Sözlük anahtarının yazımı: cümle başı büyük harfi atılır, özel
            # ad sözcüğünün (ve kısaltmanın) büyük harfi kalır.
            ozel = tuple(w for w, k in zip(sozcukler, anahtar)
                         if _buyuk_harf(w) and _ozel(k))
            if not buyuk:
                sozcukler = [w if (not _buyuk_harf(w) or _ozel(k)
                                   or _tumu_buyuk(w))
                             else _kucuk_ilk_harf(w)
                             for w, k in zip(sozcukler, anahtar)]
                terim = " ".join(sozcukler)
        cumle = yuzey_cumlesi[anahtar].get(terim.lower(), ilk_cumle[anahtar])
        adaylar[anahtar] = TerimAdayi(
            terim=terim, siklik=f, sozcuk_sayisi=n,
            ilk_cumle=_baglam_penceresi(cumle, terim),
            buyuk_harfli=buyuk,
            yuzeyler=tuple(sorted(yuzeyler[anahtar].items(),
                                  key=lambda kv: (-kv[1], kv[0]))),
            yalin=bool(yalin), tekil=bool(tekil), ozel_sozcukler=ozel,
        )

    # --- C-değeri benzeri puan (iç içe öbek düzeltmesi) ---
    kapsayanlar: Dict[Tuple[str, ...], List[int]] = defaultdict(list)
    for uzun, aday in adaylar.items():
        if len(uzun) < 2:
            continue
        for n in range(1, len(uzun)):
            for i in range(len(uzun) - n + 1):
                kisa = uzun[i:i + n]
                if kisa in adaylar:
                    kapsayanlar[kisa].append(aday.siklik)
    for anahtar, aday in adaylar.items():
        agirlik = math.log2(len(anahtar) + 1)
        ic = kapsayanlar.get(anahtar)
        if ic and max(ic) >= KAPSANMA_EN_COK_ORAN * aday.siklik:
            # Geçişlerinin neredeyse hepsi TEK bir uzun terimin içinde:
            # kesik öbek ("давление окружающей" / "… среды"). Ortalama,
            # seyrek ikinci bir kapsayan yüzünden bunu gizleyebilir.
            aday.puan = 0.0
        elif ic:
            aday.puan = agirlik * (aday.siklik - sum(ic) / len(ic))
        else:
            aday.puan = agirlik * aday.siklik

    sirali = sorted(
        adaylar.items(),
        key=lambda kv: (-kv[1].puan, -kv[1].siklik, kv[0]),
    )
    out: List[TerimAdayi] = []
    gorulen: Set[str] = set()
    for _anahtar, aday in sirali:
        if aday.puan <= 0:
            continue
        if aday.terim.lower() in gorulen:
            continue   # iki kök aynı sözlük biçimine indi: yüksek puanlı kalır
        gorulen.add(aday.terim.lower())
        out.append(aday)
        if len(out) >= max(0, int(en_cok)):
            break

    # --- Özel ad adayları (Kiril -> Latin yazım; terimlerin ardından) ---
    if dil in OZEL_AD_DILLERI and int(en_cok) > 0:
        ozeller: List[TerimAdayi] = []
        for kok, yuz in ozel_yuzeyler.items():
            f = soz_ici_toplam[kok]
            if soz_ici_buyuk[kok] != f or f < OZEL_AD_EN_AZ_SIKLIK:
                continue                   # küçük harfle de geçiyor / seyrek
            en_sik = sorted(yuz, key=lambda y: (-yuz[y], y))[0]
            if (en_sik.lower() in durak or len(en_sik) < OZEL_AD_EN_AZ_HARF
                    or _tumu_buyuk(en_sik) or not _KIRIL_RE.search(en_sik)
                    or en_sik.lower() in _ARTIK_BELIRTECLER):
                continue
            terim, yalin = _ru_ozel_ad_yalini(yuz)
            if terim.lower() in gorulen:
                continue
            ozeller.append(TerimAdayi(
                terim=terim, siklik=f, sozcuk_sayisi=1,
                ilk_cumle=_baglam_penceresi(ozel_cumlesi[kok], en_sik),
                buyuk_harfli=True, puan=float(f),
                yuzeyler=tuple(sorted(yuz.items(),
                                      key=lambda kv: (-kv[1], kv[0]))),
                yalin=yalin, tekil=True, ozel_sozcukler=(terim,),
                ozel_ad=True))
        ozeller.sort(key=lambda a: (-a.siklik, a.terim))
        out.extend(ozeller[:OZEL_AD_EN_COK])
    return out


def _tumu_buyuk(yuzey: str) -> bool:
    harfler = [c for c in yuzey if c.isalpha()]
    return len(harfler) > 1 and all(c.isupper() for c in harfler)


def _en_sik_yuzey(sayac: Counter) -> str:
    """En sık yüzey biçimi (deterministik).

    Tamamı büyük harfli biçim (başlıktaki "PIANETA MARTE") yalnız başka
    biçim yoksa seçilir (kısaltmalar: "ГОСТ", "NASA"); eşitlikte sözlük
    sırasında ilk.
    """
    adaylar = [kv for kv in sayac.items() if not _tumu_buyuk(kv[0])] \
        or list(sayac.items())
    return sorted(adaylar, key=lambda kv: (-kv[1], kv[0]))[0][0]


# ---------------------------------------------------------------------------
# Sözlük girdileri ve dosya biçimi (TeX yoluyla ortak)
# ---------------------------------------------------------------------------

#: Girdinin kaynağı: yerel motorun bağlamlı çevirisi.
KAYNAK_MODEL = "model"
#: Girdinin kaynağı: ``glossary/curated.json`` (elle doğrulanmış; yalnız
#: İngilizce kitapta).
KAYNAK_CURATED = "curated"
#: Girdinin kaynağı: ``glossary_shared.tsv``'den okundu (kullanıcı, TeX
#: yolu çevirmeni ya da önceki koşu).
KAYNAK_DOSYA = "dosya"
#: Girdinin kaynağı: gezegen adı (:func:`gezegen_girisleri`; kitapta başka
#: gezegen adları da geçtiği için anlamı kesin).
KAYNAK_GEZEGEN = "gezegen"


@dataclass
class SozlukGirdisi:
    """Kitap sözlüğünün bir satırı (kaynak dilde terim -> Türkçe)."""

    kaynak: str
    hedef: str
    not_: str = ""
    kaynak_turu: str = KAYNAK_DOSYA


def _tsv_alani(metin: str) -> str:
    """TSV alanı: sekme / satır sonu boşluğa iner (biçim bütünlüğü)."""
    return re.sub(r"[\t\r\n]+", " ", metin or "").strip()


def tsv_oku(yol) -> List[SozlukGirdisi]:
    """``glossary_shared.tsv`` oku (TeX yolu biçimi; yoksa boş liste).

    Satır: ``kaynak<TAB>Türkçe[<TAB>not]``. Boş satır ve ``#`` ile başlayan
    satır atlanır; sekmesiz ya da alanı boş satır atlanır (uyarıyla). UTF-8
    BOM ve CRLF kabul edilir. Aynı kaynak terim ikinci kez gelirse ilki
    geçerlidir.
    """
    p = Path(yol)
    if not p.is_file():
        return []
    try:
        metin = p.read_text(encoding="utf-8-sig")
    except (OSError, UnicodeDecodeError) as exc:
        logger.warning("Kitap sözlüğü okunamadı (%s): %s", p, exc)
        return []
    out: List[SozlukGirdisi] = []
    gorulen: Set[str] = set()
    atlanan = 0
    for satir in metin.splitlines():
        if not satir.strip() or satir.lstrip().startswith("#"):
            continue
        parca = satir.split("\t")
        if len(parca) < 2:
            atlanan += 1
            continue
        kaynak, hedef = parca[0].strip(), parca[1].strip()
        if not kaynak or not hedef:
            atlanan += 1
            continue
        if kaynak.lower() in gorulen:
            continue
        gorulen.add(kaynak.lower())
        out.append(SozlukGirdisi(
            kaynak=kaynak, hedef=hedef,
            not_=parca[2].strip() if len(parca) > 2 else "",
            kaynak_turu=KAYNAK_DOSYA,
        ))
    if atlanan:
        logger.warning("Kitap sözlüğü %s: %d satır biçim dışı (sekme ya da "
                       "alan eksik), atlandı.", p.name, atlanan)
    return out


def tsv_yaz(yol, girdiler: Iterable[SozlukGirdisi], *,
            uzerine_yazma: bool = True) -> bool:
    """``glossary_shared.tsv`` yaz (TeX yolu biçimiyle birebir).

    UTF-8 (BOM'suz), LF, başlık satırı yok; satır ``kaynak<TAB>Türkçe``
    (not varsa üçüncü sütun). Yazım geçici dosya + ``replace`` ile atomiktir
    (yarıda kalan yazım eski dosyayı bozmaz).

    A5 (2026-10-17): ``uzerine_yazma=False`` iken dosya zaten varsa (ya da
    yazım sırasında oluştuysa) dokunulmaz ve False döner; dosya tam içerikle
    tek adımda belirir (geçici dosyanın bağlantısı; bağlantı desteklenmeyen
    dosya sisteminde özel oluşturma). Yazıldıysa True.
    """
    p = Path(yol)
    satirlar = []
    for g in girdiler:
        alanlar = [_tsv_alani(g.kaynak), _tsv_alani(g.hedef)]
        if not alanlar[0] or not alanlar[1]:
            continue
        if _tsv_alani(g.not_):
            alanlar.append(_tsv_alani(g.not_))
        satirlar.append("\t".join(alanlar))
    icerik = "".join(s + "\n" for s in satirlar)
    p.parent.mkdir(parents=True, exist_ok=True)
    if not uzerine_yazma and p.exists():
        return False
    gecici = p.with_name(p.name + ".yaziliyor")
    gecici.write_text(icerik, encoding="utf-8")
    if uzerine_yazma:
        gecici.replace(p)
        return True
    try:
        os.link(gecici, p)               # var olan dosyada FileExistsError
    except FileExistsError:
        return False
    except OSError:
        # Sabit bağlantı desteklenmiyor: özel oluşturma ("x" kipi).
        try:
            with open(p, "x", encoding="utf-8") as f:
                f.write(icerik)
        except FileExistsError:
            return False
    finally:
        try:
            gecici.unlink()
        except OSError:
            pass
    return True


# ---------------------------------------------------------------------------
# Türkçe harf büyüklüğü
# ---------------------------------------------------------------------------

def _tr_kucuk(metin: str) -> str:
    """Türkçe küçük harf: I -> ı, İ -> i (Python ``lower`` İ'yi bozar)."""
    return (metin or "").replace("I", "ı").replace("İ", "i").lower()


#: Kamu adı (arayüz araması vb.): Türkçe kurallı küçük harf.
turkce_kucuk = _tr_kucuk


def _tr_bas_buyuk(metin: str) -> str:
    """Türkçe ilk harf büyük: i -> İ, ı -> I."""
    if not metin:
        return metin
    ilk = {"i": "İ", "ı": "I"}.get(metin[0], metin[0].upper())
    return ilk + metin[1:]


def _tr_bas_kucuk(metin: str) -> str:
    """Türkçe ilk harf küçük: İ -> i, I -> ı (``"İ".lower()`` "i" + birleşen
    nokta, ``"I".lower()`` "i" verir)."""
    if not metin:
        return metin
    return _tr_kucuk(metin[0]) + metin[1:]


# ---------------------------------------------------------------------------
# İstem düzeyi uygulama (3a) — HY-MT "terminology intervention"
# ---------------------------------------------------------------------------
# Resmî biçim (doğrulandı 2026-10-05; Hugging Face tencent/HY-MT1.5-7B model
# kartı ve github.com/Tencent-Hunyuan/HY-MT README'si — ikisi aynı):
#
#     参考下面的翻译：
#     {source_term} 翻译成 {target_term}
#
#     将以下文本翻译为{target_language}，注意只需要输出翻译后的结果，不要额外解释：
#     {source_text}
#
# Resmî kaynak tek terim çifti gösterir; birden çok çiftin nasıl verileceği
# BELGELENMEMİŞTİR — burada her çift kendi satırında aynı kalıpla verilir
# (RAPOR'da risk olarak yazıldı). Blok mevcut talimatın ÖNÜNE eklenir
# (resmî sıra: terim bloğu, boş satır, çeviri talimatı).

#: HY-MT resmî terim bloğu başlığı.
HYMT_TERIM_BASLIGI = "参考下面的翻译："
#: HY-MT resmî terim satırı kalıbı.
HYMT_TERIM_KALIBI = "{kaynak} 翻译成 {hedef}"
#: Sohbet biçimli (HY-MT dışı) motorlar için aynı anlamda İngilizce başlık.
GENEL_TERIM_BASLIGI = "Use these term translations:"
#: Sohbet biçimli motorlar için terim satırı kalıbı.
GENEL_TERIM_KALIBI = "{kaynak} = {hedef}"

# A5 (2026-10-17): Hy-MT2 model kartının terim kalıbı (tencent/Hy-MT2-7B,
# revizyon 9b0eb4e8f001def3e5ff6469a0ac96fdb39ec223, README "Hy-MT2
# Translation Task Instruction Examples", Terminology satırı). Kart dilin
# talimatla uyumlu olmasını ister ("Chinese names should be used in Chinese
# prompts, and English names should be used in English prompts"): İngilizce
# talimatlı istemde İngilizce kalıp, terim satırlarından sonra BOŞ satır,
# sonra talimat; Çince talimatta Çince kalıp (HY-MT 1.5'inkiyle aynı aile),
# terim satırlarından hemen sonra talimat (boş satır yok):
#
#     Reference the following translations:
#     {source_term} translates to {target_term}
#
#     Translate the following text into {target_lang}. Note that you must
#     ONLY output the translated result without any additional explanation:
#
#     {source_text}

#: Hy-MT2 kartının İngilizce terim bloğu başlığı.
HYMT2_TERIM_BASLIGI = "Reference the following translations:"
#: Hy-MT2 kartının İngilizce terim satırı kalıbı.
HYMT2_TERIM_KALIBI = "{kaynak} translates to {hedef}"
# Kartın varsayılan istemi ("Default Translation") ile terim istemi aynı
# cümleyle biter, tek fark kip sözcüğü: "should only" / "must ONLY".
_HYMT2_KART_VARSAYILAN_KUYRUK = ("Note that you should only output the "
                                 "translated result without any additional "
                                 "explanation:")
_HYMT2_KART_TERIM_KUYRUK = ("Note that you must ONLY output the translated "
                            "result without any additional explanation:")


def hymt2_kart_terim_talimati(talimat: str) -> str:
    """Kartın varsayılan istem cümlesini (Hy-MT2 ``prompt_mode="card"``) kartın
    TERİM istemindeki biçimine çevir ("should only" -> "must ONLY"); başka
    talimat (boru hattının kendi talimatı dahil) AYNEN döner. Terim bloğu
    eklenen istemde çekirdek çağırır (A5 oneri.patch)."""
    if not talimat or _HYMT2_KART_VARSAYILAN_KUYRUK not in talimat:
        return talimat
    return talimat.replace(_HYMT2_KART_VARSAYILAN_KUYRUK,
                           _HYMT2_KART_TERIM_KUYRUK)


#: Terim bloğu biçimleri (:func:`terim_istem_bicimi`): HY-MT 1.5 resmî Çince
#: biçim (bugünkü, BİREBİR); Hy-MT2 kartı İngilizce; Hy-MT2 kartı Çince;
#: sohbet modelleri (bugünkü İngilizce blok).
TERIM_BICIMI_HYMT = "hymt"
TERIM_BICIMI_HYMT2 = "hymt2"
TERIM_BICIMI_HYMT2_ZH = "hymt2-zh"
TERIM_BICIMI_GENEL = "genel"

#: Hy-MT2 ailesinin motor / model kimliği ("hymt2-7b", "tencent/Hy-MT2-7B",
#: "ollama:hy-mt2:7b"); "hymt-7b" (HY-MT 1.5) EŞLEŞMEZ.
_HYMT2_KIMLIK_RE = re.compile(r"hy[-_ ]?mt[-_ ]?2(?![0-9])", re.IGNORECASE)
#: Talimatta Çince karakter (kartın Çince istemi).
_CINCE_RE = re.compile(r"[\u4e00-\u9fff]")


def terim_istem_bicimi(bicim: str = "hymt", *, profil: str = "",
                       motor: str = "", talimat: str = "") -> str:
    """Terim bloğunun biçimi (:data:`TERIM_BICIMI_HYMT` …).

    *bicim*: motorun istem biçimi (``EngineSpec.format``: "hymt", "chat");
    *profil*: HY-MT ailesi istem profili (``EngineSpec.prompt_profile``:
    "" / "hymt1.5" / "hymt2"); *motor*: motor ya da model kimliği (Hy-MT2
    profili verilmemişse kimlikten tanınır); *talimat*: bloğun önüne
    ekleneceği talimat (Çince ise kartın Çince kalıbı).

    Hy-MT2 (profil, biçim ya da kimlik) -> kartın kalıbı (sohbet ucundan
    çağrılsa da); "hymt" -> HY-MT 1.5 bugünkü biçim; öteki -> sohbet biçimi.
    """
    b = (bicim or "").strip().lower()
    p = (profil or "").strip().lower()
    if (p == TERIM_BICIMI_HYMT2 or b == TERIM_BICIMI_HYMT2
            or _HYMT2_KIMLIK_RE.search(motor or "")):
        if _CINCE_RE.search(talimat or ""):
            return TERIM_BICIMI_HYMT2_ZH
        return TERIM_BICIMI_HYMT2
    if b == TERIM_BICIMI_HYMT:
        return TERIM_BICIMI_HYMT
    return TERIM_BICIMI_GENEL


#: Biçim -> (başlık, satır kalıbı, bloğun sonu). HY-MT 1.5 ve Hy-MT2
#: İngilizce: blok, BOŞ satır, talimat (resmî sıra). Hy-MT2 Çince: blok,
#: tek satır sonu, talimat (kartın Çince istemi). Sohbet: talimat ile metin
#: tek user iletisinde "talimat\n\nmetin" diye birleşir — blok tek satır
#: sonuyla biter ki talimat + metin ayrımı (ilk boş satır) bozulmasın.
_TERIM_BLOK_BICIMLERI: Dict[str, Tuple[str, str, str]] = {
    TERIM_BICIMI_HYMT: (HYMT_TERIM_BASLIGI, HYMT_TERIM_KALIBI, "\n\n"),
    TERIM_BICIMI_HYMT2: (HYMT2_TERIM_BASLIGI, HYMT2_TERIM_KALIBI, "\n\n"),
    TERIM_BICIMI_HYMT2_ZH: (HYMT_TERIM_BASLIGI, HYMT_TERIM_KALIBI, "\n"),
    TERIM_BICIMI_GENEL: (GENEL_TERIM_BASLIGI, GENEL_TERIM_KALIBI, "\n"),
}

#: Bir segmentin talimatına eklenecek en çok terim çifti (uzun istem =
#: sızıntı riski; core/translator.py kısa istem ilkesi).
ISTEM_EN_COK_TERIM = 6

#: İstem düzeyi terim desteği (3a, "sözlük-önce") VARSAYILAN AÇIK (Berke
#: kararı, 26 Ekim 2026). Gerekçe: 19 Ekim gerçek model ölçümü (Hy-MT2-7B,
#: 105 terimlik sözlük): tutarsız terim 32 → 10, süre +%17. Kapatmak için
#: ortam değişkeni ``KITAPCEVIR_SOZLUK_ISTEMI=0``.
ISTEM_TERIMLERI_VARSAYILAN = True

#: İstem desteğini koşu başına açan/kapatan ortam değişkeni ("1" / "0").
ISTEM_ORTAM_DEGISKENI = "KITAPCEVIR_SOZLUK_ISTEMI"


def istem_terimleri_acik() -> bool:
    """İstem düzeyi terim desteği açık mı? (ortam değişkeni > sabit)"""
    deger = os.environ.get(ISTEM_ORTAM_DEGISKENI, "").strip().lower()
    if deger in ("1", "true", "evet", "açık", "acik", "on"):
        return True
    if deger in ("0", "false", "hayır", "hayir", "kapalı", "kapali", "off"):
        return False
    return ISTEM_TERIMLERI_VARSAYILAN


def istem_kipi_aciklamasi() -> str:
    """Koşunun sözlük kipi, günlük için (A5, 2026-10-17): istem AÇIK =
    sözlük-önce (sözlük çeviriden ÖNCE kurulur, segmentte geçen terimler
    isteme eklenir), KAPALI = varsayılan (sözlük çeviriden SONRA; yalnız QC
    tutarlılık denetimi ve Phase 5.75). Kararın kaynağı da yazılır."""
    deger = os.environ.get(ISTEM_ORTAM_DEGISKENI)
    kaynak = (f"ortam değişkeni {ISTEM_ORTAM_DEGISKENI}={deger.strip()}"
              if deger is not None and deger.strip()
              else f"varsayılan (ISTEM_TERIMLERI_VARSAYILAN="
                   f"{ISTEM_TERIMLERI_VARSAYILAN})")
    if istem_terimleri_acik():
        return ("istem AÇIK — sözlük-önce: sözlük çeviriden önce kurulur, "
                "segmentte geçen terimler isteme eklenir; " + kaynak)
    return ("istem KAPALI — sözlük çeviriden sonra kurulur, yalnız QC terim "
            "tutarlılığı ve Phase 5.75 için; " + kaynak)


# Modelin terim bloğunu çıktıya yansıtması (sızıntı) — yalnız TAM satır.
_SIZINTI_SATIR_RE = re.compile(
    r"^(?:" + re.escape(HYMT_TERIM_BASLIGI.rstrip("：")) + r"[:：]?"
    r"|" + re.escape(GENEL_TERIM_BASLIGI) +
    r"|" + re.escape(HYMT2_TERIM_BASLIGI) +
    r"|[^\n]{1,160}? 翻译成 [^\n]{1,160})$"
)


# Başlığın ARDINDA silinen terim satırları: sohbet biçimi ("X = Y") ve
# Hy-MT2 kartı ("X translates to Y"). Başlıksız "X translates to Y" bir kitap
# cümlesi olabilir (çevrilmemiş kaynak satırı) — silinmez (kayıpsızlık).
_GENEL_CIFT_RE = re.compile(r"^[^\n=]{1,160} = [^\n]{1,160}$")
_HYMT2_CIFT_RE = re.compile(r"^[^\n]{1,160}? translates to [^\n]{1,160}$")


def istem_sizintisini_temizle(cikti: str, kaynak: Optional[str] = None) -> str:
    """Model çıktısına yansımış terim bloğu satırlarını sil.

    Yalnız bloğun kendi satırları (başlık ya da ``X 翻译成 Y``; başlığın
    ardındaki ``X = Y`` / ``X translates to Y``) silinir; Türkçe çeviri
    satırlarına dokunulmaz. Blok izi yoksa metin AYNEN döner.

    A5 (2026-10-17): *kaynak* verilirse KAYNAKTA geçen satır meşru içeriktir,
    silinmez (FX3 ilkesi: kaynakta olmayan = sızıntı).
    """
    if not cikti or ("翻译成" not in cikti and "参考下面" not in cikti
                     and GENEL_TERIM_BASLIGI not in cikti
                     and HYMT2_TERIM_BASLIGI not in cikti):
        return cikti
    kaynak_satirlari = ({s.strip() for s in kaynak.split("\n") if s.strip()}
                        if kaynak else set())
    satirlar = cikti.split("\n")
    kalan: List[str] = []
    blokta = False
    for s in satirlar:
        t = s.strip()
        if t and t in kaynak_satirlari:
            blokta = False
            kalan.append(s)
            continue
        if _SIZINTI_SATIR_RE.match(t):
            blokta = True                    # başlık ya da "X 翻译成 Y"
            continue
        if blokta and (_GENEL_CIFT_RE.match(t) or _HYMT2_CIFT_RE.match(t)):
            continue                         # başlığın ardındaki terim satırı
        blokta = False
        kalan.append(s)
    if len(kalan) == len(satirlar):
        return cikti
    return "\n".join(kalan).strip("\n")


# ---------------------------------------------------------------------------
# Doğrulama geçişi (3b) sabitleri
# ---------------------------------------------------------------------------

#: verify_terms'in dokunacağı en kısa kaynak terim (harf). Çok kısa
#: dizeler Türkçe metindeki rastlantısal eşleşmeye açık.
VERIFY_EN_AZ_HARF = 4

#: Eşleşmenin cümlesini ararken iki yana bakılan en çok karakter.
VERIFY_CUMLE_PENCERESI = 300

# Eşleşmenin hemen ardından Türkçe ek (kesme + harf): "Wärmeleitung'u".
# Kökü değiştirmek ünlü uyumunu bozar -> dokunulmaz (QC raporlar).
_TURKCE_EK_RE = re.compile(r"['’][^\W\d_]")

# Yalnız Türkçede bulunan harfler (ş ğ ı İ; ö/ü/ç Almanca/Fransızcada da
# var) — dil kararı için güçlü işaret (core.lang_detect.TURKISH_ONLY_LETTERS).
_TURKCE_HARF_RE = re.compile(r"[şğıŞĞİ]")

#: Büyük harf onarımına ("Iyon" -> "İyon") giren en kısa karşılık sözcüğü
#: (harf). Daha kısa sözcükler başka dildeki kısa sözcüklerle ("Il", "In")
#: rastlantısal eşleşmeye açık.
BUYUK_I_EN_AZ_HARF = 3

# İçinde büyük "I" geçen sözcük (harf dizisi). Ters bölüden sonra gelen dizi
# LaTeX komut adıdır, sözcük değildir.
_BUYUK_I_SOZCUK_RE = re.compile(
    r"(?<![\w\\'’\-])[^\W\d_]*I[^\W\d_]*(?![\w\-])")

# Öbek parçası: öbek sınırı olmayan en uzun dizi (konumlu eşleme için;
# :data:`_OBEK_SINIRI_RE` ile bölmenin konum taşıyan eşdeğeri).
_OBEK_PARCASI_RE = re.compile(r"[^" + _OBEK_SINIRI_RE.pattern[1:-1] + r"]+")

# Terimin hemen ardından gelen simge (ek gösterge): yer tutucu, satır içi
# matematik ya da tek harf ("points $P$", "points <<LATEX_3>>", sade
# biçimde "points P"). Tek harfin simge olup olmadığına çağıran karar verir
# (kaynak dilin tek harfli işlev sözcükleri simge değildir).
_EK_SIMGE_RE = re.compile(
    r"\s{1,2}(?:<<[A-Z]+_\d+>>|\$[^$\n]{1,40}\$|\\\([^\n]{1,40}?\\\)"
    r"|([^\W\d_])(?![\w'’\-]))")

#: Kaynak dillerin tek harfli sözcükleri (tanımlık, edat, bağlaç, zamir,
#: ilgeç): terimin ardından gelen tek harf bunlardan biriyse simge değildir.
#: Dilbilgisi tablosudur (kapalı küme); durak kelime listeleri bunların
#: hepsini taşımaz. Küçük harfle yazılır: cümle ortasındaki BÜYÜK tek harf
#: simgedir ("points A and B"); tek istisna İngilizce "I" zamiridir.
_TEK_HARFLI_SOZCUKLER: Dict[str, frozenset] = {
    "en": frozenset("aioI"),
    "de": frozenset(),
    "fr": frozenset("aàyô"),
    "es": frozenset("aeouy"),
    "it": frozenset("aeèio"),
    "ru": frozenset("абвжикосуя"),
}

#: Günlüğe yazılan en çok yineleme / bozacak geçiş örneği.
GECIS_EN_COK_ORNEK = 5


# Çoğul tamlayan eki: "noktaların", "düğümlerin" (iyelikten sonra:
# "noktalarının").
_TR_COGUL_TAMLAYAN_RE = re.compile(r"l[ae]r[ıi](?:n[ıi])?n$")


def _tamlayanla_baslar(hedef: str, yalniz_cogul: bool = False) -> bool:
    """Karşılık, tamlayan ekli sözcükle başlayan bir tamlama mı? ("düğümlerin
    kümesi", "diskin yarıçapı": "Y'nin X'i"). Biçime bakılır: ilk sözcük
    tamlayan eki gibi, son sözcük iyelik eki gibi bitmeli.

    *yalniz_cogul*: ilk sözcük ÇOĞUL tamlayansa ("düğümlerin"). Kaynakta
    çoğul adın hemen ardından gelen simge o adın üyelerini adlandırır
    ("points $P$", "bodies $A$ and $B$") ve Türkçede tamlamanın içine girer
    ("$P$ noktalarının konumu"): kalıp karşılık o cümlede bölünmeden
    kullanılamaz. Tekil tamlayandan sonra gelen simge ise çoğunlukla
    tamlananın (büyüklüğün) simgesidir ("roketin kütlesi $m$"); karşılık
    aynen kullanılır.
    """
    sozcukler = [_tr_kucuk(w) for w in re.findall(r"[^\W\d_]+", hedef or "")]
    if len(sozcukler) < 2 or sozcukler[-1][-1:] not in "ıiuü":
        return False
    ilk = sozcukler[0]
    if yalniz_cogul:
        return bool(_TR_COGUL_TAMLAYAN_RE.search(ilk))
    return bool(_TR_TAMLAYAN_RE.search(ilk)
                or _tr_olasi_tamlayan_kokleri(ilk))


def _ek_simge_var(metin: str, son: int, kaynak_durak: frozenset) -> bool:
    """*son* konumunda biten terimin hemen ardından simge geliyor mu?"""
    m = _EK_SIMGE_RE.match(metin, son)
    if not m:
        return False
    harf = m.group(1)
    return harf is None or harf not in kaynak_durak


# Başlık / altyazı içinde büyük harf onarımının DIŞINDA kalan parçalar:
# satır içi matematik ve LaTeX komut adları (etiket, atıf gibi komutların
# argümanı ayrıca korunur; bkz. verify_terms).
_BASLIK_KORUNAN_RE = r"\$[^$]*\$|\\\(.*?\\\)|\\[a-zA-Z]+\*?"


# ---------------------------------------------------------------------------
# Tutarlılık denetimi (3c) sabitleri
# ---------------------------------------------------------------------------

#: QC'ye verilecek en çok tutarlılık bulgusu. Bulgu UYARIDIR (model terim
#: seçimi; otomatik düzeltme yok); her biri QC puanından 1 düşer, puan
#: etkisi bu sayıyla sınırlı kalır. Fazlası son bulgunun iletisinde sayılır.
TUTARLILIK_EN_COK_BULGU = 5

#: Benzer sözcük önerisi için en az benzerlik oranı (difflib).
BENZER_EN_AZ_ORAN = 0.6

#: Paragraf sayıları tutmadığında oranla eşlenen paragrafın iki yanından
#: bakılan komşu paragraf sayısı.
HIZALAMA_PENCERESI = 1


# ---------------------------------------------------------------------------
# KitapSozlugu
# ---------------------------------------------------------------------------

class KitapSozlugu:
    """Bir kitabın terim sözlüğü (kaynak dilde terim -> Türkçe).

    ``glossary_shared.tsv``'den yüklenir ya da :func:`kitap_sozlugu_hazirla`
    ile çıkarılır. Genel alan sözlüğü YÜKLEMEZ (KARAR 25).
    """

    def __init__(self, girdiler: Iterable[SozlukGirdisi] = (),
                 kaynak_dil: str = "en", istem_acik: Optional[bool] = None):
        self.kaynak_dil = (kaynak_dil or "en").lower()
        #: İstem düzeyi terim desteği (3a); None -> istem_terimleri_acik().
        self.istem_acik = (istem_terimleri_acik() if istem_acik is None
                           else bool(istem_acik))
        self._girdiler: List[SozlukGirdisi] = []
        gorulen: Set[str] = set()
        for g in girdiler:
            kaynak, hedef = _tsv_alani(g.kaynak), _tsv_alani(g.hedef)
            if not kaynak or not hedef or kaynak.lower() in gorulen:
                continue
            gorulen.add(kaynak.lower())
            self._girdiler.append(SozlukGirdisi(
                kaynak, hedef, _tsv_alani(g.not_), g.kaynak_turu))
        self._kok_dizini: Optional[Dict[str, List[Tuple[
            Tuple[FrozenSet[str], ...], SozlukGirdisi]]]] = None
        self._verify: Optional[Tuple[Optional["re.Pattern[str]"],
                                     Dict[str, SozlukGirdisi]]] = None
        self._buyuk_i: Optional[Tuple[Dict[str, FrozenSet[str]],
                                      FrozenSet[str], bool]] = None
        self._yineleme: Optional[Tuple[Optional["re.Pattern[str]"]]] = None
        #: Son verify_terms çağrısında değiştirilen / atlanan geçiş sayısı.
        self.son_verify_sayisi = 0
        self.son_verify_atlanan = 0
        #: Son verify_terms çağrısında Türkçe yazıma getirilen büyük harf
        #: sayısı ("Iyon" -> "İyon"; başlık, altyazı ve cümle başı).
        self.son_verify_buyuk_harf = 0
        #: Son verify_terms çağrısında cümleyi bozacağı için DEĞİŞTİRİLMEYEN
        #: geçiş sayısı (yanındaki sözcüğü yineleyecek ya da tamlamayı
        #: bölecek karşılık) ve metinde bulunan yinelenmiş karşılık sayısı.
        self.son_verify_bozardi = 0
        self.son_verify_yineleme = 0
        #: Çeviri boyunca isteme eklenmeyen (segment, terim) çifti sayısı ve
        #: terim başına dağılımı (karşılık o cümlede bölünmeden kullanılamaz).
        self.istem_atlanan = 0
        self.istem_atlanan_terimler: Counter = Counter()
        self._istem_atlanan_gorulen: Set[Tuple[int, str]] = set()
        #: istem_bloku kipi/biçimi günlüğe yazdı mı (A5: örnek başına bir kez).
        self._kip_yazildi = False

    # -- temel -------------------------------------------------------------
    def __len__(self) -> int:
        return len(self._girdiler)

    def __iter__(self):
        return iter(list(self._girdiler))

    @property
    def girdiler(self) -> List[SozlukGirdisi]:
        return list(self._girdiler)

    def sozluk(self) -> Dict[str, str]:
        """``{kaynak: hedef}`` (dosya sırasıyla)."""
        return {g.kaynak: g.hedef for g in self._girdiler}

    @classmethod
    def dosyadan_yukle(cls, yol, kaynak_dil: str = "en") -> "KitapSozlugu":
        """``glossary_shared.tsv``'den yükle; dosya yoksa boş sözlük."""
        return cls(tsv_oku(yol), kaynak_dil)

    def tsv_yaz(self, yol) -> None:
        """Sözlüğü ``glossary_shared.tsv`` biçiminde yaz."""
        tsv_yaz(yol, self._girdiler)

    def ara(self, sorgu: str) -> List[SozlukGirdisi]:
        """Kaynak ya da Türkçe tarafta *sorgu* geçen girdiler (arayüz araması)."""
        q = _tr_kucuk((sorgu or "").strip())
        if not q:
            return self.girdiler
        return [g for g in self._girdiler
                if q in _tr_kucuk(g.kaynak) or q in _tr_kucuk(g.hedef)]

    # -- segmentte geçen terimler (istem için; kök toleranslı) ---------------
    def _dizin(self) -> Dict[str, List[Tuple[Tuple[FrozenSet[str], ...],
                                             SozlukGirdisi]]]:
        """İlk sözcüğün her kök adayı -> (sözcüklerin kök adayları, girdi)."""
        if self._kok_dizini is None:
            dizin: Dict[str, List[Tuple[Tuple[FrozenSet[str], ...],
                                        SozlukGirdisi]]] = defaultdict(list)
            for g in self._girdiler:
                adaylar = tuple(_kok_adaylari(t, self.kaynak_dil)
                                for t in _belirtecler(g.kaynak))
                if adaylar:
                    for k in adaylar[0]:
                        dizin[k].append((adaylar, g))
            for liste in dizin.values():
                liste.sort(key=lambda kv: (-len(kv[0]), kv[1].kaynak))
            self._kok_dizini = dict(dizin)
        return self._kok_dizini

    def _metin_kok_adaylari(self, sozcuk: str) -> FrozenSet[str]:
        """Metindeki sözcüğün kök adayları. Almancada büyük harfli sözcük ad
        da olabilir, cümle başındaki sıfat da: iki okuma birlikte. İngilizce
        iyelik ekli biçim ("Mercury's") yalın girişi de bulur."""
        adaylar = _kok_adaylari(sozcuk, self.kaynak_dil)
        if self.kaynak_dil == "en" and sozcuk[-2:] in ("'s", "’s"):
            adaylar = adaylar | _kok_adaylari(sozcuk[:-2], self.kaynak_dil)
        if self.kaynak_dil == "de" and sozcuk[:1].isupper():
            adaylar = adaylar | _kok_adaylari(sozcuk.lower(), self.kaynak_dil)
        return adaylar

    def _tek_harfli_sozcukler(self) -> frozenset:
        """Kaynak dilde sözcük olan tek harfler (simge sayılmaz)."""
        return (_TEK_HARFLI_SOZCUKLER.get(self.kaynak_dil, frozenset())
                | frozenset(w for w in _durak_kelimeler(self.kaynak_dil)
                            if len(w) == 1))

    def _gecen_girdiler(self, metin: str,
                        bolunenler: Optional[Set[int]] = None
                        ) -> List[SozlukGirdisi]:
        """Metinde geçen girdiler (geçiş sırasıyla, tekrarsız; en uzun eşleşme).

        İki sözcük ortak kök adayı taşıyorsa eşleşir (:func:`_kok_adaylari`):
        sözlük biçimindeki anahtar ("тяга", "Kühlkanal") metindeki çekimli
        biçimi ("тяги", "Kühlkanäle") bulur.

        *bolunenler* verilirse, herhangi bir geçişinin hemen ardından simge
        gelen ve karşılığı çoğul tamlayanla başlayan girdilerin ``id``'si eklenir
        (kalıp karşılık o cümlede bölünmeden kullanılamaz; bkz.
        :meth:`segment_terimleri`).
        """
        if not metin or not self._girdiler:
            return []
        dizin = self._dizin()
        out: List[SozlukGirdisi] = []
        gorulen: Set[int] = set()
        kaynak_durak = (self._tek_harfli_sozcukler()
                        if bolunenler is not None else frozenset())
        for pm in _OBEK_PARCASI_RE.finditer(metin):
            araliklar = _belirtec_araliklari(pm.group(0))
            toks = [t for t, _son in araliklar]
            if not toks:
                continue
            adaylar = [self._metin_kok_adaylari(t) for t in toks]
            i = 0
            while i < len(toks):
                olasi: Dict[int, Tuple[Tuple[FrozenSet[str], ...],
                                       SozlukGirdisi]] = {}
                for k in adaylar[i]:
                    for anahtar, g in dizin.get(k, ()):
                        olasi.setdefault(id(g), (anahtar, g))
                eslesen = None
                for anahtar, g in sorted(
                        olasi.values(),
                        key=lambda kv: (-len(kv[0]), kv[1].kaynak)):
                    if (i + len(anahtar) <= len(toks)
                            and all(a & b for a, b in
                                    zip(anahtar, adaylar[i:i + len(anahtar)]))):
                        eslesen = (anahtar, g)
                        break
                if eslesen is None:
                    i += 1
                    continue
                anahtar, g = eslesen
                if id(g) not in gorulen:
                    gorulen.add(id(g))
                    out.append(g)
                if (bolunenler is not None and id(g) not in bolunenler
                        and _tamlayanla_baslar(g.hedef, yalniz_cogul=True)
                        and _ek_simge_var(
                            metin,
                            pm.start() + araliklar[i + len(anahtar) - 1][1],
                            kaynak_durak)):
                    bolunenler.add(id(g))
                i += len(anahtar)
        return out

    def segment_terimleri(self, metin: str,
                          en_cok: int = ISTEM_EN_COK_TERIM
                          ) -> List[Tuple[str, str]]:
        """Segmentte geçen terimlerin ``(kaynak, hedef)`` çiftleri (istem
        için).

        Eşleşme sayım köküyle yapılır (çekimli biçim de bulunur: Rusça
        "двигателя" -> "двигатель"); en uzun terim önce, örtüşme yok.

        Karşılığı cümleye bölünmeden sığmayacak terim bu segmentte VERİLMEZ:
        karşılık çoğul tamlayanla başlıyor ("düğümlerin kümesi") ve kaynakta
        terimin hemen ardından bir simge geliyor ("set of nodes $P$"). Simge
        Türkçede tamlamanın içine girer ("$P$ düğümlerinin kümesi"); kalıp
        karşılığı gören model onu aynen yapıştırıp tamlayanı yineler. Atlanan
        (segment, terim) çifti :attr:`istem_atlanan`'da sayılır.
        """
        bolunenler: Set[int] = set()
        gecen = self._gecen_girdiler(metin, bolunenler)
        if bolunenler:
            for g in gecen:
                if id(g) in bolunenler:
                    self._istem_atlamayi_say(metin, g)
            gecen = [g for g in gecen if id(g) not in bolunenler]
        sinir = max(0, int(en_cok))
        if len(gecen) > sinir:
            # Sınır aşılıyorsa çok sözcüklü (daha özgül) terim önce seçilir:
            # sık geçen tek sözcükler onu istemin dışına itmesin. Seçilenler
            # metindeki sırayla verilir.
            sirali = sorted(range(len(gecen)),
                            key=lambda i: " " not in gecen[i].kaynak)
            secilen = set(sirali[:sinir])
            gecen = [g for i, g in enumerate(gecen) if i in secilen]
        return [(g.kaynak, g.hedef) for g in gecen]

    def _istem_atlamayi_say(self, metin: str, g: SozlukGirdisi) -> None:
        """İsteme eklenmeyen (segment, terim) çiftini bir kez say; terimi
        günlüğe ilk atlandığında yaz (aynı segmentin istemi yeniden deneme
        ve kurtarmada yeniden kurulur)."""
        anahtar = (hash(metin), g.kaynak)
        if anahtar in self._istem_atlanan_gorulen:
            return
        self._istem_atlanan_gorulen.add(anahtar)
        self.istem_atlanan += 1
        self.istem_atlanan_terimler[g.kaynak] += 1
        if self.istem_atlanan_terimler[g.kaynak] == 1:
            logger.info("Kitap sözlüğü: '%s' -> '%s' bu segmentte isteme "
                        "eklenmedi (ardından simge geliyor; karşılık çoğul "
                        "tamlayanla başladığı için bölünmeden kullanılamaz). "
                        "Sonraki geçişler sayılır, yeniden yazılmaz.",
                        g.kaynak, g.hedef)

    def istem_bloku(self, metin: str, bicim: str = "hymt",
                    en_cok: int = ISTEM_EN_COK_TERIM, *, profil: str = "",
                    motor: str = "", talimat: str = "") -> str:
        """Segment için terim bloğu (talimatın ÖNÜNE eklenir); terim yoksa ya
        da istem desteği kapalıysa (:data:`ISTEM_TERIMLERI_VARSAYILAN`) "".

        ``bicim="hymt"``: HY-MT 1.5 resmî "terminology intervention" biçimi
        (bugünkü, BİREBİR). Hy-MT2 (*profil* "hymt2" ya da *motor* kimliği
        Hy-MT2): model kartının terim kalıbı — *talimat* İngilizceyse
        İngilizce, Çinceyse Çince (A5, 2026-10-17). Başka biçim (sohbet
        modelleri): aynı anlamda İngilizce blok. Seçim
        :func:`terim_istem_bicimi`; başlık/kalıp/son :data:`_TERIM_BLOK_BICIMLERI`.

        Bu örnekte ilk çağrıda kip ve seçilen biçim günlüğe BİR kez yazılır
        (pipeline.log: hangi kipte koşulduğu).
        """
        tur = (terim_istem_bicimi(bicim, profil=profil, motor=motor,
                                  talimat=talimat)
               if self.istem_acik else "")
        if not getattr(self, "_kip_yazildi", False):
            self._kip_yazildi = True
            if self.istem_acik:
                logger.info("Kitap sözlüğü istemi AÇIK: terim bloğu biçimi %s "
                            "(motor biçimi=%r, profil=%r).", tur, bicim or "",
                            profil or "")
            else:
                logger.info("Kitap sözlüğü istemi KAPALI: terimler isteme "
                            "eklenmiyor (açmak için %s=1).",
                            ISTEM_ORTAM_DEGISKENI)
        if not self.istem_acik:
            return ""
        ciftler = self.segment_terimleri(metin, en_cok=en_cok)
        if not ciftler:
            return ""
        baslik, kalip, son = _TERIM_BLOK_BICIMLERI[tur]
        satirlar = [kalip.format(kaynak=k, hedef=h) for k, h in ciftler]
        return baslik + "\n" + "\n".join(satirlar) + son

    # -- doğrulama geçişi (3b) --------------------------------------------
    def _verify_deseni(self) -> Tuple[Optional["re.Pattern[str]"],
                                      Dict[str, SozlukGirdisi]]:
        if self._verify is None:
            harita: Dict[str, SozlukGirdisi] = {}
            for g in self._girdiler:
                if g.kaynak.lower() == g.hedef.lower():
                    continue  # çevrilmeyen terim (özel ad): değişecek bir şey yok
                if sum(1 for c in g.kaynak if c.isalpha()) < VERIFY_EN_AZ_HARF:
                    continue
                harita.setdefault(g.kaynak, g)
                bas_buyuk = g.kaynak[:1].upper() + g.kaynak[1:]
                harita.setdefault(bas_buyuk, g)
            if not harita:
                self._verify = (None, {})
            else:
                alternatifler = sorted(harita, key=lambda f: (-len(f), f))
                desen = re.compile(
                    r"(?<![\w'’\-])(?:"
                    + "|".join(re.escape(f) for f in alternatifler)
                    + r")(?![\w\-])"
                )
                self._verify = (desen, harita)
        return self._verify

    def verify_terms(self, metin: str, term_map=None) -> str:
        """Çıktıda ÖZGÜN dilde kalmış terimi karşılığına çevir (3b).

        ``GlossaryEngine.verify_terms(metin, term_map)`` ile aynı imza (Phase
        5.75'te yerine geçer); ``term_map`` kullanılmaz. Kurallar:

        * Yalnız tam eşleşme: sözlükteki yazılış ya da (yalnız CÜMLE BAŞINDA)
          ilk harfi büyük biçimi; sözcük sınırlı (kök/ek eşleşmesi YOK).
          Cümle ortasındaki büyük harfli biçim başlık/özel addır, dokunulmaz.
        * Başlık/altyazı, matematik, kod, atıf ve LaTeX komutları korunur
          (``glossary._protect_math_zones`` — eski geçişle aynı koruma).
        * Terimin ardından Türkçe ek geliyorsa ("Wärmeleitung'u") dokunulmaz
          (kökü değiştirmek ünlü uyumunu bozar; QC raporlar).
        * Terim, karşılığından hemen sonra parantez içinde özgün dilde
          verilmişse ("ısı iletimi (Wärmeleitung)") dokunulmaz.
        * Cümlesi Türkçe olmayan (MT'nin çevirmediği ya da yarı çevirdiği)
          yerde dokunulmaz: Türkçe işaretleri kaynak dilin işlev
          sözcüklerinden KESİN fazla olmalı; tek terimi değiştirmek karışık
          dilli cümle üretir, o cümle QC'nin "çevrilmemiş" denetimine kalır.
        * Tablo/dizin satırında (kaçışsız ``&``) dokunulmaz.
        * Karşılık cümleyi bozacaksa dokunulmaz: yanındaki sözcüğü
          yineleyecekse ("düğümlerinin" + "düğümlerin kümesi") ya da çoğul
          tamlayanla başlayan karşılığın ardından simge geliyorsa (tamlama
          bölünür). Sayılır (:attr:`son_verify_bozardi`).
        * Genel alan sözlükleri YÜKLENMEZ; yalnız bu kitabın sözlüğü.

        Ayrıca (terim değiştirmeden): sözlük karşılığının büyük harf yazımı
        onarılır ("Iyon Akımı" -> "İyon Akımı"; başlık, altyazı, cümle başı;
        :attr:`son_verify_buyuk_harf`), metinde yinelenmiş karşılık sayılır
        (:attr:`son_verify_yineleme`; dokunulmaz) ve çeviri boyunca isteme
        eklenmeyen terimlerin toplamı günlüğe yazılır.
        """
        self.son_verify_sayisi = 0
        self.son_verify_atlanan = 0
        self.son_verify_buyuk_harf = 0
        self.son_verify_bozardi = 0
        self.son_verify_yineleme = 0
        if not metin or not self._girdiler:
            return metin
        self._istem_atlananlari_bildir()
        desen, harita = self._verify_deseni()
        buyuk_i_var = self._buyuk_i_dagarcigi()[2]
        yineleme_deseni = self._yineleme_deseni()
        if desen is None and not buyuk_i_var and yineleme_deseni is None:
            return metin
        from latex_pipeline.glossary import (
            _protect_math_zones, _restore_math_zones,
        )
        korunmus, stash = _protect_math_zones(metin)
        # İki dilde ortak işlev sözcüğü (en "an" ~ tr "an") karara katılmaz.
        tr_tum, kaynak_tum = _durak_kelimeler("tr"), _durak_kelimeler(self.kaynak_dil)
        tr_durak, kaynak_durak = tr_tum - kaynak_tum, kaynak_tum - tr_tum
        tek_harfliler = self._tek_harfli_sozcukler()
        bozacaklar: List[str] = []

        def _degistir(m: "re.Match[str]") -> str:
            bulunan = m.group(0)
            g = harita.get(bulunan)
            if g is None:
                return bulunan
            bas, son = m.start(), m.end()
            if bulunan != g.kaynak and not _cumle_basi_mi(korunmus, bas):
                # Küçük harfli terimin büyük harfli biçimi yalnız cümle başında
                # aranır; cümle ortasında büyük harf başlık/özel ad işaretidir
                # ("\textit{Experimental Combustion}", tablo başlığı).
                self.son_verify_atlanan += 1
                return bulunan
            if _TURKCE_EK_RE.match(korunmus, son):
                self.son_verify_atlanan += 1
                return bulunan
            if _parantez_icinde_ozgun(korunmus, bas, g.hedef):
                self.son_verify_atlanan += 1
                return bulunan
            if _ardindan_parantezde_hedef(korunmus, son, g.hedef):
                # "terim (karşılık)" kalıbı: model terimi bırakıp karşılığını
                # parantezde vermiş; değiştirmek "karşılık (karşılık)" yapar
                # (V2 bulgusu Y4).
                self.son_verify_atlanan += 1
                return bulunan
            if _tablo_satiri_mi(korunmus, bas):
                # Tablo/dizin satırı (çıplak '&'): hücre çevirisi kendi boru
                # hattında; dizinlerde iki dil yan yana durabilir.
                self.son_verify_atlanan += 1
                return bulunan
            cevre = _cumle_araligi(korunmus, bas, son)
            cevre = cevre.replace(bulunan, " ")
            if not _turkce_cevre(cevre, tr_durak, kaynak_durak):
                self.son_verify_atlanan += 1
                return bulunan
            if (_komsu_sozcugu_yineler(korunmus, bas, son, g.hedef)
                    or (_tamlayanla_baslar(g.hedef, yalniz_cogul=True)
                        and _gecis_ek_simgesi(korunmus, son, stash,
                                              tek_harfliler))):
                # Karşılık yanındaki sözcüğü yineler ("düğümlerinin
                # düğümlerin kümesi") ya da ardından gelen simge tamlamayı
                # böler: Türkçe cümle bozulur. Yanlış ama akıcı bir terim,
                # bozuk bir cümleden iyidir: dokunulmaz, sayılır.
                self.son_verify_atlanan += 1
                self.son_verify_bozardi += 1
                bozacaklar.append(f"'{g.kaynak}' -> '{g.hedef}'")
                return bulunan
            self.son_verify_sayisi += 1
            hedef = g.hedef
            if bulunan[:1].isupper() and (
                    not g.kaynak[:1].isupper()
                    or _kesin_cumle_basi_mi(korunmus, bas)):
                # Sözlük karşılığı sözlük yazımındadır (cins ad küçük harf):
                # cümle başında baş harfi büyütülür. Anahtarı büyük harfli
                # terim (Almanca ad) cümle ORTASINDA karşılığın yazımıyla
                # girer ("Druckverlust" -> "basınç kaybı").
                hedef = _tr_bas_buyuk(hedef)
            return hedef

        sonuc = desen.sub(_degistir, korunmus) if desen is not None else korunmus
        if self.son_verify_sayisi:
            logger.info("Kitap sözlüğü: özgün dilde kalmış %d terim geçişi "
                        "karşılığına çevrildi (%d geçişe dokunulmadı).",
                        self.son_verify_sayisi, self.son_verify_atlanan)
        if self.son_verify_bozardi:
            logger.info("Kitap sözlüğü: %d geçiş, karşılığı cümleyi bozacağı "
                        "için değiştirilmedi (özgün terim kaldı): %s",
                        self.son_verify_bozardi,
                        "; ".join(bozacaklar[:GECIS_EN_COK_ORNEK]))
        if buyuk_i_var:
            sonuc = self._buyuk_i_gecisi(sonuc, stash)
        if yineleme_deseni is not None:
            self._yinelemeleri_say(yineleme_deseni, sonuc, stash)
        if not (self.son_verify_sayisi or self.son_verify_buyuk_harf):
            return metin
        return _restore_math_zones(sonuc, stash)

    def _istem_atlananlari_bildir(self) -> None:
        """Çeviri boyunca isteme eklenmeyen terimlerin toplamını günlüğe yaz
        (çeviri sonrası geçişin başında: çeviri bitmiştir)."""
        if not self.istem_atlanan:
            return
        dagilim = sorted(self.istem_atlanan_terimler.items(),
                         key=lambda kv: (-kv[1], kv[0]))
        logger.info("Kitap sözlüğü: çeviri boyunca %d segmentte terim isteme "
                    "eklenmedi (karşılık bölünmeden kullanılamazdı): %s",
                    self.istem_atlanan,
                    ", ".join(f"{t} ×{n}" for t, n in
                              dagilim[:GUNLUK_EN_COK_TERIM]))

    # -- yinelenmiş karşılık: sayılır, dokunulmaz (3b) ------------------------
    def _yineleme_deseni(self) -> Optional["re.Pattern[str]"]:
        """Tamlayanla başlayan karşılıkların, önlerindeki sözcükle birlikte
        arandığı desen (Türkçe küçük harfli metinde); böyle karşılık yoksa
        None. Grup 1: önceki sözcük, grup 2: karşılığın ilk sözcüğü."""
        if self._yineleme is None:
            govdeler: List[str] = []
            for g in self._girdiler:
                if not _tamlayanla_baslar(g.hedef):
                    continue
                sozcukler = [re.escape(_tr_kucuk(w))
                             for w in re.findall(r"[^\W\d_]+", g.hedef)]
                govdeler.append("(" + sozcukler[0] + r")\s+"
                                + r"\s+".join(sozcukler[1:]))
            self._yineleme = (re.compile(
                r"(?<![\w'’\-])([^\W\d_]+)\s+(?:"
                + "|".join(sorted(set(govdeler), key=lambda d: (-len(d), d)))
                + r")") if govdeler else None,)
        return self._yineleme[0]

    def _yinelemeleri_say(self, desen: "re.Pattern[str]", govde: str,
                          stash: List[str]) -> None:
        """Metinde, tamlayanla başlayan sözlük karşılığının önündeki sözcükle
        aynı tamlayanı yinelediği yerleri say ("$P$ düğümlerinin düğümlerin
        kümesidir"). İstemdeki kalıp karşılığı cümleye sığdıramayan modelin
        izidir; cümleyi düzeltmek sözlük geçişinin işi değildir (sözcük
        silinmez): yalnız sayılır ve günlüğe yazılır."""
        from latex_pipeline.glossary import _GLOSS_HEADING_CMD_RE

        ornekler: List[str] = []
        for metin in [govde] + [o for o in stash
                                if _GLOSS_HEADING_CMD_RE.match(o)]:
            kucuk = _tr_kucuk(metin)
            for m in desen.finditer(kucuk):
                onceki = m.group(1)
                ilk = next(x for x in m.groups()[1:] if x)
                if not (_tr_yineleme_mi(onceki, ilk)
                        and (_TR_TAMLAYAN_RE.search(onceki)
                             or _tr_olasi_tamlayan_kokleri(onceki))):
                    continue
                self.son_verify_yineleme += 1
                ornekler.append(metin[m.start():m.end()])
        if self.son_verify_yineleme:
            logger.info("Kitap sözlüğü: %d yerde sözlük karşılığı önündeki "
                        "sözcüğü yineliyor (dokunulmadı; modelin yazdığı "
                        "cümle): %s", self.son_verify_yineleme,
                        "; ".join(f"«{o}»" for o in
                                  ornekler[:GECIS_EN_COK_ORNEK]))

    # -- büyük harf yazımı: "Iyon" -> "İyon" (3b) ---------------------------
    def _buyuk_i_dagarcigi(self) -> Tuple[Dict[str, FrozenSet[str]],
                                          FrozenSet[str], bool]:
        """``(katlanmış biçim -> karşılık sözcükleri, kaynak sözcükleri,
        onarılacak sözcük var mı)``.

        Karşılıklardaki "i" / "ı" içeren sözcükler sözlüğün Türkçe
        dağarcığıdır (Türkçe küçük harfle); katlanmış biçim iki harfi
        birleştirir (eşleşme anahtarı). Kaynak terimlerin sözcükleri onarımın
        DIŞINDA tutulur: karşılığıyla aynı yazılan kaynak sözcüğe (Almanca
        "Impuls") Türkçe kural uygulanmaz.
        """
        if self._buyuk_i is None:
            dagarcik: Dict[str, Set[str]] = defaultdict(set)
            kaynak: Set[str] = set()
            for g in self._girdiler:
                for w in re.findall(r"[^\W\d_]+", g.kaynak):
                    kaynak.add(w.lower())
                for w in re.findall(r"[^\W\d_]+", g.hedef):
                    k = _tr_kucuk(w)
                    if len(k) >= BUYUK_I_EN_AZ_HARF and ("i" in k or "ı" in k):
                        dagarcik[k.replace("ı", "i")].add(k)
            self._buyuk_i = (
                {k: frozenset(v) for k, v in dagarcik.items()},
                frozenset(kaynak),
                any("i" in w for v in dagarcik.values() for w in v))
        return self._buyuk_i

    def _buyuk_i_duzelt(self, sozcuk: str) -> Optional[str]:
        """*sozcuk*, sözlükteki bir karşılık sözcüğünün "İ" yerine "I" ile
        büyütülmüş hâliyse Türkçe yazımı; değilse None.

        Sözlükte "ı" ile yazılan sözcük ("ısı" -> "Isı") doğru yazımdır,
        dokunulmaz; iki okuma da sözlükte varsa karar verilmez.
        """
        dagarcik, kaynak, _var = self._buyuk_i_dagarcigi()
        if "I" not in sozcuk or sozcuk.lower() in kaynak:
            return None
        adaylar = dagarcik.get(_tr_kucuk(sozcuk).replace("ı", "i"))
        if not adaylar:
            return None
        duzeltilmis: Set[str] = set()
        for karsilik in adaylar:
            if len(karsilik) != len(sozcuk):
                continue
            harfler: Optional[List[str]] = []
            for x, c in zip(sozcuk, karsilik):
                if _tr_kucuk(x) == c:
                    harfler.append(x)
                elif x == "I" and c == "i":
                    harfler.append("İ")
                else:
                    harfler = None
                    break
            if harfler is None:
                continue
            yeni = "".join(harfler)
            if yeni == sozcuk:
                return None
            duzeltilmis.add(yeni)
        return duzeltilmis.pop() if len(duzeltilmis) == 1 else None

    def _buyuk_i_gecisi(self, korunmus: str, stash: List[str]) -> str:
        """Sözlük karşılığının büyük harfini Türkçe yazıma getir.

        Model, sözlükte "i" ile başlayan karşılığı ("iyon akımı") başlıkta ya
        da cümle başında büyütürken "I" yazabilir ("Iyon Akımı"). Kanıt
        sözlüğün kendi dağarcığıdır; yalnız büyük harfin beklendiği yerde
        onarılır: başlık / altyazı içinde (her sözcük) ve gövdede cümle
        başında. Cümle ortasındaki büyük harfli sözcük özel ad ya da yabancı
        sözcük olabilir, dokunulmaz. *stash* içindeki başlık öğeleri yerinde
        güncellenir; gövde (*korunmus*) döndürülür.
        """
        from latex_pipeline.glossary import (
            _GLOSS_HEADING_CMD_RE, _GLOSS_PROTECTED_CMD_RE,
        )

        def _degistir(m: "re.Match[str]") -> str:
            yeni = self._buyuk_i_duzelt(m.group(0))
            if yeni is None:
                return m.group(0)
            self.son_verify_buyuk_harf += 1
            return yeni

        korunan = re.compile("(" + _GLOSS_PROTECTED_CMD_RE.pattern + "|"
                             + _BASLIK_KORUNAN_RE + ")", re.DOTALL)
        for i, oge in enumerate(stash):
            if "I" not in oge or not _GLOSS_HEADING_CMD_RE.match(oge):
                continue
            parcalar = korunan.split(oge)
            # Yakalama gruplu bölme: çift sıralar metin, tek sıralar korunan.
            parcalar[::2] = [_BUYUK_I_SOZCUK_RE.sub(_degistir, p)
                             for p in parcalar[::2]]
            stash[i] = "".join(parcalar)

        def _govdede(m: "re.Match[str]") -> str:
            if (not _cumle_basi_mi(korunmus, m.start())
                    or _tablo_satiri_mi(korunmus, m.start())):
                return m.group(0)
            return _degistir(m)

        sonuc = _BUYUK_I_SOZCUK_RE.sub(_govdede, korunmus)
        if self.son_verify_buyuk_harf:
            logger.info("Kitap sözlüğü: %d yerde sözlük karşılığının büyük "
                        "harfi Türkçe yazıma getirildi (I -> İ; başlık, "
                        "altyazı, cümle başı).", self.son_verify_buyuk_harf)
        return sonuc

    # Geriye uyum / okunurluk: GlossaryEngine ile ortak ad.
    @property
    def term_count(self) -> int:
        return len(self._girdiler)


# Cümle sonu işaretleri (ardından gelen sözcük cümle başıdır).
_CUMLE_SONU_ISARETLERI = ".!?:…"


def _cumle_basi_mi(metin: str, bas: int) -> bool:
    """*bas* konumu cümle başı mı? (metin/paragraf başı ya da öncesinde,
    boşluk ve açılış tırnağı/parantezi atlanınca, cümle sonu işareti)."""
    i = bas - 1
    while i >= 0 and metin[i] in " \t\"“«‘'(":
        i -= 1
    if i < 0:
        return True
    if metin[i] == "\n":
        j = i - 1
        while j >= 0 and metin[j] in " \t":
            j -= 1
        return j < 0 or metin[j] == "\n"  # boş satır: paragraf başı
    return metin[i] in _CUMLE_SONU_ISARETLERI


def _kesin_cumle_basi_mi(metin: str, bas: int) -> bool:
    """Kesin cümle başı: metin / paragraf başı ya da nokta, ünlem, soru
    işaretinden sonra (iki nokta sayılmaz: ardından küçük harf gelir)."""
    if not _cumle_basi_mi(metin, bas):
        return False
    i = bas - 1
    while i >= 0 and metin[i] in " \t\"“«‘'(":
        i -= 1
    return i < 0 or metin[i] != ":"


_CIPLAK_VE_RE = re.compile(r"(?<!\\)&")


def _tablo_satiri_mi(metin: str, bas: int) -> bool:
    """Eşleşmenin satırı tablo satırı mı? (kaçışsız '&' içerir)"""
    sol = metin.rfind("\n", 0, bas) + 1
    sag = metin.find("\n", bas)
    return bool(_CIPLAK_VE_RE.search(metin, sol, sag if sag >= 0 else len(metin)))


def _parantez_icinde_ozgun(metin: str, bas: int, hedef: str) -> bool:
    """Terim "karşılık (terim)" kalıbında mı? (çevirmenin bilinçli notu)."""
    onu = metin[max(0, bas - 3):bas]
    if "(" not in onu:
        return False
    pencere = metin[max(0, bas - len(hedef) - 40):bas]
    return _tr_kucuk(hedef) in _tr_kucuk(pencere)


def _ardindan_parantezde_hedef(metin: str, son: int, hedef: str) -> bool:
    """Terim "terim (karşılık)" kalıbında mı? (Ardından boşluk + "(" +
    karşılık; Türkçe küçük harf karşılaştırması, çekim eki serbest.)"""
    m = re.match(r"\s*\(\s*", metin[son:son + 4])
    if not m:
        return False
    bas = son + m.end()
    parca = metin[bas:bas + len(hedef) + 8]
    return _tr_kucuk(parca).startswith(_tr_kucuk(hedef))


# Cümle sınırı: cümle sonu işareti + boşluk ya da satır sonu.
_CUMLE_SINIRI_RE = re.compile(r"[.!?…](?=\s)|\n")


def _cumle_araligi(metin: str, bas: int, son: int) -> str:
    """Eşleşmenin cümlesi (cümle sonu işareti ya da satır sonu sınırlı;
    iki yana en çok :data:`VERIFY_CUMLE_PENCERESI` karakter)."""
    sol = max(0, bas - VERIFY_CUMLE_PENCERESI)
    sag = min(len(metin), son + VERIFY_CUMLE_PENCERESI)
    onceki = [m.end() for m in _CUMLE_SINIRI_RE.finditer(metin, sol, bas)]
    sonraki = _CUMLE_SINIRI_RE.search(metin, son, sag)
    return metin[(onceki[-1] if onceki else sol):(sonraki.start() if sonraki else sag)]


def _turkce_cevre(cevre: str, tr_durak: frozenset,
                  kaynak_durak: frozenset) -> bool:
    """Cümle Türkçe mi? Türkçe işaretleri (işlev sözcüğü + Türkçeye özgü
    harf) kaynak dilin işlev sözcüklerinden KESİN fazla olmalı: yarı
    çevrilmiş karışık cümlede ("Hot gas flows through the lüle boğazı
    before the exit.") terime dokunulmaz — o cümle QC'nin işidir."""
    sozcukler = [_tr_kucuk(w) for w in re.findall(r"[^\W\d_]+", cevre)]
    tr = sum(1 for w in sozcukler if w in tr_durak)
    if _TURKCE_HARF_RE.search(cevre):
        tr += 1
    kaynak = sum(1 for w in sozcukler if w in kaynak_durak)
    return tr >= 1 and tr > kaynak


_ONCEKI_SOZCUK_RE = re.compile(r"([^\W\d_]+)(?:['’][^\W\d_]+)?\s+$")
_SONRAKI_SOZCUK_RE = re.compile(r"\s+([^\W\d_]+)")

#: Komşu sözcük aranırken eşleşmenin iki yanından bakılan en çok karakter.
KOMSU_SOZCUK_PENCERESI = 60

_KORUMA_YER_TUTUCU_RE = re.compile(r"\s{1,2}__GLOSSSTASH_(\d+)__")


#: Yineleme sayılması için ek almış biçimde ortak kökün en az harfi. Kısa
#: sözcükte önek eşleşmesi başka sözcüğü de tutar ("bir" / "birim").
YINELEME_KOK_EN_AZ_HARF = 5


def _tr_yineleme_mi(a: str, b: str) -> bool:
    """İki bitişik Türkçe sözcük aynı sözcüğün yinelemesi mi? Aynı yazım ya
    da biri ötekinin ek almış biçimi ("düğümlerin" / "düğümlerinin"); ek
    almış biçimde ortak kök en az :data:`YINELEME_KOK_EN_AZ_HARF` harfli."""
    if a == b:
        return bool(a)
    kisa, uzun = sorted((a, b), key=len)
    return len(kisa) >= YINELEME_KOK_EN_AZ_HARF and uzun.startswith(kisa)


def _komsu_sozcugu_yineler(metin: str, bas: int, son: int, hedef: str) -> bool:
    """Karşılık yerine konursa yanındaki sözcüğü yineler mi? Hemen önceki
    sözcük karşılığın ilk sözcüğünün, hemen sonraki sözcük son sözcüğünün
    yinelemesiyse ("düğümlerinin" + "düğümlerin kümesi"; "akış hızı" +
    "hızı"; bkz. :func:`_tr_yineleme_mi`)."""
    sozcukler = [_tr_kucuk(w) for w in re.findall(r"[^\W\d_]+", hedef or "")]
    if not sozcukler:
        return False
    om = _ONCEKI_SOZCUK_RE.search(metin, max(0, bas - KOMSU_SOZCUK_PENCERESI),
                                  bas)
    if om and _tr_yineleme_mi(_tr_kucuk(om.group(1)), sozcukler[0]):
        return True
    sm = _SONRAKI_SOZCUK_RE.match(metin, son)
    return bool(sm and _tr_yineleme_mi(_tr_kucuk(sm.group(1)), sozcukler[-1]))


def _gecis_ek_simgesi(korunmus: str, son: int, stash: Sequence[str],
                      tek_harfliler: frozenset) -> bool:
    """Korunmuş metinde terimin hemen ardından simge geliyor mu? (satır içi
    matematiğin yer tutucusu ya da tek harf; bkz. :func:`_ek_simge_var`)"""
    m = _KORUMA_YER_TUTUCU_RE.match(korunmus, son)
    if m:
        i = int(m.group(1))
        return i < len(stash) and stash[i].lstrip().startswith(("$", "\\("))
    return _ek_simge_var(korunmus, son, tek_harfliler)


# ---------------------------------------------------------------------------
# Terim çevirisi (2)
# ---------------------------------------------------------------------------

#: ``translate_batch_raw`` çağrısı başına aday sayısı.
TERIM_TOPLU_BOYUT = 8

#: Karşılık bir terim olmalı, cümle değil: en çok
#: ``kaynak sözcük sayısı * katsayı + pay`` sözcük.
KARSILIK_SOZCUK_KATSAYISI = 3
KARSILIK_SOZCUK_PAYI = 2

# Çıktıda kalmamalı: kaynak alfabesi (Kiril), yer tutucu, istem kalıntısı.
# A5 (2026-10-17): ayrıca köşeli yer tutucu ("[[FORMÜLA_0]]"), model özel
# belirteci ("<|extra_0|>", "<think>"), özel kullanım alanı karakteri (iç
# stash belirteci), istem kalıpları (Hy-MT2 kartı ve sohbet bloğu) ve LaTeX
# komutu — terim karşılığında hiçbiri meşru değildir.
_KIRIL_RE = re.compile(r"[Ѐ-ӿ]")
_KALINTI_RE = re.compile(
    r"<<|>>|@@|\[\[|\]\]|\[MT_FAIL\]|翻译|参考|<\|[^|\n]{0,40}\|>|</?think>"
    r"|[\ue000-\uf8ff]|\\[A-Za-z]+"
    r"|\btranslates to\b|Reference the following|Use these term translations"
    r"|Translate the following|Translate from\b", re.IGNORECASE)

#: Türkçede de içerik sözcüğü olan kısa kaynak dil işlev sözcükleri (sayı
#: "on", "el", "un", "at", "al"): karşılıkta görülmeleri red sebebi DEĞİL
#: ("on yıl", "el kitabı"). Kaynak dilin öteki işlev sözcükleri (the, of,
#: der, die, la, il…) karşılıkta kalmışsa model terimi yarım çevirmiştir.
TURKCE_ORTAK_SOZCUKLER = frozenset({"on", "el", "un", "at", "al"})


def curated_yolu() -> Path:
    """``glossary/curated.json`` (proje kökü; CWD'den bağımsız)."""
    return Path(__file__).resolve().parent.parent / "glossary" / "curated.json"


def curated_terimleri(yol=None) -> Dict[str, str]:
    """Elle doğrulanmış İngilizce->Türkçe terimler: ``{terim: Türkçe}``.

    ``keep_original`` girdisi Türkçe tarafta özgün yazılışı taşır. Dosya
    yoksa / bozuksa boş sözlük (boru hattı durmaz).
    """
    p = Path(yol) if yol else curated_yolu()
    try:
        veri = json.loads(p.read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        logger.warning("curated.json okunamadı (%s): %s", p, exc)
        return {}
    out: Dict[str, str] = {}
    terimler = veri.get("terms", {}) if isinstance(veri, dict) else {}
    if isinstance(terimler, dict):
        for en, bilgi in terimler.items():
            if isinstance(bilgi, dict):
                tr = str(bilgi.get("tr", "") or "").strip()
                if bilgi.get("keep_original") and not tr:
                    tr = en
            elif isinstance(bilgi, str):
                tr = bilgi.strip()
            else:
                continue
            if en.strip() and tr:
                out[en.strip()] = tr
    return out


def kitaptaki_curated(latex_govde: str,
                      curated: Dict[str, str]) -> List[SozlukGirdisi]:
    """Kitapta (düzyazıda, sözcük sınırlı) geçen curated terimleri.

    İngilizce kitapta sözlüğün başlangıcıdır (elle doğrulanmış karşılık).
    Sıra: kitapta ilk geçiş sırası (deterministik).
    """
    if not curated or not latex_govde:
        return []
    temiz = govdeyi_temizle(latex_govde)
    anahtarlar = sorted(curated, key=lambda t: (-len(t), t))
    desen = re.compile(
        r"(?<![\w\-])(?:" + "|".join(re.escape(t) for t in anahtarlar)
        + r")(?![\w\-])", re.IGNORECASE)
    kucuk = {t.lower(): t for t in anahtarlar}
    out: List[SozlukGirdisi] = []
    gorulen: Set[str] = set()
    for m in desen.finditer(temiz):
        t = kucuk.get(m.group(0).lower())
        if t is None or t.lower() in gorulen:
            continue
        gorulen.add(t.lower())
        out.append(SozlukGirdisi(t, curated[t], kaynak_turu=KAYNAK_CURATED))
    return out


#: Gezegen adları: kaynak yazım -> Türkçesi. Yazımı ya da anlamı alanla
#: kesinleşen tek özel ad kümesi: tek başına sorulunca "Mercury" metal
#: ("cıva"), "Jupiter" özgün yazımıyla döner. Yazımı aynı kalan "Mars" yalnız
#: kanıttır, giriş olmaz.
_GEZEGEN_ADLARI: Dict[str, Dict[str, str]] = {
    dil: dict(zip(adlar, ("Merkür", "Venüs", "Mars", "Jüpiter", "Satürn",
                          "Uranüs", "Neptün", "Plüton")))
    for dil, adlar in {
        "en": ("Mercury", "Venus", "Mars", "Jupiter", "Saturn", "Uranus",
               "Neptune", "Pluto"),
        "de": ("Merkur", "Venus", "Mars", "Jupiter", "Saturn", "Uranus",
               "Neptun", "Pluto"),
        "fr": ("Mercure", "Vénus", "Mars", "Jupiter", "Saturne", "Uranus",
               "Neptune", "Pluton"),
        "es": ("Mercurio", "Venus", "Marte", "Júpiter", "Saturno", "Urano",
               "Neptuno", "Plutón"),
        "it": ("Mercurio", "Venere", "Marte", "Giove", "Saturno", "Urano",
               "Nettuno", "Plutone"),
        "ru": ("Меркурий", "Венера", "Марс", "Юпитер", "Сатурн", "Уран",
               "Нептун", "Плутон"),
    }.items()
}
# Ardından tireli sayı gelen ad araç adıdır ("Saturn-5", "Venera-9"):
# gezegen kanıtı değildir.
_ARAC_ADI_RE = re.compile(r"[^\W\d_]+[-‐–—]\d\w*")
#: Bir gezegen adının anlamı, kitapta en az bu kadar BAŞKA gezegen adı
#: geçiyorsa kesindir (kimya kitabındaki "Mercury" cıvadır).
GEZEGEN_KANITI_EN_AZ = 2


def gezegen_girisleri(latex_govde: str, kaynak_dil: str
                      ) -> List[SozlukGirdisi]:
    """Kitapta geçen gezegen adlarının kesin sözlük girişleri.

    Ad büyük harfle geçmeli ve kitapta en az :data:`GEZEGEN_KANITI_EN_AZ`
    başka gezegen adı bulunmalı. Aynı sözcük küçük harfle de geçiyorsa
    ("mercury", "уран": metal) o ad girmez: sözlük eşleşmesi harf
    büyüklüğüne bakmaz, metali de gezegen yapardı.
    """
    dil = (kaynak_dil or "en").lower()
    adlar = _GEZEGEN_ADLARI.get(dil)
    if not adlar or not latex_govde:
        return []
    kokler = {ad: _kok_adaylari(ad, dil) for ad in adlar}
    buyukler: Set[str] = set()
    kucukler: Set[str] = set()
    metin = _ARAC_ADI_RE.sub(" ", govdeyi_temizle(latex_govde))
    for tok in dict.fromkeys(_belirtecler(metin)):
        # Uzunluk sınırı: kök adayları kaba kesimdir, ek en çok üç harftir
        # ("Меркурия"); daha uzun sözcük başka addır.
        for ad, k in kokler.items():
            if (abs(len(tok) - len(ad)) <= 3
                    and _iyeliksiz_kokler(tok, dil) & k):
                (buyukler if _buyuk_harf(tok) else kucukler).add(ad)
    if len(buyukler) <= GEZEGEN_KANITI_EN_AZ:
        return []
    return [SozlukGirdisi(ad, hedef, kaynak_turu=KAYNAK_GEZEGEN)
            for ad, hedef in adlar.items()
            if ad in buyukler and ad not in kucukler and ad != hedef]


def _iyeliksiz_kokler(tok: str, dil: str) -> FrozenSet[str]:
    """Sözcüğün kök adayları; İngilizce ve Almanca iyelik eki ("Mercury's")
    atılmış biçimiyle."""
    return _kok_adaylari(re.sub(r"['’]s?$", "", tok), dil)


def _baglamli_metin(aday: TerimAdayi) -> str:
    """Bağlamlı istek: ilk geçtiği cümle + boş satır + terim.

    Model iki paragrafı birlikte çevirir; terimin karşılığı cümlenin
    çevirisiyle aynı anlamda seçilir ("true anomaly" cümlesindeki
    "anomaly" -> "anomali"). Son paragraf terimin karşılığıdır.
    """
    return f"{aday.ilk_cumle}\n\n{aday.terim}"


def _latin_mi(metin: str) -> bool:
    return not _KIRIL_RE.search(metin or "")


def _yanki_anahtari(metin: str) -> str:
    """Yankı karşılaştırması: küçük harf, aksansız, yalnız harfler
    ("Heat-Pump" = "heat pump", "Warmepumpe" = "Wärmepumpe")."""
    s = (metin or "").replace("ı", "i").replace("İ", "i").casefold()
    s = unicodedata.normalize("NFKD", s)
    return "".join(c for c in s
                   if c.isalpha() and not unicodedata.combining(c))


def _kaynak_islev_sozcukleri(kaynak_dil: Optional[str]) -> frozenset:
    """Karşılıkta görülmemesi gereken kaynak dil işlev sözcükleri: kaynak
    dilin sık sözcükleri, Türkçede de sık olanlar ve
    :data:`TURKCE_ORTAK_SOZCUKLER` çıkarılarak (dil verilmezse boş)."""
    if not kaynak_dil:
        return frozenset()
    dil = kaynak_dil.lower()
    return (_durak_kelimeler(dil) - _durak_kelimeler("tr")
            - TURKCE_ORTAK_SOZCUKLER)


#: Karşılığın (ya da terimin) elenme nedenleri (C2, 2026-11-11; B-11).
#: Elenen terim "sözlükte yok" sayılır; neden sözlük raporuna ve günlüğe
#: yazılır.
NEDEN_BOS = "bos"
NEDEN_UZUN = "uzun"
NEDEN_KALINTI = "kalinti"
NEDEN_KAYNAK_ALFABESI = "kaynak_alfabesi"
NEDEN_YANKI = "yanki"
NEDEN_KAYNAK_DILI = "kaynak_dili"
NEDEN_BASKA_DIL = "baska_dil"
NEDEN_CUMLE = "cumle"
NEDEN_TAMLAMA = "tamlama"
NEDEN_ES_TERIM = "es_terim"
NEDEN_CELISKI = "celiski"
NEDEN_BAGLAM = "baglam"
NEDEN_OZEL_AD = "ozel_ad"

#: Nedenlerin Türkçe açıklaması (rapor ve günlük).
NEDEN_ACIKLAMALARI: Dict[str, str] = {
    NEDEN_BOS: "karşılık boş ya da cevap ayıklanamadı",
    NEDEN_UZUN: "karşılık terim için aşırı uzun (cümle)",
    NEDEN_KALINTI: "karşılıkta yer tutucu ya da istem kalıntısı",
    NEDEN_KAYNAK_ALFABESI: "karşılıkta kaynak alfabesi kaldı",
    NEDEN_YANKI: "karşılık kaynakla aynı (çevrilmemiş) ve özel ad değil",
    NEDEN_KAYNAK_DILI: "karşılıkta kaynak dilin işlev sözcüğü kaldı",
    NEDEN_BASKA_DIL: "karşılıkta başka dilde sözcük",
    NEDEN_CUMLE: "karşılık terim değil (cümle, karşılaştırma ya da iki "
                 "karşılık)",
    NEDEN_TAMLAMA: "karşılık bozuk biçimde (tamlayan eki var, iyelik eki yok)",
    NEDEN_ES_TERIM: "aynı terimin iki yazımına iki farklı karşılık",
    NEDEN_CELISKI: "sözlükteki öteki girişlerle çelişen karşılık",
    NEDEN_BAGLAM: "karşılık modelin aynı cevaptaki cümle çevirisinde geçmiyor",
    NEDEN_OZEL_AD: "özel adın Latin harfli yazımı alınamadı",
}


def _karsilik_coz(cikti, aday: TerimAdayi, baglamli: bool,
                  kaynak_dil: Optional[str] = None
                  ) -> Tuple[Optional[str], str, str]:
    """Model çıktısını çöz: ``(karşılık, neden, ham)``.

    Geçerliyse ``(karşılık, "", ham)``; değilse ``(None, neden, ham)`` —
    *neden* :data:`NEDEN_ACIKLAMALARI` anahtarıdır, *ham* çıktının terim
    satırıdır (rapor için). Kurallar :func:`karsilik_ayikla` belgesinde.
    """
    if not isinstance(cikti, str):
        return None, NEDEN_BOS, ""
    c = cikti.strip()
    if not c or c.startswith("[MT_FAIL]"):
        return None, NEDEN_BOS, c
    if baglamli:
        paragraflar = [p.strip() for p in re.split(r"\n[ \t]*\n", c)
                       if p.strip()]
        if len(paragraflar) < 2:
            return None, NEDEN_BOS, c
        c = paragraflar[-1]
    ham = c
    if "\n" in c:
        return None, NEDEN_UZUN, ham
    # Tırnak ve cümle sonu noktalaması, sırası ne olursa olsun, atılır
    # (sohbet modeli: '"ısı akısı".' — C2, 2026-11-11).
    while True:
        yalin = c.strip(" \t\"'“”„«»‹›`").rstrip(".;:,!?").strip()
        if yalin == c:
            break
        c = yalin
    if not c:
        return None, NEDEN_BOS, ham
    ham = c
    sinir = aday.sozcuk_sayisi * KARSILIK_SOZCUK_KATSAYISI + KARSILIK_SOZCUK_PAYI
    if len(c.split()) > sinir:
        return None, NEDEN_UZUN, ham
    if _KALINTI_RE.search(c):
        return None, NEDEN_KALINTI, ham
    if _KIRIL_RE.search(c):
        return None, NEDEN_KAYNAK_ALFABESI, ham
    if _yanki_anahtari(c) == _yanki_anahtari(aday.terim):
        # Almancada her ad büyük harflidir: büyük harf özel ad kanıtı
        # değildir, yankı çevrilmemiş addır ("Kupfer" -> "Kupfer"). Özel adın
        # girişi zaten bilgi taşımaz (model adı değiştirmez).
        if (not (aday.buyuk_harfli and _latin_mi(aday.terim))
                or (kaynak_dil or "").lower() == "de"):
            return None, NEDEN_YANKI, ham
        return aday.terim, "", ham
    islev = _kaynak_islev_sozcukleri(kaynak_dil)
    if islev and any(t.lower() in islev for t in _belirtecler(c)):
        return None, NEDEN_KAYNAK_DILI, ham
    return c, "", ham


def karsilik_ayikla(cikti, aday: TerimAdayi, baglamli: bool, *,
                    kaynak_dil: Optional[str] = None) -> Optional[str]:
    """Model çıktısından terimin Türkçe karşılığını çıkar; geçersizse None.

    Geçersiz: boş / ``[MT_FAIL]`` / bağlamlı istekte ikinci paragraf yok /
    çok satırlı / terim değil cümle (sözcük sınırı,
    :data:`KARSILIK_SOZCUK_KATSAYISI`) / yer tutucu, model özel belirteci,
    istem kalıbı ya da LaTeX komutu (:data:`_KALINTI_RE`) / Kiril harfi
    kalmış / yankı (kaynakla aynı; harf büyüklüğü, tire ve aksan farkı yok
    sayılır; yalnız cümle içinde büyük harfle geçen Latin alfabeli özel adda
    kabul — özel adın karşılığı kendisidir; Almancada kabul edilmez) /
    *kaynak_dil* verildiyse kaynak dilin işlev sözcüğü kalmış ("the ısı
    pompası", "die Wärme…": model terimi yarım çevirmiş; A5, 2026-10-17).

    Nedeniyle birlikte: :func:`_karsilik_coz`. Sözlük yazımı ve öteki
    denetimler: :func:`karsiligi_duzelt`, :func:`karsiligi_denetle`.
    """
    return _karsilik_coz(cikti, aday, baglamli, kaynak_dil)[0]


# ---------------------------------------------------------------------------
# Karşılığın sözlük yazımı ve sözlük biçimi (C2, 2026-11-11; B-12, B-18)
# ---------------------------------------------------------------------------
# Model terimi satır başında görür: karşılığı büyük harfle başlatır
# ("Sıcaklık"), bağlamdaki hâl ekini taşır ("formülde") ya da çoğul yazar
# ("özgül impulslar"). Sözlük-önce bu biçimi her cümleye taşır. Sözlüğe
# yazılan karşılık Türkçenin SÖZLÜK YAZIMINDA ve SÖZLÜK BİÇİMİNDE olur:
# cins ad küçük harfle, özel ad büyük harfle; yalın, tekil.
# Kurallar yazım ve ses bilgisi kurallarıdır (model ya da motor bilgisi yok).

#: :func:`karsiligi_duzelt` düzeltme adları (sözlük raporuna yazılır).
DUZELTME_KUCUK_HARF = "küçük harf"
DUZELTME_BULUNMA_EKI = "bulunma eki"
DUZELTME_COGUL_EKI = "çoğul eki"
DUZELTME_OZEL_AD_EKI = "özel ad eki"

#: Özel ada kesme işaretiyle eklenen Türkçe ek ("Laval'in", "Mach’ın").
_OZEL_AD_EKI_RE = re.compile(r"['’][^\W\d_]+$")

_TR_UNLULER = "aeıioöuüâîû"
_TR_KALIN_UNLULER = "aıouâû"
#: Sert ünsüzler: ardından bulunma eki "-ta/-te" gelir (ünsüz benzeşmesi).
_TR_SERT_UNSUZLER = "fstkçşhp"

#: Yalın biçimi bulunma ekli gibi görünen sözcükler (iki heceli kök + ünlü
#: uyumuna ve ünsüz benzeşmesine uyan "-da/-de/-ta/-te"): ek ATILMAZ.
_TR_BULUNMA_GORUNUMLULER = frozenset({
    "ajanda", "veranda", "propaganda", "pagoda", "anakonda", "kaide",
    "kaside",
})

#: Yalın biçimi çoğul ekli gibi görünen sözcükler ("-lar/-ler" kökün
#: parçası): ek ATILMAZ.
_TR_COGUL_GORUNUMLULER = frozenset({
    "dolar", "polar", "bipolar", "unipolar", "molar", "solar", "kiler",
    "modüler", "moleküler", "seküler", "popüler", "regüler", "tübüler",
    "sirküler", "partiküler", "spektaküler", "kapiler", "binoküler",
    "vasküler", "anüler", "granüler", "selüler", "retiküler", "oküler",
    "nodüler", "globüler", "angüler", "glandüler", "müsküler", "valvüler",
})

#: Sonu "-ın/-in/-un/-ün" olan adlar: "türbinde" = "türbin" + "-de"dir,
#: iyelikli "türbi" + "-nde" değil. Bileşik karşılığın son sözcüğünde
#: "-Vnda/-Vnde" iyelik + bulunma sayılır ("hesaplama modunda" -> "hesaplama
#: modu"); kökü bu listedeyse yalnız "-da/-de" atılır.
_TR_N_SONLU_ADLAR = frozenset({
    "türbin", "bobin", "kabin", "benzin", "zemin", "protein", "vitamin",
    "platin", "disiplin", "ürün", "dizin", "sorun", "yayın", "basın",
    "yığın", "yangın", "salgın", "baskın", "taşkın", "oyun", "boyun",
    "burun", "kanun", "tütün", "düğün", "altın", "kadın", "karın", "gelin",
    "akın", "ekin",
})

#: Bulunma eki atılacak kökte en az ünlü (hece) sayısı: tek heceli kökte
#: yalın sözcükler ek sanılır ("nok-ta", "lis-te", "pos-ta").
_TR_BULUNMA_KOK_EN_AZ_UNLU = 2
#: Çoğul eki atılacak kökün en az harfi.
_TR_COGUL_KOK_EN_AZ_HARF = 2

#: Karşılıkta özel ad saymak için kaynak sözcükle en az ortak harf.
OZEL_AD_ORTAK_EN_AZ_HARF = 3

#: Almanca kişi adından türeyen sıfatın eki ("Newtonsche", "Fourier'sche"):
#: kaynak sözcük, karşılıktaki adın bu ekle uzamış biçimi olabilir.
_DE_KISI_SIFATI_EKI = "sch"


def _tr_son_unlu(metin: str) -> str:
    for c in reversed(metin):
        if c in _TR_UNLULER:
            return c
    return ""


def _tr_unlu_sayisi(metin: str) -> int:
    return sum(1 for c in metin if c in _TR_UNLULER)


def _tr_uyumlu(kok: str, ek_unlusu: str) -> bool:
    """Büyük ünlü uyumu: kalın kökten sonra "a", ince kökten sonra "e"."""
    son = _tr_son_unlu(kok)
    return bool(son) and ((son in _TR_KALIN_UNLULER) == (ek_unlusu == "a"))


def _tr_bulunma_ekini_at(sozcuk: str, bilesik: bool) -> Optional[str]:
    """Son sözcükteki bulunma ekini ("-da/-de/-ta/-te", "-daki/-deki") at;
    ek yoksa ya da güvenle atılamıyorsa None.

    Koşullar: ünlü uyumu ve ünsüz benzeşmesi tutmalı, kök en az iki ünlü
    taşımalı (tek heceli kökte "nokta", "liste", "posta" gibi yalın sözcükler
    ek sanılır), sözcük :data:`_TR_BULUNMA_GORUNUMLULER`'de olmamalı.
    *bilesik*: karşılık birden çok sözcüklü mü (iyelik + bulunma okuması).
    """
    w = _tr_kucuk(sozcuk)
    govde = sozcuk
    if w.endswith("ki") and w[-4:-2] in ("da", "de", "ta", "te"):
        govde, w = sozcuk[:-2], w[:-2]             # "çıkışındaki" -> "çıkışında"
    if w in _TR_BULUNMA_GORUNUMLULER or w[-2:] not in ("da", "de", "ta", "te"):
        return None
    kok, kok_k = govde[:-2], w[:-2]
    if not _tr_uyumlu(kok_k, w[-1]):
        return None
    if _tr_unlu_sayisi(kok_k) < _TR_BULUNMA_KOK_EN_AZ_UNLU:
        return None
    if (bilesik and w[-2] == "d" and kok_k[-1] == "n"
            and kok_k[-2] in "ıiuü" and kok_k not in _TR_N_SONLU_ADLAR):
        return kok[:-1]                # iyelik + "-nda": "modunda" -> "modu"
    if (w[-2] == "t") != (kok_k[-1:] in _TR_SERT_UNSUZLER):
        return None                    # ünsüz benzeşmesi tutmuyor: ek değil
    return kok


def _tr_cogul_ekini_at(sozcuk: str) -> Optional[str]:
    """Son sözcükteki çoğul ekini ("-lar/-ler") at; ek yoksa None."""
    w = _tr_kucuk(sozcuk)
    if w in _TR_COGUL_GORUNUMLULER or w[-3:] not in ("lar", "ler"):
        return None
    kok_k = w[:-3]
    if (len(kok_k) < _TR_COGUL_KOK_EN_AZ_HARF
            or not _tr_uyumlu(kok_k, w[-2])):
        return None
    return sozcuk[:-3]


def _yazim_katla(metin: str) -> str:
    """Özel ad karşılaştırması: küçük harf, aksansız ("Nußelt" ~ "Nusselt")."""
    s = (metin or "").replace("ı", "i").replace("İ", "i").replace("ß", "ss")
    s = unicodedata.normalize("NFKD", s.casefold())
    return "".join(c for c in s if c.isalpha() and not unicodedata.combining(c))


def _kaynak_parcalari(terim: str) -> List[str]:
    """Kaynak terimin sözcük parçaları (kısa çizgi ve kesme işareti ayırır:
    "Biot-Zahl" -> "Biot", "Zahl")."""
    return [p for p in re.split(r"[\s\-‐'’]+", terim or "") if p]


def _tasinan_sozcuk(cekirdek: str, parcalar: Sequence[str], dil: str) -> bool:
    """Karşılıktaki sözcük kaynaktan AYNEN taşınmış mı (çevrilmemiş ad)?

    Kaynak parçasıyla aynı ya da onun Türkçe ek almış biçimi; Almancada
    ayrıca kişi adından türeyen sıfat ("Newtonsche" ~ "Newton").
    """
    c = _yazim_katla(cekirdek)
    if len(c) < OZEL_AD_ORTAK_EN_AZ_HARF:
        return False
    for p in parcalar:
        k = _yazim_katla(p)
        if len(k) < OZEL_AD_ORTAK_EN_AZ_HARF:
            continue
        if c == k or c.startswith(k):
            return True
        if (dil == "de" and k.startswith(c)
                and k[len(c):].startswith(_DE_KISI_SIFATI_EKI)):
            return True
    return False


_KARSILIK_SOZCUGU_RE = re.compile(r"^([^\W\d_]+)(.*)$", re.S)


def _tr_sozcuk_bas_kucuk(sozcuk: str) -> str:
    """Sözcüğün baş harfini Türkçe kuralla küçült (I -> ı, İ -> i).

    "I" ile başlayan sözcükte baş harften sonraki ilk ünlü inceyse (e, i,
    ö, ü) baş harf "i" olur: Türkçede "ı" ile başlayan sözcüğün sonraki
    ünlüsü kalındır ("ısı", "ışık", "ırmak"). "Iletim", "Itki" modelin "İ"
    yerine "I" yazdığı biçimdir; "ıletim" diye sözlüğe girmemelidir.
    """
    if sozcuk[:1] == "I":
        for c in sozcuk[1:]:
            k = _tr_kucuk(c)
            if k in _TR_UNLULER:
                if k not in _TR_KALIN_UNLULER:
                    return "i" + sozcuk[1:]
                break
    return _tr_bas_kucuk(sozcuk)


def turkce_sozluk_yazimi(hedef: str, aday: "TerimAdayi", kaynak_dil: str) -> str:
    """Karşılığı Türkçenin sözlük yazımına getir (B-12).

    Cins adın baş harfi küçülür (satır başı büyük harfi, başlık yazımı);
    büyük harfi KALAN sözcükler: kısaltma ("GPS"), kaynaktan aynen taşınan
    özel ad ("Biot sayısı") ve — Almanca dışında — kaynak terimdeki özel ad
    sözcüğü sayısı kadar büyük harfli sözcük (çevrilmiş ya da başka
    alfabeden yazılmış özel ad: "Moon" -> "Ay", "сопло Лаваля" -> "Laval
    lülesi"). Almancada her ad büyük harfli olduğu için kaynağın büyük harfi
    kanıt sayılmaz; yalnız taşınan sözcük özel addır.
    """
    dil = (kaynak_dil or "").lower()
    parcalar = _kaynak_parcalari(aday.terim)
    if dil == "de":
        ozel_parcalar = [p for p in parcalar if p[:1].isupper()]
        kalan = 0
    else:
        ozel_parcalar = [p for o in aday.ozel_sozcukler
                         for p in _kaynak_parcalari(o)]
        if not ozel_parcalar and aday.buyuk_harfli:
            # Aday özel sözcük listesi taşımıyor ama cümle içinde büyük
            # harfle geçiyor (elle kurulmuş aday, eski kayıt).
            ozel_parcalar = [p for p in parcalar if p[:1].isupper()]
        kalan = len(ozel_parcalar) + (1 if aday.ozel_ad
                                      and not ozel_parcalar else 0)
    out: List[str] = []
    for w in hedef.split(" "):
        m = _KARSILIK_SOZCUGU_RE.match(w)
        if not m or not m.group(1)[0].isupper():
            out.append(w)
            continue
        cekirdek = m.group(1)
        if any(c.isupper() for c in cekirdek[1:]):
            out.append(w)                 # kısaltma ("GPS") ya da karma yazım
            continue
        if _tasinan_sozcuk(cekirdek, ozel_parcalar, dil):
            kalan -= 1
            out.append(w)
            continue
        if kalan > 0:
            kalan -= 1
            out.append(w)
            continue
        out.append(_tr_sozcuk_bas_kucuk(w))
    return " ".join(out)


def turkce_sozluk_bicimi(hedef: str, tekil_kaynak: bool
                         ) -> Tuple[str, List[str]]:
    """Karşılığın son sözcüğünü sözlük biçimine indir (B-18): bulunma eki
    ("formülde" -> "formül", "hesaplama modunda" -> "hesaplama modu") ve —
    kaynak terim tekilse — çoğul eki ("özgül impulslar" -> "özgül impuls").
    Dönüş: ``(karşılık, uygulanan düzeltmeler)``."""
    sozcukler = hedef.split(" ")
    son = sozcukler[-1]
    duzeltmeler: List[str] = []
    if not son or not son[-1].isalpha() or son[0].isupper():
        # Büyük harfli son sözcük özel ad ya da kısaltmadır ("Kepler"): ek
        # aranmaz.
        return hedef, duzeltmeler
    yeni = _tr_bulunma_ekini_at(son, bilesik=len(sozcukler) > 1)
    if yeni:
        son = yeni
        duzeltmeler.append(DUZELTME_BULUNMA_EKI)
    if tekil_kaynak:
        yeni = _tr_cogul_ekini_at(son)
        if yeni:
            son = yeni
            duzeltmeler.append(DUZELTME_COGUL_EKI)
    return " ".join(sozcukler[:-1] + [son]), duzeltmeler


def karsiligi_duzelt(hedef: str, aday: "TerimAdayi", kaynak_dil: str
                     ) -> Tuple[str, List[str]]:
    """Model karşılığını sözlük yazımına ve biçimine getir:
    :func:`turkce_sozluk_yazimi` + :func:`turkce_sozluk_bicimi`.
    Dönüş: ``(karşılık, uygulanan düzeltmeler)`` — sözlük raporuna yazılır."""
    duzeltmeler: List[str] = []
    if aday.ozel_ad:
        # Özel adın sözlük biçimi adın kendisidir: kesme işaretli Türkçe ek
        # atılır ("Laval'in" -> "Laval"); harf büyüklüğüne dokunulmaz
        # (denetim büyük harf arar).
        yalin = " ".join(_OZEL_AD_EKI_RE.sub("", w) for w in hedef.split(" "))
        return yalin, ([DUZELTME_OZEL_AD_EKI] if yalin != hedef else [])
    yazim = turkce_sozluk_yazimi(hedef, aday, kaynak_dil)
    if yazim != hedef:
        duzeltmeler.append(DUZELTME_KUCUK_HARF)
    bicim, ekler = turkce_sozluk_bicimi(yazim, aday.tekil)
    return bicim, duzeltmeler + ekler


# ---------------------------------------------------------------------------
# Karşılık denetimi, sözlük içi tutarlılık ve sözlük raporu (C2, 2026-11-11;
# bulgu B-11)
# ---------------------------------------------------------------------------
# Sözlük-önce, sözlükteki her karşılığı kitabın her cümlesine taşır: bozuk ya
# da olanaksız karşılık hiç girişten kötüdür. Burada yalnız MEKANİK olarak
# görülebilen bozukluk elenir (biçim, dil, sözlüğün kendi içindeki çelişki);
# karşılığın anlamca doğruluğu modelin işidir. Elenen terim "sözlükte yok"
# sayılır ve nedeniyle sözlük raporuna (:data:`SOZLUK_RAPOR_ADI`) ve günlüğe
# yazılır.

#: Türk alfabesinin küçük harfleri (düzeltme işaretliler dahil). Karşılıktaki
#: cins ad sözcüğünde bunların dışında harf (q, w, x, ä, é, ß …) varsa sözcük
#: çevrilmemiştir ya da başka dildedir.
_TR_HARFLER = frozenset("abcçdefgğhıijklmnoöprsştuüvyzâîû")

#: Türk alfabesi dışında harf taşıdığı hâlde Türkçe metinde aynen yazılan
#: uluslararası birim ve element adları.
_ULUSLARARASI_BIRIMLER = frozenset({
    "watt", "kilowatt", "megawatt", "gigawatt", "miliwatt", "newton",
    "kilonewton", "weber", "maxwell", "lux", "wolfram",
})

#: Başka bir kaynak dilin işlev sözcüğü olup Türkçede de sözcük olanlar
#: ("hat integrali", "ses hızı", "pas önleyici", "il sınırı"): başka dil
#: denetiminde red sebebi DEĞİL. (Kaynak dilin kendi işlev sözcükleri için
#: daha dar liste: :data:`TURKCE_ORTAK_SOZCUKLER`.)
_TR_ESSESLI_SOZCUKLER = frozenset({
    "as", "bis", "can", "dal", "dans", "dem", "der", "do", "er", "es", "et",
    "ha", "has", "hat", "hay", "he", "il", "im", "in", "is", "it", "la",
    "ma", "mit", "not", "nur", "pas", "ser", "ses", "si", "sin", "sur", "sus",
})

#: Karşılıkta denetlenen sözcüğün en az harfi: tek harf simgedir ("x
#: ekseni", "λ sayısı"), dil denetimine girmez.
DENETIM_SOZCUK_EN_AZ_HARF = 2

#: Karşılığı yüklem yapan son sözcükler (yardımcı eylemin geniş zamanı ve
#: ek eylem): karşılık terim değil cümledir ("uydu hareket eder").
_TR_YUKLEM_SONLARI = frozenset({
    "eder", "olur", "edilir", "olunur", "ederler", "olurlar", "vardır",
    "yoktur", "değildir",
})

#: Karşılaştırma sözcüğü: karşılık terim değil yargıdır ("daha yüksek").
_TR_KARSILASTIRMA = "daha"

#: Karşılıkta iki seçenek ya da cümle noktalaması.
_IKI_KARSILIK_RE = re.compile(r"[,;:/]|\s(?:veya|ya da|yahut)\s")

#: Kesin tamlayan (ilgi) eki: çoğul ("noktaların"), iyelikten sonra
#: ("aracının") ve kesme işaretli özel ad ("Dünya'nın"). Sonu "-ın/-in" olan
#: yalın sözcükler ("yakın", "etkin", "türbin") bu kalıba girmez.
_TR_TAMLAYAN_RE = re.compile(r"(?:l[ae]r[ıi]n|[ıiuü]n[ıiuü]n|['’]n?[ıiuü]n)$")

#: Sözlük içi tutarlılık: aynı kaynak sözcüğü paylaşan girişlerde çoğunluk
#: aranması için en az giriş (daha küçük grupta bir aykırı giriş kanıt
#: değildir: "heat exchanger" -> "eşanjör").
BILESEN_GRUP_EN_AZ = 4
#: Karşılaştırmaya giren Türkçe sözcüğün en az harfi.
BILESEN_SOZCUK_EN_AZ_HARF = 3


@functools.lru_cache(maxsize=1)
def _baska_dil_sozcukleri() -> FrozenSet[str]:
    """Kaynak dillerin (Latin alfabeli) işlev sözcükleri; Türkçede de sözcük
    olanlar (:data:`_TR_ESSESLI_SOZCUKLER`, :data:`TURKCE_ORTAK_SOZCUKLER`)
    ve Türkçe işlev sözcükleri çıkarılarak."""
    tum: Set[str] = set()
    for dil in KAYNAK_DILLER:
        tum |= {w for w in _durak_kelimeler(dil)
                if len(w) >= DENETIM_SOZCUK_EN_AZ_HARF
                and not _KIRIL_RE.search(w)}
    return frozenset(tum - _durak_kelimeler("tr") - _TR_ESSESLI_SOZCUKLER
                     - TURKCE_ORTAK_SOZCUKLER)


def karsiligi_denetle(hedef: str, aday: "TerimAdayi",
                      kaynak_dil: Optional[str] = None) -> Optional[str]:
    """Sözlük yazımına getirilmiş karşılığı denetle; geçerliyse None, değilse
    elenme nedeni (:data:`NEDEN_ACIKLAMALARI` anahtarı).

    * :data:`NEDEN_CUMLE` — terim değil: iki karşılık ya da cümle
      noktalaması ("hız, sürat"; "a / b"; "a veya b"), karşılaştırma
      ("daha yüksek"), yüklem ("hareket eder").
    * :data:`NEDEN_TAMLAMA` — bozuk biçim: tamlayan eki taşıyan sözcükten
      sonra son sözcük iyelik eki almamış ("noktaların yeriy").
    * :data:`NEDEN_BASKA_DIL` — cins ad sözcüğünde Türk alfabesi dışında harf
      ("waarbij", "wärme") ya da bir kaynak dilin işlev sözcüğü ("of", "du").
      Büyük harfli sözcük (özel ad, kısaltma), tek harfli simge ve
      uluslararası birim adı denetlenmez.
    """
    sozcukler = hedef.split()
    kucuk = [_tr_kucuk(w) for w in sozcukler]
    if not kucuk:
        return NEDEN_BOS
    if (_IKI_KARSILIK_RE.search(hedef) or _TR_KARSILASTIRMA in kucuk
            or kucuk[-1] in _TR_YUKLEM_SONLARI):
        return NEDEN_CUMLE
    if aday.ozel_ad:
        # Özel adın karşılığı Latin harfli, her sözcüğü büyük harfle başlayan
        # addır; küçük harfli cevap ad değil açıklamadır.
        if not all(w[:1].isupper() for w in sozcukler):
            return NEDEN_OZEL_AD
        return None
    if (len(kucuk) > 1 and kucuk[-1][-1:] not in "ıiuü"
            and any(_TR_TAMLAYAN_RE.search(w) for w in kucuk[:-1])):
        return NEDEN_TAMLAMA
    yabanci = _baska_dil_sozcukleri()
    for w in sozcukler:
        for parca in re.split(r"[-‐'’]", w):
            harfler = "".join(c for c in parca if c.isalpha())
            if (len(harfler) < DENETIM_SOZCUK_EN_AZ_HARF
                    or harfler[0].isupper()):
                continue
            k = _tr_kucuk(harfler)
            if k in _ULUSLARARASI_BIRIMLER:
                continue
            if k in yabanci or any(c not in _TR_HARFLER for c in k):
                return NEDEN_BASKA_DIL
    return None


#: Bağlam denetimi (isteğe bağlı): karşılık, modelin AYNI cevapta verdiği
#: cümle çevirisinde (son sözcüğü ek alabilir) geçmiyorsa elenir; ardından
#: yalnız terim sorulur ve o cevap da cümleyle uyuşmalıdır. Modelin terimi
#: bağlamda başka, tek başına başka çevirdiği durumu yakalar ("locus of
#: points": cümlede "geometrik yer", tek başına bozuk biçim). VARSAYILAN
#: KAPALI: ek model çağrısı gerektirmez ama kaç doğru girişi de eleyeceği
#: gerçek modelle ölçülmeden açılmaz (ölçüm komutu C2 raporunda).
BAGLAM_DENETIMI_VARSAYILAN = False
#: Bağlam denetimini koşu başına açan / kapatan ortam değişkeni ("1" / "0").
BAGLAM_DENETIMI_ORTAM_DEGISKENI = "KITAPCEVIR_SOZLUK_BAGLAM_DENETIMI"


def baglam_denetimi_acik() -> bool:
    """Bağlam denetimi açık mı? (ortam değişkeni > sabit)"""
    deger = os.environ.get(BAGLAM_DENETIMI_ORTAM_DEGISKENI, "").strip().lower()
    if deger in ("1", "true", "evet", "açık", "acik", "on"):
        return True
    if deger in ("0", "false", "hayır", "hayir", "kapalı", "kapali", "off"):
        return False
    return BAGLAM_DENETIMI_VARSAYILAN


def _baglam_cevirisi(cikti) -> str:
    """Bağlamlı cevabın cümle çevirisi (son paragraf dışındaki paragraflar);
    cevap tek paragrafsa ""."""
    if not isinstance(cikti, str):
        return ""
    paragraflar = [p.strip() for p in re.split(r"\n[ \t]*\n", cikti.strip())
                   if p.strip()]
    return " ".join(paragraflar[:-1]) if len(paragraflar) >= 2 else ""


def _alt_dizi_mi(kisa: Sequence[str], uzun: Sequence[str]) -> bool:
    n = len(kisa)
    return any(tuple(uzun[i:i + n]) == tuple(kisa)
               for i in range(len(uzun) - n + 1))


def _tr_ayni_sozcuk(a: str, b: str) -> bool:
    """İki Türkçe sözcük aynı sözcüğün biçimi mi? (biri ötekinin ek almış
    hâli; ünsüz yumuşaması dahil: "sıcaklık" / "sıcaklığı")"""
    kisa, uzun = sorted((a, b), key=len)
    if len(kisa) < BILESEN_SOZCUK_EN_AZ_HARF:
        return kisa == uzun
    kokler = [kisa]
    if kisa[-1] in _YUMUSAMA:
        kokler.append(kisa[:-1] + _YUMUSAMA[kisa[-1]])
    return uzun.startswith(tuple(kokler))


#: Türetme etiketleri (rapordaki ``duzeltmeler`` alanı): tek sözcüklü terimin
#: karşılığı onu içeren bileşikten alındı / bileşiğin karşılığı alt terimin
#: karşılığıyla yeniden kuruldu.
DUZELTME_BILESIKTEN = "bileşik terimden türetildi"
DUZELTME_ALT_TERIMDEN = "alt terimden türetildi"

#: Anahtar terim: kitabın en sık kaç tek sözcüklü adayı (başlıkta geçenlere
#: ek olarak) anahtar sayılır. Kısa anahtar terim adaylığıyla aynı sıra
#: (:data:`KISA_ANAHTAR_UST_SIRA`): iki yerde "kitabın en sık adları" aynı
#: kümedir.
ANAHTAR_TERIM_UST_SIRA = KISA_ANAHTAR_UST_SIRA

#: Anahtar terim, onu içeren bileşikle çelişiyor ve karşılığı bileşikten
#: çıkarılamıyorsa KENDİ karşılığıyla sözlükte kalsın mı? VARSAYILAN KAPALI:
#: sözlüğün kendi içinde çelişen bir cevabı kitabın her yerine taşımak
#: (terim uydurma ya da başka anlamdaysa) tutarsız çeviriden kötüdür; terim
#: elenir ve "sözlüğe giremeyen anahtar terim" olarak raporlanır. Açılırsa
#: terim kalır, uymayan bileşik türetilir ya da elenir.
ANAHTAR_TERIM_CELISKIDE_KALIR = False

#: Tamlayan (ilgi) eki olabilecek sözcük sonları: ünsüzden sonra "-ın",
#: ünlüden sonra "-nın". Yalın sözcükler de böyle bitebilir ("türbin",
#: "yığın"): tek başına kanıt değildir, yalnız kuşku işaretidir.
_TR_OLASI_TAMLAYAN_SONLARI = ("ın", "in", "un", "ün")


def anahtar_terimler(adaylar: Iterable["TerimAdayi"], latex_govde: str,
                     kaynak_dil: str) -> FrozenSet[str]:
    """Kitabın anahtar terimleri (küçük harfle): başlıkta geçen ya da kitabın
    en sık :data:`ANAHTAR_TERIM_UST_SIRA` tek sözcüklü adayı arasında olan
    tek sözcüklü adaylar. Özel ad adayları (Latin yazımı sorulanlar) girmez.

    Anahtar terim sözlükte kalır (:func:`sozluk_ici_tutarlilik`): kitap
    boyunca tek karşılıkla çevrilmesi, tek başına verilen cevabın bileşikteki
    okumadan zayıf olmasından önemlidir.
    """
    dil = (kaynak_dil or "en").lower()
    tekler = [a for a in adaylar if a.sozcuk_sayisi == 1 and not a.ozel_ad]
    if not tekler:
        return frozenset()
    baslik_kokleri: Set[str] = set()
    for toks in _baslik_sozcukleri(latex_govde):
        for tok in toks:
            baslik_kokleri |= _kok_adaylari(tok, dil)
            if dil != "de":
                baslik_kokleri |= _kok_adaylari(tok.lower(), dil)
    sik = sorted(tekler, key=lambda a: -a.siklik)[:ANAHTAR_TERIM_UST_SIRA]
    secilen = {a.terim.lower() for a in sik}
    for a in tekler:
        if _kok_adaylari(a.terim, dil) & baslik_kokleri:
            secilen.add(a.terim.lower())
    return frozenset(secilen)


def _tr_iyeliksiz(sozcuk: str) -> List[str]:
    """Sözcüğün üçüncü kişi iyelik eki atılmış olası biçimleri ("motoru" ->
    "motor", "pompası" -> "pompa"); ek yoksa boş liste. Biçimbilim yok:
    yalnız son harflere bakılır, çağıran sonucu başka kanıtla sınar."""
    out: List[str] = []
    if len(sozcuk) > BILESEN_SOZCUK_EN_AZ_HARF and sozcuk[-1] in "ıiuü":
        if (sozcuk[-2] == "s" and len(sozcuk) > BILESEN_SOZCUK_EN_AZ_HARF + 1
                and sozcuk[-3] in _TR_UNLULER):
            out.append(sozcuk[:-2])
        if sozcuk[-2] not in _TR_UNLULER:
            out.append(sozcuk[:-1])
    return out


def _tr_olasi_tamlayan_kokleri(sozcuk: str) -> List[str]:
    """Sözcük tamlayan (ilgi) eki taşıyor OLABİLİRSE ekin atılmış biçimleri
    ("tankın" -> "tank", "pompanın" -> "pompa"); son harfler uymuyorsa boş
    liste. Yalın sözcük de böyle bitebilir: çağıran kökü kanıtla sınar."""
    if (len(sozcuk) <= BILESEN_SOZCUK_EN_AZ_HARF + 1
            or sozcuk[-2:] not in _TR_OLASI_TAMLAYAN_SONLARI):
        return []
    out = [sozcuk[:-2]]
    if sozcuk[-3] == "n" and sozcuk[-4] in _TR_UNLULER:
        out.append(sozcuk[:-3])
    return [k for k in out if len(k) >= BILESEN_SOZCUK_EN_AZ_HARF]


def _alt_karsilik_gecer_mi(tr_tokens: Sequence[str],
                           hedef_tokens: Sequence[str]) -> bool:
    """Bileşiğin karşılığı alt terimin karşılığını taşıyor mu?

    :func:`_hedef_gecer_mi` hoşgörüsüne ek: çok sözcüklü karşılığın son
    sözcüğündeki iyelik eki, bileşikte yerini başka eke bırakabilir ("roket
    motoru" -> "roket motorlarının nozulu").
    """
    if _hedef_gecer_mi(tr_tokens, hedef_tokens):
        return True
    if len(hedef_tokens) < 2:
        return False
    if any(_hedef_gecer_mi(tr_tokens, list(hedef_tokens[:-1]) + [kok])
           for kok in _tr_iyeliksiz(hedef_tokens[-1])):
        return True
    # Bileşiğin öteki sözcüğü araya girebilir ("indirgenmiş hız" ->
    # "indirgenmiş çıkış hızı"): karşılığın sözcükleri sırayla geçiyorsa
    # (son sözcük ek alabilir) çelişki yoktur.
    son_bicimleri = [hedef_tokens[-1]] + _tr_iyeliksiz(hedef_tokens[-1])
    i = 0
    for w in hedef_tokens[:-1]:
        while i < len(tr_tokens) and tr_tokens[i] != w:
            i += 1
        if i == len(tr_tokens):
            return False
        i += 1
    return any(_hedef_gecer_mi([t], [kok])
               for t in tr_tokens[i:] for kok in son_bicimleri)


def sozluk_ici_tutarlilik(girdiler: Iterable[SozlukGirdisi], kaynak_dil: str,
                          *, anahtar_terimler: Optional[Iterable[str]] = None,
                          turetilenler: Optional[list] = None,
                          ) -> Tuple[List[SozlukGirdisi],
                                     List[Tuple[SozlukGirdisi, str, str]]]:
    """Sözlüğün kendi içindeki çelişkileri çöz: ``(kalan, elenenler)``;
    elenen: ``(girdi, neden, açıklama)``. Sıra korunur, deterministiktir.

    1. Eş terim (:data:`NEDEN_ES_TERIM`): aynı terimin iki yazımı
       ("semi-major axis" / "semimajor axis") farklı karşılık taşıyorsa ikisi
       de elenir (hangisinin doğru olduğu bilinemez).
    2. Alt terim (:data:`NEDEN_CELISKI`): bir terim başka girişlerin içinde
       geçiyor ("relative" / "relative motion") ve bileşiğin karşılığı
       terimin karşılığını (ek almış biçimiyle de) taşımıyor.

       * Bileşiklerin çoğu terimin karşılığını taşıyorsa ya da terim elle
         doğrulanmışsa terim kalır; uymayan bileşik terimden TÜRETİLİR
         (yalnız ek gerektirmeyen dizilişte: bileşiğin öteki sözcüğünün
         karşılığı sözlükte biliniyor ve terimin yeri eksiz) ya da elenir.
       * Değilse bileşik, bağlamıyla daha güvenilirdir. TEK SÖZCÜKLÜ terimin
         karşılığı bileşikten alınır: bileşiğin öteki sözcüğünün karşılığı
         sözlükte biliniyorsa geriye kalan sözcük terimin karşılığıdır
         ("force" -> "kuvvet", "thrust force" -> "itiş kuvveti": "thrust" ->
         "itiş"). Terim sözlükte KALIR.
       * ÇOK SÖZCÜKLÜ terimin sık geçmesi doğruluğuna kanıt değildir (yanlışsa
         sözlük onu bütün kitaba yayar). Terim ancak bileşiklerin en az yarısı
         onu taşıyorsa ya da iki dilde aynı yazılan sözcüğü yalnız o
         koruyorsa ("angular momentum" -> "açısal momentum") kalır; uymayan
         bileşik ("angular momentum vector" -> "eylemsizlik vektörü")
         türetilir ya da elenir. Kanıt yoksa ikisi de sözlüğe girmez.
       * Bu yapılamıyorsa: anahtar terim (*anahtar_terimler*; tek sözcüklü)
         kendi karşılığıyla kalır, uymayan bileşik türetilir ya da elenir.
         Öteki terim elenir; onunla aynı sözcüğü paylaşıp yine de uyuşmayan
         ya da tek başına uymayan bileşik de elenir (hangisinin bozuk olduğu
         bilinemez), birbirini destekleyen bileşikler kalır.
    3. Ortak sözcük çoğunluğu (:data:`NEDEN_CELISKI`): aynı kaynak sözcüğü
       paylaşan en az :data:`BILESEN_GRUP_EN_AZ` girişten biri dışında hepsi
       aynı Türkçe sözcüğü taşıyorsa o bir giriş elenir ("… body": dört
       girişte "cisim", birinde "gövde").

    Model dışı girişler (elle doğrulanmış, dosyadan) ELENMEZ ve DEĞİŞMEZ;
    çelişkide model girişi elenir ya da türetilir.

    *turetilenler* verilirse karşılığı değişen her giriş için
    ``(yeni girdi, eski karşılık, türetme etiketi, açıklama)`` eklenir
    (:data:`DUZELTME_BILESIKTEN`, :data:`DUZELTME_ALT_TERIMDEN`). Hiçbir
    karşılık uydurulmaz: türetilen karşılık, modelin verdiği karşılıkların
    sözcüklerinden kurulur.
    """
    dil = (kaynak_dil or "en").lower()
    girdiler = list(girdiler)
    n = len(girdiler)
    elenen: Dict[int, Tuple[str, str]] = {}
    anahtar = frozenset(t.lower() for t in (anahtar_terimler or ()))
    turetilen: Dict[int, Tuple[str, str, str]] = {}   # i -> (eski, etiket, açıklama)

    def _korunan(i: int) -> bool:
        return girdiler[i].kaynak_turu != KAYNAK_MODEL

    def _canli(i: int) -> bool:
        return i not in elenen

    def _yazim(i: int) -> str:
        return _tr_kucuk(" ".join(girdiler[i].hedef.split()))

    # --- 1) eş terim ---
    gruplar: Dict[str, List[int]] = defaultdict(list)
    for i, g in enumerate(girdiler):
        gruplar[_yanki_anahtari(g.kaynak)].append(i)
    for idx in gruplar.values():
        if len(idx) < 2 or len({_yazim(i) for i in idx}) == 1:
            continue
        korunanlar = [i for i in idx if _korunan(i)]
        for i in idx:
            if i in korunanlar or (korunanlar
                                   and _yazim(i) == _yazim(korunanlar[0])):
                continue
            oteki = girdiler[next(j for j in idx if j != i)]
            elenen[i] = (NEDEN_ES_TERIM,
                         f"öteki yazım: '{oteki.kaynak}' -> '{oteki.hedef}'")

    # --- kaynak sözcüklerinin kökleri (sözlüğün kendi dağarcığında) ---
    def _bicim(tok: str) -> str:
        return tok if dil == "de" else tok.lower()

    belirtecler = [[_bicim(t) for t in _belirtecler(g.kaynak)]
                   for g in girdiler]
    kok_haritasi = _kitap_kokleri((t for ts in belirtecler for t in ts), dil)
    kokler = [tuple(kok_haritasi[t] for t in ts) for ts in belirtecler]
    durak = _durak_kelimeler(dil) | _OBEK_DISI.get(dil, frozenset())
    hedef_tok = [_tr_belirtecler(g.hedef) for g in girdiler]

    def _tr_sozcukler(i: int) -> List[str]:
        return [t.split("'")[0].split("’")[0] for t in hedef_tok[i]]

    # --- 2) alt terim ---
    def _hedef_ata(i: int, yeni: str, etiket: str, aciklama: str) -> None:
        g = girdiler[i]
        eski = turetilen[i][0] if i in turetilen else g.hedef
        turetilen[i] = (eski, etiket, aciklama)
        girdiler[i] = SozlukGirdisi(g.kaynak, yeni, g.not_, g.kaynak_turu)
        hedef_tok[i] = _tr_belirtecler(yeni)

    def _gorulen_sozcukler(haric: Sequence[int]) -> Set[str]:
        """Öteki canlı girişlerin karşılıklarında geçen sözcükler: bir
        sözcüğün yalın biçiminin sözlükte ayrıca geçtiğinin kanıtı."""
        return {t for i in range(n) if _canli(i) and i not in haric
                for t in _tr_sozcukler(i)}

    def _ayir(a: int, b: int) -> Optional[Tuple[List[str], List[str], str]]:
        """Bileşik *b*'nin karşılığını, alt terim *a*'ya ve bileşiğin öteki
        sözcüklerine düşen parçalara ayır: ``(a'nın parçası, öteki parça,
        a'nın yeri)``; yer "bas" (karşılığın başında) ya da "son". Parçalar
        karşılığın özgün yazımıyladır. Öteki sözcüklerin karşılığı sözlükte
        bilinmiyorsa (ayrı giriş ya da ortak sözcük çoğunluğu) None.
        """
        ka, kb = kokler[a], kokler[b]
        if kb[:len(ka)] == ka:
            kalan_tok, kalan_kok = belirtecler[b][len(ka):], kb[len(ka):]
        elif kb[-len(ka):] == ka:
            kalan_tok, kalan_kok = belirtecler[b][:-len(ka)], kb[:-len(ka)]
        else:
            return None     # terim bileşiğin ortasında: öteki sözcükler dağınık
        r_kok = tuple(k for t, k in zip(kalan_tok, kalan_kok)
                      if t.lower() not in durak)
        cb = hedef_tok[b]
        ozgun = _SOZCUK_RE.findall(girdiler[b].hedef)
        if not r_kok or len(cb) < 2 or len(ozgun) != len(cb):
            return None
        # (1) öteki sözcükler sözlükte ayrı giriş
        for e in range(n):
            if e in (a, b) or not _canli(e) or kokler[e] != r_kok:
                continue
            r = hedef_tok[e]
            m = len(r)
            if not m or m >= len(cb):
                continue
            sonda = _hedef_gecer_mi(cb[-m:], r)
            basta = _hedef_gecer_mi(cb[:m], r)
            if sonda and not basta:
                return ozgun[:-m], ozgun[-m:], "bas"
            if basta and not sonda:
                return ozgun[m:], ozgun[:m], "son"
        # (2) tek sözcük: aynı kaynak sözcüğü paylaşan girişlerin çoğunluğu
        if len(r_kok) == 1:
            for u, a_parca, r_parca, yer in (
                    (cb[-1], ozgun[:-1], ozgun[-1:], "bas"),
                    (cb[0], ozgun[1:], ozgun[:1], "son")):
                u = u.split("'")[0].split("’")[0]
                if len(u) < BILESEN_SOZCUK_EN_AZ_HARF:
                    continue
                tasiyan = sum(
                    1 for i in range(n)
                    if i != a and _canli(i) and r_kok[0] in kokler[i]
                    and any(_tr_ayni_sozcuk(u, w) for w in _tr_sozcukler(i)))
                if tasiyan >= BILESEN_GRUP_EN_AZ:
                    return a_parca, r_parca, yer
        return None

    def _terim_parcasi_yalin(a_parca: Sequence[str], yer: str,
                             haric: Sequence[int]) -> Optional[str]:
        """Bileşikten ayrılan parça tek sözcüklü terimin sözlük biçimi mi?
        Tek sözcük olmalı. Ek taşıyor olabilecek sözcük ("tankın",
        "kuvveti") yalnız yalını sözlükte başka yerde geçiyorsa yalına iner;
        kanıt yoksa None (biçim uydurulmaz)."""
        if len(a_parca) != 1:
            return None
        w = a_parca[0]
        k = _tr_kucuk(w)
        if len(k) < BILESEN_SOZCUK_EN_AZ_HARF or not k.isalpha():
            return None
        gorulen = _gorulen_sozcukler(haric)
        if k in gorulen:
            return w
        if yer == "bas":
            if _TR_TAMLAYAN_RE.search(k):
                return None
            ekli_kokler = _tr_olasi_tamlayan_kokleri(k)
        else:
            ekli_kokler = _tr_iyeliksiz(k)
        if not ekli_kokler:
            return w
        for kok in ekli_kokler:
            if kok in gorulen:
                return w[:len(kok)]
        return None

    def _bilesikten_coz(a: int, bilesikler: Sequence[int]
                        ) -> Optional[Tuple[str, int]]:
        """Tek sözcüklü *a*'nın karşılığını onu içeren bileşiklerden çıkar:
        ``(karşılık, kanıt bileşiği)``. Hiçbir bileşik ayrılamıyorsa ya da
        ayrılanlar aynı sözcükte anlaşmıyorsa None."""
        bulunan: Dict[str, Tuple[str, int]] = {}
        for b in bilesikler:
            ayrim = _ayir(a, b)
            if ayrim is None:
                continue
            yalin = _terim_parcasi_yalin(ayrim[0], ayrim[2], (a, b))
            if yalin is not None:
                bulunan.setdefault(_tr_kucuk(yalin), (yalin, b))
        if len(bulunan) != 1:
            return None
        return next(iter(bulunan.values()))

    def _bilesigi_turet(a: int, b: int) -> Optional[str]:
        """Bileşik *b*'nin karşılığını alt terim *a*'nın karşılığıyla
        yeniden kur. Terimin bileşikteki yeri ek taşıyor olabilirse (tamlayan
        ya da iyelik eki: alt terimin karşılığına ek ÜRETMEK gerekirdi) ya da
        öteki sözcüklerin karşılığı bilinmiyorsa None."""
        ayrim = _ayir(a, b)
        if ayrim is None:
            return None
        a_parca, r_parca, yer = ayrim
        son = _tr_kucuk(a_parca[-1])
        if son not in _gorulen_sozcukler((a, b)):
            if yer == "bas" and (_TR_TAMLAYAN_RE.search(son)
                                 or _tr_olasi_tamlayan_kokleri(son)):
                return None
            if yer == "son" and _tr_iyeliksiz(son):
                return None
        alt = girdiler[a].hedef
        yeni = (alt + " " + " ".join(r_parca) if yer == "bas"
                else " ".join(r_parca) + " " + alt)
        return yeni if _tr_kucuk(yeni) != _yazim(b) else None

    def _ortak_sozcuk_var(a: int, b: int) -> bool:
        return any(len(t) >= BILESEN_SOZCUK_EN_AZ_HARF and _tr_ayni_sozcuk(t, u)
                   for t in _tr_sozcukler(a) for u in _tr_sozcukler(b)
                   if len(u) >= BILESEN_SOZCUK_EN_AZ_HARF)

    def _yazim_kaniti(a: int, i: int) -> int:
        """*a* teriminin kaynak sözcüklerinden kaçı *i*'nin karşılığında aynı
        yazımla duruyor ("angular momentum" -> "açısal momentum": 1)? İki
        dilde aynı yazılan sözcük, karşılığın doğruluğuna modelden bağımsız
        kanıttır."""
        hedefte = {_tr_kucuk(t) for t in hedef_tok[i]}
        return sum(t.lower() in hedefte for t in girdiler[a].kaynak.split()
                   if len(t) >= BILESEN_SOZCUK_EN_AZ_HARF)

    def _kisa_terim_baskin(a: int, uyan: Sequence[int],
                           uymayan: Sequence[int]) -> bool:
        """Çok sözcüklü *a* terimi, uymayan bileşiklere karşı kalır mı?

        Kısa terimin sık geçmesi doğruluğuna kanıt değildir: yanlışsa sözlük
        onu bütün kitaba yayar. Ya bileşiklerin en az yarısı onu destekler ya
        da yazım kanıtı uymayanların hepsinden güçlüdür."""
        if len(kokler[a]) < 2 or any(_korunan(b) for b in uymayan):
            return False
        if uyan:
            return len(uymayan) <= len(uyan)
        return all(_yazim_kaniti(a, a) > _yazim_kaniti(a, b) for b in uymayan)

    for a in range(n):
        if not _canli(a) or not kokler[a]:
            continue
        uyan: List[int] = []
        uymayan: List[int] = []
        for b in range(n):
            if (b == a or not _canli(b) or len(kokler[b]) <= len(kokler[a])
                    or not _alt_dizi_mi(kokler[a], kokler[b])):
                continue
            (uyan if _alt_karsilik_gecer_mi(hedef_tok[b], hedef_tok[a])
             else uymayan).append(b)
        if not uymayan:
            continue
        tek_sozcuk = len(kokler[a]) == 1
        if not (_korunan(a) or len(uyan) > len(uymayan)
                or _kisa_terim_baskin(a, uyan, uymayan)):
            # Terimin kendi karşılığını bileşikler desteklemiyor.
            if tek_sozcuk and not uyan:
                cozum = _bilesikten_coz(a, uymayan)
                if cozum is not None:
                    yeni, kanit = cozum
                    _hedef_ata(a, yeni, DUZELTME_BILESIKTEN,
                               f"'{girdiler[kanit].kaynak}' -> "
                               f"'{girdiler[kanit].hedef}'")
                    for b in uymayan:
                        if (not _korunan(b) and not _alt_karsilik_gecer_mi(
                                hedef_tok[b], hedef_tok[a])):
                            elenen[b] = (NEDEN_CELISKI,
                                         f"'{girdiler[a].kaynak}' sözlükte "
                                         f"'{girdiler[a].hedef}'; bu terimde "
                                         f"başka karşılık")
                    continue
            if not (tek_sozcuk and girdiler[a].kaynak.lower() in anahtar):
                b = uymayan[0]
                elenen[a] = (NEDEN_CELISKI,
                             f"bileşik terimde başka karşılık: "
                             f"'{girdiler[b].kaynak}' -> '{girdiler[b].hedef}'")
                if not tek_sozcuk:
                    # Tek başına uymayan bileşiğin de kanıtı yoktur: hangisinin
                    # doğru olduğu bilinmiyorsa ikisi de sözlüğe girmez.
                    for b in uymayan:
                        if (not _korunan(b)
                                and _yazim_kaniti(a, b) <= _yazim_kaniti(a, a)
                                and (_ortak_sozcuk_var(a, b)
                                     or (not uyan and len(uymayan) == 1))):
                            elenen[b] = (
                                NEDEN_CELISKI,
                                f"alt terim '{girdiler[a].kaynak}' -> "
                                f"'{girdiler[a].hedef}' ile aynı sözcüğü "
                                f"paylaşıyor ama karşılığını taşımıyor")
                continue
        # Terim sözlükte kalıyor: uymayan bileşik türetilir ya da elenir.
        for b in uymayan:
            if _korunan(b):
                continue
            yeni_bilesik = _bilesigi_turet(a, b)
            if yeni_bilesik is not None:
                _hedef_ata(b, yeni_bilesik, DUZELTME_ALT_TERIMDEN,
                           f"'{girdiler[a].kaynak}' sözlükte "
                           f"'{girdiler[a].hedef}'")
            else:
                elenen[b] = (NEDEN_CELISKI,
                             f"'{girdiler[a].kaynak}' sözlükte "
                             f"'{girdiler[a].hedef}'; bu terimde başka "
                             f"karşılık")

    # --- 3) ortak sözcük çoğunluğu ---
    kok_gruplari: Dict[str, List[int]] = defaultdict(list)
    kok_ornegi: Dict[str, str] = {}
    for i in range(n):
        if not _canli(i):
            continue
        for tok, k in dict(zip(belirtecler[i], kokler[i])).items():
            if tok.lower() in durak or len(tok) < BILESEN_SOZCUK_EN_AZ_HARF:
                continue
            if i not in kok_gruplari[k]:
                kok_gruplari[k].append(i)
            kok_ornegi.setdefault(k, tok)
    for k in sorted(kok_gruplari):
        idx = [i for i in kok_gruplari[k] if _canli(i)]
        if len(idx) < BILESEN_GRUP_EN_AZ:
            continue
        adaylar = sorted({t for i in idx for t in _tr_sozcukler(i)
                          if len(t) >= BILESEN_SOZCUK_EN_AZ_HARF},
                         key=lambda t: (len(t), t))
        en_iyi: Tuple[int, str, List[int]] = (0, "", [])
        for t in adaylar:
            kapsanan = [i for i in idx
                        if any(_tr_ayni_sozcuk(t, u) for u in _tr_sozcukler(i))]
            if len(kapsanan) > en_iyi[0]:
                en_iyi = (len(kapsanan), t, kapsanan)
        if en_iyi[0] != len(idx) - 1:
            continue
        aykiri = next(i for i in idx if i not in en_iyi[2])
        if not _korunan(aykiri):
            elenen[aykiri] = (NEDEN_CELISKI,
                              f"'{kok_ornegi[k]}' öteki {len(idx) - 1} girişte "
                              f"'{en_iyi[1]}', burada başka karşılık")

    kalan = [g for i, g in enumerate(girdiler) if i not in elenen]
    if turetilenler is not None:
        turetilenler.extend((girdiler[i], *turetilen[i])
                            for i in sorted(turetilen) if i not in elenen)
    return kalan, [(girdiler[i], *elenen[i]) for i in sorted(elenen)]


#: Sözlük raporunun dosya adı (kitap klasöründe, sözlük dosyasının yanında).
#: Sözlük dosyasının biçimine dokunulmaz; rapor ayrı bir JSON dosyasıdır.
SOZLUK_RAPOR_ADI = "glossary_shared.rapor.json"
#: Raporda bir terimin yazılan en çok yüzey biçimi.
RAPOR_EN_COK_YUZEY = 8
#: Günlükte bir neden için adı yazılan en çok terim (tamamı raporda).
GUNLUK_EN_COK_TERIM = 12


class SozlukRaporu:
    """Sözlük kurulumunun kaydı: girişler (ham model cevabı, uygulanan
    düzeltmeler) ve elenen terimler (neden). Günlüğe özet, kitap klasörüne
    :data:`SOZLUK_RAPOR_ADI` olarak tam liste yazılır. Gerçek kurulum
    verisidir; ham cevaplar sonradan çevrimdışı yeniden oynatılabilir."""

    def __init__(self, kaynak_dil: str = "en") -> None:
        self.kaynak_dil = (kaynak_dil or "en").lower()
        self.girisler: List[dict] = []
        self.elenenler: List[dict] = []
        self.aday_sayisi = 0
        #: Kitabın anahtar terimleri ve sözlüğe giremeyenleri (küçük harf).
        self.anahtar_terimler: List[str] = []
        self.anahtar_eksik: List[str] = []

    @staticmethod
    def _aday_alanlari(aday: Optional[TerimAdayi]) -> dict:
        if aday is None:
            return {}
        return {"siklik": aday.siklik, "yalin": aday.yalin,
                "yuzeyler": dict(aday.yuzeyler[:RAPOR_EN_COK_YUZEY])}

    def giris(self, kaynak: str, hedef: str, *, ham: str = "",
              duzeltmeler: Sequence[str] = (), kaynak_turu: str = KAYNAK_MODEL,
              aday: Optional[TerimAdayi] = None) -> None:
        self.girisler.append({"kaynak": kaynak, "hedef": hedef, "ham": ham,
                              "duzeltmeler": list(duzeltmeler),
                              "kaynak_turu": kaynak_turu,
                              **self._aday_alanlari(aday)})

    def elenen(self, kaynak: str, neden: str, *, ham: str = "",
               aciklama: str = "", aday: Optional[TerimAdayi] = None) -> None:
        self.elenenler.append({
            "kaynak": kaynak, "ham": ham, "neden": neden,
            "aciklama": aciklama or NEDEN_ACIKLAMALARI.get(neden, neden),
            **self._aday_alanlari(aday)})

    def girisi_ele(self, kaynak: str, neden: str, aciklama: str = "") -> None:
        """Yazılmış bir girişi elenenlere taşı (sözlük içi tutarlılık)."""
        for i, g in enumerate(self.girisler):
            if g["kaynak"] == kaynak:
                del self.girisler[i]
                self.elenenler.append({
                    "kaynak": kaynak, "ham": g.get("ham") or g["hedef"],
                    "neden": neden,
                    "aciklama": (NEDEN_ACIKLAMALARI.get(neden, neden)
                                 + (f" ({aciklama})" if aciklama else "")),
                    **{k: g[k] for k in ("siklik", "yalin", "yuzeyler")
                       if k in g}})
                return
        self.elenen(kaynak, neden, aciklama=aciklama)

    def girisi_turet(self, kaynak: str, hedef: str, eski: str, etiket: str,
                     aciklama: str = "") -> None:
        """Yazılmış bir girişin karşılığını sözlüğün kendi girişlerinden
        türetilen karşılıkla değiştir (sözlük içi tutarlılık). Modelin ham
        cevabı ``ham`` alanında kalır; ``turetme`` kanıtı taşır."""
        for g in self.girisler:
            if g["kaynak"] == kaynak:
                g["ham"] = g.get("ham") or eski
                g["hedef"] = hedef
                g["duzeltmeler"] = list(g.get("duzeltmeler", ())) + [etiket]
                g["turetme"] = f"'{eski}' yerine; {aciklama}" if aciklama \
                    else f"'{eski}' yerine"
                return

    def anahtar_terimleri_isle(self, anahtar: Iterable[str]) -> None:
        """Anahtar terimleri kaydet; sözlüğe giremeyenleri (karşılığı
        alınamayan ya da elenen) ayır. Bunlar kitapta tek karşılıkla
        çevrilmeyebilir: raporda ve günlükte ayrıca görünür."""
        girenler = {g["kaynak"].lower() for g in self.girisler}
        self.anahtar_terimler = sorted(t.lower() for t in anahtar)
        self.anahtar_eksik = [t for t in self.anahtar_terimler
                              if t not in girenler]
        for kayit in self.girisler + self.elenenler:
            if kayit["kaynak"].lower() in self.anahtar_terimler:
                kayit["anahtar"] = True

    def sozluk(self) -> dict:
        from datetime import datetime
        return {"surum": 1, "tarih": datetime.now().isoformat(timespec="seconds"),
                "kaynak_dil": self.kaynak_dil, "aday": self.aday_sayisi,
                "giris": len(self.girisler), "elenen": len(self.elenenler),
                "anahtar_terim": len(self.anahtar_terimler),
                "anahtar_eksik": list(self.anahtar_eksik),
                "girisler": self.girisler, "elenenler": self.elenenler}

    def gunluge_yaz(self) -> None:
        """Düzeltme ve eleme özetini günlüğe yaz (pipeline.log)."""
        duzeltmeler: Counter = Counter(d for g in self.girisler
                                       for d in g["duzeltmeler"])
        duzeltilen = sum(1 for g in self.girisler if g["duzeltmeler"])
        if duzeltilen:
            logger.info("Kitap sözlüğü: %d karşılık sözlük yazımına ve "
                        "biçimine getirildi (%s).", duzeltilen,
                        ", ".join(f"{ad} {n}" for ad, n in
                                  sorted(duzeltmeler.items())))
        turetilen = [g for g in self.girisler if g.get("turetme")]
        if turetilen:
            ornekler = "; ".join(
                f"{g['kaynak']} -> {g['hedef']} ({g['turetme']})"
                for g in turetilen[:GUNLUK_EN_COK_TERIM])
            if len(turetilen) > GUNLUK_EN_COK_TERIM:
                ornekler += f"; … (+{len(turetilen) - GUNLUK_EN_COK_TERIM})"
            logger.info("Kitap sözlüğü: %d karşılık sözlüğün kendi "
                        "girişlerinden türetildi: %s", len(turetilen), ornekler)
        if self.anahtar_eksik:
            logger.info("Kitap sözlüğü: sözlüğe giremeyen anahtar terim %d "
                        "(toplam %d anahtar terim; kitapta tek karşılıkla "
                        "çevrilmeyebilir, elle eklenebilir): %s",
                        len(self.anahtar_eksik), len(self.anahtar_terimler),
                        ", ".join(self.anahtar_eksik[:GUNLUK_EN_COK_TERIM]))
        if not self.elenenler:
            return
        logger.info("Kitap sözlüğü: %d terim elendi, sözlüğe girmedi "
                    "(tam liste: %s).", len(self.elenenler), SOZLUK_RAPOR_ADI)
        nedenler: Dict[str, List[dict]] = defaultdict(list)
        for e in self.elenenler:
            nedenler[e["neden"]].append(e)
        for neden in sorted(nedenler):
            liste = nedenler[neden]
            ornekler = "; ".join(
                f"{e['kaynak']} -> {e['ham']}" if e["ham"] else e["kaynak"]
                for e in liste[:GUNLUK_EN_COK_TERIM])
            if len(liste) > GUNLUK_EN_COK_TERIM:
                ornekler += f"; … (+{len(liste) - GUNLUK_EN_COK_TERIM})"
            logger.info("Kitap sözlüğü: elenen %d terim — %s: %s", len(liste),
                        NEDEN_ACIKLAMALARI.get(neden, neden), ornekler)

    def yaz(self, kitap_klasoru) -> None:
        """Raporu kitap klasörüne yaz (atomik; yazılamazsa sessiz — rapor
        yardımcıdır, sözlüğü ve çeviriyi durdurmaz)."""
        hedef = Path(kitap_klasoru) / SOZLUK_RAPOR_ADI
        gecici = hedef.with_name(hedef.name + ".yaziliyor")
        try:
            gecici.write_text(json.dumps(self.sozluk(), ensure_ascii=False,
                                         indent=2) + "\n", encoding="utf-8")
            gecici.replace(hedef)
        except OSError as exc:
            logger.debug("Sözlük raporu yazılamadı: %s", exc)


def sozluk_raporu_oku(kitap_klasoru) -> Optional[dict]:
    """Kitap klasöründeki sözlük raporu; yoksa / bozuksa None."""
    try:
        veri = json.loads((Path(kitap_klasoru) / SOZLUK_RAPOR_ADI)
                          .read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    return veri if isinstance(veri, dict) else None


def _parcalar(liste: Sequence, boyut: int):
    boyut = max(1, int(boyut))
    for i in range(0, len(liste), boyut):
        yield liste[i:i + boyut]


def terimleri_cevir(adaylar: Sequence[TerimAdayi], cevirmen,
                    kaynak_dil: str = "en", *,
                    curated: Optional[Dict[str, str]] = None,
                    toplu_boyut: int = TERIM_TOPLU_BOYUT,
                    onceki: Optional[Dict[str, str]] = None,
                    parti_bitti: Optional[Callable[[Dict[str, str]], None]] = None,
                    rapor: Optional["SozlukRaporu"] = None,
                    ) -> List[SozlukGirdisi]:
    """Adayları BİR kez, bağlamlı çevir (seçili yerel motorla).

    *cevirmen*: ``translate_batch_raw(metinler, max_length=...)`` sunan
    nesne (``core.translator.BookTranslator``: bütün arka uçlarda —
    MLX, Ollama, LM Studio, OpenAI uyumlu, GGUF — çalışan genel çağrı;
    koruma zinciri ve çeviri belleği YOK, motor kodu değişmez). Önce
    bağlamlı istek (:func:`_baglamli_metin`); karşılığı ayıklanamayan aday
    için tek başına terim istenir; o da geçersizse aday sözlüğe girmez
    (uydurma karşılık yazılmaz).

    *curated* (İngilizce kitap): eşleşen aday modele GİTMEZ, curated
    karşılık kullanılır (modelin önüne geçer).

    *onceki* (B3, K8): kesilen önceki kurulumun karşılıkları (terim ->
    Türkçe); eşleşen aday modele GİTMEZ. *parti_bitti*: her parti bitince
    o ana kadarki karşılıklarla çağrılır (çağıran ara kaydı yazar).

    C2 (2026-11-11): model cevabı sözlük yazımına ve biçimine getirilir
    (:func:`karsiligi_duzelt`: cins ad küçük harf, yalın tekil) ve denetlenir
    (:func:`karsiligi_denetle`); geçemeyen karşılık yazılmaz. *rapor*
    verilirse her adayın ham cevabı, düzeltmeleri ya da elenme nedeni oraya
    yazılır.

    ``BackendUnavailable`` (model kullanılamıyor) yukarı çıkar; çağıran
    sözlüğü yazmaz.
    """
    curated_k = {k.lower(): v for k, v in (curated or {}).items()}
    onceki_k = {k.lower(): v for k, v in (onceki or {}).items() if v}
    girdiler: List[SozlukGirdisi] = []
    model_adaylari: List[TerimAdayi] = []
    for a in adaylar:
        c = curated_k.get(a.terim.lower())
        if c:
            girdiler.append(SozlukGirdisi(a.terim, c, kaynak_turu=KAYNAK_CURATED))
            if rapor is not None:
                rapor.giris(a.terim, c, kaynak_turu=KAYNAK_CURATED, aday=a)
        else:
            model_adaylari.append(a)
    if not model_adaylari or cevirmen is None:
        return girdiler
    sonuc: Dict[int, str] = {}
    hazir = [a for a in model_adaylari if a.terim.lower() in onceki_k]
    for a in hazir:
        sonuc[id(a)] = onceki_k[a.terim.lower()]
    if hazir:
        logger.info("Kitap sözlüğü: %d terimin karşılığı yarım kalan önceki "
                    "kurulumdan alındı (modele gitmedi).", len(hazir))
    sorulacak = [a for a in model_adaylari if id(a) not in sonuc]

    def _bildir() -> None:
        if parti_bitti is None:
            return
        try:
            parti_bitti({a.terim: sonuc[id(a)] for a in model_adaylari
                         if id(a) in sonuc})
        except Exception as exc:   # ara kayıt yardımcıdır; çeviriyi durdurmaz
            logger.debug("Kitap sözlüğü ara kaydı yazılamadı: %s", exc)

    def _cagir(metinler: List[str]) -> List[Optional[str]]:
        try:
            out = cevirmen.translate_batch_raw(metinler)
        except Exception as exc:
            if type(exc).__name__ == "BackendUnavailable":
                raise
            logger.warning("Kitap sözlüğü: terim çevirisi çağrısı başarısız "
                           "(%s); bu parti atlandı.", exc)
            return [None] * len(metinler)
        if not isinstance(out, list) or len(out) != len(metinler):
            return [None] * len(metinler)
        return out

    kayit: Dict[int, dict] = {}      # aday -> son cevabın kaydı (rapor)
    baglam_acik = baglam_denetimi_acik()
    cumle_cevirisi: Dict[int, List[str]] = {}   # aday -> cümle çevirisi

    def _karsiligi_isle(cikti, aday: TerimAdayi, baglamli: bool,
                        dil: str) -> Optional[str]:
        """Ham model cevabı -> sözlüğe yazılacak karşılık (ya da None):
        ayıkla, sözlük yazımına / biçimine getir, denetle."""
        h, neden, ham = _karsilik_coz(cikti, aday, baglamli, dil)
        duzeltmeler: List[str] = []
        if h:
            h, duzeltmeler = karsiligi_duzelt(h, aday, dil)
            neden = karsiligi_denetle(h, aday, dil) or ""
        if baglam_acik and baglamli:
            cumle = _baglam_cevirisi(cikti)
            if cumle:
                cumle_cevirisi[id(aday)] = _tr_belirtecler(cumle)
        if (h and not neden and baglam_acik and not aday.ozel_ad
                and h != aday.terim and id(aday) in cumle_cevirisi
                and not _hedef_gecer_mi(cumle_cevirisi[id(aday)],
                                        _tr_belirtecler(h))):
            neden = NEDEN_BAGLAM
        if not h or neden:
            kayit[id(aday)] = {"ham": ham, "neden": neden or NEDEN_BOS}
            return None
        kayit[id(aday)] = {"ham": ham, "duzeltmeler": duzeltmeler}
        return h

    toplam = len(model_adaylari)
    # Sayaç (arayüzün terim ilerlemesi, core.events): önceki kurulumdan
    # gelenler bitmiş sayılır; her parti sonunda gerçek sayı yazılır.
    biten = len(hazir)
    if hazir:
        logger.info("Kitap sözlüğü: %d/%d terim çevrildi.", biten, toplam)
    for parti in _parcalar(sorulacak, toplu_boyut):
        ciktilar = _cagir([_baglamli_metin(a) for a in parti])
        for a, c in zip(parti, ciktilar):
            h = _karsiligi_isle(c, a, True, kaynak_dil)
            if h:
                sonuc[id(a)] = h
        biten += len(parti)
        _bildir()
        logger.info("Kitap sözlüğü: %d/%d terim çevrildi.", biten, toplam)
    eksik = [a for a in sorulacak if id(a) not in sonuc]
    if eksik:
        for parti in _parcalar(eksik, toplu_boyut):
            ciktilar = _cagir([a.terim for a in parti])
            for a, c in zip(parti, ciktilar):
                h = _karsiligi_isle(c, a, False, kaynak_dil)
                if h:
                    sonuc[id(a)] = h
            _bildir()
    dusen = [a.terim for a in model_adaylari if id(a) not in sonuc]
    if dusen:
        logger.info("Kitap sözlüğü: %d adayın karşılığı alınamadı, sözlüğe "
                    "girmedi (%s).", len(dusen), ", ".join(dusen[:8]))
    for a in model_adaylari:
        k = kayit.get(id(a), {})
        if id(a) in sonuc:
            girdiler.append(SozlukGirdisi(a.terim, sonuc[id(a)],
                                          kaynak_turu=KAYNAK_MODEL))
            if rapor is not None:
                rapor.giris(a.terim, sonuc[id(a)], ham=k.get("ham", ""),
                            duzeltmeler=k.get("duzeltmeler", ()), aday=a)
        elif rapor is not None:
            rapor.elenen(a.terim, k.get("neden", NEDEN_BOS),
                         ham=k.get("ham", ""), aday=a)
    return girdiler


# ---------------------------------------------------------------------------
# B3 (2026-11-11): sözlüğün kimliği, yarım kurulumun ara kaydı, arayüzden
# düzenleme (doğrulama + atomik kayıt)
# ---------------------------------------------------------------------------

#: Sözlüğün kimlik kaydı (kitap klasöründe; sözlük dosyasının biçimine
#: dokunulmaz, TeX yolu TSV'yi aynen okur). Alanlar: ``kaynak_kimligi``
#: (kaynak dosyanın SHA-1'i; bilinmiyorsa gövdenin), ``tsv_sha1`` (sözlük
#: yazıldığı andaki içeriğin SHA-1'i: sonradan değiştiyse elle
#: düzenlenmiştir), ``olusturan``, ``terim``, ``tarih``.
SOZLUK_KIMLIK_ADI = "glossary_shared.kimlik.json"
#: Kimlikteki ``olusturan`` değerleri: model kurdu / kökeni bilinmiyor
#: (kullanıcı ya da TeX yolu koydu; elle yapılmış sayılır).
OLUSTURAN_MODEL = "model"
OLUSTURAN_BILINMIYOR = "bilinmiyor"
#: Kaynağı değişmiş, dokunulmamış sözlüğün kenara alındığı ad.
ONCEKI_SOZLUK_ADI = "glossary_shared.onceki.tsv"
#: Yarım kalan sözlük kurulumunun ara kaydının eki (TSV + "#" başlık satırı).
ARA_KAYIT_EKI = ".yarim"
_ARA_KIMLIK_ONEKI = "# kimlik: "
#: Kaynak kimliğinin okunduğu çıkarım kayıtları (translate_book
#: EXTRACTION_INFO_NAME ve 1_cikar'ın kitap.json'u; eşitliği
#: tests/test_B3_sozluk_onay.py denetler).
CIKARIM_KIMLIK_DOSYALARI = ("full_book.kaynak.json", "kitap.json")
#: Kaynak dosya bilinmediğinde gövde kimliğinin öneki.
GOVDE_KIMLIK_ONEKI = "govde:"


def _sha1_metin(metin: str) -> str:
    return hashlib.sha1((metin or "").encode("utf-8")).hexdigest()


def _dosya_sha1(yol) -> Optional[str]:
    try:
        return hashlib.sha1(Path(yol).read_bytes()).hexdigest()
    except OSError:
        return None


def _kullanilmayan_yol(yol: Path) -> Path:
    if not yol.exists():
        return yol
    for i in range(2, 1000):
        aday = yol.with_name(f"{yol.stem}.{i}{yol.suffix}")
        if not aday.exists():
            return aday
    return yol


def kitap_kaynak_kimligi(kitap_klasoru,
                         latex_govde: Optional[str] = None) -> Optional[str]:
    """Sözlüğün bağlandığı kaynak kimliği: çıkarımın kaynak dosyasının
    SHA-1'i (yeniden çıkarımda değişmez); bilinmiyorsa gövdenin SHA-1'i,
    gövde de verilmemişse None (karşılaştırma yapılmaz)."""
    klasor = Path(kitap_klasoru)
    for ad in CIKARIM_KIMLIK_DOSYALARI:
        try:
            veri = json.loads((klasor / ad).read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue
        sha1 = veri.get("source_sha1") if isinstance(veri, dict) else None
        if isinstance(sha1, str) and sha1.strip():
            return sha1.strip()
    if latex_govde is None:
        return None
    return GOVDE_KIMLIK_ONEKI + _sha1_metin(latex_govde)


def sozluk_kimligi_oku(kitap_klasoru) -> Optional[dict]:
    try:
        veri = json.loads((Path(kitap_klasoru) / SOZLUK_KIMLIK_ADI)
                          .read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    return veri if isinstance(veri, dict) else None


def sozluk_kimligi_yaz(kitap_klasoru, kaynak_kimligi: str, *,
                       olusturan: str = OLUSTURAN_MODEL) -> None:
    """Sözlüğün o anki içeriğini kaynağa bağla (atomik; yazılamazsa sessiz)."""
    klasor = Path(kitap_klasoru)
    yol = klasor / SOZLUK_DOSYA_ADI
    from datetime import datetime
    veri = {"kaynak_kimligi": kaynak_kimligi, "tsv_sha1": _dosya_sha1(yol),
            "olusturan": olusturan, "terim": len(tsv_oku(yol)),
            "tarih": datetime.now().isoformat(timespec="seconds")}
    hedef = klasor / SOZLUK_KIMLIK_ADI
    gecici = hedef.with_name(hedef.name + ".yaziliyor")
    try:
        gecici.write_text(json.dumps(veri, ensure_ascii=False, indent=2) + "\n",
                          encoding="utf-8")
        gecici.replace(hedef)
    except OSError as exc:
        logger.debug("Sözlük kimliği yazılamadı: %s", exc)


@dataclass
class SozlukDurumu:
    """Klasördeki sözlüğün kimlik denetimi (arayüz ve translate_book)."""

    var: bool
    kimlik: Optional[dict]
    #: Sözlük elle düzenlenmiş (ya da kökeni bilinmiyor) mu?
    duzenlenmis: bool
    #: Sözlük başka bir kaynak için mi hazırlanmış?
    baska_kaynak: bool

    @property
    def kenara_al(self) -> bool:
        """Başka kaynağın, dokunulmamış model sözlüğü: yeniden kurulur."""
        return self.var and self.baska_kaynak and not self.duzenlenmis

    @property
    def ileti(self) -> str:
        if not (self.var and self.baska_kaynak):
            return ""
        if self.duzenlenmis:
            return ("DİKKAT: Kitap sözlüğü (glossary_shared.tsv) başka bir kaynak "
                    "dosya için hazırlanmış ve elle düzenlenmiş; üzerine "
                    "yazılmadı, bu çeviride kullanılıyor. Bu kitaba ait değilse "
                    "dosyayı silin ya da yeniden adlandırın.")
        return ("Kitap sözlüğü (glossary_shared.tsv) başka bir kaynak dosya için "
                "hazırlanmış ve elle düzenlenmemiş.")


def sozluk_kimligini_denetle(kitap_klasoru, kaynak_kimligi: Optional[str]
                             ) -> SozlukDurumu:
    yol = Path(kitap_klasoru) / SOZLUK_DOSYA_ADI
    if not yol.is_file():
        return SozlukDurumu(False, None, False, False)
    kimlik = sozluk_kimligi_oku(kitap_klasoru)
    if kimlik is None:
        return SozlukDurumu(True, None, True, False)
    duzenlenmis = (kimlik.get("olusturan") != OLUSTURAN_MODEL
                   or kimlik.get("tsv_sha1") != _dosya_sha1(yol))
    kayitli = kimlik.get("kaynak_kimligi")
    baska = bool(kaynak_kimligi and kayitli and kayitli != kaynak_kimligi)
    return SozlukDurumu(True, kimlik, duzenlenmis, baska)


def ara_kayit_yolu(kitap_klasoru) -> Path:
    return Path(kitap_klasoru) / (SOZLUK_DOSYA_ADI + ARA_KAYIT_EKI)


def _ara_kayit_kimligi(latex_govde: str, kaynak_dil: str) -> str:
    """Ara kaydın geçerli olduğu kurulum: aynı gövde, aynı kaynak dil."""
    return f"{(kaynak_dil or 'en').lower()}:{_sha1_metin(latex_govde)}"


def ara_kayit_oku(yol, kimlik: str) -> Dict[str, str]:
    """Yarım kurulumun karşılıkları; başka kurulumunsa ya da yoksa boş."""
    p = Path(yol)
    try:
        ilk = p.read_text(encoding="utf-8").split("\n", 1)[0]
    except (OSError, UnicodeDecodeError):
        return {}
    if ilk.strip() != _ARA_KIMLIK_ONEKI + kimlik:
        return {}
    return {g.kaynak: g.hedef for g in tsv_oku(p)}


def ara_kayit_yaz(yol, kimlik: str, karsiliklar: Dict[str, str]) -> None:
    p = Path(yol)
    satirlar = [_ARA_KIMLIK_ONEKI + kimlik]
    for k, v in karsiliklar.items():
        k, v = _tsv_alani(k), _tsv_alani(v)
        if k and v:
            satirlar.append(f"{k}\t{v}")
    gecici = p.with_name(p.name + ".yaziliyor")
    gecici.write_text("\n".join(satirlar) + "\n", encoding="utf-8")
    gecici.replace(p)


def _ara_kaydi_sil(yol) -> None:
    try:
        Path(yol).unlink()
    except OSError:
        pass


#: Arayüz düzenlemesinin doğrulama iletileri.
DOGRULAMA_BOS_KAYNAK = "{satir}. satırda kaynak terim boş."
DOGRULAMA_BOS_HEDEF = "{satir}. satırda Türkçe karşılık boş ({kaynak})."
DOGRULAMA_TEKRAR = "{satir}. satırdaki terim ({kaynak}) {ilk}. satırda da var."


def sozluk_satirlarini_dogrula(satirlar: Iterable[Sequence]
                               ) -> Tuple[List[SozlukGirdisi], List[str]]:
    """Arayüzde düzenlenen satırları doğrula: ``(girdiler, hatalar)``.

    Satır: ``(kaynak, Türkçe[, not])``. Tamamen boş satır atlanır (silinmiş
    sayılır). Kaynak ya da karşılık boşsa, aynı kaynak terim (harf
    büyüklüğü farkı yok sayılarak) iki kez geçiyorsa hata. Sekme ve satır
    sonu boşluğa iner (TSV biçim bütünlüğü). Hata varsa dosya yazılmamalı.
    """
    girdiler: List[SozlukGirdisi] = []
    hatalar: List[str] = []
    ilk_satir: Dict[str, int] = {}
    for no, satir in enumerate(satirlar, start=1):
        alanlar = [_tsv_alani("" if a is None else str(a)) for a in satir]
        alanlar += [""] * (3 - len(alanlar))
        kaynak, hedef, not_ = alanlar[:3]
        if not kaynak and not hedef and not not_:
            continue
        if not kaynak:
            hatalar.append(DOGRULAMA_BOS_KAYNAK.format(satir=no))
            continue
        if not hedef:
            hatalar.append(DOGRULAMA_BOS_HEDEF.format(satir=no, kaynak=kaynak))
            continue
        anahtar = kaynak.lower()
        if anahtar in ilk_satir:
            hatalar.append(DOGRULAMA_TEKRAR.format(satir=no, kaynak=kaynak,
                                                   ilk=ilk_satir[anahtar]))
            continue
        ilk_satir[anahtar] = no
        girdiler.append(SozlukGirdisi(kaynak, hedef, not_))
    return girdiler, hatalar


def sozlugu_kaydet(kitap_klasoru, satirlar: Iterable[Sequence]) -> List[str]:
    """Arayüzde düzenlenen sözlüğü doğrula ve ATOMİK yaz; hata listesi döner
    (boşsa yazıldı). Hata varsa dosyaya dokunulmaz. Kimlik kaydına
    dokunulmaz: içerik değiştiği için sözlük artık "elle düzenlenmiş"
    sayılır ve sonraki çeviride ezilmez."""
    girdiler, hatalar = sozluk_satirlarini_dogrula(satirlar)
    if hatalar:
        return hatalar
    tsv_yaz(Path(kitap_klasoru) / SOZLUK_DOSYA_ADI, girdiler)
    return []


def kitap_sozlugu_hazirla(latex_govde: str, kaynak_dil: str, kitap_klasoru,
                          cevirmen_saglayici: Optional[Callable[[], object]] = None,
                          *, curated: Optional[Dict[str, str]] = None,
                          en_cok: int = ADAY_EN_COK,
                          kaynak_kimligi: Optional[str] = None) -> KitapSozlugu:
    """Kitabın sözlüğünü hazırla: klasörde ``glossary_shared.tsv`` varsa
    onu YÜKLE (kullanıcının / TeX yolu çevirmeninin / önceki koşunun
    sözlüğü önceliklidir, üzerine yazılmaz); yoksa çıkar, çevir, yaz.

    *cevirmen_saglayici*: çevirmeni döndüren çağrılabilir (tembel model
    yükleme; aday yoksa model hiç yüklenmez). Model kullanılamazsa ya da
    çeviri yarıda kalırsa dosya YAZILMAZ (sonraki koşu yeniden dener);
    o koşu için eldeki (curated) girdilerle devam edilir.

    B3 (2026-11-11, K8): terim çevirisi her parti sonunda ara kayda
    (``glossary_shared.tsv.yarim``; başında gövdenin kimliği) yazılır.
    Kurulum kesilirse (iptal, çökme) sonraki koşu AYNI gövdede bitmiş
    terimleri modele yeniden sormaz. Sözlük yazılınca ara kayıt silinir ve
    sözlüğün kimliği (:data:`SOZLUK_KIMLIK_ADI`) yazılır.
    """
    dil = (kaynak_dil or "en").lower()
    yol = Path(kitap_klasoru) / SOZLUK_DOSYA_ADI
    # A5 (2026-10-17): hangi kipte koşulduğu pipeline.log'a (sözlük-önce
    # A/B ölçümünün kanıtı; translate_book istem açıkken bu işlevi çeviriden
    # ÖNCE, kapalıyken SONRA çağırır).
    logger.info("Kitap sözlüğü kipi: %s", istem_kipi_aciklamasi())
    if baglam_denetimi_acik():
        logger.info("Kitap sözlüğü: bağlam denetimi AÇIK (%s): karşılık, "
                    "modelin cümle çevirisinde geçmiyorsa elenir.",
                    BAGLAM_DENETIMI_ORTAM_DEGISKENI)
    if kaynak_kimligi is None:
        kaynak_kimligi = kitap_kaynak_kimligi(kitap_klasoru, latex_govde)
    if yol.is_file():
        # B3 (2026-11-11): sözlük başka bir kaynak için hazırlanmışsa ve
        # kimse dokunmamışsa (modelin yazdığı hâliyle duruyorsa) kenara alınır
        # ve yeniden kurulur; elle düzenlenmişse EZİLMEZ, kullanılır ve
        # kullanıcı uyarılır.
        durum = sozluk_kimligini_denetle(kitap_klasoru, kaynak_kimligi)
        if durum.kenara_al:
            kenar = _kullanilmayan_yol(yol.with_name(ONCEKI_SOZLUK_ADI))
            try:
                yol.replace(kenar)
            except OSError as exc:
                logger.warning("Kitap sözlüğü kenara alınamadı (%s): %s", yol, exc)
            else:
                logger.warning(durum.ileti + " Eski sözlük %s adıyla saklandı; "
                               "sözlük yeniden kuruluyor.", kenar.name)
        else:
            if durum.ileti:
                logger.warning(durum.ileti)
            sozluk = KitapSozlugu.dosyadan_yukle(yol, dil)
            logger.info("Kitap sözlüğü dosyadan yüklendi: %s (%d terim).",
                        yol, len(sozluk))
            if durum.kimlik is None:
                # Kimliği olmayan (kullanıcının ya da TeX yolunun koyduğu, eski
                # sürümün yazdığı) sözlük: bundan sonra bu kaynağa bağlanır,
                # elle yapılmış sayılır (hiçbir zaman kendiliğinden kenara
                # alınmaz).
                sozluk_kimligi_yaz(kitap_klasoru, kaynak_kimligi,
                                   olusturan=OLUSTURAN_BILINMIYOR)
            return sozluk

    adaylar = aday_terimler(latex_govde, dil, en_cok=en_cok)
    girdiler: List[SozlukGirdisi] = []
    rapor = SozlukRaporu(dil)
    cur: Dict[str, str] = {}
    if dil == "en":
        cur = curated if curated is not None else curated_terimleri()
        girdiler.extend(kitaptaki_curated(latex_govde, cur))
        for g in girdiler:
            rapor.giris(g.kaynak, g.hedef, kaynak_turu=KAYNAK_CURATED)
        # Elle doğrulanmış terimin çekimli biçimi de adaydan düşer (aday
        # artık sözlük biçiminde; yüzey biçimleri de karşılaştırılır).
        alinan = {g.kaynak.lower() for g in girdiler}
        adaylar = [a for a in adaylar
                   if a.terim.lower() not in alinan
                   and not any(y.lower() in alinan for y, _n in a.yuzeyler)]
    # Gezegen adları modele sorulmaz: başka gezegenler de geçiyorsa karşılık
    # kesindir. Elle doğrulanmış giriş varsa o kalır.
    var_olan = {g.kaynak.lower() for g in girdiler}
    gezegenler = [g for g in gezegen_girisleri(latex_govde, dil)
                  if g.kaynak.lower() not in var_olan]
    if gezegenler:
        girdiler.extend(gezegenler)
        for g in gezegenler:
            rapor.giris(g.kaynak, g.hedef, kaynak_turu=KAYNAK_GEZEGEN)
        alinan_gezegen = {g.kaynak.lower() for g in gezegenler}
        adaylar = [a for a in adaylar if a.terim.lower() not in alinan_gezegen
                   and not any(y.lower() in alinan_gezegen
                               for y, _n in a.yuzeyler)]
    rapor.aday_sayisi = len(adaylar)
    logger.info("Kitap sözlüğü: %d aday terim (%s), %d curated terim, "
                "%d gezegen adı.", len(adaylar), dil,
                len(girdiler) - len(gezegenler), len(gezegenler))

    cevirmen = None
    if adaylar and cevirmen_saglayici is not None:
        try:
            cevirmen = cevirmen_saglayici()
        except Exception as exc:
            logger.warning("Kitap sözlüğü: çeviri modeli açılamadı (%s); "
                           "sözlük bu koşuda yazılmadı.", exc)
            return KitapSozlugu(girdiler, dil)
    ara_yol = ara_kayit_yolu(kitap_klasoru)
    ara_kimlik = _ara_kayit_kimligi(latex_govde, dil)
    onceki = ara_kayit_oku(ara_yol, ara_kimlik)
    try:
        girdiler.extend(terimleri_cevir(
            adaylar, cevirmen, dil, curated=cur, onceki=onceki,
            parti_bitti=lambda k: ara_kayit_yaz(ara_yol, ara_kimlik, k),
            rapor=rapor))
    except Exception as exc:
        logger.warning("Kitap sözlüğü: terim çevirisi yarıda kaldı (%s); "
                       "sözlük bu koşuda yazılmadı (bitmiş terimler ara "
                       "kayıtta, sonraki koşu modele yeniden sormaz).", exc)
        return KitapSozlugu(girdiler, dil)
    # C2 (2026-11-11, B-11): sözlüğün kendi içindeki çelişkiler elenir; elenen
    # terim "sözlükte yok" sayılır, rapora ve günlüğe yazılır. Anahtar terim
    # (başlıkta geçen ya da en sık tek sözcüklü aday) sözlükte kalır;
    # karşılığı değişen giriş raporda "turetme" alanıyla görünür.
    turetilenler: list = []
    anahtar = anahtar_terimler(adaylar, latex_govde, dil)
    girdiler, celisenler = sozluk_ici_tutarlilik(
        girdiler, dil,
        anahtar_terimler=anahtar if ANAHTAR_TERIM_CELISKIDE_KALIR else None,
        turetilenler=turetilenler)
    for g, eski, etiket, aciklama in turetilenler:
        rapor.girisi_turet(g.kaynak, g.hedef, eski, etiket, aciklama)
    for g, neden, aciklama in celisenler:
        rapor.girisi_ele(g.kaynak, neden, aciklama)
    rapor.anahtar_terimleri_isle(anahtar)
    rapor.gunluge_yaz()
    sozluk = KitapSozlugu(girdiler, dil)
    if len(sozluk):
        # A5 (2026-10-17): terim çevirisi dakikalar sürebilir; bu arada
        # kullanıcı (ya da TeX yolu) dosyayı koyduysa ÜZERİNE YAZILMAZ —
        # kullanıcının sözlüğü önceliklidir ve yüklenir.
        try:
            yazildi = tsv_yaz(yol, sozluk.girdiler, uzerine_yazma=False)
        except OSError as exc:
            logger.warning("Kitap sözlüğü yazılamadı (%s): %s", yol, exc)
        else:
            if yazildi:
                logger.info("Kitap sözlüğü yazıldı: %s (%d terim).", yol,
                            len(sozluk))
                _ara_kaydi_sil(ara_yol)
                sozluk_kimligi_yaz(kitap_klasoru, kaynak_kimligi,
                                   olusturan=OLUSTURAN_MODEL)
                rapor.yaz(kitap_klasoru)
            else:
                logger.warning("Kitap sözlüğü %s terim çevirisi sürerken "
                               "oluşturulmuş; üzerine yazılmadı, o dosya "
                               "yüklendi (kullanıcı sözlüğü önceliklidir).",
                               yol)
                return KitapSozlugu.dosyadan_yukle(yol, dil)
    return sozluk


# ---------------------------------------------------------------------------
# Tutarlılık denetimi (3c) — QC uyarısı, otomatik değiştirme YOK
# ---------------------------------------------------------------------------

@dataclass
class TutarlilikBulgusu:
    """Bir sözlük teriminin çeviride farklı karşılıklarla geçmesi."""

    kaynak: str
    hedef: str
    kaynak_paragraf: int     # kaynakta terimin geçtiği (hizalanan) paragraf
    uyumlu: int              # çeviride sözlük karşılığının geçtiği
    farkli: int              # karşılığın da, özgün terimin de geçmediği
    ilk_satir: int           # çeviride ilk "farklı" paragrafın ilk satırı
    ornek: str = ""          # o paragraftan kısa kesit
    benzer: str = ""         # karşılığa benzeyen sözcük (olası farklı karşılık)


def _paragraf_araliklari(satirlar: Sequence[str]) -> List[Tuple[int, int]]:
    """Boş satırla ayrılmış paragrafların ``(ilk, son+1)`` satır dizinleri."""
    out: List[Tuple[int, int]] = []
    bas = None
    for i, s in enumerate(satirlar):
        if s.strip():
            if bas is None:
                bas = i
        elif bas is not None:
            out.append((bas, i))
            bas = None
    if bas is not None:
        out.append((bas, len(satirlar)))
    return out


def _temiz_paragraflar(govde: str) -> Tuple[List[Tuple[int, int]], List[str],
                                            List[str]]:
    """``(aralıklar, ham satırlar, temiz satırlar)`` — temizlik satır hizalı."""
    ham = (govde or "").split("\n")
    temiz = govdeyi_temizle(govde or "").split("\n")
    if len(temiz) != len(ham):  # pragma: no cover - temizlik hizayı korur
        temiz = [govdeyi_temizle(s) for s in ham]
    return _paragraf_araliklari(ham), ham, temiz


_YUMUSAMA = {"p": "b", "ç": "c", "t": "d", "k": "ğ"}


def _hedef_gecer_mi(tr_tokens: Sequence[str], hedef_tokens: Sequence[str]) -> bool:
    """Türkçe sözcük dizisinde sözlük karşılığı geçiyor mu? (çekim toleranslı)

    Son sözcük ekli olabilir ("anomali" -> "anomalisi", "kitap" ->
    "kitabı": ünsüz yumuşaması); önceki sözcükler birebir.
    """
    n = len(hedef_tokens)
    if not n or len(tr_tokens) < n:
        return False
    son = hedef_tokens[-1]
    kokler = [son]
    if son and son[-1] in _YUMUSAMA:
        kokler.append(son[:-1] + _YUMUSAMA[son[-1]])
        if son[-1] == "k":
            kokler.append(son[:-1] + "g")  # "renk" -> "rengi"
    bas = list(hedef_tokens[:-1])
    for i in range(len(tr_tokens) - n + 1):
        if list(tr_tokens[i:i + n - 1]) != bas:
            continue
        if tr_tokens[i + n - 1].startswith(tuple(kokler)):
            return True
    return False


def _tr_belirtecler(metin: str) -> List[str]:
    return [_tr_kucuk(t) for t in _SOZCUK_RE.findall(metin or "")]


def _benzer_sozcuk(tokens: Sequence[str], hedef: str) -> str:
    """Paragrafta karşılığa en çok benzeyen sözcük (oran eşiği üstünde)."""
    import difflib
    en_iyi, oran_iyi = "", 0.0
    h = _tr_kucuk(hedef)
    for w in dict.fromkeys(tokens):
        if len(w) < 3 or w.startswith(h):
            continue
        oran = difflib.SequenceMatcher(None, h, w[:len(h) + 4]).ratio()
        if oran > oran_iyi:
            en_iyi, oran_iyi = w, oran
    return en_iyi if oran_iyi >= BENZER_EN_AZ_ORAN else ""


def tutarlilik_bulgulari(sozluk: "KitapSozlugu", kaynak_govde: str,
                         ceviri_govde: str) -> List[TutarlilikBulgusu]:
    """Kitap sözlüğüne göre terim tutarlılığı (QC uyarısı; değiştirme YOK).

    Kaynakta terimin geçtiği her paragraf, çevirideki karşılık paragrafla
    eşlenir (paragraf sayıları eşitse sırayla; değilse oranla ve
    ±:data:`HIZALAMA_PENCERESI` komşuyla). Eşlenen paragrafta sözlük
    karşılığı (Türkçe çekim toleranslı) varsa "uyumlu"; ne karşılık ne de
    özgün terim varsa "farklı" sayılır (özgün dilde kalan terim "çevrilmemiş"
    denetimlerinin ve verify_terms'in işidir, burada sayılmaz).

    Bulgu: terim en az iki paragrafta geçiyor ve en az bir "farklı" var —
    ya bazı yerlerde sözlük karşılığı bazı yerlerde başka karşılık (mt okuma
    MT-36: "anomaly" -> "anormallik" ×6, "anomali" ×1) ya da karşılık hiç
    kullanılmamış (en az iki farklı geçiş). Sıra: farklı sayısı azalan.
    """
    if sozluk is None or not len(sozluk) or not kaynak_govde or not ceviri_govde:
        return []
    girdiler = [g for g in sozluk.girdiler
                if _tr_kucuk(g.kaynak) != _tr_kucuk(g.hedef)]
    if not girdiler:
        return []
    k_ara, _k_ham, k_temiz = _temiz_paragraflar(kaynak_govde)
    t_ara, t_ham, t_temiz = _temiz_paragraflar(ceviri_govde)
    if not k_ara or not t_ara:
        return []
    alt = KitapSozlugu(girdiler, sozluk.kaynak_dil)
    hedef_tok = {id(g): _tr_belirtecler(g.hedef) for g in alt.girdiler}
    kaynak_tok = {id(g): _tr_belirtecler(g.kaynak) for g in alt.girdiler}

    def _tr_paragraf(j: int) -> str:
        a, b = t_ara[j]
        return "\n".join(t_temiz[a:b])

    t_tok_onbellek: Dict[int, List[str]] = {}

    buyuk_i_var = alt._buyuk_i_dagarcigi()[2]

    def _t_tok(j: int) -> List[str]:
        if j not in t_tok_onbellek:
            metin = _tr_paragraf(j)
            if buyuk_i_var and "I" in metin:
                # Karşılığın "İ" yerine "I" ile büyütülmüş yazımı ("Iyon
                # Akımı") başka karşılık değildir: yazım kusurudur, sözlük
                # geçişi onarır; burada "farklı karşılık" sayılmaz.
                metin = _BUYUK_I_SOZCUK_RE.sub(
                    lambda m: alt._buyuk_i_duzelt(m.group(0)) or m.group(0),
                    metin)
            t_tok_onbellek[j] = _tr_belirtecler(metin)
        return t_tok_onbellek[j]

    esit = len(k_ara) == len(t_ara)
    oran = len(t_ara) / len(k_ara)
    sayac: Dict[int, List[int]] = {}      # id -> [paragraf, uyumlu, farklı]
    ilk_farkli: Dict[int, int] = {}       # id -> çeviri paragraf dizini
    for i, (a, b) in enumerate(k_ara):
        k_metin = "\n".join(k_temiz[a:b])
        gecen = alt._gecen_girdiler(k_metin)
        if not gecen:
            continue
        if esit:
            adaylar_j = [i]
            merkez = i
        else:
            merkez = min(len(t_ara) - 1, int(round(i * oran)))
            adaylar_j = [j for j in range(merkez - HIZALAMA_PENCERESI,
                                          merkez + HIZALAMA_PENCERESI + 1)
                         if 0 <= j < len(t_ara)]
        toks = [w for j in adaylar_j for w in _t_tok(j)]
        for g in gecen:
            s = sayac.setdefault(id(g), [0, 0, 0])
            s[0] += 1
            if _hedef_gecer_mi(toks, hedef_tok[id(g)]):
                s[1] += 1
            elif _hedef_gecer_mi(toks, kaynak_tok[id(g)]):
                continue  # özgün dilde kalmış: başka denetimin işi
            else:
                s[2] += 1
                ilk_farkli.setdefault(id(g), merkez)

    bulgular: List[TutarlilikBulgusu] = []
    for g in alt.girdiler:
        s = sayac.get(id(g))
        if not s:
            continue
        paragraf, uyumlu, farkli = s
        if paragraf < 2 or farkli < 1 or (uyumlu == 0 and farkli < 2):
            continue
        j = ilk_farkli[id(g)]
        a, b = t_ara[j]
        ornek = " ".join(" ".join(t_ham[a:b]).split())[:120]
        benzer = ""
        if len(hedef_tok[id(g)]) == 1:
            benzer = _benzer_sozcuk(_t_tok(j), g.hedef)
        bulgular.append(TutarlilikBulgusu(
            kaynak=g.kaynak, hedef=g.hedef, kaynak_paragraf=paragraf,
            uyumlu=uyumlu, farkli=farkli, ilk_satir=a + 1, ornek=ornek,
            benzer=benzer,
        ))
    bulgular.sort(key=lambda b: (-b.farkli, b.kaynak.lower()))
    return bulgular


def bulgu_iletisi(b: TutarlilikBulgusu) -> str:
    """QC raporu için Türkçe ileti."""
    ileti = (f"Terim tutarsızlığı (kitap sözlüğü): '{b.kaynak}' sözlükte "
             f"'{b.hedef}'; {b.farkli} paragrafta farklı karşılık")
    if b.uyumlu:
        ileti += f", {b.uyumlu} paragrafta sözlükteki karşılık"
    if b.benzer:
        ileti += f" (ör. '{b.benzer}')"
    return ileti


# ---------------------------------------------------------------------------
# Genel sözlükle çelişki: kitap sözlüğü önceliklidir (KARAR 25)
# ---------------------------------------------------------------------------
# glossary/curated.json'un QC kuralları (yanlış karşılık listesi, beklenen
# karşılık) kaynaktan bağımsız tarar: Türkçe metinde "jeton" geçtiği her
# yerde "token -> belirteç" kuralı ihlal sayılır. Kitabın sözlüğü o terim
# için başka bir karşılık seçmişse (ör. "token -> jeton (token)") genel
# kural o kitapta uygulanmaz. Yalnız ÇELİŞKİ kalkar: kitabın
# seçmediği yanlış karşılık bulunmaya devam eder.

_PARANTEZ_RE = re.compile(r"\(([^()]*)\)")


def _alan_bicimleri(alan: str) -> List[str]:
    """Sözlük alanının ayrı biçimleri: parantezsiz hâl, parantez içi ve "/"
    ile ayrılan seçenekler ("jeton (token)" -> "jeton", "token";
    "sahteleme / sahtelemek" -> "sahteleme", "sahtelemek")."""
    out: List[str] = []
    for parca in [_PARANTEZ_RE.sub(" ", alan or ""),
                  *_PARANTEZ_RE.findall(alan or "")]:
        for secenek in parca.split("/"):
            secenek = " ".join(secenek.split())
            if secenek and secenek not in out:
                out.append(secenek)
    return out


#: Türemiş terimin ("tokenization") tabanı sayılacak en kısa giriş (harf):
#: kısa sözcük başka sözcüğün başına rastlantıyla denk gelir ("mass" /
#: "massage").
TURETME_TABANI_EN_AZ_HARF = 5
#: Aynı kökten iki Türkçe karşılığın ortak baş harf sayısı ("dönüşüm" /
#: "dönüştürücü").
TURETME_ORTAK_BAS_HARF = 4


class KarsilikSecimleri:
    """Kitap sözlüğünün seçtiği Türkçe karşılıklar (QC: genel sözlük
    kuralıyla çelişki denetimi; sözlüğe dokunmaz).

    Eşleşme Türkçe küçük harfle ve çekim toleransıyla yapılır
    (:func:`_hedef_gecer_mi`: son sözcük ek alabilir, ünsüz yumuşaması).
    """

    def __init__(self, sozluk: Iterable[SozlukGirdisi],
                 kaynak_dil: Optional[str] = None):
        self.kaynak_dil = (kaynak_dil or getattr(sozluk, "kaynak_dil", "en")
                           or "en").lower()
        #: Bütün karşılık biçimleri (belirteç dizileri, tekrarsız).
        self._hedefler: List[Tuple[str, ...]] = []
        #: Kaynak terimin sayım kökü -> o girdinin karşılık biçimleri.
        self._terimler: Dict[Tuple[str, ...], List[Tuple[str, ...]]] = {}
        for g in sozluk:
            bicimler = [b for b in (tuple(_tr_belirtecler(h))
                                    for h in _alan_bicimleri(g.hedef)) if b]
            for b in bicimler:
                if b not in self._hedefler:
                    self._hedefler.append(b)
            for k in _alan_bicimleri(g.kaynak):
                kok = self._kok(k)
                if kok:
                    self._terimler.setdefault(kok, []).extend(bicimler)

    def __bool__(self) -> bool:
        return bool(self._hedefler)

    def _kok(self, terim: str) -> Tuple[str, ...]:
        return tuple(_sayim_koku(t, self.kaynak_dil) for t in _belirtecler(terim))

    @staticmethod
    def _eslesir(ifade: Sequence[str], bicim: Sequence[str],
                 ekli_icerik: bool = False) -> bool:
        # (a) ifade biçimin içinde TAM sözcüklerle geçer ("jeton" <- "jeton
        #     (token)"); ekli_icerik=True ise son sözcüğü ekli de olabilir
        #     ("belirteç" <- "erişim belirteci").
        # (b) ifade biçimin çekimli hâlidir: aynı sözcük sayısı, son sözcük
        #     ek alır ("jetonlar" <- "jeton", "nozulun" <- "nozul").
        # Daha uzun ifade, içindeki tek sözcük seçildi diye eşleşmez ("ses"
        # seçimi "alt ses"i kapsamaz).
        n = len(ifade)
        if ekli_icerik:
            if _hedef_gecer_mi(bicim, ifade):
                return True
        elif any(tuple(bicim[i:i + n]) == tuple(ifade)
                 for i in range(len(bicim) - n + 1)):
            return True
        return n == len(bicim) and _hedef_gecer_mi(ifade, bicim)

    def secili_mi(self, ifade: str) -> bool:
        """Kitap *ifade*yi (Türkçe) bir terimin karşılığı olarak seçmiş mi?

        Seçim: karşılık biçiminde tam sözcüklerle geçmesi ya da biçimin
        çekimli hâli olması. "access token -> erişim jetonu" seçimi tek
        başına "jeton"u kapsamaz (metindeki "erişim jetonu" zaten "jeton"
        kuralına takılmaz; tek başına "jeton" kitabın seçimi değildir).
        """
        toks = _tr_belirtecler(ifade)
        return bool(toks) and any(self._eslesir(toks, b) for b in self._hedefler)

    def desen_secili_mi(self, desen: "re.Pattern[str]") -> bool:
        """Kitabın seçtiği bir karşılık *desen*e uyuyor mu? (koddaki sabit
        "bilinen yanlış çeviri" desenleri için)"""
        return any(desen.search(" ".join(b)) for b in self._hedefler)

    def celisir_mi(self, terim: str, beklenen: str) -> bool:
        """Kitap kaynak dildeki *terim*i tanımlıyor ve seçtiği karşılık genel
        sözlüğün *beklenen* karşılığı DEĞİL mi? (çelişki yoksa False)

        Terimin kendisi kitapta yoksa türediği tek sözcüklü giriş geçerlidir:
        kitap "token" için "jeton" seçtiyse genel sözlüğün "tokenization" ->
        "belirteçleme" kuralı da kitabın seçimiyle çelişir."""
        kok = self._kok(terim)
        secilenler = self._terimler.get(kok)
        bek = _tr_belirtecler(beklenen)
        if not bek:
            return False
        if not secilenler:
            return self._turetme_celisir(kok, bek)
        return not any(self._eslesir(bek, b, ekli_icerik=True)
                       for b in secilenler)

    def alt_terimi_celisir_mi(self, terim: str, beklenen: str) -> bool:
        """Çok sözcüklü *terim*in içinde kitabın tanımladığı bir terim geçiyor
        ama *beklenen* karşılık kitabın o terime seçtiği karşılığı taşımıyor
        mu? (genel başlık sözlüğünün "Thrust Coefficient" -> "İtki Katsayısı"
        girişi, kitapta "thrust" -> "itme kuvveti" iken)"""
        kok, bek = self._kok(terim), _tr_belirtecler(beklenen)
        return bool(bek) and any(
            len(k) < len(kok) and _alt_dizi_mi(k, kok)
            and not any(_hedef_gecer_mi(bek, b) for b in bicimler)
            for k, bicimler in self._terimler.items())

    def _turetme_celisir(self, kok: Sequence[str], bek: Sequence[str]) -> bool:
        """Tek sözcüklü terim, kitaptaki tek sözcüklü bir girişten türemiş
        (onunla başlıyor; en uzunu) ve beklenen karşılığın başı o girişin
        karşılığıyla ortak değil mi? ("orbital" -> "yörüngesel", kitapta
        "orbit" -> "yörünge": ortak, çelişki yok)"""
        if len(kok) != 1 or len(bek) != 1:
            return False
        tabanlar = [k for k in self._terimler
                    if len(k) == 1 and len(k[0]) >= TURETME_TABANI_EN_AZ_HARF
                    and len(k[0]) < len(kok[0]) and kok[0].startswith(k[0])]
        if not tabanlar:
            return False
        bicimler = [b for b in self._terimler[max(tabanlar,
                                                  key=lambda k: len(k[0]))]
                    if len(b) == 1]
        return bool(bicimler) and not any(
            len(os.path.commonprefix([b[0], bek[0]])) >= TURETME_ORTAK_BAS_HARF
            for b in bicimler)
