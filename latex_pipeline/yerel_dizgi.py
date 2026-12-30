"""B1 (11 Kasım 2026): yerel çeviri zincirinin Türkçe dizgi onarımları.

Hepsi DETERMİNİSTİK ve modelden bağımsızdır (model çağrısı yok); çeviri
çıktısı Türkçe iken çalışır. ``latex_pipeline.translator`` çağırır.

* :func:`noktasiz_buyuk_i_onar` — "Ikinci", "Ilişki": modelin ASCII
  kuralıyla büyüttüğü "i" ("İ" olmalı).
* :func:`matematik_eki_bitistir` — satır içi matematiğe bitişen Türkçe ek
  ("<<LATEX_3>>ü", "<<LATEX_3>> ü" → "<<LATEX_3>>'ü").
* :func:`baglac_karsiligi` — display matematikten sonra tek başına kalan
  bağlaç paragrafı ("where" → "burada"; modele tek sözcük gidince soru
  zarfı "nerede" dönüyor).
* :func:`matematik_metnini_cevir` — matematik içindeki düzyazı
  (``\\text{const.}`` → ``\\text{sabit}``): kapalı tabloyla, kayıpsız.
"""
from __future__ import annotations

import os
import re
from collections import Counter
from typing import Callable, Dict, Optional, Tuple

from latex_pipeline.yerel_display import KESME_ISARETLERI

# ---------------------------------------------------------------------------
# 1. Noktasız büyük I
# ---------------------------------------------------------------------------
# Türkçede "ı" ile başlayan sözcüğün sonraki ünlüsü kalındır (ünlü uyumu:
# Isı, Irak, Ilık, Işık, Irmak, Izgara, Islak, Israr). "I" + (ünsüzler) +
# İNCE ünlü (e, i, ö, ü) ile başlayan sözcük ("Ikinci", "Ilişki", "Ivme",
# "Iç", "Ise") ancak "İ" ile yazılır; model terimi sözlük isteminden küçük
# harfle alıp cümle başında ASCII kuralıyla büyütünce "I" çıkıyor (bir model
# denemesinde iki kez; sözlük-önce açıkken). Yabancı özel ad ("Illinois",
# "Intel", "Iridium") kaynakta AYNEN geçer; kaynakta geçen sözcüğe
# dokunulmaz.
_BUYUK_I_RE = re.compile(r"(?<![^\W\d_])I(?=[a-zçğıöşü])([a-zçğıöşü]+)")
_INCE_UNLULER = "eiöü"
_UNLULER = "aeıioöuü"


def noktasiz_buyuk_i_onar(translated: str, source: str) -> Tuple[str, int]:
    """"Ikinci" → "İkinci". Döner ``(metin, onarılan_sayısı)``.

    Koşullar: sözcük "I" + küçük harflerle yazılmış; "I"dan sonraki İLK ünlü
    ince; sözcük (ek öncesi gövdesiyle) *source*'ta geçmiyor.
    """
    if not translated or "I" not in translated:
        return translated, 0
    fixed = 0

    def _fix(m: "re.Match[str]") -> str:
        nonlocal fixed
        rest = m.group(1)
        first_vowel = next((c for c in rest if c in _UNLULER), "")
        if first_vowel not in _INCE_UNLULER or not first_vowel:
            return m.group(0)
        word = m.group(0)
        # Harf büyüklüğüne bakılmaz: kaynakta "index" geçiyorsa modelin cümle
        # başında bıraktığı "Index" yabancı sözcüktür, "İndex" yapılmaz.
        if source and re.search(r"(?<![^\W\d_])" + re.escape(word), source,
                                re.IGNORECASE):
            return word               # kaynakta geçen özel ad / yabancı sözcük
        fixed += 1
        return "İ" + rest

    return _BUYUK_I_RE.sub(_fix, translated), fixed


# ---------------------------------------------------------------------------
# 1b. Cümle başında küçük kalan harf
# ---------------------------------------------------------------------------
# Kitap sözlüğünün terimleri isteme küçük harfle girer; model cümle başında da
# onları küçük yazabiliyor ("ısı iletimi, … enerjidir. … ele alır. ısı …").
# Parçanın kaynağı büyük harfle başlayan bir cümleyse çevirisi de öyle başlar.
# Denklemden sonra süren parça ("where …" -> "burada …") kaynakta küçük harfle
# başladığı için dokunulmaz; kaynakta AYNEN geçen sözcük ("pH", "k-means")
# küçük kalır.
_CUMLE_SONU_RE = re.compile(r"[.!?:;…][\"'”’»)\]]*\s*$")
# Noktalamasız parça ancak bu kadar sözcüklüyse cümle sayılır (Almancada her ad
# büyük harfle başlar: cümle içinden alınmış kısa vurgu parçası cümle değildir).
_CUMLE_EN_AZ_SOZCUK = 8
_ILK_SOZCUK_RE = re.compile(r"[a-zçğıöşü][^\W_]+(?:[-’'][^\W_]+)*")
# Cümle sınırı: noktadan önceki sözcük en az dört harfli ve iki ünlülüyse
# kısaltma değildir ("bkz.", "vb.", "yakl.", "Şek." dışarıda kalır).
_IC_CUMLE_RE = re.compile(
    r"(?<![^\W\d_])(?P<once>[^\W\d_]{4,})(?P<ara>[.!?…][\"'”’»)]*[ \t]+)"
    r"(?P<ilk>[a-zçğıöşü][^\W_]+(?:[-’'][^\W_]+)*)")
_KAYNAK_KUCUK_CUMLE_RE = re.compile(
    r"(?<![^\W\d_])[^\W\d_]{4,}[.!?…][\"'”’»)]*\s+(?P<ilk>[^\W\d_])")


def _tr_buyuk_harf(ch: str) -> str:
    return {"i": "İ", "ı": "I"}.get(ch, ch.upper())


def cumle_basi_buyut(translated: str, source: str) -> Tuple[str, int]:
    """Cümle başında küçük kalmış harfi büyüt. Döner ``(metin, sayı)``."""
    kaynak, metin = (source or "").strip(), translated or ""
    if not kaynak or not metin.strip():
        return translated, 0

    def _kaynakta(sozcuk: str) -> bool:
        return re.search(r"(?<![^\W_])" + re.escape(sozcuk) + r"(?![^\W_])",
                         kaynak) is not None

    n = 0
    bas = len(metin) - len(metin.lstrip())
    m = _ILK_SOZCUK_RE.match(metin, bas)
    if (m and kaynak[0].isupper() and not _kaynakta(m.group(0))
            and (_CUMLE_SONU_RE.search(kaynak)
                 or len(kaynak.split()) >= _CUMLE_EN_AZ_SOZCUK)):
        metin = metin[:bas] + _tr_buyuk_harf(metin[bas]) + metin[bas + 1:]
        n += 1
    # Kaynağın kendisi cümleye küçük harfle başlıyorsa iç sınırlara dokunulmaz.
    if any(k.group("ilk").islower() for k in _KAYNAK_KUCUK_CUMLE_RE.finditer(kaynak)):
        return metin, n

    def _ic(k: "re.Match[str]") -> str:
        nonlocal n
        ilk = k.group("ilk")
        if (sum(c in _UNLULER for c in k.group("once").lower()) < 2
                or _kaynakta(ilk)):
            return k.group(0)
        n += 1
        return k.group("once") + k.group("ara") + _tr_buyuk_harf(ilk[0]) + ilk[1:]

    return _IC_CUMLE_RE.sub(_ic, metin), n


# Başlıkta ünlü uyumunun karar veremediği sözcük ("Özgül Impuls": "I"dan
# sonraki ünlü kalın, alıntı sözcük): kanıt kitabın kendi gövdesidir. Aynı
# sözcük düzyazıda küçük harfle "impuls" diye geçiyor, "ımpuls" diye hiç
# geçmiyorsa büyüğü "İ"dir; tersi ("İsı" / "ısı") de aynı ölçütle "I" olur.
# Özel ad ("Isaac") küçük harfle geçmediği için kanıtsız kalır, dokunulmaz.
_BASLIK_RE = re.compile(
    r"\\(?:part|chapter|section|subsection|subsubsection)\*?"
    r"(?:\[(?P<kisa>[^\[\]{}\n]*)\])?\s*"
    r"\{(?P<ad>(?:[^{}\n]|\{[^{}\n]*\})*)\}")
_I_SOZCUGU_RE = re.compile(r"(?<![^\W\d_])(?<!\\)([Iİ])([a-zçğıöşü]{2,})(?![^\W\d_])")


def baslik_buyuk_i_onar(govde: str, kaynak: str,
                        ek_mi: Callable[[str, int], bool]) -> Tuple[str, int]:
    """Başlıklardaki yanlış I / İ harfini gövde kanıtıyla düzelt; aynı başlık
    metni (en az iki sözcük) gövdede başka yerde, ör. içindekiler tablosunda
    geçiyorsa orada da. Döner ``(gövde, onarılan başlık sözcüğü)``.

    *ek_mi(metin, konum)*: konumdaki harf dizisi Türkçe çekim eki mi
    ("impulsun" → "impuls" + "un"). Kaynakta küçük harfle AYNEN geçen sözcük
    ("input") yabancı sözcük olabilir: dokunulmaz."""
    if not govde or "\\" not in govde:
        return govde, 0
    kararlar: Dict[str, str] = {}
    fixed = 0

    def _gecer(sozcuk: str) -> bool:
        return any(m.end() == len(govde) or not govde[m.end()].isalpha()
                   or ek_mi(govde, m.end())
                   for m in re.finditer(
                       r"(?<![^\W\d_])(?<!\\)" + re.escape(sozcuk), govde))

    def _karar(m: "re.Match[str]") -> str:
        nonlocal fixed
        word, first, rest = m.group(0), m.group(1), m.group(2)
        if word not in kararlar:
            other, own_low, other_low = (("İ", "ı", "i") if first == "I"
                                         else ("I", "i", "ı"))
            foreign = re.search(r"(?<![^\W\d_])i" + re.escape(rest)
                                + r"(?![^\W\d_])", kaynak or "")
            kararlar[word] = (other + rest if not foreign
                              and _gecer(other_low + rest)
                              and not _gecer(own_low + rest) else word)
        if kararlar[word] != word:
            fixed += 1
        return kararlar[word]

    degisen: Dict[str, str] = {}

    def _baslik(m: "re.Match[str]") -> str:
        whole = m.group(0)
        for ad in ("ad", "kisa"):               # sondan başa: konum kaymaz
            old = m.group(ad)
            if not old:
                continue
            new = _I_SOZCUGU_RE.sub(_karar, old)
            if new != old:
                a, b = m.start(ad) - m.start(), m.end(ad) - m.start()
                whole = whole[:a] + new + whole[b:]
                if len(old.split()) >= 2:
                    degisen[old] = new
        return whole

    out = _BASLIK_RE.sub(_baslik, govde)
    for old, new in degisen.items():
        out = re.sub(r"(?<![^\W\d_])" + re.escape(old) + r"(?![^\W\d_])",
                     lambda _m, _new=new: _new, out)
    return out, fixed


# ---------------------------------------------------------------------------
# 2. Satır içi matematiğe bitişen ek
# ---------------------------------------------------------------------------
# Türkçede simgeye gelen ek kesme işaretiyle yazılır ("$x$'in"). Model eki
# yer tutucuya bitişik ("<<LATEX_3>>ü") ya da boşlukla ("<<LATEX_3>> ü")
# yazabiliyor; geri yazım harfe bitişen formülün ardına boşluk koyduğu için
# iki durumda da "$\vec{a}$ ü döndürür" basılıyordu (bir model denemesi).
# Bitişik durumda ek dizisi latex_pipeline.translator._TR_SUFFIX_RUN_RE ile
# tanınır (çağıran verir); boşluklu durumda yalnız aşağıdaki, tek başına
# Türkçe sözcük OLMAYAN ekler birleştirilir ("de", "da", "ya", "ki", "ile",
# "in", "un", "ün" ayrı sözcük olabilir: dokunulmaz).
BOSLUKLU_EKLER = frozenset({
    "ı", "i", "u", "ü", "yı", "yi", "yu", "yü", "nı", "ni", "nu", "nü",
    "nın", "nin", "nun", "nün", "dır", "dir", "dur", "dür", "tır", "tir",
    "tur", "tür", "dan", "den", "tan", "ten", "ndan", "nden",
})
_HARF_DIZISI_RE = re.compile(r"[^\W\d_]+")
_EK_YER_TUTUCU_RE = re.compile(r"<<LATEX_(\d+)>>")


def matematik_eki_bitistir(translated: str, source: str,
                           satir_ici_matematik: Callable[[int], bool],
                           bitisik_ek: Callable[[str, int], bool],
                           ) -> Tuple[str, int]:
    """Satır içi matematik yer tutucusunun ardındaki Türkçe eki kesme
    işaretiyle bitiştir. Döner ``(metin, sayı)``.

    *satir_ici_matematik(n)*: ``<<LATEX_n>>`` satır içi matematik mi;
    *bitisik_ek(metin, konum)*: konumdaki harf dizisi Türkçe çekim eki mi
    (``glued_turkish_suffix``). Kaynakta yer tutucuya AYNI harf dizisi
    bitişikse ("$n$th", "$x$s") ya da boşluklu ek kaynakta ayrı sözcük
    olarak geçiyorsa ("i" değişkeni) dokunulmaz.
    """
    if not translated or "<<LATEX_" not in translated:
        return translated, 0
    apostrophe = "’" if "’" in translated else "'"
    out = []
    pos = 0
    fixed = 0
    for m in _EK_YER_TUTUCU_RE.finditer(translated):
        end = m.end()
        if end >= len(translated) or not satir_ici_matematik(int(m.group(1))):
            continue
        nxt = translated[end]
        run_at = end
        if nxt == " " and end + 1 < len(translated):
            run_at = end + 1
        run = _HARF_DIZISI_RE.match(translated, run_at)
        if run is None or run.group(0) != run.group(0).lower():
            continue
        suffix = run.group(0)
        after = translated[run.end():run.end() + 1]
        if after and (after.isalnum() or after in "'’_"):
            continue
        if run_at == end:
            if not bitisik_ek(translated, end):
                continue
            if source and (m.group(0) + suffix) in source:
                continue              # kaynakta da bitişik ("$n$th")
        else:
            if suffix not in BOSLUKLU_EKLER:
                continue
            if source and re.search(
                    r"(?<![^\W\d_])" + re.escape(suffix) + r"(?![^\W\d_])",
                    source):
                continue              # kaynakta ayrı sözcük (değişken adı)
        out.append(translated[pos:end])
        out.append(apostrophe)
        pos = run_at
        fixed += 1
    if not fixed:
        return translated, 0
    out.append(translated[pos:])
    return "".join(out), fixed


# ---------------------------------------------------------------------------
# 3. Tek başına bağlaç paragrafı
# ---------------------------------------------------------------------------
# Display matematiklerin arasında tek başına duran bağlaç ("… <display>
# where <display> is the sum …"). Bağlam grubu tutmayınca parça modele TEK
# SÖZCÜK olarak gidiyor; bağlamsız "where" her modelde soru zarfına
# ("nerede") dönebilir. Tablo yalnız matematik anlatımında anlamı tek olan
# bağlaçları taşır; tabloda olmayan parça eskisi gibi modele gider.
BAGLAC_KARSILIKLARI: Dict[str, Dict[str, str]] = {
    "en": {"where": "burada", "and": "ve", "or": "veya", "with": "ve",
           "that is": "yani", "i.e.": "yani", "hence": "dolayısıyla",
           "thus": "böylece", "so that": "öyle ki", "while": "iken"},
    "de": {"wobei": "burada", "wo": "burada", "und": "ve", "oder": "veya",
           "mit": "ve", "das heißt": "yani", "d. h.": "yani", "d.h.": "yani",
           "also": "dolayısıyla", "somit": "böylece", "sodass": "öyle ki"},
    "fr": {"où": "burada", "et": "ve", "ou": "veya", "avec": "ve",
           "c'est-à-dire": "yani", "donc": "dolayısıyla", "ainsi": "böylece"},
    "es": {"donde": "burada", "y": "ve", "o": "veya", "con": "ve",
           "es decir": "yani", "por tanto": "dolayısıyla", "así": "böylece"},
    "it": {"dove": "burada", "e": "ve", "o": "veya", "con": "ve",
           "cioè": "yani", "quindi": "dolayısıyla", "così": "böylece"},
    "ru": {"где": "burada", "и": "ve", "или": "veya", "причём": "burada",
           "причем": "burada", "то есть": "yani", "т. е.": "yani",
           "т.е.": "yani", "следовательно": "dolayısıyla", "откуда": "buradan"},
}
_BAGLAC_KENAR_RE = re.compile(r"^(\s*)(.*?)([\s,;:]*)$", re.S)


def baglac_karsiligi(text: str, source_lang: str = "en") -> Optional[str]:
    """*text* yalnız bir bağlaçsa Türkçe karşılığı (baş boşluğu, sondaki
    virgül / iki nokta ve ilk harfin büyüklüğü korunur); değilse None."""
    table = BAGLAC_KARSILIKLARI.get(source_lang or "en")
    if not table or not text or not text.strip():
        return None
    m = _BAGLAC_KENAR_RE.match(text)
    if m is None:
        return None
    lead, core, tail = m.groups()
    tr = table.get(" ".join(core.split()).casefold())
    if tr is None:
        return None
    if core[:1].isupper():
        tr = {"i": "İ", "ı": "I"}.get(tr[0], tr[0].upper()) + tr[1:]
    return lead + tr + tail


# Tek başına duran İKİ harfli sözcük (liste maddesi, tablo hücresi): dil →
# {sözcük: Türkçesi}. Bu boyda simge, birim ve element kısaltması ("Re",
# "pH", "kg", "He", "In") sözcükten biçimle ayrılamaz; bu yüzden ölçüt
# kapalı tablodur: tabloda olmayan metin ne modele gider ne değişir. Yanıt ve
# bağlaç dışındaki iki harfli sözcükler (edat, zamir) tek başına anlam
# taşımadığından alınmadı. Bağlaçların karşılığı BAGLAC_KARSILIKLARI'ndadır.
KISA_SOZCUKLER: Dict[str, Dict[str, str]] = {
    "en": {"no": "hayır", "if": "eğer",
           "or": BAGLAC_KARSILIKLARI["en"]["or"]},
    "de": {"ja": "evet"},
    "fr": {"et": BAGLAC_KARSILIKLARI["fr"]["et"],
           "ou": BAGLAC_KARSILIKLARI["fr"]["ou"]},
    "es": {"sí": "evet", "no": "hayır"},
    "it": {"sì": "evet", "no": "hayır"},
    "ru": {"да": "evet"},
}


def kisa_sozcuk_karsiligi(text: str, source_lang: str = "en") -> Optional[str]:
    """*text* tek başına duran iki harfli bir yanıt / bağlaçsa ("No", "Ja",
    "Да", "Sí", "or") Türkçesi (kenar boşluğu ve ilk harfin büyüklüğü
    korunur); değilse None. Tamamı büyük harfli Latin dizi kısaltma ya da
    formüldür ("NO" azot oksit): None."""
    core = (text or "").strip()
    tr = KISA_SOZCUKLER.get(source_lang or "en", {}).get(core.lower())
    if tr is None or (core.isupper() and core.isascii()):
        return None
    if core[0].isupper():
        tr = {"i": "İ", "ı": "I"}.get(tr[0], tr[0].upper()) + tr[1:]
    start = text.index(core)
    return text[:start] + tr + text[start + len(core):]


# ---------------------------------------------------------------------------
# 4. Matematik içindeki düzyazı (\text{…})
# ---------------------------------------------------------------------------
# Karar (beta raporu kusur #12, "p = const."): KURALA BAĞLA.
#   * Matematik modele HİÇ gitmez (yer tutucu); içindeki \text{…} parçası da
#     gitmez. Parçayı bağlamsız modele çevirtmek söz dizimini bozar
#     ("\text{for all } x" → "için x") ve alt simge kısaltmalarını ("max",
#     "eff", "esc") çevirir; bu yüzden model yolu YOK.
#   * Yerinde, sözcük sırası değişmeden okunabilen KAPALI bir sözcük kümesi
#     tabloyla çevrilir ("const." → "sabit", "otherwise" → "aksi hâlde",
#     "and" → "ve", "or" → "veya", "where" → "burada", "if" → "eğer").
#   * Tabloda olmayan düzyazı ("for all", birkaç sözcüklü açıklama) AYNEN
#     kalır ve sayılır (kayıpsız; koşu istatistiğinde görünür).
#   * Alt / üst simgedeki metin, birim, Roma rakamı, tek harf çevrilmez.
# Derlenebilirlik: yalnız metin kipindeki komutların (\text, \textrm,
# \textit, \textbf, \mbox, \intertext) içeriği Türkçe harf alabilir;
# matematik yazı tipi komutlarında (\mathrm, \operatorname) Türkçe harfli
# karşılık YAZILMAZ (matematik fontunda glif olmayabilir), yalnız ASCII
# karşılık ("sabit") yazılır.
MATEMATIK_METNI_ORTAM_DEGISKENI = "KITAPCEVIR_MATEMATIK_METNI"
# "kural": tabloyla çevir (varsayılan); "koru": hiç dokunma.
MATEMATIK_METNI_VARSAYILAN = "kural"
MATEMATIK_METNI_KIPLERI = ("kural", "koru")

MATEMATIK_METNI_TABLOSU: Dict[str, Dict[str, str]] = {
    "en": {"const": "sabit", "const.": "sabit", "constant": "sabit",
           "cst": "sabit", "cst.": "sabit", "otherwise": "aksi hâlde",
           "else": "aksi hâlde", "and": "ve", "or": "veya",
           "where": "burada", "with": "ile", "if": "eğer",
           "i.e.": "yani", "that is": "yani", "such that": "öyle ki",
           "for": "için", "when": "iken", "elsewhere": "diğer yerlerde"},
    "de": {"const": "sabit", "const.": "sabit", "konst": "sabit",
           "konst.": "sabit", "konstant": "sabit", "sonst": "aksi hâlde",
           "und": "ve", "oder": "veya", "wobei": "burada", "mit": "ile",
           "falls": "eğer", "wenn": "eğer", "für": "için",
           "d. h.": "yani", "d.h.": "yani"},
    "fr": {"const": "sabit", "const.": "sabit", "cste": "sabit",
           "constante": "sabit", "sinon": "aksi hâlde", "et": "ve",
           "ou": "veya", "où": "burada", "avec": "ile", "si": "eğer",
           "pour": "için"},
    "es": {"const": "sabit", "const.": "sabit", "cte": "sabit",
           "cte.": "sabit", "constante": "sabit", "y": "ve", "o": "veya",
           "donde": "burada", "con": "ile", "si": "eğer", "para": "için",
           "en otro caso": "aksi hâlde"},
    "it": {"const": "sabit", "const.": "sabit", "cost": "sabit",
           "cost.": "sabit", "costante": "sabit", "altrimenti": "aksi hâlde",
           "e": "ve", "o": "veya", "dove": "burada", "con": "ile",
           "se": "eğer", "per": "için"},
    "ru": {"const": "sabit", "const.": "sabit", "конст": "sabit",
           "конст.": "sabit", "иначе": "aksi hâlde", "и": "ve",
           "или": "veya", "где": "burada", "при": "için", "если": "eğer",
           "для": "için"},
}
# Söz dizimi yüzünden yalnız bağımsız dururken (denklemin sonunda, virgülle
# ayrılmış) çevrilenler: ardından koşul ifadesi geliyorsa Türkçede ifadenin
# ARKASINA geçmeleri gerekir ("x > 0 için"); yerinde çeviri "için x > 0"
# basar. Bu sözcükler yalnız \text{…} ardından matematik gelmiyorsa çevrilir.
_ARDA_GELEN = frozenset({"için", "iken", "ile"})
_METIN_KOMUTLARI = ("text", "textrm", "textit", "textbf", "textnormal",
                    "mbox", "intertext", "shortintertext")
_FONT_KOMUTLARI = ("mathrm", "operatorname", "mathit", "mathsf")
_MAT_METIN_RE = re.compile(
    r"\\(" + "|".join(_METIN_KOMUTLARI + _FONT_KOMUTLARI) + r")\s*\{([^{}]*)\}")
_MAT_KENAR_RE = re.compile(r"^([\s~,;:\\]*)(.*?)([\s~,;:\\]*)$", re.S)
_DUZYAZI_RE = re.compile(r"[^\W\d_]{2,}(?:\s+[^\W\d_]{2,})+")


def matematik_metni_kipi(value: Optional[str] = None) -> str:
    raw = value if value is not None else os.environ.get(
        MATEMATIK_METNI_ORTAM_DEGISKENI, "")
    raw = (raw or "").strip().lower()
    return raw if raw in MATEMATIK_METNI_KIPLERI else MATEMATIK_METNI_VARSAYILAN


def _simge_konumunda(math: str, start: int) -> bool:
    """\\text{…} alt / üst simge konumunda mı ("x_\\text{max}", "T^{\\text{in}}")?"""
    before = math[:start].rstrip()
    if before.endswith(("_", "^")):
        return True
    return bool(re.search(r"[_^]\{[^{}]*\Z", before))


def matematik_metnini_cevir(math: str, source_lang: str = "en",
                            kip: Optional[str] = None) -> Tuple[str, int, int]:
    """Matematik öğesinin içindeki düzyazıyı tabloyla çevir.

    Döner ``(öğe, çevrilen, korunan_düzyazı)``: *korunan_düzyazı* tabloda
    olmadığı için kaynak dilde bırakılan çok sözcüklü \\text{…} sayısıdır.
    Öğenin geri kalanı BİREBİR aynıdır.
    """
    if not math or "\\" not in math or matematik_metni_kipi(kip) != "kural":
        return math, 0, 0
    table = MATEMATIK_METNI_TABLOSU.get(source_lang or "en")
    if not table:
        return math, 0, 0
    done = kept = 0

    def _sub(m: "re.Match[str]") -> str:
        nonlocal done, kept
        cmd, body = m.group(1), m.group(2)
        if _simge_konumunda(math, m.start()):
            return m.group(0)
        edge = _MAT_KENAR_RE.match(body)
        lead, core, tail = edge.groups() if edge else ("", body, "")
        key = " ".join(core.split()).casefold()
        tr = table.get(key)
        if tr is None:
            if cmd in _METIN_KOMUTLARI and _DUZYAZI_RE.search(core):
                kept += 1
            return m.group(0)
        if cmd in _FONT_KOMUTLARI and not tr.isascii():
            return m.group(0)
        if tr in _ARDA_GELEN:
            rest = math[m.end():].lstrip()
            if rest and not rest.startswith(("\\]", "$", "\\)", "\\end", "\\\\",
                                             "&", ",", ".", ";")):
                kept += 1             # yerinde çevrilemez: kaynak dilde kaldı
                return m.group(0)
        if core[:1].isupper():
            tr = {"i": "İ", "ı": "I"}.get(tr[0], tr[0].upper()) + tr[1:]
        done += 1
        return "\\" + cmd + "{" + lead + tr + tail + "}"

    return _MAT_METIN_RE.sub(_sub, math), done, kept


# ---------------------------------------------------------------------------
# 5. Düz metindeki Yunan harfleri ve tek simgeler (C1, dalga C; bulgu B-8)
# ---------------------------------------------------------------------------
# Kaynak düz metinde Unicode Yunan harfi ("Letting ν be the angle") ve tek
# simge ("x → ∞") taşıyabilir; bunlar yer tutucu DEĞİLDİR, modele giderler.
# 11 Kasım ölçümünde üç koşunun üçünde de hepsi korunmuştu (13/13, 11/11,
# 11/11); bulgunun kanıt cümlesinde kaynağın kendisi "mu" yazıyordu. Kural
# bu yüzden koruma bekçisidir, yer tutucu değil (yer tutucu sayısını
# artırmak B-2'deki kaybı büyütürdü):
#   * model harfi OKUNUŞUNA çevirdiyse ("Nu'nun", "pi") harf geri yazılır;
#     yalnız harf çeviride eksikse ve okunuş kaynakta sözcük olarak
#     geçmiyorsa (kaynağın yazdığı "mu" korunur);
#   * harfe gelen ek kesme işaretiyle bağlanır ("νnün" / "ν nün" → "ν'nün");
#   * hâlâ eksik kalan harf / simge sayılır; katı kipte parça geri alınır.
# Harf → okunuşları (İngilizce ve Türkçe yazılış). Türkçede başka anlamı
# olan kısa yazılışlar ("ki", "fi", "ro", "kapa") tabloda YOKTUR.
YUNAN_OKUNUSLARI: Dict[str, Tuple[str, ...]] = {
    "α": ("alpha", "alfa"), "β": ("beta",), "γ": ("gamma", "gama"),
    "δ": ("delta",), "ε": ("epsilon",), "ζ": ("zeta",), "η": ("eta",),
    "θ": ("theta", "teta"), "ι": ("iota",), "κ": ("kappa",),
    "λ": ("lambda", "lamda"), "μ": ("mu", "mü"), "ν": ("nu", "nü"),
    "ξ": ("xi", "ksi"), "ο": ("omicron", "omikron"), "π": ("pi",),
    "ρ": ("rho",), "σ": ("sigma",), "τ": ("tau",),
    "υ": ("upsilon", "ipsilon"), "φ": ("phi",), "χ": ("chi", "khi"),
    "ψ": ("psi",), "ω": ("omega",),
}
# Türkçede ayrı sözcük olan okunuş (soru eki "mu", "mü"): yalnız büyük harfle
# başlıyorsa ya da kesme işaretli ek almışsa harfin okunuşu sayılır.
_TURKCE_SOZCUK_OKUNUS = frozenset({"mu", "mü"})
# Aynı harfin başka kod noktaları (mikro işareti, simge biçimleri) → temel harf.
YUNAN_DENKLERI = {"µ": "μ", "ϕ": "φ", "ϑ": "θ", "ϵ": "ε", "ϱ": "ρ", "ς": "σ",
                  "ϖ": "π", "ϰ": "κ"}
# Kaybı sayılan tek simgeler (düz metinde karşılığı sözcükle yazılmayanlar;
# "°" ve "×" Türkçede "derece" / "kez" diye yazılabildiği için listede yok).
TEK_SIMGELER = "∞±∂∇√∑∫∏∈∉⊂⊆∪∩∀∃ℏ→↔⇒⇔"
SIMGE_BEKCISI_ORTAM_DEGISKENI = "KITAPCEVIR_SIMGE_BEKCISI"
# "say": eksik harf / simge sayılır ve günlüğe yazılır (varsayılan; çeviri
# basılır). "geri_al": parça sayı bekçisindeki gibi geri alınır ve kurtarma
# sırasına girer. Varsayılanın "say" olma gerekçesi: katı kipin özgün dilde
# kalan parça sayısına etkisi gerçek modelle ölçülmedi.
SIMGE_BEKCISI_VARSAYILAN = "say"
SIMGE_BEKCISI_KIPLERI = ("say", "geri_al")

_YUNAN_RE = re.compile(r"[Ͱ-Ͽἀ-῿µ]")
_TEK_SIMGE_RE = re.compile("[" + re.escape(TEK_SIMGELER) + "]")
_DIZGI_YER_TUTUCU_RE = re.compile(r"<<\s*[A-Za-z][^<>\n]{0,24}>>")
_KESME_ISARETLERI = KESME_ISARETLERI     # tek kaynak: yerel_display


def simge_bekcisi_kipi(value: Optional[str] = None) -> str:
    raw = value if value is not None else os.environ.get(
        SIMGE_BEKCISI_ORTAM_DEGISKENI, "")
    raw = (raw or "").strip().lower()
    return raw if raw in SIMGE_BEKCISI_KIPLERI else SIMGE_BEKCISI_VARSAYILAN


def _temel(ch: str) -> str:
    return YUNAN_DENKLERI.get(ch, ch)


def _yunan_sayimi(text: str) -> "Counter[str]":
    return Counter(_temel(c) for c in _YUNAN_RE.findall(
        _DIZGI_YER_TUTUCU_RE.sub(" ", text or "")))


def simge_kaybi(source: str, translated: str) -> "Counter[str]":
    """Kaynağın düz metnindeki tek simgelerden (TEK_SIMGELER) çeviride eksik
    kalanlar (yer tutucunun içi sayılmaz)."""
    src = Counter(_TEK_SIMGE_RE.findall(_DIZGI_YER_TUTUCU_RE.sub(" ", source or "")))
    if not src:
        return Counter()
    out = Counter(_TEK_SIMGE_RE.findall(
        _DIZGI_YER_TUTUCU_RE.sub(" ", translated or "")))
    return src - out


def yunan_harflerini_onar(translated: str, source: str,
                          ) -> Tuple[str, int, "Counter[str]"]:
    """Modelin okunuşuna çevirdiği Yunan harfini geri yaz. Döner ``(metin,
    onarılan, kayıp)``; *kayıp*: onarımdan sonra da çeviride eksik kalan
    harflerin sayımı (temel harf → adet).

    Onarım koşulları: harf kaynağın düz metninde çeviridekinden ÇOK geçiyor;
    okunuşu çeviride ayrı sözcük olarak duruyor ve kaynakta sözcük olarak
    geçmiyor; okunuş eksik harflerden yalnız BİRİNE uyuyor (δ ile Δ ikisi
    de eksikse tahmin yok). Ek aynen kalır ("Nu'nun" → "ν'nun")."""
    if not translated or not source or not _YUNAN_RE.search(source):
        return translated, 0, Counter()
    src = _yunan_sayimi(source)
    missing = src - _yunan_sayimi(translated)
    if not missing:
        return translated, 0, missing
    # Kaynaktaki yazılış (ilk görülen kod noktası) geri yazılır.
    written: Dict[str, str] = {}
    for c in _YUNAN_RE.findall(_DIZGI_YER_TUTUCU_RE.sub(" ", source)):
        written.setdefault(_temel(c), c)
    by_name: Dict[str, list] = {}
    for letter in missing:
        for name in YUNAN_OKUNUSLARI.get(letter.lower(), ()):
            by_name.setdefault(name, []).append(letter)
    fixed = 0
    out = translated
    for name, letters in sorted(by_name.items(), key=lambda kv: -len(kv[0])):
        if len(letters) != 1 or missing[letters[0]] <= 0:
            continue
        letter = letters[0]
        if re.search(r"(?<![^\W\d_])" + re.escape(name) + r"(?![^\W\d_])",
                     source, re.IGNORECASE):
            continue                       # kaynağın kendi sözcüğü
        # Model harfi komut olarak da yazabilir ("\\nu"): ters bölüyle birlikte
        # değişir, yoksa "\\ν" tanımsız komut olurdu.
        rx = re.compile(r"(?:(?<![^\W\d_])(?<!\\)|(?<!\\)\\)("
                        + re.escape(name[0].upper())
                        + r"|" + re.escape(name[0]) + r")" + re.escape(name[1:])
                        + r"(?![^\W\d_])")

        def _sub(m: "re.Match[str]", _l=letter, _n=name) -> str:
            nonlocal fixed
            if missing[_l] <= 0:
                return m.group(0)
            if _n in _TURKCE_SOZCUK_OKUNUS:
                after = m.string[m.end():m.end() + 1]
                if not (m.group(1).isupper()
                        or (after and after in _KESME_ISARETLERI)):
                    return m.group(0)      # Türkçe soru eki olabilir
            missing[_l] -= 1
            fixed += 1
            return written.get(_l, _l)

        out = rx.sub(_sub, out)
    return out, fixed, +missing


def yunan_eki_bitistir(translated: str, source: str,
                       bitisik_ek: Callable[[str, int], bool],
                       ) -> Tuple[str, int]:
    """Düz metindeki tek Yunan harfine gelen Türkçe eki kesme işaretiyle
    bağla ("νnün" / "ν nün" → "ν'nün"). Döner ``(metin, sayı)``.

    Harf tek başına bir simge olmalı (önünde harf yok). Bitişik durumda
    harf dizisi Türkçe ek dizisi olmalı (*bitisik_ek*) ve aynı bitişik
    yazılış kaynakta geçmemeli ("μm" birimdir); boşluklu durumda yalnız
    ayrı sözcük olmayan ekler (BOSLUKLU_EKLER) ve ek kaynakta ayrı sözcük
    değilse."""
    if not translated or not _YUNAN_RE.search(translated):
        return translated, 0
    apostrophe = "’" if "’" in translated else "'"
    src_norm = "".join(_temel(c) for c in (source or ""))
    out = []
    pos = 0
    fixed = 0
    for m in _YUNAN_RE.finditer(translated):
        start, end = m.span()
        if start < pos:
            continue
        before = translated[start - 1:start]
        if before and (before.isalpha() or before == "\\"):
            continue
        if end >= len(translated):
            continue
        run_at = end
        if translated[end] == " " and end + 1 < len(translated):
            run_at = end + 1
        run = _HARF_DIZISI_RE.match(translated, run_at)
        if run is None or run.group(0) != run.group(0).lower():
            continue
        suffix = run.group(0)
        if _YUNAN_RE.search(suffix):
            continue
        after = translated[run.end():run.end() + 1]
        if after and (after.isalnum() or after in "'’_"):
            continue
        if run_at == end:
            if not bitisik_ek(translated, end):
                continue
            if (_temel(m.group(0)) + suffix) in src_norm:
                continue                   # kaynakta da bitişik ("μm")
        else:
            if suffix not in BOSLUKLU_EKLER:
                continue
            if source and re.search(
                    r"(?<![^\W\d_])" + re.escape(suffix) + r"(?![^\W\d_])",
                    source):
                continue
        out.append(translated[pos:end])
        out.append(apostrophe)
        pos = run_at
        fixed += 1
    if not fixed:
        return translated, 0
    out.append(translated[pos:])
    return "".join(out), fixed


__all__ = [
    "KISA_SOZCUKLER", "baslik_buyuk_i_onar", "kisa_sozcuk_karsiligi",
    "BAGLAC_KARSILIKLARI", "BOSLUKLU_EKLER", "MATEMATIK_METNI_ORTAM_DEGISKENI",
    "MATEMATIK_METNI_TABLOSU", "MATEMATIK_METNI_VARSAYILAN", "baglac_karsiligi",
    "matematik_eki_bitistir", "matematik_metni_kipi", "matematik_metnini_cevir",
    "noktasiz_buyuk_i_onar",
    "SIMGE_BEKCISI_ORTAM_DEGISKENI", "TEK_SIMGELER", "YUNAN_DENKLERI",
    "YUNAN_OKUNUSLARI", "simge_bekcisi_kipi", "simge_kaybi",
    "yunan_eki_bitistir", "yunan_harflerini_onar",
]
