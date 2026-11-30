"""C1 (11 Kasım 2026, dalga C; okuma bulgusu B-7): Latince kısaltmalar.

Olgu (11 Kasım ölçümü, 20 sayfada 5 kez): kaynak ``\\textit{i.e.}`` /
``\\textit{e.g.}`` yazıyor; kısa italik "simge" sayılıp BÜTÜN yer tutucuya
alınıyordu. Model anlamını göremediği yer tutucuyu ad gibi çekimledi ("ve
i.e.'e dik"), kendi karşılığının yanına bıraktı ("(i.e.), yani", "yani
i.e. olarak") ya da tümden düşürdü (B-2: paragraf dört denemede de yer
tutucu kaybıyla özgün dilde kaldı). Aynı kitapta DÜZ yazılmış "(e.g., some
comets)" doğru çevrildi ("(örneğin bazı kuyruklu yıldızlar)").

Kural (deterministik, modelden bağımsız):

1. :func:`vurgu_kabugunu_ac` — çeviriden ÖNCE kaynakta italik kabuk açılır
   (``\\textit{i.e.}`` → ``i.e.``): kısaltma cümlesiyle birlikte modele
   düz metin olarak gider, yer tutucu sayısı azalır. Türkçe karşılık italik
   yazılmaz (italik yabancı sözcük olduğu içindi).
2. :func:`kisaltmalari_cevir` — çeviriden SONRA çıktıda hâlâ duran kısaltma
   kapalı tablodan Türkçeye çevrilir (:data:`LATINCE_KISALTMALAR`). Model
   karşılığını yanına zaten yazdıysa kısaltma silinir (yineleme kalmaz).

Tablo kapalıdır; tabloda olmayan kısaltmaya dokunulmaz.
"""
from __future__ import annotations

import re
from typing import Dict, List, Optional, Tuple

from latex_pipeline.yerel_display import KESME_ISARETLERI

# Kanonik kısaltma → sabit Türkçe karşılık.
LATINCE_KISALTMALAR: Dict[str, str] = {
    "i.e.": "yani",
    "viz.": "yani",
    "e.g.": "örneğin",
    "cf.": "bkz.",
    "etc.": "vb.",
    "et al.": "ve ark.",
}
# Modelin aynı anlamda yazabildiği karşılıklar: kısaltmanın yakınında biri
# varsa kısaltma yinelemedir, silinir.
ES_ANLAMLILAR: Dict[str, Tuple[str, ...]] = {
    "i.e.": ("yani", "başka bir deyişle", "diğer bir deyişle",
             "bir başka deyişle"),
    "viz.": ("yani", "şöyle ki"),
    "e.g.": ("örneğin", "örn.", "mesela", "söz gelimi", "sözgelimi"),
    "cf.": ("bkz.", "bakınız", "krş.", "karşılaştırınız"),
    "etc.": ("vb.", "vs.", "ve benzeri", "ve benzerleri", "vesaire"),
    "et al.": ("ve ark.", "ve arkadaşları", "vd.", "ve diğerleri"),
}
# Türkçede ardından virgül yazılmayan karşılıklar: kısaltmanın virgülü
# ("i.e., …") karşılıkla birlikte taşınmaz ("yani …").
VIRGULSUZ_KARSILIKLAR = frozenset({"yani"})
# Yineleme penceresi: karşılık kısaltmanın bu kadar SÖZCÜK yakınında ve aynı
# cümle parçasındaysa (arada . ; : ! ? yok) kısaltma yinelemedir. Gerekçe:
# görülen dört biçim — bitişik ("yani i.e."), parantezli ("(i.e.), yani"),
# bir sözcük arayla ("i.e. mesafesi yani"); daha uzak karşılık başka bir
# yan cümleye ait olabilir.
YINELEME_PENCERESI = 2

_GOVDE_DESENLERI: Tuple[Tuple[str, str], ...] = (
    ("i.e.", r"i\.\s?e\."),
    ("e.g.", r"e\.\s?g\."),
    ("cf.", r"cf\."),
    ("etc.", r"etc\."),
    ("viz.", r"viz\."),
    ("et al.", r"et\s+al\."),
)
# Kabuk içinde son nokta düşmüş olabilir ("\textit{i.e}.").
_GOVDE = "|".join(p for _k, p in _GOVDE_DESENLERI)
_GOVDE_NOKTASIZ = "|".join(p[:-2] + r"\.?" for _k, p in _GOVDE_DESENLERI)
_KABUK_KOMUTLARI = r"textit|emph|textsl"
_BILDIRIM_KOMUTLARI = r"it|em|itshape|sl|slshape"
_VURGULU_RE = re.compile(
    r"\\(?:" + _KABUK_KOMUTLARI + r")\{\s*(?P<a>" + _GOVDE_NOKTASIZ
    + r")(?P<av>\s*,)?\s*\}"
    r"|\{\\(?:" + _BILDIRIM_KOMUTLARI + r")\s+(?P<b>" + _GOVDE_NOKTASIZ
    + r")(?P<bv>\s*,)?\s*\}", re.IGNORECASE)
# Düz metinde: önünde harf / ters bölü yok; son nokta zorunlu.
_DUZ_RE = re.compile(r"(?<![^\W\d_])(?<!\\)(?:" + _GOVDE + r")", re.IGNORECASE)
# Kaynakta kabuğu açılmayacak olan: atıf birimi ("Soyad \textit{et al.}")
# çevirmenin atıf kurallarına bırakılır.
_ACILMAYAN = frozenset({"et al."})
_SOZCUK_RE = re.compile(r"[^\W\d_]+\.?")
_CUMLE_KESEN = ";:!?"
_BELIRTEC_RE = re.compile(r"[^\W\d_]+\.?|[;:!?]")
_KESME = KESME_ISARETLERI                 # tek kaynak: yerel_display


def kanonik(govde: str) -> Optional[str]:
    """Eşleşen kısaltma metninin tablo anahtarı ("I. e" → "i.e.")."""
    s = re.sub(r"\s+", " ", (govde or "").strip().lower())
    s = s.replace(". ", ".") if not s.startswith("et") else s
    if not s.endswith("."):
        s += "."
    return s if s in LATINCE_KISALTMALAR else None


def vurgu_kabugunu_ac(text: str) -> Tuple[str, int]:
    """Kaynak metinde vurgu kabuğundaki Latince kısaltmayı düz metne çevir
    (``\\textit{i.e.}`` → ``i.e.``, ``\\emph{e.g.,}`` → ``e.g.,``,
    ``{\\it cf.}`` → ``cf.``). Döner ``(metin, sayı)``. Kısaltmanın harfleri
    ve noktalaması aynen kalır; yalnız kabuk kalkar."""
    if not text or "\\" not in text:
        return text, 0
    n = 0

    def _sub(m: "re.Match[str]") -> str:
        nonlocal n
        body = m.group("a") or m.group("b")
        comma = m.group("av") or m.group("bv") or ""
        key = kanonik(body)
        if key is None or key in _ACILMAYAN:
            return m.group(0)
        n += 1
        out = body
        # Kabuğun içinde son nokta yoksa ve dışında da yoksa eklenir
        # (kısaltma noktasız kalmasın: "\textit{i.e} the" → "i.e. the").
        if not out.endswith(".") and not m.string.startswith(".", m.end()):
            out += "."
        return out + comma.strip()

    return _VURGULU_RE.sub(_sub, text), n


def _buyuk_harfle(tr: str) -> str:
    return {"i": "İ", "ı": "I"}.get(tr[0], tr[0].upper()) + tr[1:]


def _pencere(tokens: List[str], serbest: frozenset, geriye: bool) -> List[str]:
    """Kısaltmadan dışarı doğru aynı cümle parçasının sözcükleri (küçük
    harf, sondaki nokta atılmış). ``; : ! ?`` ve cümle sonu noktası
    pencereyi keser; *serbest* (noktalı karşılık parçaları: "örn.", "vb.")
    kesmez."""
    out: List[str] = []
    for tok in (reversed(tokens) if geriye else tokens):
        if tok in _CUMLE_KESEN:
            break
        low = tok.lower()
        if low.endswith(".") and low not in serbest:
            if not geriye:
                out.append(low.rstrip("."))
            break
        out.append(low.rstrip("."))
    return out[::-1] if geriye else out


def _yakin_karsilik(text: str, start: int, end: int, key: str) -> bool:
    """Kısaltmanın çevresinde (aynı cümle parçası, YINELEME_PENCERESI sözcük)
    modelin yazdığı bir karşılık var mı?"""
    synonyms = [[p.lower() for p in _SOZCUK_RE.findall(s)]
                for s in ES_ANLAMLILAR.get(key, ())]
    serbest = frozenset(p for parts in synonyms for p in parts
                        if p.endswith("."))
    left = _pencere(_BELIRTEC_RE.findall(text[:start]), serbest, True)
    right = _pencere(_BELIRTEC_RE.findall(text[end:]), serbest, False)
    for parts in synonyms:
        want = [p.rstrip(".") for p in parts]
        k = len(want)
        span = YINELEME_PENCERESI + k - 1
        for seq in (left[-span:], right[:span]):
            if any(seq[i:i + k] == want for i in range(len(seq) - k + 1)):
                return True
    return False


# Kısaltmanın çevresinin çevrilmemiş sayılması için kaynakla aynen eşleşmesi
# gereken komşu sözcük sayısı (iki sözcük: tek sözcük — özel ad, sayı — iki
# dilde aynı olabilir).
CEVRE_SOZCUK_SAYISI = 2


def _cevresi_kaynakta(text: str, start: int, end: int, src_plain: str) -> bool:
    """Kısaltma, ardındaki (yoksa önündeki) CEVRE_SOZCUK_SAYISI sözcükle
    birlikte kaynakta AYNEN geçiyor mu (çevrilmemiş bağlam)?"""
    plain, _n = vurgu_kabugunu_ac(text[start:end])
    words_after = text[end:].split()[:CEVRE_SOZCUK_SAYISI]
    if len(words_after) == CEVRE_SOZCUK_SAYISI:
        return " ".join([plain.strip()] + words_after) in src_plain
    words_before = text[:start].split()[-CEVRE_SOZCUK_SAYISI:]
    if len(words_before) == CEVRE_SOZCUK_SAYISI:
        return " ".join(words_before + [plain.strip()]) in src_plain
    return False


def kisaltmalari_cevir(translated: str,
                       source: Optional[str] = None) -> Tuple[str, Dict[str, int]]:
    """Çeviri çıktısında duran Latince kısaltmaları tabloyla Türkçeye çevir.

    *source* verilirse yalnız kaynakta da geçen kısaltmalar işlenir (çıktıya
    kaynakta olmayan bir şey yazılmaz). Döner ``(metin, sayım)``:

    * ``cevrilen`` — tablodan karşılığı yazılan;
    * ``yineleme`` — yanında modelin karşılığı olduğu için silinen;
    * ``birakilan`` — ek bitişmiş ("i.e.'e"): kural ad gibi çekimlenmiş
      kısaltmayı onaramaz, dokunulmaz.

    Vurgu kabuğundaki biçim (``\\textit{i.e.}``) kabuğuyla birlikte
    değişir. Yer tutucular, matematik ve komut adları etkilenmez.
    """
    counts = {"cevrilen": 0, "yineleme": 0, "birakilan": 0}
    if not translated or "." not in translated:
        return translated, counts
    allowed: Optional[set] = None
    if source is not None:
        allowed = set()
        for m in _VURGULU_RE.finditer(source):
            key = kanonik(m.group("a") or m.group("b"))
            if key:
                allowed.add(key)
        for m in _DUZ_RE.finditer(source):
            key = kanonik(m.group(0))
            if key:
                allowed.add(key)
        if not allowed:
            return translated, counts
    # Eşleşmeler: önce kabuklu, sonra kabuğun dışındaki düz biçimler.
    found: List[Tuple[int, int, str, str]] = []      # (baş, son, anahtar, gövde)
    taken: List[Tuple[int, int]] = []
    for m in _VURGULU_RE.finditer(translated):
        key = kanonik(m.group("a") or m.group("b"))
        if key:
            found.append((m.start(), m.end(), key, m.group("a") or m.group("b")))
            taken.append(m.span())
    for m in _DUZ_RE.finditer(translated):
        if any(a <= m.start() < b for a, b in taken):
            continue
        key = kanonik(m.group(0))
        if key:
            found.append((m.start(), m.end(), key, m.group(0)))
    if not found:
        return translated, counts
    out = translated
    # Kaynağın düz biçimi (kabuklar açık, boşluk tek): kısaltmanın çevresi
    # çıktıda kaynaktakiyle AYNIYSA o yer çevrilmemiştir (yankı / özgün dilde
    # kalan cümle); kaynak dildeki cümlenin içine Türkçe sözcük yazılmaz.
    src_plain = (" ".join(vurgu_kabugunu_ac(source)[0].split())
                 if source is not None else "")
    for start, end, key, body in sorted(found, reverse=True):
        if allowed is not None and key not in allowed:
            continue
        if src_plain and _cevresi_kaynakta(out, start, end, src_plain):
            continue
        after = out[end:end + 1]
        if after and after in _KESME and out[end + 1:end + 2].isalpha():
            counts["birakilan"] += 1          # "i.e.'e": ad gibi çekimlenmiş
            continue
        tr = LATINCE_KISALTMALAR[key]
        # Kısaltmanın hemen ardındaki virgül (kabuğun içinde ya da dışında).
        tail = re.match(r"\s*,", out[end:])
        inner_comma = out[start:end].rstrip("} \t").endswith(",")
        if _yakin_karsilik(out, start, end, key):
            a, b = start, end
            if tail is not None:
                b = end + tail.end()
            # Tek başına parantezdeyse ("(i.e.)") parantezle birlikte silinir.
            if out[:a].rstrip().endswith("(") and out[b:].lstrip().startswith(")"):
                a = out.rfind("(", 0, a)
                b = out.index(")", b) + 1
                comma = re.match(r"\s*,", out[b:])
                if comma is not None:
                    b += comma.end()
            left, right = out[:a], out[b:]
            if left.endswith(" ") and (right.startswith(" ") or not right):
                right = right.lstrip(" ")
            elif not left.endswith((" ", "(", "\n")) and right[:1].isalnum():
                left += " "
            out = left + right
            counts["yineleme"] += 1
            continue
        if body[:1].isupper():
            tr = _buyuk_harfle(tr)
        b = end
        comma_out = ""
        if tail is not None:
            b = end + tail.end()
            comma_out = "" if tr.lower() in VIRGULSUZ_KARSILIKLAR else ","
        elif inner_comma and tr.lower() not in VIRGULSUZ_KARSILIKLAR:
            comma_out = ","
        # Karşılık noktayla bitiyorsa ve ardından cümle noktası geliyorsa
        # nokta yinelenmez ("etc.." değil).
        if tr.endswith(".") and out[b:b + 1] == ".":
            b += 1
        out = out[:start] + tr + comma_out + out[b:]
        counts["cevrilen"] += 1
    return out, counts


# Özgün dilde kalan parçada kabuğu geri yazarken kısaltmanın iki yanında
# aranan bağlamın uzunluğu (karakter) ve bağlamın en az harf sayısı. Çevrilen
# metinde kaynağın 24 karakterlik bağlamı aynen geçmez; yalnız özgün dilde
# bırakılan metin eşleşir. 12 harf ≈ iki sözcük: tek sözcüklük bağlam
# ("the") rastlantıyla eşleşebilir.
KABUK_BAGLAM_KARAKTERI = 24
KABUK_BAGLAM_EN_AZ_HARF = 12


def _esnek(parca: str) -> str:
    """Boşluk dizileri esnek, geri kalanı birebir desen."""
    return r"\s+".join(re.escape(p) for p in parca.split())


def ozgun_kalanda_kabugu_geri_yaz(output: str, source: str) -> Tuple[str, int]:
    """Özgün dilde bırakılan metinde (çevrilemeyen parça / cümle) açılmış
    vurgu kabuğunu geri yaz: kaynak BİREBİR kalsın. Döner ``(metin, sayı)``.

    Çeviriden önce ``\\textit{i.e.}`` düz metne açılıyor
    (:func:`vurgu_kabugunu_ac`); parça çevrilemeyip özgün dilde kalırsa
    kaynaktan yalnız bu kabuk kadar farklı olurdu. Kaynaktaki her kabuklu
    kısaltmanın iki yanındaki bağlam (``KABUK_BAGLAM_KARAKTERI``) çıktıda
    AYNEN duruyorsa o yer özgün dilde kalmıştır: kabuk geri yazılır.
    Çevrilen metinde bağlam eşleşmez, dokunulmaz."""
    if not output or not source or "\\" not in source:
        return output, 0
    fixed = 0
    for m in _VURGULU_RE.finditer(source):
        body = m.group("a") or m.group("b")
        key = kanonik(body)
        if key is None or key in _ACILMAYAN:
            continue
        plain, _n = vurgu_kabugunu_ac(m.group(0))
        para_start = source.rfind("\n\n", 0, m.start()) + 1
        para_end = source.find("\n\n", m.end())
        para_end = len(source) if para_end < 0 else para_end
        before = source[max(para_start, m.start() - KABUK_BAGLAM_KARAKTERI):m.start()]
        after = source[m.end():min(para_end, m.end() + KABUK_BAGLAM_KARAKTERI)]
        # Bağlam sözcük ortasından başlamasın / bitmesin.
        before = before[before.find(" ") + 1:] if " " in before.strip() else before
        after = after[:after.rfind(" ")] if " " in after.strip() else after
        letters = sum(c.isalpha() for c in before + after)
        if letters < KABUK_BAGLAM_EN_AZ_HARF:
            continue
        rx = re.compile(
            "(" + _esnek(before) + (r"\s*" if before.strip() else "") + ")"
            + re.escape(plain)
            + "(" + (r"\s*" if after.strip() else "") + _esnek(after) + ")")
        new, n = rx.subn(lambda mm, _w=m.group(0): mm.group(1) + _w + mm.group(2),
                         output, count=1)
        if n:
            output = new
            fixed += n
    return output, fixed


__all__ = [
    "ES_ANLAMLILAR", "LATINCE_KISALTMALAR", "VIRGULSUZ_KARSILIKLAR",
    "YINELEME_PENCERESI", "kanonik", "kisaltmalari_cevir", "vurgu_kabugunu_ac",
    "KABUK_BAGLAM_KARAKTERI", "ozgun_kalanda_kabugu_geri_yaz",
]
