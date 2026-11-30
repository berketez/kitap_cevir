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
"""
from __future__ import annotations

import re
from typing import Callable, Optional, Tuple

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
      (:func:`yerel_kurtarma.kaynak_dilde_kalan`).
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
    if _kurtarma.kaynak_dilde_kalan(out, src, source_lang or "en",
                                    cumle_dedektoru=cumle_dedektoru):
        return HUCRE_KAYNAK_DILDE
    return HUCRE_TAMAM


__all__ = [
    "BIRIM_BAGLACLARI", "BIRIM_SIMGELERI", "HUCRE_KAYNAK_DILDE",
    "HUCRE_SUPHELI_YANKI", "HUCRE_TAMAM", "TABLO_HUCRESI_NEDENI",
    "TABLO_HUCRE_DENEME_BUTCESI", "birim_baglacini_cevir", "birim_gorunumlu",
    "hucre_durumu", "kabuk_ayir",
]
