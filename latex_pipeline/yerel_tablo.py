"""C1 (11 Kasım 2026, dalga C; okuma bulgusu B-17): tablo hücrelerinin
çevirisinde modelden bağımsız yardımcılar.

Olgular (11 Kasım ölçümü):

* Rusça tablonun BÜTÜN hücreleri kaynak dilde kaldı. Kök neden model değil:
  "birim / simge hücresi" ölçütü yalnız Latin harfli sözcük arıyordu; Kiril
  hücre ("Кислород + керосин") birim sayılıp modele HİÇ gitmedi.
* ``\\textbf{shape}`` başlık hücresi "salt LaTeX komutu" sayılıp atlandı.
* "ρ in kg/m³" başlığında 3+ harfli sözcük yok: hücre birim sayıldı, "in"
  bağlacı kaynak dilde kaldı.
* Model kısa hücreyi olduğu gibi döndürdüğünde bunu gören yoktu (tek istek,
  denetim yok, günlükte "Translated tabular content").

Buradaki işlevler model ÇAĞIRMAZ; çağrıları ``latex_pipeline.translator``
yapar:

* :func:`birim_gorunumlu` — hücre yalnız birim / simge / sayı mı (her
  alfabede).
* :func:`kabuk_ayir` — tek vurgu kabuğuna sarılı hücrenin içi.
* :func:`birim_baglacini_cevir` — "ρ in kg/m³" → "ρ (kg/m³)".
* :func:`hucre_durumu` — çevrilen hücre kaynak dilde mi kaldı.
* :func:`yarim_ceviri` — hücrenin bir bölümü çevrilmiş, kalanı kaynak dilde.
* :func:`icindekiler_numaralari` — içindekiler tablosundaki bölüm numarası
  hücreleri ("4.1"; ondalık sayı değildir).
"""
from __future__ import annotations

import re
from typing import Callable, List, Optional, Sequence, Set, Tuple

from latex_pipeline import yerel_kurtarma as _kurtarma

# Kurtarılamayan hücrenin özgün dilde kalma nedeni (kept_source_list "neden"
# alanı; ``ozgun_dilde_kalanlar.json``).
TABLO_HUCRESI_NEDENI = "tablo hücresi kaynak dilde kaldı"
# Kaynak dilde kalan hücre için modele giden EN ÇOK ek deneme. Hücreler kısa
# ve çoktur (bir tabloda onlarca); iki deneme farklı iki yol demektir (başlık
# kipi: "çevirisi zorunlu, kaynağı yineleme" talimatı; sonra bellek atlanarak
# düz tekrar). Daha fazlası aynı girdiyi yineler.
TABLO_HUCRE_DENEME_BUTCESI = 2

HUCRE_TAMAM = "tamam"
HUCRE_KAYNAK_DILDE = "kaynak_dilde"
# Kaynakla aynı dönen, işlev sözcüksüz 1–2 sözcüklü hücre: özel ad / iki
# dilde aynı yazılan sözcük ("Beton") olabilir; küçük harfle başlıyorsa
# cins addır ("shape"), bir kez başlık kipinde yeniden denenir. Tutmazsa
# kaynak kalır ve SAYILMAZ (yanlış alarm olmasın).
HUCRE_SUPHELI_YANKI = "supheli_yanki"

# "Sözcük": 3+ harflik, ünlü taşıyan harf dizisi (her alfabe). Ünlüsüz ya da
# 1–2 harfli dizi birim / simgedir ("kg", "км", "Hz", "ρ").
_SOZCUK_RE = re.compile(r"[^\W\d_]{3,}")
_UNLULER = frozenset(
    "aeiouyAEIOUY"
    "àáâãäåæèéêëìíîïòóôõöøœùúûüýÿÀÁÂÃÄÅÆÈÉÊËÌÍÎÏÒÓÔÕÖØŒÙÚÛÜÝ"
    "ıİ"
    "аеёиоуыэюяАЕЁИОУЫЭЮЯіїєІЇЄ")
_KIRIL_RE = re.compile(r"[\u0400-\u052F]")
_YUNAN_RE = re.compile(r"[\u0370-\u03FF\u1F00-\u1FFF]")
_YER_TUTUCU_RE = re.compile(r"<<(?:LATEX|CMD)_\d+>>")
_MAT_KOMUT_RE = re.compile(r"\$[^$]*\$|\\[A-Za-z@]+\*?")
# Kaynak dilin alfabesi Latin değilse (Türkçe çıktıda o alfabeden sözcük
# kalmamalı): dil kodu → o alfabenin harf deseni.
_YABANCI_ALFABE = {"ru": _KIRIL_RE}


def _sozcukler(text: str):
    cleaned = _YER_TUTUCU_RE.sub(" ", text or "")
    cleaned = _MAT_KOMUT_RE.sub(" ", cleaned)
    for w in _SOZCUK_RE.findall(cleaned):
        if _YUNAN_RE.search(w):
            continue                          # Yunan harf dizisi simgedir
        if any(c in _UNLULER for c in w):
            yield w


def birim_gorunumlu(text: str) -> bool:
    """Hücre yalnız birim / simge / sayı mı (çevrilecek sözcük yok)?

    Ölçüt alfabeden bağımsızdır: ünlü taşıyan 3+ harfli bir sözcük yoksa
    hücre birim görünümlüdür ("km3 −2 s", "kg/m³", "км/с", "ρ"); "Sun",
    "Moon", "Кислород" çevrilmeye gider. Komut adı, satır içi matematik ve
    yer tutucu sözcük sayılmaz."""
    return next(_sozcukler(text), None) is None


# Tek vurgu kabuğuna sarılı hücre: \textbf{…}, \textit{…}, \emph{…},
# \textsc{…}, \underline{…} (içi ayraçsız).
_KABUK_RE = re.compile(
    r"(\s*\\(?:textbf|textit|emph|textsc|underline)\{)([^{}]*)(\}\s*)")


def kabuk_ayir(cell: str) -> Optional[Tuple[str, str, str]]:
    """Hücre tek bir vurgu kabuğuysa ``(ön, iç, art)`` (``ön + iç + art ==
    cell`` birebir) ve içi çevrilecek sözcük taşıyorsa; değilse None."""
    m = _KABUK_RE.fullmatch(cell or "")
    if m is None or birim_gorunumlu(m.group(2)):
        return None
    return m.group(1), m.group(2), m.group(3)


# Nicelik ile birimi bağlayan sözcük ("ρ in kg/m³"): dil → bağlaç.
BIRIM_BAGLACLARI = {"en": "in", "de": "in", "it": "in", "fr": "en",
                    "es": "en", "ru": "в"}
# Birim sayılan simgeler (SI ve yaygın türevler; önek ayrıca denenir).
BIRIM_SIMGELERI = frozenset({
    "m", "g", "s", "K", "A", "N", "J", "W", "V", "T", "L", "l", "h", "t",
    "Pa", "Hz", "mol", "cd", "rad", "sr", "bar", "min", "eV", "Ω", "°C",
    "°F", "°", "%", "dB", "C", "F", "H", "S", "Wb", "lm", "lx", "Bq", "Gy",
    "Sv", "kat", "d", "a", "atm", "cal", "kcal", "Wh", "Ah", "rpm", "ppm",
})
_BIRIM_ONEKLERI = ("", "k", "M", "G", "T", "m", "c", "d", "h", "μ", "µ", "n",
                   "p", "da")
_BIRIM_PARCA_RE = re.compile(r"[^\s·⋅*/()\[\]]+")
_UST_RE = re.compile(r"(?:\^\{?[-−]?\d+\}?|[⁻⁰¹²³⁴⁵⁶⁷⁸⁹]+|[-−]?\d+)\Z")


def _birim_mi(text: str) -> bool:
    """*text* yalnız birim simgelerinden mi oluşuyor ("kg/m³", "W/(m K)",
    "kg/$m^{3}$", "m s^-2")?"""
    s = re.sub(r"\$([^$]*)\$", r"\1", text or "")
    s = re.sub(r"\\(?:mathrm|text|textsuperscript)\s*\{([^{}]*)\}", r"\1", s)
    s = s.replace("{", "").replace("}", "")
    parts = _BIRIM_PARCA_RE.findall(s)
    if not parts:
        return False
    for part in parts:
        core = _UST_RE.sub("", part)
        if not core:
            continue                          # salt üs / sayı
        if not any(core[len(p):] in BIRIM_SIMGELERI
                   for p in _BIRIM_ONEKLERI if core.startswith(p)):
            return False
    return True


def birim_baglacini_cevir(cell: str, source_lang: str = "en") -> Optional[str]:
    """"NİCELİK bağlaç BİRİM" hücresini Türkçe tablo başlığı biçimine çevir
    ("ρ in kg/m³" → "ρ (kg/m³)"); kalıba uymuyorsa None.

    Koşullar: nicelik sözcük taşımayan bir simgedir (harf, matematik ya da
    yer tutucu içerir; salt sayı değildir), birim yalnız birim
    simgelerinden oluşur. Sözcük taşıyan hücre ("Dichte ρ in kg/m³") modele
    gider. Baştaki / sondaki boşluk korunur."""
    word = BIRIM_BAGLACLARI.get(source_lang or "en")
    if not word or not cell or not cell.strip():
        return None
    m = re.fullmatch(r"(\s*)(\S(?:.*?\S)?)\s+" + re.escape(word)
                     + r"\s+(\S(?:.*\S)?)(\s*)", cell, re.S)
    if m is None:
        return None
    lead, quantity, unit, trail = m.groups()
    if not birim_gorunumlu(quantity) or not _birim_mi(unit):
        return None
    if not re.search(r"[^\W\d_]|\$|<<", quantity):
        return None
    return lead + quantity + " (" + unit + ")" + trail


# Yarım çeviri ölçütü: çıktıda kaynağın bu kadar ARDIŞIK sözcüğü aynen duruyor
# ve en az biri kaynakta küçük harfle başlıyor ("practical considerations",
# "Interplanetary trajectories"). Tek sözcük iki dilde aynı yazılabilir
# ("model", "film"); hepsi büyük harfle başlayan dizi özel addır ("Monte
# Carlo").
YARIM_CEVIRI_ARDISIK = 2
# Daha uzun hücre düzyazıdır (kaynakça satırı, kitap adı taşıyan açıklama):
# içinde özgün dilde ad geçmesi olağandır, onu cümle dedektörü değerlendirir.
YARIM_CEVIRI_EN_COK_SOZCUK = 12
# Ayraç içindeki özgün terim aranırken bundan kısa sözcük ("ing.", "to") kanıt
# sayılmaz.
AYRAC_ICI_SOZCUK_EN_AZ_HARF = 4
_HARF_DIZISI_RE = re.compile(r"[^\W\d_]+")
_AYRAC_ICI_RE = re.compile(r"\(([^()]*)\)")
# Metin olmayan komut argümanı (etiket, atıf, adres).
_ARGUMAN_RE = re.compile(
    r"\\(?:label|(?:eq|page|auto|c)?ref|cite\w*|url|includegraphics)\*?"
    r"(?:\[[^\]]*\])?\{[^{}]*\}")
_ROMA_RE = re.compile(r"[ivxlcdm]+")
# Türkçede de aynen yazılan Latince kalıplar ("ex post tercihler").
LATINCE_KALIPLAR = frozenset({
    ("a", "priori"), ("a", "posteriori"), ("ad", "hoc"), ("de", "facto"),
    ("ex", "ante"), ("ex", "post"), ("in", "situ"), ("in", "vitro"),
    ("in", "vivo"), ("per", "se"), ("vice", "versa")})


# İngilizce metinde yalnız özel adın içinde geçen küçük harfli ad parçacıkları
# ("van der Waals", "de Broglie", "Leonardo da Vinci"): Türkçede de aynen
# yazılır, kalıntı kanıtı değildir. Öteki kaynak dillerde bunlar işlev
# sözcüğüdür; orada muaf tutulmaz.
AD_PARCACIKLARI = frozenset({
    "van", "von", "der", "den", "de", "da", "di", "du", "del", "della", "la",
    "le", "ter", "ten", "zu", "ibn", "bin", "al", "el"})


def _ad_parcacigi_siralari(src: Sequence[str], lang: str) -> Set[int]:
    """Kişi adının küçük harfli parçacıklarının sırası ("van der Waals", "de
    Broglie"). Parçacık kaynak dilin işlev sözcüğüyse (Fransızca "de", Almanca
    "der") ancak ad kanıtıyla sayılır: önünde o dile yabancı bir parçacık
    vardır ya da cins adları küçük harfle yazan dilde büyük harfli sözcük
    izler. Almanca "von Druck" / "von Neumann" ayırt edilemez, sayılmaz."""
    islev = _kurtarma._islev_sozcukleri(lang)
    out: Set[int] = set()
    for k, w in enumerate(src):
        if w in AD_PARCACIKLARI and (
                w not in islev or (k - 1) in out
                or (lang != "de" and src[k + 1:k + 2]
                    and src[k + 1][:1].isupper())):
            out.add(k)
    return out


# Çeviride kalırsa cümlenin o bölümü çevrilmemiştir ("(Giriş to) …", "Elements
# of Roket itkisi"). İçerik sözcüğü ise teknik ad olarak bilerek kalabilir
# ("Transformer encoder katmanları").
_ISLEV_SOZCUKLERI = frozenset({
    "a", "an", "the", "of", "to", "and", "or", "in", "on", "at", "by", "for",
    "from", "with", "as", "is", "are", "be", "into", "through", "between",
    "under", "over", "per", "via", "its", "their", "this", "that", "which",
    "than", "versus", "see", "while", "if"})
# Programlama deyimi: "Python for loop" -> "Python for döngüsü".
_KOD_DEYIMLERI = frozenset({"for", "while", "if"})
_KOD_DEYIMI_ADLARI = frozenset({
    "loop", "loops", "statement", "statements", "block", "blocks", "clause",
    "clauses", "expression", "expressions"})
# Bu kadar sözcüğü art arda, içerik sözcükleri büyük harfle duran parça özgün
# dilinde bırakılmış eser adıdır ("The Biology of Humans at Our Best").
_ESER_ADI_EN_AZ_SOZCUK = 5


def _ingilizce_kalinti(src: Sequence[str], out: Sequence[str],
                       sayilmaz: Set[int]) -> bool:
    """İngilizce kaynağın çeviride art arda duran sözcükleri çevrilmemiş
    kalıntı mı? Kanıt: aralarında işlev sözcüğü ya da en az iki küçük harfli
    içerik sözcüğü."""
    low = [w.lower() for w in src]
    k = 0
    while k < len(src):
        uzun = max((next((n for n in range(min(len(src) - k, len(out) - j))
                          if low[k + n] != out[j + n]),
                         min(len(src) - k, len(out) - j))
                    for j in range(len(out)) if out[j] == low[k]), default=0)
        dizi = range(k, k + uzun)
        k += max(1, uzun)
        # Hepsi büyük harfle başlayan dizi addır ("The Model Thinker"); yalnız
        # kısa sözcüklerden oluşan dizi birim ya da işarettir ("in kg").
        if (uzun < YARIM_CEVIRI_ARDISIK
                or not any(src[i].islower() for i in dizi)
                or not any(len(src[i]) > 3 for i in dizi)):
            continue
        islev = [i for i in dizi if low[i] in _ISLEV_SOZCUKLERI and i not in sayilmaz
                 and not (low[i] in _KOD_DEYIMLERI and i + 1 < len(src)
                          and low[i + 1] in _KOD_DEYIMI_ADLARI)]
        icerik = [i for i in dizi if low[i] not in _ISLEV_SOZCUKLERI
                  and i not in sayilmaz]
        if uzun >= _ESER_ADI_EN_AZ_SOZCUK and icerik and all(
                src[i][:1].isupper() for i in icerik):
            continue
        if islev or sum(src[i].islower() for i in icerik) >= 2:
            return True
    return False


def yarim_ceviri(kaynak: str, cikti: str, source_lang: str = "en") -> bool:
    """Kısa hücrenin / başlığın bir bölümü çevrilmiş, kalanı kaynak dilde mi
    ("Summary and practical considerations" → "Özet ve practical
    considerations")? Çıktısı kaynakla aynı olan hücre yarım DEĞİLDİR
    (yankıyı :func:`hucre_durumu` ayrıca değerlendirir). Çevirinin yanına
    ayraç içinde yazılan özgün terim ("Kesinlik etkisi (certainty effect)")
    kalıntı sayılmaz; kaynakta da ayraç içinde duran metin sayılır."""
    kaynakta = {m.lower() for m in _AYRAC_ICI_RE.findall(kaynak or "")}
    kaynak_kucuk = (kaynak or "").lower()
    kaynak_bitisik = re.sub(r"\s+", "", kaynak_kucuk)   # OCR: "b ayesian"

    def _ozgun_terim(ic: str) -> bool:
        """Ayraç içi yalnız kaynağın sözcükleri mi ("(ing. certainty
        effect)")? Kısa işaretler sayılmaz; "(Giriş to)" özgün terim değildir."""
        sozler = [w for w in re.findall(r"[^\W\d_]+", ic.lower())
                  if len(w) >= AYRAC_ICI_SOZCUK_EN_AZ_HARF]
        return bool(sozler) and all(w in kaynak_kucuk or w in kaynak_bitisik
                                    for w in sozler)

    cikti = _AYRAC_ICI_RE.sub(
        lambda m: " " if m.group(1).lower() not in kaynakta
        and _ozgun_terim(m.group(1)) else m.group(0), cikti or "")

    def _harf_dizileri(metin: str) -> List[str]:
        metin = _ARGUMAN_RE.sub(" ", _YER_TUTUCU_RE.sub(" ", metin or ""))
        return _HARF_DIZISI_RE.findall(_MAT_KOMUT_RE.sub(" ", metin))

    src = _harf_dizileri(kaynak)
    out = [w.lower() for w in _harf_dizileri(cikti)]
    low = [w.lower() for w in src]
    if low == out or not (YARIM_CEVIRI_ARDISIK <= len(src)
                          <= YARIM_CEVIRI_EN_COK_SOZCUK):
        return False
    n = YARIM_CEVIRI_ARDISIK
    kalan = {tuple(out[k:k + n]) for k in range(len(out) - n + 1)}
    # Kısaltma, Roma rakamı, tek harf ve Latince kalıp kalıntı kanıtı değildir.
    sayilmaz = {k for k, w in enumerate(src)
                if len(w) < 2 or w.isupper() or _ROMA_RE.fullmatch(w)}
    sayilmaz |= _ad_parcacigi_siralari(src, source_lang or "en")
    for k in range(len(src) - 1):
        if tuple(low[k:k + 2]) in LATINCE_KALIPLAR:
            sayilmaz.update((k, k + 1))
    if (source_lang or "en") == "en":
        return _ingilizce_kalinti(src, out, sayilmaz)
    for k in range(len(src) - n + 1):
        parca = src[k:k + n]
        if (tuple(low[k:k + n]) in kalan
                and sayilmaz.isdisjoint(range(k, k + n))
                and any(w.islower() for w in parca)
                and any(len(w) > 3 for w in parca)):
            return True
    return False


# ---------------------------------------------------------------------------
# İçindekiler tablosu: bölüm numarası ondalık sayı değildir
# ---------------------------------------------------------------------------
# Kitabın basılı içindekiler (ya da şekil / tablo listesi) tablosunda numara
# kendi hücresindedir ("4.1 & Introduction & 37"); sayı hücresi kuralı onu
# ondalık sanıp "4,1" yapıyordu. Sütun başlığı ("Section") yoktur; kanıt
# satırların biçiminden toplanır.
_NUMARA_HUCRESI_RE = re.compile(r"\d{1,3}(?:\.\d{1,3})*\.?")
_NUMARALI_BASLIK_RE = re.compile(r"(\d{1,3}(?:\.\d{1,3})+)\.?\s+(?=\S)")
_SAYFA_HUCRESI_RE = re.compile(r"\d{1,4}|[ivxlc]{1,7}")
_SAYFA_SONU_RE = re.compile(r"[\s.…]\s*(\d{1,4})\s*\Z")
# Numara dizisinin en az bu oranı "bir sonraki numara" olmalı (4.1 → 4.2,
# 4.5 → 4.5.1, 4.8 → 5): 0,1 adımla giden ölçüm sütunundan ayırmaya sayfa
# sütunu ve başlık hücresi de katılır.
ICINDEKILER_ARDISIK_ORANI = 0.5
# Sayfa numaraları azalmaz; bu orana kadar azalma OCR hatası sayılır.
ICINDEKILER_SAYFA_AZALMA_ORANI = 0.2
# Tek satır kanıt değildir ("1.5 & Water & 20" veri satırı da olabilir).
ICINDEKILER_EN_AZ_SATIR = 2


def _sonraki_numara(a: Tuple[int, ...], b: Tuple[int, ...]) -> bool:
    """*b*, içindekiler sırasında *a*'dan hemen sonra gelebilir mi?"""
    if len(b) == len(a) + 1 and b[:-1] == a:
        return b[-1] <= 1                      # 4 → 4.1, 4.5 → 4.5.1
    k = len(b) - 1
    return (k < len(a) and b[:k] == a[:k] and b[k] == a[k] + 1) or (
        len(b) >= 2 and b[-1] <= 1 and b[0] == a[0] + 1)


def icindekiler_numaralari(satirlar: Sequence[Sequence[str]],
                           ) -> Set[Tuple[int, int]]:
    """İçindekiler biçimli tablonun numara hücreleri: ``{(satır, sütun)}``.

    *satirlar*: her satırın hücre metinleri (kural komutları olabilir).
    Bir satır "numara + başlık + sayfa" biçimindedir: ilk dolu hücre numara
    (ya da "4.5.1 Başlık" gibi numaralı başlık), ardından sözcük taşıyan
    hücre, sonda sayfa (kendi hücresinde ya da başlığın sonunda). Tablo,
    böyle en az ICINDEKILER_EN_AZ_SATIR satırda numaralar artıyor, çoğu
    ardışık ve sayfalar azalmıyorsa içindekilerdir. Numara sütununun üstünde
    kendi başlık hücresi olan tablo ("Oran & Ortam & Adet") veridir."""
    duz = [[_MAT_KOMUT_RE.sub(" ", c).replace("{", " ").replace("}", " ").strip()
            if "$" not in c else c.strip() for c in row] for row in satirlar]
    numaralar: List[Tuple[int, ...]] = []
    sayfalar: List[int] = []
    adaylar: List[Tuple[int, int]] = []
    for r, row in enumerate(duz):
        dolu = [(c, t) for c, t in enumerate(row) if t]
        if not dolu:
            continue
        sutun, ilk = dolu[0]
        kalan = dolu[1:]
        if _NUMARA_HUCRESI_RE.fullmatch(ilk) and kalan:
            numara, baslik = ilk.rstrip("."), kalan[0][1]
            kalan = kalan[1:]
        else:
            m = _NUMARALI_BASLIK_RE.match(ilk)
            if m is None:
                continue
            numara, baslik, sutun = m.group(1), ilk[m.end():], -1
        if birim_gorunumlu(baslik):
            continue
        if len(kalan) == 1 and _SAYFA_HUCRESI_RE.fullmatch(kalan[0][1]):
            sayfa = kalan[0][1]
        elif not kalan:
            m = _SAYFA_SONU_RE.search(baslik)
            if m is None:
                continue
            sayfa = m.group(1)
        else:
            continue
        numaralar.append(tuple(int(p) for p in numara.split(".")))
        if sayfa.isdigit():
            sayfalar.append(int(sayfa))
        if sutun >= 0 and "." in numara:
            adaylar.append((r, sutun))
    if not adaylar or len(numaralar) < ICINDEKILER_EN_AZ_SATIR:
        return set()
    adim = list(zip(numaralar, numaralar[1:]))
    if any(b <= a for a, b in adim):
        return set()
    if (sum(_sonraki_numara(a, b) for a, b in adim)
            < ICINDEKILER_ARDISIK_ORANI * len(adim)):
        return set()
    azalan = sum(b < a for a, b in zip(sayfalar, sayfalar[1:]))
    if azalan > ICINDEKILER_SAYFA_AZALMA_ORANI * max(1, len(sayfalar) - 1):
        return set()
    # Numara sütununda ilk numaradan önce sözcük: veri tablosunun başlığı.
    # Sayfayla biten satır ("Preface & & v") başlık değil, numarasız girdidir.
    sutunlar = {c for _r, c in adaylar}
    for row in duz[:adaylar[0][0]]:
        dolu = [t for t in row if t]
        # Bütün sütunları dolu satır ise başlıktır, son hücresi sayfaya benzese
        # bile ("Mach & Gas & v", "Oran & Ülke & 1990").
        if (len(dolu) >= 2
                and (not _SAYFA_HUCRESI_RE.fullmatch(dolu[-1])
                     or (len(dolu) == len(row) and len(row) >= 3))
                and any(c < len(row) and not birim_gorunumlu(row[c])
                        for c in sutunlar)):
            return set()
    return set(adaylar)


# "Yes" karşılıkları (altı kaynak dil): tabloda varsa "No" yanıttır.
_OLUMLU_YANITLAR = frozenset({"yes", "ja", "oui", "sí", "sì", "si", "да"})


def no_yanit_mi(satirlar: Sequence[Sequence[str]], satir: int,
                sutun: int) -> bool:
    """"No" hücresi olumsuz yanıt mı, numara sütununun başlığı mı ("No &
    Name")? Tabloda olumlu yanıt varsa yanıttır; yoksa başlık satırındaki ve
    satırın ilk dolu hücresindeki "No" numara başlığı sayılır."""
    if any(c.strip().lower() in _OLUMLU_YANITLAR for row in satirlar for c in row):
        return True
    dolu = [r for r, row in enumerate(satirlar) if any(c.strip() for c in row)]
    ilk = next((c for c, t in enumerate(satirlar[satir]) if t.strip()), sutun)
    return bool(dolu) and satir != dolu[0] and sutun != ilk


def hucre_durumu(kaynak: str, cikti: str, source_lang: str = "en", *,
                 cumle_dedektoru: Optional[Callable[[str], bool]] = None,
                 ) -> str:
    """Çevrilen hücre kaynak dilde mi kaldı? Döner HUCRE_TAMAM,
    HUCRE_KAYNAK_DILDE ya da HUCRE_SUPHELI_YANKI.

    Yanlış alarm vermeyenler: sayısal / simgesel / birim hücresi, kaynakla
    aynı yazılan özel ad ya da ortak sözcük (büyük harfle başlayan, işlev
    sözcüksüz 1–2 sözcük: "Beton", "Newton").

    Kaynak dilde sayılanlar:

    * kaynak dilin alfabesi Latin değilse (Rusça) çıktıda o alfabeden
      sözcük kalması (tam ya da kısmi);
    * kaynakla aynı dönen ve kaynak dilin işlev sözcüğünü taşıyan hücre
      ("Load on the part");
    * uzun hücrede zincirin ortak dedektörünün kaynak dilde bulduğu cümle
      (:func:`yerel_kurtarma.kaynak_dilde_kalan`);
    * yarım çeviri (:func:`yarim_ceviri`).
    """
    src, out = (kaynak or "").strip(), (cikti or "").strip()
    if not src or not out or birim_gorunumlu(src):
        return HUCRE_TAMAM
    alphabet = _YABANCI_ALFABE.get(source_lang or "en")
    if alphabet is not None:
        if any(alphabet.search(w) for w in _sozcukler(out)):
            return HUCRE_KAYNAK_DILDE
    duz_src, duz_out = _kurtarma.duz_metin(src), _kurtarma.duz_metin(out)
    if duz_src == duz_out:
        words = re.findall(r"[^\W\d_]+", duz_src)
        marks = (_kurtarma._islev_sozcukleri(source_lang or "en")
                 - _kurtarma._islev_sozcukleri("tr"))
        if any(w in marks for w in words):
            return HUCRE_KAYNAK_DILDE
        real = list(_sozcukler(src))
        if 0 < len(real) <= 2 and len(words) <= 2:
            first = real[0]
            # Almancada cins adlar da büyük harfle yazılır: ayırt edilemez.
            if first[:1].islower() and (source_lang or "en") != "de":
                return HUCRE_SUPHELI_YANKI
        return HUCRE_TAMAM
    if yarim_ceviri(src, out, source_lang or "en"):
        return HUCRE_KAYNAK_DILDE
    if _kurtarma.kaynak_dilde_kalan(out, src, source_lang or "en",
                                    cumle_dedektoru=cumle_dedektoru):
        return HUCRE_KAYNAK_DILDE
    return HUCRE_TAMAM


__all__ = [
    "BIRIM_BAGLACLARI", "BIRIM_SIMGELERI", "HUCRE_KAYNAK_DILDE",
    "HUCRE_SUPHELI_YANKI", "HUCRE_TAMAM", "TABLO_HUCRESI_NEDENI",
    "TABLO_HUCRE_DENEME_BUTCESI", "birim_baglacini_cevir", "birim_gorunumlu",
    "hucre_durumu", "icindekiler_numaralari", "kabuk_ayir", "no_yanit_mi",
    "yarim_ceviri",
]
