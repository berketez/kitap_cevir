# -*- coding: utf-8 -*-
"""Kiril indis onarımı (BUG_CORPUS P8, 10 Kasım 2026).

Rusça teknik kitaplarda formül indisleri dik (roman) Kiril kısaltmalardır
(``p_к`` = камера, ``F_кр`` = критическое, ``w_вх`` = вход). Formül OCR'ı
(Surya/texify) Kiril bilmez; her harfi biçimce benzeyen Latin ya da Yunan
harfine çevirir ve aynı indisi tutarsız yazar: к -> ``\\kappa`` / ``\\rm k``
/ ``K`` / ``x``; кр -> ``\\kappa p`` / ``KP`` / ``\\rm kp``; из -> ``\\rm H3``
/ ``\\text{M3}``; вх -> ``\\rm BX`` / ``\\rm bx``.

Ölçüm (JRD Kitap 1, 386 sayfa): 6.582 indisten yalnız 64'ü Kiril okunmuş.
Çeviride ajanlar bunları elle onarmıştı; o onarımlar (3.837 formül, hizalı)
bu modülün doğruluk ölçütüdür (``tests/test_kiril_indis_20261110.py``).

Yöntem (yalnız belge ağırlıklı olarak Kiril ise ve yalnız ALT İNDİS
konumunda):

1. İndis "sözcüklere" ayrılır. Dik sarmal (``\\rm``, ``\\text{}``,
   ``\\mathrm{}`` …) içindeki harf dizisi ya da sarmalsız Latin/Yunan
   belirteç dizisi bir sözcüktür.
2. Her belirtecin biçimce karışabildiği Kiril harfler ``BENZER`` tablosundan
   alınır; sözcüğün aday okunuşları üretilir.
3. Adaylardan **tam olarak biri** kısaltma sözlüğündeyse (``KISALTMALAR`` +
   kitabın OCR'ın doğru okuduğu kendi Kiril indisleri) sözcük
   ``\\text{…}`` olarak yazılır. Hiçbiri ya da birden çoğu sözlükteyse
   dokunulmaz ve "çözülemeyen" olarak rapora yazılır.
4. Güçlü Yunan belirteçleri (``\\kappa``, ``\\Phi``, ``\\phi``, ``\\pi``)
   sözcük çözülemese de tek harf olarak çevrilir: indis konumunda bunların
   gerçek Yunan harfi olması ölçümde %2'nin altında.

Dokunulmayanlar: taban (indis olmayan) konumdaki her şey; yalnız görünüşü
Kiril eşiyle aynı harflerden oluşan sözcükler (``a``, ``c``, ``p``, ``co``:
basılı görünüş zaten doğru); sarmalsız tek küçük Latin harf (``n``, ``r``,
``k``, ``x``: gerçek indis olabilir); bilinen Latin indis sözcükleri
(``max``, ``min``, ``opt`` …).

Kayıpsızlık: indis içeriğinin harfleri yalnız biçimce eşdeğeriyle değişir;
harf sayısı, rakamlar ve noktalama aynı kalır. Her değişiklik sayılarak
raporlanır (``IndisRaporu``).

Taranmış Kiril kitapta ayrıca (``tarama_onar``; ``ocr_cop`` çağırır):
matematiğe düşmüş küçük harfli sözcükler, birimler, noktası düşmüş bölüm
numarası, bitişmiş sayı aralığı, oksit formülleri, ``\\lg`` okunmuş ``tg``,
Mach sayısının yazı tipi ve karışık alfabeli sözcükler onarılır.

Sözleşme: ``onar_raporlu(markdown) -> (markdown, IndisRaporu)``; PDF
gerektirmez. Dönüştürücüde ``matematik_bekci``'den sonra çağrılır.
"""
from __future__ import annotations

import itertools
import logging
import re
from dataclasses import dataclass, field
from typing import Dict, FrozenSet, Iterable, List, Optional, Sequence, Set, Tuple

from latex_pipeline.matematik_onarim import matematik_bolgeleri

logger = logging.getLogger(__name__)

# ---------------------------------------------------------------------------
# Sabitler
# ---------------------------------------------------------------------------

# Belge "Kiril" sayılır: matematik dışındaki harflerin en az bu oranı Kiril.
KIRIL_BELGE_ORANI = 0.5
# Karar için en az bu kadar harf gerekir (kısa parçada karar verilmez).
KIRIL_BELGE_ENAZ_HARF = 200
# Bir sözcük için üretilecek en çok aday okunuş (patlamaya karşı).
ENCOK_ADAY = 256

# OCR belirteci -> karışabildiği Kiril harfler (biçim benzerliği). Ölçüm:
# JRD Kitap 1 ajan onarımları. Yalnız GÖRÜNÜŞÜ farklı çiftler onarımı
# tetikler; görünüşü aynı olanlar (ES_GORUNUM) tek başına tetiklemez.
BENZER: Dict[str, Tuple[str, ...]] = {
    # Latin küçük
    "a": ("а",), "b": ("в",), "c": ("с",), "e": ("е", "в"), "k": ("к",),
    "m": ("т", "м"), "n": ("п", "д"), "o": ("о",), "p": ("р",), "r": ("г", "т"),
    "t": ("т",), "u": ("и",), "x": ("х", "к"), "y": ("у", "ч"),
    "v": ("у",), "w": ("ш",), "l": ("л",), "g": ("д",), "s": ("з",),
    # Latin büyük (OCR büyük/küçük ayrımını tutmaz: küçük Kiril)
    "A": ("а",), "B": ("в",), "C": ("с", "С"), "D": ("р",), "E": ("е",),
    "H": ("н", "и"), "K": ("к",), "M": ("м", "и"), "O": ("о",), "P": ("р",),
    "T": ("т",), "X": ("х",), "Y": ("у",), "V": ("у",),
    # Rakam (yalnız sözcük içinde)
    "0": ("о",), "3": ("з",), "6": ("б",), "4": ("ч",),
    # Yunan
    r"\kappa": ("к",), r"\Phi": ("ф",), r"\phi": ("ф",), r"\varphi": ("ф",),
    r"\pi": ("п",), r"\Pi": ("п", "П"), r"\Gamma": ("г", "Г"),
    r"\tau": ("т",), r"\mu": ("и", "ц"), r"\chi": ("х",),
    r"\lambda": ("л",), r"\sigma": ("э",), r"\epsilon": ("е", "э"),
    r"\varepsilon": ("е", "э"), r"\delta": ("б",), r"\omega": ("ш",),
}
# Sözcük çözülemese de tek başına çevrilen güçlü belirteçler.
GUCLU_YUNAN: Dict[str, str] = {
    r"\kappa": "к", r"\Phi": "ф", r"\phi": "ф", r"\pi": "п", r"\Pi": "п",
}
# Onarımı tetikleyen (indis konumunda gerçek olması beklenmeyen) Yunan.
TETIK_YUNAN: FrozenSet[str] = frozenset((
    r"\kappa", r"\Phi", r"\phi", r"\pi", r"\Pi", r"\Gamma", r"\tau",
    r"\mu", r"\chi", r"\lambda", r"\sigma", r"\delta", r"\omega"))
# Görünüşü Kiril eşiyle aynı Latin harfler: yalnız bunlardan oluşan sözcük
# zaten doğru basılır, dokunulmaz.
ES_GORUNUM: FrozenSet[str] = frozenset("aceopxy")
# Büyük harfli kimyasal formüller (indiste gerçek olabilir: p_{CO}).
KIMYASAL: FrozenSet[str] = frozenset((
    "CO", "OH", "NO", "HF", "CH", "NH", "BO", "HO", "CN", "ON", "HCl"))
# Çözülmüş bir kısaltmaya açık ayırıcıyla bağlı tek harfin karşılığı.
BULASMA: Dict[str, str] = {
    "r": "г", "o": "о", "O": "о", "H": "н", "c": "с", "C": "с", "B": "в",
    "T": "т", r"\tau": "т", "p": "р", "P": "р", "y": "у", "n": "п",
    "k": "к", "K": "к", "x": "х", r"\Gamma": "г", "t": "т", "e": "е",
    r"\kappa": "к", r"\pi": "п", r"\phi": "ф", r"\Phi": "ф",
}
# Sarmalsız tek harf olarak da çevrilen büyük Latin harfler (ölçüm: K 15/15).
TEK_BUYUK: Dict[str, str] = {"K": "к"}
# Dik sarmal içinde tek harf olarak çevrilenler (ölçüm: \rm k 116/118,
# \rm K 35/35, \rm H 93/98, \rm n 56/59, \rm T 27/32, \rm M 7/8).
TEK_SARMALLI: Dict[str, str] = {
    "k": "к", "K": "к", "H": "н", "n": "п", "T": "т", "M": "м",
    r"\phi": "ф", r"\Phi": "ф", r"\kappa": "к", r"\pi": "п",
}
# Bilinen Latin indis sözcükleri (çevrilmez).
LATIN_SOZCUKLER: FrozenSet[str] = frozenset((
    "max", "min", "opt", "const", "id", "lim", "sup", "inf", "exp", "idem",
))
# İndiste bunlardan biri varsa indis bir ifadedir (gerçek Yunan/Latin
# simgeler: "\\kappa+1", "\\kappa=0"): dokunulmaz.
IFADE_ISARETLERI: FrozenSet[str] = frozenset("=+<>/()[]|*")

# Rusça teknik metinlerde indis olarak kullanılan kısaltmalar. Tek harfler
# ayrıca (her Kiril küçük harf geçerli bir indistir).
KISALTMALAR: FrozenSet[str] = frozenset((
    # genel mühendislik
    "кр", "вх", "вых", "ср", "ст", "пр", "тр", "гр", "ск", "из", "об", "вн",
    "внут", "нар", "нач", "кон", "ном", "опт", "расч", "доп", "пот", "эф",
    "уд", "ид", "теор", "экс", "эксп", "изб", "полн", "пол", "пост", "вращ",
    "колеб", "хим", "кин", "тв", "газ", "ж", "нас", "кип", "пл", "конд",
    "дис", "ад", "рад", "тан", "раб", "ок", "ог", "уч", "закр", "докр",
    "обр", "прод", "реакц", "деф", "пос", "ож", "дозв", "станд", "перех",
    "эл", "недос", "пуск", "кк", "рт", "нк", "мех", "тепл", "охл", "зв",
    "дв", "сопл", "атм", "вак", "зем", "пуст", "сум", "общ", "эк", "экв",
    "макс", "мин", "ист", "действ", "пред", "крит", "тур", "нас", "бак",
    "маг", "под", "отб", "расш", "вязк", "лам", "турб",
    # büyük harfli kısaltmalar
    "ПС", "ГГ", "КС", "ТНА", "ЖРД", "ДУ", "РН", "ЛА", "КПД", "РД", "ГДЛ",
))
_KIRIL_KUCUK = "абвгдежзиклмнопрстуфхцчшщэюя"

# Dik yazı sarmalları: \text{…}, \mathrm{…} … (grup alan) ve \rm (bildirim).
_SARMAL_KOMUT_RE = re.compile(
    r"\\(?:text|textrm|mathrm|mathsf|mathbf|textbf|mathit|operatorname)\s*\{")
_BILDIRIM_RE = re.compile(r"\\(?:rm|bf|sf|it)(?![A-Za-z])\s*")
_STIL_RE = re.compile(r"\\(?:scriptscriptstyle|scriptstyle|displaystyle|textstyle)(?![A-Za-z])\s*")
_KIRIL_RE = re.compile(r"[А-Яа-яЁё]")
_MATEMATIK_DIK_RE = re.compile(r"\\(?:rm|mathrm|mathsf|mathbf|bf|sf)(?![A-Za-z])")
_BELIRTEC_RE = re.compile(
    r"\\[A-Za-z]+(?![A-Za-z])|\\.|[A-Za-zА-Яа-яЁё]|\d|\s+|.", re.S)


# ---------------------------------------------------------------------------
# Rapor
# ---------------------------------------------------------------------------

@dataclass
class IndisRaporu:
    uygulandi: bool = False                 # belge Kiril sayıldı mı
    degisen: Dict[Tuple[str, str], int] = field(default_factory=dict)
    cozulemeyen: Dict[str, int] = field(default_factory=dict)
    denetlenen: int = 0                     # bakılan indis sayısı
    tutarlilik: int = 0                     # kitap içi tutarlılıkla onarılan
    duzyazi: Dict[str, int] = field(default_factory=dict)   # $\\Pi C$ -> ПС
    sekil_harfi: int = 0                    # "рис. 9.6, $\\delta$" -> б

    def degisiklik(self, once: str, sonra: str) -> None:
        k = (once, sonra)
        self.degisen[k] = self.degisen.get(k, 0) + 1

    def coz_yok(self, once: str) -> None:
        self.cozulemeyen[once] = self.cozulemeyen.get(once, 0) + 1

    @property
    def toplam(self) -> int:
        return sum(self.degisen.values())


# ---------------------------------------------------------------------------
# Belge dili
# ---------------------------------------------------------------------------

def kiril_belge_mi(markdown: str) -> bool:
    """Matematik dışındaki harflerin çoğu Kiril mi?"""
    disi: List[str] = []
    imlec = 0
    for bas, son in matematik_bolgeleri(markdown):
        disi.append(markdown[imlec:bas])
        imlec = son
    disi.append(markdown[imlec:])
    metin = "".join(disi)
    kiril = len(_KIRIL_RE.findall(metin))
    latin = len(re.findall(r"[A-Za-z]", metin))
    if kiril + latin < KIRIL_BELGE_ENAZ_HARF:
        return False
    return kiril / (kiril + latin) >= KIRIL_BELGE_ORANI


def kitap_kisaltmalari(markdown: str) -> Set[str]:
    """Kitabın OCR'ın doğru okuduğu kendi Kiril indis sözcükleri (tümü Kiril,
    en az iki harf, en az iki kez geçen)."""
    say: Dict[str, int] = {}
    for bas, son in matematik_bolgeleri(markdown):
        for m in re.finditer(r"(?<![А-Яа-яЁё])[а-яё]{2,8}(?![А-Яа-яЁё])",
                             markdown[bas:son]):
            say[m.group(0)] = say.get(m.group(0), 0) + 1
    return {k for k, v in say.items() if v >= 2}


# ---------------------------------------------------------------------------
# Sözcük çözümü
# ---------------------------------------------------------------------------

def _adaylar(belirtecler: Sequence[str]) -> Optional[List[str]]:
    """Belirteç dizisinin Kiril aday okunuşları; çevrilemeyen belirteç
    varsa ``None``. Zaten Kiril olan harf kendisi olarak kalır."""
    secenekler: List[Tuple[str, ...]] = []
    for b in belirtecler:
        if _KIRIL_RE.fullmatch(b):
            secenekler.append((b,))
        elif b in BENZER:
            secenekler.append(BENZER[b])
        else:
            return None
    toplam = 1
    for s in secenekler:
        toplam *= len(s)
        if toplam > ENCOK_ADAY:
            return None
    return ["".join(p) for p in itertools.product(*secenekler)]


def _sozluk_secimi(adaylar: Iterable[str], sozluk: Set[str],
                   tek_harf: bool = True) -> Optional[str]:
    """Adaylardan sözlükteki TEK okunuşu seç. Önce yerleşik kısaltmalar;
    orada hiç yoksa kitabın kendi indis sözcükleri. Birden çok uyan varsa
    ``None`` (belirsiz)."""
    kume = set(adaylar)
    for kaynak in (KISALTMALAR, sozluk):
        uyan = sorted(a for a in kume if (
            a in kaynak or (tek_harf and len(a) == 1 and a in _KIRIL_KUCUK)))
        if len(uyan) == 1:
            return uyan[0]
        if len(uyan) > 1:
            return None
    return None


def sozcuk_coz(belirtecler: Sequence[str], sozluk: Set[str],
               sarmalli: bool) -> Optional[str]:
    """Bir indis sözcüğünü Kiril okunuşuna çöz; çözülemezse ``None``.

    ``sarmalli``: sözcük dik yazı sarmalı içinde mi (``\rm kp``). Onarım
    için sözcükte bir tetikleyici aranır: Kiril harf, Yunan belirteci ya da
    görünüşü Kiril eşinden farklı bir Latin harf. Yalnız eş görünümlü
    harflerden oluşan sözcük (``co``, ``cp``) zaten doğru basılır.
    """
    bel = [b for b in belirtecler if not b.isspace()]
    if not bel:
        return None
    if all(_KIRIL_RE.fullmatch(b) for b in bel):
        return None                              # zaten Kiril
    duz = "".join(bel)
    if duz.lower() in LATIN_SOZCUKLER:
        return None
    if len(bel) > 1 and duz in KIMYASAL:
        return None
    if len(bel) == 1:
        b = bel[0]
        if sarmalli:
            return TEK_SARMALLI.get(b)
        return GUCLU_YUNAN.get(b) or TEK_BUYUK.get(b)
    tetik = any(_KIRIL_RE.fullmatch(b) or b in TETIK_YUNAN
                or (len(b) == 1 and b.isalpha() and b not in ES_GORUNUM)
                for b in bel)
    if not tetik:
        return None
    adaylar = _adaylar(bel)
    if adaylar is None:
        return None
    return _sozluk_secimi(adaylar, sozluk, tek_harf=False)


def _belirtecle(s: str) -> List[str]:
    return [m.group(0) for m in _BELIRTEC_RE.finditer(s)]


# Düzleştirilmiş indis öğesi: (tür, metin, dik_mi)
#   tür: "harf" (sözcük parçası olabilen belirteç), "rakam", "ayrac"
#   (kısaltma ayırıcı: . , - ~ "\ " "\,"), "bosluk", "diger"
_Oge = Tuple[str, str, bool]
_AYRACLAR = frozenset((".", ",", "-", "~", "\\ ", "\\,", "\\;", "\\:"))


def _duzle(icerik: str) -> Optional[List[_Oge]]:
    """İndis içeriğini sarmalları açarak düz öğe dizisine çevir. İç içe
    grup, alt/üst simge ya da tanınmayan yapı varsa ``None`` (dokunulmaz)."""
    out: List[_Oge] = []
    s = _STIL_RE.sub("", icerik, count=1) if _STIL_RE.match(icerik) else icerik

    def ekle(parca: str, dik: bool) -> bool:
        for b in _belirtecle(parca):
            if b in ("{", "}", "_", "^", "&", "$"):
                return False
            if b.isspace():
                out.append(("bosluk", b, dik))
            elif b in _AYRACLAR:
                out.append(("ayrac", b, dik))
            elif b.isdigit():
                out.append(("rakam", b, dik))
            elif (len(b) == 1 and b.isalpha()) or b in BENZER:
                out.append(("harf", b, dik))
            else:
                out.append(("diger", b, dik))
        return True

    # Bütün indis tek bildirimle dik: "\rm kp".
    m = _BILDIRIM_RE.match(s)
    if m and "{" not in s and not _BILDIRIM_RE.search(s, m.end()):
        return out if ekle(s[m.end():], True) else None
    i = 0
    duz_bas = 0
    while i < len(s):
        m = _SARMAL_KOMUT_RE.match(s, i)
        grup_bas = m.end() - 1 if m else (
            i if re.match(r"\{\s*\\(?:rm|bf|sf)(?![A-Za-z])", s[i:]) else -1)
        if grup_bas < 0:
            i += 2 if s[i] == "\\" else 1
            continue
        son = _grup_sonu(s, grup_bas)
        if son < 0:
            return None
        if not ekle(s[duz_bas:i], False):
            return None
        ic = s[grup_bas + 1:son]
        if not m:
            ic = _BILDIRIM_RE.sub("", ic.lstrip(), count=1)
        if not ekle(ic, True):
            return None
        i = son + 1
        duz_bas = i
    if not ekle(s[duz_bas:], False):
        return None
    return out


def _sozcukler(ogeler: Sequence[_Oge]) -> List[List[int]]:
    """Öğe dizisindeki sözcüklerin öğe indeksleri. Sözcük: harf öğelerinin
    (aralarında yalnız boşluk olabilir) en uzun dizisi; harften sonra gelen
    "0/3/6/4" rakamları da aday harf olarak sözcüğe katılır."""
    out: List[List[int]] = []
    i, n = 0, len(ogeler)
    while i < n:
        if ogeler[i][0] != "harf":
            i += 1
            continue
        idx = [i]
        j = i + 1
        while j < n:
            tur, metin, _dik = ogeler[j]
            if tur == "harf" or (tur == "rakam" and metin in BENZER):
                idx.append(j)
                j += 1
                continue
            if tur == "bosluk" and j + 1 < n and (
                    ogeler[j + 1][0] == "harf"
                    or (ogeler[j + 1][0] == "rakam" and ogeler[j + 1][1] in BENZER)):
                j += 1
                continue
            break
        out.append(idx)
        i = j
    return out


def _sozcuk_parcala(bel: Sequence[str], sozluk: Set[str], sarmalli: bool
                    ) -> Optional[List[Optional[str]]]:
    """Sözcüğü çöz. Döner: her belirteç için Kiril karşılığı (çok belirteçli
    kısaltmada ilk belirteçte tam metin, kalanlarda ``""``) ya da ``None``
    (o belirteç olduğu gibi kalır). Hiçbir şey çözülemezse ``None``."""
    n = len(bel)
    tam = sozcuk_coz(bel, sozluk, sarmalli)
    if tam is not None:
        return [tam] + [""] * (n - 1)
    # Sondaki rakamları ayır ("\kappa 0", "\rm kp 2").
    k = n
    while k > 1 and bel[k - 1].isdigit():
        k -= 1
    if k < n:
        tam = sozcuk_coz(bel[:k], sozluk, sarmalli)
        if tam is not None:
            return [tam] + [""] * (k - 1) + [None] * (n - k)
    # Güçlü Yunan belirteçleri: komşularıyla sözlükteki en uzun kısaltma,
    # olmazsa tek harf ("a\kappa" -> a + к, "\kappa p i" -> кр + i).
    if not any(b in GUCLU_YUNAN for b in bel):
        return None
    out: List[Optional[str]] = [None] * n
    i = 0
    while i < n:
        bulundu = False
        for j in range(min(n, i + 6), i, -1):
            dilim = list(bel[i:j])
            if not any(b in GUCLU_YUNAN for b in dilim):
                continue
            if len(dilim) == 1:
                out[i] = GUCLU_YUNAN[dilim[0]]
                i = j
                bulundu = True
                break
            adaylar = _adaylar(dilim)
            if adaylar is None:
                continue
            uyan = _sozluk_secimi(adaylar, sozluk, tek_harf=False)
            if uyan is not None:
                out[i] = uyan
                for t in range(i + 1, j):
                    out[t] = ""
                i = j
                bulundu = True
                break
        if not bulundu:
            i += 1
    return out


def _yaz_ogeler(ogeler: Sequence[_Oge], kiril: Dict[int, str]) -> str:
    """Öğe dizisini LaTeX'e yaz. ``kiril``: öğe indeksi -> Kiril metin
    (``""`` = önceki kısaltmanın parçası, basılmaz). Kiril parçalar
    ``\\text{…}`` içinde; aralarındaki ayırıcı aynı ``\\text``'e alınır.
    Çözülmeyen dik Latin öğeler ``\\mathrm{…}`` olarak kalır."""
    # 1) Parçalara dönüştür: ("k", metin) / ("d", metin) dik ham / ("h", metin) ham
    parca: List[Tuple[str, str]] = []
    for i, (tur, metin, dik) in enumerate(ogeler):
        if i in kiril:
            if kiril[i]:
                parca.append(("k", kiril[i]))
            continue
        if tur == "bosluk":
            parca.append(("b", " "))
        elif tur == "ayrac":
            parca.append(("a", metin))
        elif dik and tur in ("harf", "rakam") and not metin.startswith("\\"):
            parca.append(("d", metin))
        else:
            parca.append(("h", metin))
    # 2) Kiril - ayırıcı - Kiril zincirlerini tek \text'te topla.
    out: List[str] = []
    i, n = 0, len(parca)
    while i < n:
        tur, metin = parca[i]
        if tur == "k":
            govde = metin
            j = i + 1
            while j < n:
                # aradaki boşluk/ayırıcılar + sonraki Kiril parça
                t = j
                ara = ""
                while t < n and parca[t][0] in ("a", "b"):
                    ara += parca[t][1]
                    t += 1
                if t < n and parca[t][0] == "k":
                    ayirici = ara.strip()
                    if ayirici in (".", ",", "-"):
                        govde += ayirici + parca[t][1]
                    elif ayirici == "" and not ara:
                        govde += r"\," + parca[t][1]
                    else:
                        govde += r"\," + parca[t][1]
                    j = t + 1
                    continue
                break
            out.append(r"\text{%s}" % govde)
            i = j
            continue
        if tur == "d":
            j = i
            govde = ""
            while j < n and parca[j][0] == "d":
                govde += parca[j][1]
                j += 1
            out.append(r"\mathrm{%s}" % govde)
            i = j
            continue
        out.append(metin)
        i += 1
    s = "".join(out)
    s = re.sub(r"\s+", " ", s).strip()
    # Çözülen sözcükle komşusu arasındaki OCR boşluğu anlamsızdır.
    s = re.sub(r"(\\text\{[^{}]*\})\s+(?=[\dA-Za-z])", r"\1", s)
    s = re.sub(r"(?<=[\dA-Za-z])\s+(?=\\text\{)", "", s)
    return s


def indis_coz(icerik: str, sozluk: Set[str],
              rapor: Optional[IndisRaporu] = None) -> Optional[str]:
    """Bir alt indisin içeriğini (ayraçsız) onar; değişiklik yoksa ``None``."""
    ogeler = _duzle(icerik)
    if not ogeler:
        return None
    for k, (tur, metin, _dik) in enumerate(ogeler):
        if tur == "diger" and metin in IFADE_ISARETLERI:
            return None
        # Rakama bitişik eksi işareti de ifadedir ("\\kappa-1").
        if metin == "-" and ((k + 1 < len(ogeler) and ogeler[k + 1][0] == "rakam")
                             or (k > 0 and ogeler[k - 1][0] == "rakam")):
            return None
    kiril: Dict[int, str] = {}
    cozulmeyen: List[List[int]] = []
    degisen = False
    for idx in _sozcukler(ogeler):
        bel = [ogeler[i][1] for i in idx]
        sarmalli = any(ogeler[i][2] for i in idx)
        if all(_KIRIL_RE.fullmatch(b) for b in bel):
            # Zaten Kiril: olduğu gibi (ama \text içinde yazılmak üzere).
            if sarmalli:
                kiril[idx[0]] = "".join(bel)
                for i in idx[1:]:
                    kiril[i] = ""
                # "\\rm дис" / "\\mathrm{дис}": matematik yazı tipinde Kiril
                # glif yok (PDF'de boş kutu); "\\text{дис}" metin yazı tipini
                # kullanır.
                if _MATEMATIK_DIK_RE.search(icerik):
                    degisen = True
            continue
        coz = _sozcuk_parcala(bel, sozluk, sarmalli)
        if coz is None:
            cozulmeyen.append(idx)
            continue
        for i, c in zip(idx, coz):
            if c is not None:
                kiril[i] = c
                if not _KIRIL_RE.fullmatch(ogeler[i][1]):
                    degisen = True
        if any(c is None for c in coz):
            kalan = [i for i, c in zip(idx, coz) if c is None]
            if kalan:
                cozulmeyen.append(kalan)
    # Bulaşma: indiste bir kısaltma çözüldüyse, açık bir ayırıcıyla ona
    # bağlı tek harfli sözcükler de aynı bileşik kısaltmanın parçasıdır
    # ("\pi,\tau" -> п.т; "\rm BX,o" -> вх.о).
    if degisen:
        for idx in cozulmeyen:
            if len(idx) != 1:
                continue
            i = idx[0]
            karsilik = BULASMA.get(ogeler[i][1])
            if karsilik and _ayraca_komsu(ogeler, i):
                kiril[i] = karsilik
    if not degisen:
        if rapor is not None:
            for idx in cozulmeyen:
                bel = [ogeler[i][1] for i in idx]
                if _supheli_mi(bel, any(ogeler[i][2] for i in idx)):
                    rapor.coz_yok("".join(bel))
        return None
    return _yaz_ogeler(ogeler, kiril)


def _ayraca_komsu(ogeler: Sequence[_Oge], i: int) -> bool:
    """``i`` öğesinin (boşluk atlanarak) solunda ya da sağında ayırıcı var mı?"""
    for adim in (-1, 1):
        j = i + adim
        while 0 <= j < len(ogeler) and ogeler[j][0] == "bosluk":
            j += adim
        if 0 <= j < len(ogeler) and ogeler[j][0] == "ayrac":
            return True
    return False


def _supheli_mi(bel: Sequence[str], sarmalli: bool) -> bool:
    """Çözülemeyen sözcük rapora yazılmaya değer mi (Kiril olması olası mı)?"""
    if any(b in TETIK_YUNAN for b in bel):
        return True
    if sarmalli and any(len(b) == 1 and b.isalpha() and not _KIRIL_RE.fullmatch(b)
                        for b in bel):
        return "".join(bel).lower() not in LATIN_SOZCUKLER
    return False


def _grup_sonu(s: str, i: int) -> int:
    """``s[i] == '{'`` için eşleşen ``}``'ın indeksi (yoksa -1)."""
    d = 0
    k = i
    while k < len(s):
        c = s[k]
        if c == "\\":
            k += 2
            continue
        if c == "{":
            d += 1
        elif c == "}":
            d -= 1
            if d == 0:
                return k
        k += 1
    return -1


def _indisleri_onar(tex: str, sozluk: Set[str], rapor: IndisRaporu) -> str:
    """Bir matematik gövdesindeki bütün alt indisleri onar."""
    out: List[str] = []
    i = 0
    imlec = 0
    n = len(tex)
    while i < n:
        c = tex[i]
        if c == "\\":
            i += 2
            continue
        if c != "_":
            i += 1
            continue
        j = i + 1
        while j < n and tex[j] == " ":
            j += 1
        if j >= n:
            break
        if tex[j] == "{":
            son = _grup_sonu(tex, j)
            if son < 0:
                i = j + 1
                continue
            icerik = tex[j + 1:son]
            rapor.denetlenen += 1
            yeni = indis_coz(icerik, sozluk, rapor)
            if yeni is not None:
                # İç içe indisler de (özyineleme yok: iç yapıya dokunulmaz).
                out.append(tex[imlec:j + 1])
                out.append(yeni)
                imlec = son
                rapor.degisiklik(icerik.strip(), yeni)
                i = son + 1
                continue
            i = j + 1                         # içerideki indislere de bak
            continue
        # Ayraçsız tek belirteçli indis: "_\kappa", "_K".
        m = re.match(r"\\[A-Za-z]+(?![A-Za-z])|[A-Za-z]", tex[j:])
        if m:
            b = m.group(0)
            rapor.denetlenen += 1
            coz = GUCLU_YUNAN.get(b) or TEK_BUYUK.get(b)
            if coz:
                out.append(tex[imlec:j])
                out.append(r"{\text{%s}}" % coz)
                imlec = j + len(b)
                rapor.degisiklik(b, r"\text{%s}" % coz)
            i = j + len(b)
            continue
        i = j + 1
    out.append(tex[imlec:])
    return "".join(out)


# ---------------------------------------------------------------------------
# Kitap içi tutarlılık (ikinci geçiş)
# ---------------------------------------------------------------------------

# Taban simge + alt indis: taban, "_"den önceki son harf/komut (şapka,
# çizgi gibi sarmalların kapanışı ve üst simge atlanır).
_TABAN = r"(?P<taban>\\[A-Za-z]+|[A-Za-z])\}*(?:\s*\^(?:\{[^{}]*\}|\\[A-Za-z]+|.)|')*\s*"
_COZULMUS_RE = re.compile(_TABAN + r"_\{\\text\{(?P<k>[а-яё])\}\}")
_TEK_HAM_RE = re.compile(
    _TABAN + r"_(?:\{\s*(?P<a>\\[A-Za-z]+|[A-Za-z])\s*\}|(?P<b>\\[A-Za-z]+(?![A-Za-z])|[A-Za-z]))")
# Aynı tabanda Kiril indis en az bu kadar kez çözülmüşse, o tabandaki
# benzer tek harf de aynı indistir.
TUTARLILIK_ESIGI = 3
# İkinci geçişte çevrilebilen sarmalsız tek belirteçler (görünüşü Kiril
# eşinden farklı olanlar; eş görünümlüler zaten doğru basılır).
# Ölçüm (JRD): "m" ve "x" gerçek indis olarak sık geçiyor (k_m, C_x;
# 65 yanlış onarım) -> listede yok.
_TUTARLILIK_ADAYLARI: FrozenSet[str] = frozenset((
    "n", "r", "k", "H", "T", "B", r"\tau", r"\Gamma", "K"))


def _tutarlilik_gecisi(markdown: str, rapor: IndisRaporu) -> str:
    """Aynı taban simgede çözülmüş Kiril indise bakarak sarmalsız tek
    harfli indisleri onar (``p_{\\text{п}}`` 40 kez varsa ``p_n`` de odur)."""
    bolgeler = matematik_bolgeleri(markdown)
    say: Dict[Tuple[str, str], int] = {}
    for bas, son in bolgeler:
        for m in _COZULMUS_RE.finditer(markdown, bas, son):
            k = (m.group("taban"), m.group("k"))
            say[k] = say.get(k, 0) + 1
    if not say:
        return markdown
    parcalar: List[str] = []
    imlec = 0
    for bas, son in bolgeler:
        for m in _TEK_HAM_RE.finditer(markdown, bas, son):
            ham = m.group("a") or m.group("b")
            if ham not in _TUTARLILIK_ADAYLARI:
                continue
            taban = m.group("taban")
            uyan = [c for c in BENZER.get(ham, ())
                    if say.get((taban, c), 0) >= TUTARLILIK_ESIGI]
            if len(uyan) != 1:
                continue
            a = m.start("a") if m.group("a") else m.start("b")
            b = m.end("a") if m.group("a") else m.end("b")
            if a < imlec:
                continue
            yeni = r"\text{%s}" % uyan[0]
            parcalar.append(markdown[imlec:a])
            parcalar.append(yeni if m.group("a") else "{%s}" % yeni)
            imlec = b
            rapor.degisiklik(ham, yeni)
            rapor.tutarlilik += 1
    if not parcalar:
        return markdown
    parcalar.append(markdown[imlec:])
    return "".join(parcalar)


# ---------------------------------------------------------------------------
# Düzyazıdan matematiğe düşmüş Kiril (BUG_CORPUS P15)
# ---------------------------------------------------------------------------

# Büyük harfli kısaltmada OCR belirteci -> büyük Kiril harf.
BUYUK_BENZER: Dict[str, str] = {
    r"\Pi": "П", r"\Gamma": "Г", r"\Phi": "Ф", r"\Lambda": "Л",
    "A": "А", "B": "В", "C": "С", "E": "Е", "H": "Н", "K": "К", "M": "М",
    "O": "О", "P": "Р", "T": "Т", "X": "Х", "Y": "У",
}
# Kitabın düzyazısında en az bu kadar kez geçen büyük harfli Kiril sözcük
# kısaltma sayılır.
DUZYAZI_KISALTMA_ESIGI = 5
_DUZYAZI_SARMAL_RE = re.compile(
    r"\\(?:mathbb|mathbf|mathrm|mathsf|text|textbf|boldsymbol)\s*\{([^{}]*)\}"
    r"|\{\s*\\(?:bf|rm)\s+([^{}]*)\}")
# "рис. 9.6, $\delta$": alt şekil harfi (б, в, д, г) Yunan okunmuş.
_SEKIL_HARFI: Dict[str, str] = {
    r"\delta": "б", r"\epsilon": "в", r"\varepsilon": "в",
    r"\partial": "д", r"\Gamma": "г",
}
_SEKIL_HARFI_RE = re.compile(
    r"((?:[Рр]ис|[Тт]абл)\.\s*\d+(?:\.\d+)*\s*,\s*)\$(\\[A-Za-z]+)\$")


def _duzyazi_kisaltmalari(markdown: str, bolgeler: Sequence[Tuple[int, int]]
                          ) -> Set[str]:
    """Yerleşik büyük harfli kısaltmalar + kitabın düzyazısında sık geçen
    büyük harfli Kiril sözcükler (2-5 harf)."""
    disi: List[str] = []
    imlec = 0
    for bas, son in bolgeler:
        disi.append(markdown[imlec:bas])
        imlec = son
    disi.append(markdown[imlec:])
    say: Dict[str, int] = {}
    for m in re.finditer(r"(?<![А-Яа-яЁё])[А-ЯЁ]{2,5}(?![А-Яа-яЁё])", " ".join(disi)):
        say[m.group(0)] = say.get(m.group(0), 0) + 1
    kume = {k for k, v in say.items() if v >= DUZYAZI_KISALTMA_ESIGI}
    kume.update(k for k in KISALTMALAR if k.isupper())
    return kume


def _duzyazi_gecisi(markdown: str, rapor: IndisRaporu) -> str:
    """Tümü büyük harfli bir Kiril kısaltmaya çözülen satır içi matematiği
    düz metne çevir (``$\\Pi C$`` -> ``ПС``) ve şekil göndermesindeki alt
    şekil harfini onar (``рис. 9.6, $\\delta$`` -> ``рис. 9.6, б``)."""
    bolgeler = matematik_bolgeleri(markdown)
    kisaltmalar = _duzyazi_kisaltmalari(markdown, bolgeler)
    parcalar: List[str] = []
    imlec = 0
    for bas, son in bolgeler:
        if markdown.startswith("$$", bas - 2):
            continue                             # görüntü matematiği
        ic = markdown[bas:son].strip()
        if not ic or len(ic) > 40:
            continue
        duz = _DUZYAZI_SARMAL_RE.sub(lambda m: m.group(1) or m.group(2) or "", ic)
        bel = [b for b in _belirtecle(duz) if not b.isspace()]
        if len(bel) < 2:
            continue
        harfler: List[str] = []
        for b in bel:
            if re.fullmatch(r"[А-ЯЁ]", b):
                harfler.append(b)
            elif b in BUYUK_BENZER:
                harfler.append(BUYUK_BENZER[b])
            else:
                harfler = []
                break
        if not harfler:
            continue
        sozcuk = "".join(harfler)
        if sozcuk not in kisaltmalar or bas - 1 < imlec:
            continue
        parcalar.append(markdown[imlec:bas - 1])
        parcalar.append(sozcuk)
        imlec = son + 1
        rapor.duzyazi[sozcuk] = rapor.duzyazi.get(sozcuk, 0) + 1
    if parcalar:
        parcalar.append(markdown[imlec:])
        markdown = "".join(parcalar)

    def sekil(m: "re.Match[str]") -> str:
        harf = _SEKIL_HARFI.get(m.group(2))
        if harf is None:
            return m.group(0)
        rapor.sekil_harfi += 1
        return m.group(1) + harf
    return _SEKIL_HARFI_RE.sub(sekil, markdown)


# ---------------------------------------------------------------------------
# Harf ekli denklem etiketi (BUG_CORPUS P14)
# ---------------------------------------------------------------------------

_TAG_RE = re.compile(r"\\tag\{([^{}]*)\}")
_HARFLI_TAG_RE = re.compile(r"^(\d+(?:\.\d+)+)([aаbбвг])$")
# Harf ekli etiket dizisinde bir sonraki harfin OCR'da aldığı biçimler:
# önceki ek -> {okunan biçim: doğru ek}. Kiril: а б в г; Latin: a b.
_SONRAKI_EK_KIRIL: Dict[str, Dict[str, str]] = {
    "a": {"6": "б", "b": "б", "б": "б"}, "а": {"6": "б", "b": "б"},
    "б": {"B": "в", "8": "в", "b": "в"}, "в": {"r": "г", "2": "г"},
}
_SONRAKI_EK_LATIN: Dict[str, Dict[str, str]] = {"a": {"6": "b"}}


def etiket_harfi_onar(govde: str, kiril: bool) -> Tuple[str, Dict[str, str]]:
    """Harf ekli denklem numarasında rakama dönmüş eki onar.

    OCR ``(2.71б)``'yi ``2.716`` okur: "б" rakam "6" olur ve etiket başka
    bir denklemin numarasına dönüşür. Kural: bir etiket ``X`` + harf
    (``2.71a``) ise ve HEMEN ardındaki etiket ``X`` + o harfin ardılının
    OCR biçimiyse (``2.716``), ardıl harf yazılır (``2.71б``; Latin belgede
    ``2.71b``). Dizi sürer: ``7.25B`` -> ``7.25в``, ``7.25r`` -> ``7.25г``.

    Düzyazıdaki ``(2.716)`` göndermeleri de, belgede o numarayı taşıyan
    başka etiket yoksa düzeltilir. Döner: ``(gövde, {eski: yeni})``.
    """
    eslesmeler = list(_TAG_RE.finditer(govde))
    if len(eslesmeler) < 2:
        return govde, {}
    tablo = _SONRAKI_EK_KIRIL if kiril else _SONRAKI_EK_LATIN
    degisen: Dict[int, str] = {}
    onceki = eslesmeler[0].group(1).strip()
    for k in range(1, len(eslesmeler)):
        simdiki = eslesmeler[k].group(1).strip()
        m = _HARFLI_TAG_RE.match(onceki)
        yeni = None
        if m:
            kok, ek = m.group(1), m.group(2)
            for okunan, dogru in tablo.get(ek, {}).items():
                if simdiki == kok + okunan:
                    yeni = kok + dogru
                    break
        if yeni is not None and yeni != simdiki:
            degisen[k] = yeni
            onceki = yeni
        else:
            onceki = simdiki
    if not degisen:
        return govde, {}
    esleme: Dict[str, str] = {}
    parcalar: List[str] = []
    imlec = 0
    for k, m in enumerate(eslesmeler):
        if k not in degisen:
            continue
        parcalar.append(govde[imlec:m.start(1)])
        parcalar.append(degisen[k])
        imlec = m.end(1)
        esleme[m.group(1).strip()] = degisen[k]
    parcalar.append(govde[imlec:])
    govde = "".join(parcalar)
    # Düzyazı göndermeleri: eski numara artık hiçbir etikette yoksa.
    kalan = {m.group(1).strip() for m in _TAG_RE.finditer(govde)}
    for eski, yeni in esleme.items():
        if eski in kalan:
            continue
        govde = re.sub(r"\((%s)\)" % re.escape(eski), "(%s)" % yeni, govde)
    logger.info("Harf ekli denklem etiketi onarıldı: %s", esleme)
    return govde, esleme


# ---------------------------------------------------------------------------
# Taranmış kitap: düzyazı, birim, numara, kimya ve işlev adı onarımları
# ---------------------------------------------------------------------------
#
# Bu bölüm yalnız TARANMIŞ Kiril kitapta çalışır (``ocr_cop`` çağırır;
# taranmış olup olmadığını o bilir). Metin katmanlı PDF ve EPUB etkilenmez.
# Ortak ilke: düzeltme ancak kitabın kendisinde kanıt varsa yapılır (kitabın
# sözcükleri, bölüm sırası, aynı sütundaki hücre, geçen bileşik, çoğunluk
# yazımı); kanıt yoksa yer şüpheli olarak raporlanır, metin değişmez.

@dataclass
class TaramaKaydi:
    satir: int          # Markdown satır numarası (1 tabanlı)
    tur: str            # "sozcuk" | "kisaltma" | "birim" | "bolum_no" | "aralik"
                        # | "kimya" | "tg" | "mach" | "karisik_alfabe" | "sayi"
    once: str
    sonra: str          # şüphelide ""


# Kitabın düzyazısında en az bu kadar geçen sözcük "kitabın sözcüğü"dür.
SOZCUK_ESIGI = 3
# Çekim farkı: son bu kadar harf değişebilir, kök en az bu kadar harftir.
CEKIM_EKI_AZAMI = 2
KOK_ENAZ = 6
# Tek harfli sözcük olabilen Kiril harfler (edat ve bağlaçlar).
_TEK_HARFLI_SOZCUKLER: FrozenSet[str] = frozenset("вокусиая")
# Sarmalsız düzyazı harflerinin ek benzerleri (indislerde görülmeyen).
_DUZYAZI_EK: Dict[str, Tuple[str, ...]] = {
    "b": ("ь", "в"), "h": ("н",), "Г": ("г",), "S": ("з",), "d": ("д",),
    r"\Pi": ("д",),
}
# Sözcüğün başından kopup tek simge olmuş harf: "$\Gamma$ идразин",
# "$\hat{\Pi}$ ля газов".
_KOPUK_HARF_RE = re.compile(
    r"^\s*(?P<vurgu>(?:\\(?:hat|vec|dot|bar|tilde|mathbf|mathrm|text)\s*\{\s*)*)"
    r"(?P<harf>\\[A-Za-z]+|[A-Za-z])\s*\}*\s*$")
_TABANSIZ_RE = re.compile(
    r"^\s*(?P<rakam>\d?)\s*(?:\{\s*\}\s*)?_\s*"
    r"(?P<ic>\{(?:[^{}]|\{[^{}]*\})*\}|[A-Za-z](?![A-Za-z]))(?P<kalan>.*)$", re.S)
_ARALIK_BASI_RE = re.compile(r"^(?:\\[ ,;:!]|~|\s|\\q?quad(?![A-Za-z]))+")
# Latin harf listede yok: "в т. $K$." nokta adıdır ("K noktasında").
_KISALTMA_SONU: Dict[str, str] = {
    r"\varepsilon": "е", r"\epsilon": "е", r"\pi": "п", r"\Pi": "п",
    r"\kappa": "к", r"\partial": "д",
}
# "т. $\varepsilon$ ." (т. е.), "т. $\pi$." (т. п.)
_KISALTMA_SON_RE = re.compile(
    r"(?<![А-Яа-яЁё])([Тт])\s*\.\s*\$\s*(\\[A-Za-z]+|[A-Za-z])\s*\$\s*\.")
# "$\tau$ . е." (т. е.), "и $\tau$. д."
_KISALTMA_BAS_RE = re.compile(
    r"\$\s*\\tau\s*\$\s*\.\s*([едпк])\s*\.(?!\w)")


def _satir_no(md: str, konum: int) -> int:
    return md.count("\n", 0, konum) + 1


def _uygula(md: str, duzen: List[Tuple[int, int, str]]) -> str:
    """Çakışmayan (baş, son, yeni) düzenlemelerini uygula."""
    parca: List[str] = []
    imlec = 0
    for a, b, yeni in sorted(duzen):
        if a < imlec:
            continue
        parca.append(md[imlec:a])
        parca.append(yeni)
        imlec = b
    parca.append(md[imlec:])
    return "".join(parca)


def _kitap_sozcukleri(md: str, bolgeler: Sequence[Tuple[int, int]]) -> Dict[str, int]:
    """Matematik dışındaki tümü Kiril sözcüklerin (küçük harfle) sayımı."""
    say: Dict[str, int] = {}
    imlec = 0
    parca: List[str] = []
    for bas, son in bolgeler:
        parca.append(md[imlec:bas])
        imlec = son
    parca.append(md[imlec:])
    for m in re.finditer(r"(?<![A-Za-z0-9©])[А-Яа-яЁё]+(?![A-Za-z0-9©])", " ".join(parca)):
        s = m.group(0).lower()
        say[s] = say.get(s, 0) + 1
    return say


def _duzyazi_adaylari(rakam: str, ic: str) -> List[str]:
    """Tabansız simge içeriğinin küçük harfli Kiril aday okunuşları."""
    if ic.startswith("{"):
        ic = ic[1:-1]
    ic = _SARMAL_KOMUT_RE.sub("{", ic)
    ic = _BILDIRIM_RE.sub("", ic)
    ic = _STIL_RE.sub("", ic)
    if re.search(r"[=+<>/()\[\]|*\-,.;:&$]", ic):
        return []
    bel = [b for b in _belirtecle(rakam + re.sub(r"[{}^\s]", "", ic))]
    if not bel or "".join(bel).lower() in LATIN_SOZCUKLER:
        return []
    if not any(not b.isdigit() for b in bel):
        return []
    secenek: List[Tuple[str, ...]] = []
    i = 0
    while i < len(bel):
        b = bel[i]
        # "ы" iki belirteç okunur: "bl", "bI", "b1".
        if b == "b" and i + 1 < len(bel) and bel[i + 1] in ("l", "I", "1"):
            secenek.append(("ы",))
            i += 2
            continue
        if _KIRIL_RE.fullmatch(b):
            secenek.append((b.lower(),))
        else:
            harfler = tuple(dict.fromkeys(
                h.lower() for h in BENZER.get(b, ()) + _DUZYAZI_EK.get(b, ())))
            if not harfler:
                return []
            secenek.append(harfler)
        i += 1
    toplam = 1
    for s in secenek:
        toplam *= len(s)
    if toplam > ENCOK_ADAY:
        return []
    return ["".join(p) for p in itertools.product(*secenek)]


def _en_sik(adaylar: Iterable[str], say: Dict[str, int], esik: int) -> Optional[str]:
    """Kitapta en az ``esik`` kez geçen tek aday (birden çoksa ``None``)."""
    uyan = [a for a in dict.fromkeys(adaylar) if say.get(a, 0) >= esik]
    return uyan[0] if len(uyan) == 1 else None


def _kitapta_cekimli(sozcuk: str, say: Dict[str, int]) -> bool:
    """Sözcüğün yalnız son iki harfi (çekim eki) farklı bir biçimi kitapta
    geçiyor mu?"""
    kok = len(sozcuk) - CEKIM_EKI_AZAMI
    return kok >= KOK_ENAZ and any(
        w.startswith(sozcuk[:kok]) and abs(len(w) - len(sozcuk)) <= CEKIM_EKI_AZAMI
        for w in say)


def _cumle_basi_mi(onceki: str) -> bool:
    """Paragraf başındaki sözcük yeni bir cümle mi açıyor?"""
    s = re.sub(r"\\tag\{[^{}]*\}|\(\d+(?:\.\d+)+[а-яa-z]?\)|\$|\\\]|\s", "", onceki[-160:])
    return not s or s[-1] in ".!?"


def _duzyazi_sozcukleri(md: str, kayit: List[TaramaKaydi]) -> str:
    """Matematiğe düşmüş küçük harfli sözcüğü düz metne çevir.

    OCR satırdan kaymış bir sözcüğü tabansız alt simge olarak yazar:
    ``$_{\\text{ГДе}}$`` (где), ``$4_{TO}$`` (что), ``жидкости $_{\\rm B}$
    форсунке`` (в). Tabansız alt simge gerçek formülde anlamsızdır; yine de
    yalnız kitabın kendi sözcüğüne çözülen parça çevrilir. Bölünmüş sözcüğün
    parçası (``величи $_{\\rm Hbl}$`` -> ``величины``) komşusuyla birleşince
    kitabın sözcüğünü veriyorsa birleştirilir.
    """
    bolgeler = matematik_bolgeleri(md)
    say = _kitap_sozcukleri(md, bolgeler)
    duzen: List[Tuple[int, int, str]] = []
    for bas, son in bolgeler:
        if md.startswith("$$", bas - 2) or son - bas > 80:
            continue
        m = _TABANSIZ_RE.match(md[bas:son])
        if not m:
            continue
        once = md[max(0, bas - 200):bas - 1]
        sonra = md[son + 1:son + 60]
        satir_basi = not once.strip() or bool(re.search(r"\n\s*$", once))
        # Soldaki simgenin alt indisi olabilir: "$I_v$ $_x$", "HNO $_3$".
        if not satir_basi and not re.search(r"[а-яё,;:.)\-—]\s*$", once):
            continue
        adaylar = _duzyazi_adaylari(m.group("rakam"), m.group("ic"))
        if not adaylar:
            continue
        kalan = _ARALIK_BASI_RE.sub("", m.group("kalan")).strip()
        sol = re.search(r"([а-яё]+)(-?)\s*$", once) if not satir_basi else None
        sag = re.match(r"\s*([а-яё]+)", sonra) if not kalan else None
        yeni: Optional[str] = None
        a, b = bas - 1, son + 1
        # 1) Bölünmüş sözcük: komşu parça tek başına kitabın sözcüğü değil.
        #    Parçanın kendisi bağımsız bir sözcükse ("с", "на") komşunun
        #    başka hiçbir yerde geçmemesi gerekir; tek harfli edat ancak
        #    satır sonu tiresiyle bölünmüşse birleşir ("соединен с насосом").
        tekil = list(dict.fromkeys(adaylar))
        bagimsiz = any(say.get(x, 0) >= SOZCUK_ESIGI for x in tekil)
        esik = 2 if bagimsiz else SOZCUK_ESIGI
        tireli = bool(sol and sol.group(2))
        sol_p = sol.group(1) if sol and (tireli or say.get(sol.group(1), 0) < esik) else ""
        sag_p = sag.group(1) if sag and say.get(sag.group(1), 0) < esik else ""
        if len(tekil[0]) == 1 and bagimsiz and not tireli:
            sol_p = sag_p = ""
        for s1, s2 in ((sol_p, sag_p), (sol_p, ""), ("", sag_p)):
            if not (s1 or s2):
                continue
            uyan = [x for x in tekil if s1 + x + s2 in say]
            if not uyan and s2:
                uyan = [x for x in tekil if _kitapta_cekimli(s1 + x + s2, say)]
            if len(uyan) == 1:
                yeni = uyan[0]
                if s1:
                    a -= len(once) - sol.start(1) - len(s1)
                if s2:
                    b += sag.start(1)
                break
        # 2) Bağımsız sözcük.
        if yeni is None:
            tek = [x for x in adaylar if len(x) > 1 or x in _TEK_HARFLI_SOZCUKLER]
            yeni = _en_sik(tek, say, SOZCUK_ESIGI)
            if yeni is None or (len(yeni) == 1 and (kalan or sag is None)):
                continue
            if kalan and not re.match(r"[A-Za-z\\{(]", kalan):
                continue
            if satir_basi and _cumle_basi_mi(once):
                yeni = yeni[0].upper() + yeni[1:]
            if kalan:
                yeni += " $%s$" % kalan
            elif sonra[:1] and not sonra[0].isspace() and sonra[0] not in ".,;:)":
                yeni += " "
            if once[-1:] and not once[-1].isspace() and once[-1] not in "(-—":
                yeni = " " + yeni
        kayit.append(TaramaKaydi(_satir_no(md, bas), "sozcuk", md[bas - 1:son + 1], yeni.strip()))
        duzen.append((a, b, yeni))
    # Sözcüğün baş harfi: komşu parça kitabın sözcüğü değil, harfle birleşince
    # kitabın sözcüğü. Vurgusuz küçük Latin harf gerçek değişken olabilir;
    # yalnız paragraf başında denenir.
    for bas, son in bolgeler:
        if md.startswith("$$", bas - 2) or son - bas > 30:
            continue
        m = _KOPUK_HARF_RE.match(md[bas:son])
        sag = re.match(r"\s*([а-яё]+)", md[son + 1:son + 60])
        if not m or not sag or say.get(sag.group(1), 0) >= SOZCUK_ESIGI:
            continue
        once = md[max(0, bas - 200):bas - 1]
        satir_basi = not once.strip() or bool(re.search(r"\n\s*$", once))
        harf = m.group("harf")
        if (not satir_basi and len(harf) == 1 and harf.islower()
                and not m.group("vurgu")):
            continue
        parca = sag.group(1)
        uyan = [h for h in dict.fromkeys(
            x.lower() for x in BENZER.get(harf, ()) + _DUZYAZI_EK.get(harf, ()))
            if say.get(h + parca, 0) > say.get(parca, 0)
            or (len(parca) >= KOK_ENAZ and _kitapta_cekimli(h + parca, say))]
        if len(uyan) != 1:
            continue
        buyuk = _cumle_basi_mi(once) if satir_basi else harf.lstrip("\\")[0].isupper()
        yeni = uyan[0].upper() if buyuk else uyan[0]
        kayit.append(TaramaKaydi(_satir_no(md, bas), "sozcuk",
                                 md[bas - 1:son + 1] + " " + parca, yeni + parca))
        duzen.append((bas - 1, son + 1 + sag.start(1), yeni))
    if duzen:
        md = _uygula(md, duzen)

    def son_kis(m: "re.Match[str]") -> str:
        harf = _KISALTMA_SONU.get(m.group(2))
        if harf is None:
            return m.group(0)
        yeni = "%s. %s." % (m.group(1), harf)
        kayit.append(TaramaKaydi(_satir_no(md, m.start()), "kisaltma", m.group(0), yeni))
        return yeni

    def bas_kis(m: "re.Match[str]") -> str:
        yeni = "т. %s." % m.group(1)
        kayit.append(TaramaKaydi(_satir_no(md, m.start()), "kisaltma", m.group(0), yeni))
        return yeni
    md = _KISALTMA_SON_RE.sub(son_kis, md)
    return _KISALTMA_BAS_RE.sub(bas_kis, md)


# --- Birimler ---------------------------------------------------------------

# OCR'ın yazdığı birim -> kaynak birim (kapalı liste). Değeri None olan
# yazım olduğu gibi kalır (yalnız bileşik birimin parçası sayılır).
_BIRIMLER: Dict[str, Optional[str]] = {
    "m": "м", "м": None, "cm": "см", "cM": "см", "cм": "см", "см": None,
    "mm": "мм", "MM": "мм", "мм": None, "km": "км", "kM": "км", "KM": "км", "км": None,
    "c": "с", "с": None, "r": "г", "г": None, "kr": "кг", "кг": None, "кr": "кг",
    "H": "Н", "Н": None, "kH": "кН", "KH": "кН", "кH": "кН", "кН": None,
    "MHa": "МПа", "MПa": "МПа", "МПa": "МПа", "MПа": "МПа", "МПа": None,
    "Пa": "Па", "Па": None, "kПа": "кПа", "Дж": None, "кДж": None, "kДж": "кДж",
    "моль": None, "кмоль": None, "kмоль": "кмоль", "град": None,
}
# Tek başına da (sayı olmadan, virgülden sonra) birim olduğu kesin yazımlar.
_KESIN_BIRIM: FrozenSet[str] = frozenset(("cM", "MM", "kr", "MHa", "kM"))
# \text{ M}\Pi a: "П" harfi sarmalın dışında Yunan okunmuş megapaskal.
_MPA_RE = re.compile(
    r"(?:\\(?:text|mathrm|textrm)\s*\{(?P<bosluk>\s?)\s*[MМ]\s*\}|\{\s*\\rm\s+[MМ]\s*\})\s*\\Pi\s*[aа](?![A-Za-z])")
_MPA_DUZ_RE = re.compile(r"(?<![A-Za-zА-Яа-яЁё])[MМ]\s*\$\s*\\Pi\s*[aа]\s*\$")
_BIRIM_SARMAL_RE = re.compile(
    r"\\(?:text|mathrm|textrm)\s*\{(?P<a>[^{}$\\]*)\}|\{\s*\\rm\s+(?P<b>[^{}$\\]*)\}")
_BIRIM_ONCESI_RE = re.compile(r"\d\s*\}?(?:\\[ ,;:!]|~|\s)*$")
_VIRGUL_ONCESI_RE = re.compile(r",\s*(?:&\s*)?$")


def _birim_coz(icerik: str) -> Optional[str]:
    """Sarmal içeriği yalnız listedeki birimlerden oluşuyorsa kaynak yazımı;
    değilse ya da değişiklik gerekmiyorsa ``None``."""
    degisti = False
    out: List[str] = []
    for p in re.split(r"([\s/()·.\-]+)", icerik):
        if not p or re.fullmatch(r"[\s/()·.\-]+", p):
            out.append(p)
            continue
        if p not in _BIRIMLER:
            return None
        yeni = _BIRIMLER[p]
        out.append(yeni or p)
        degisti = degisti or yeni is not None
    return "".join(out) if degisti else None


def _birim_gecisi(md: str, kayit: List[TaramaKaydi]) -> str:
    """Dik yazı sarmalındaki Latin okunmuş Kiril birimleri onar
    (``3040~{\\rm m/c}`` -> ``3040~\\text{м/с}``). Yalnız sayının ardında ya
    da köşeli ayraçlı birim gösteriminde; alt ve üst simgede dokunulmaz."""
    duzen: List[Tuple[int, int, str]] = []
    for bas, son in matematik_bolgeleri(md):
        tex = md[bas:son]
        if "\\" not in tex:
            continue
        ic: List[Tuple[int, int, str]] = []
        for m in _MPA_RE.finditer(tex):
            ic.append((m.start(), m.end(), r"\text{%sМПа}" % (m.group("bosluk") or "")))
        # "[r/(\text{cm}^2 \cdot \text{c})]": yalnız birimden oluşan ayraç.
        koseli = re.fullmatch(r"\s*\[(.+)\]\s*", tex, re.S)
        yalin = koseli and re.sub(
            r"\\(?:text|mathrm|textrm|rm)(?![A-Za-z])|\\cdot|\^\s*\{?-?\d\}?|[{}\s]",
            lambda k: " " if k.group(0) != "}" else "", koseli.group(1))
        birim_ayraci = bool(yalin) and "/" in yalin and all(
            p in _BIRIMLER for p in re.split(r"[\s/()·]+", yalin) if p)
        for m in _BIRIM_SARMAL_RE.finditer(tex):
            govde = m.group("a") if m.group("a") is not None else m.group("b")
            onceki = tex[:m.start()]
            if re.search(r"[_^]\s*\{?\s*$", onceki):
                continue
            if re.match(r"\s*_", tex[m.end():]):
                continue                     # "2\\mathrm{H}_2": simge, birim değil
            coz = _birim_coz(govde)
            if coz is None:
                continue
            kesin = all(p in _KESIN_BIRIM for p in re.split(r"[\s/()·]+", govde) if p)
            if not (birim_ayraci or _BIRIM_ONCESI_RE.search(onceki)
                    or (kesin and _VIRGUL_ONCESI_RE.search(onceki))):
                continue
            ic.append((m.start(), m.end(), r"\text{%s}" % coz))
        if birim_ayraci:
            m = re.match(r"\s*\[\s*(r|kr)\s*(?=/)", tex)
            if m:
                ic.append((m.start(1), m.end(1), r"\text{%s}" % _BIRIMLER[m.group(1)]))
        for a, b, yeni in ic:
            kayit.append(TaramaKaydi(_satir_no(md, bas), "birim", tex[a:b], yeni))
            duzen.append((bas + a, bas + b, yeni))
    if duzen:
        md = _uygula(md, duzen)

    def duz(m: "re.Match[str]") -> str:
        kayit.append(TaramaKaydi(_satir_no(md, m.start()), "birim", m.group(0), "МПа"))
        return "МПа"
    return _MPA_DUZ_RE.sub(duz, md)


# --- Bölüm numarası ve sayı aralığı -----------------------------------------

_BOLUM_RE = re.compile(r"§\s*(\d+)\.(\d+)(?!\d)")
_BASKA_YAYIN_RE = re.compile(
    r"\.?\s*(?:\[\d|(?:работ|книг|стать|учебник|монограф|закон|ГОСТ|СНиП|УК\b|ГК\b))")
_BITISIK_BOLUM_RE = re.compile(r"(§\s*)(\d{2,4})(?=\.?\s)(?!\.\d)")
_ARALIK_HUCRE_RE = re.compile(r"\d+(?:\s*[—–-]\s*\d+)+")
_TIRE = "—"
# Bitişmiş aralığın iki ucu arasındaki en büyük oran ("1280—1350").
ARALIK_ORANI = 2.0


def _bolum_no_gecisi(md: str, kayit: List[TaramaKaydi],
                     supheli: List[TaramaKaydi]) -> str:
    """Noktası düşmüş bölüm numarasını onar (``§ 44`` -> ``§ 4.4``): kitapta
    ``4.3`` ya da ``4.5`` bölümü var, düz ``44`` numaralı dizi yoksa."""
    var = {(int(a), int(b)) for a, b in _BOLUM_RE.findall(md)}
    if len(var) < SOZCUK_ESIGI:
        return md
    duz = {int(m.group(2)) for m in _BITISIK_BOLUM_RE.finditer(md)}

    def yaz(m: "re.Match[str]") -> str:
        s = m.group(2)
        uyan = [(int(s[:i]), int(s[i:])) for i in range(1, len(s)) if s[i] != "0"]
        uyan = [(a, b) for a, b in uyan if (a, b) in var or (
            (a, b - 1) in var and ((a, b + 1) in var or (a + 1, 1) in var))]
        # Düz numaralı bölüm dizisi (§ 43, § 44, § 45) varsa numara gerçektir.
        # "§ 12 работы [5]", "§ 21 ГОСТ": başka bir yayının paragrafı.
        if (len(uyan) != 1 or int(s) - 1 in duz or int(s) + 1 in duz
                or _BASKA_YAYIN_RE.match(md, m.end())):
            supheli.append(TaramaKaydi(_satir_no(md, m.start()), "bolum_no", m.group(0), ""))
            return m.group(0)
        yeni = "%s%d.%d" % (m.group(1), uyan[0][0], uyan[0][1])
        kayit.append(TaramaKaydi(_satir_no(md, m.start()), "bolum_no", m.group(0), yeni))
        return yeni
    return _BITISIK_BOLUM_RE.sub(yaz, md)


def _hucre_sayisi(h: str) -> Optional[float]:
    m = re.fullmatch(r"\d+(?:[.,]\d+)?", h.strip())
    return float(h.strip().replace(",", ".")) if m else None


def _aralik_gecisi(md: str, kayit: List[TaramaKaydi],
                   supheli: List[TaramaKaydi]) -> str:
    """Tablo hücresinde çizgisi düşmüş sayı aralığını onar.

    Kanıt aynı sütundadır: ya aynı rakamlarla yazılmış bir aralık
    (``1050250`` altında ``10—50—250``) ya da sekiz haneli sayının iki
    yarısının, sütunun öteki üç-dört haneli değerleriyle aynı büyüklükte
    olması (``12801350`` -> ``1280—1350``; satırda başka bir aralık da var).
    Rakamları arasına bölü işareti girmiş ondalık sayı (``1,0/38``) yalnız
    şüpheli yazılır: düşen rakamın hangisi olduğu metinden bilinemez.
    """
    satirlar = md.split("\n")
    degisti = False
    i = 0
    while i < len(satirlar):
        if not satirlar[i].lstrip().startswith("|"):
            i += 1
            continue
        j = i
        while j < len(satirlar) and satirlar[j].lstrip().startswith("|"):
            j += 1
        tablo = [satirlar[k].split("|") for k in range(i, j)]
        for si, hucreler in enumerate(tablo):
            for hi, h in enumerate(hucreler):
                deger = h.strip()
                if re.fullmatch(r"\d+,\d*/\d+", deger):
                    supheli.append(TaramaKaydi(i + si + 1, "sayi", deger, ""))
                    continue
                if not re.fullmatch(r"\d{6,8}", deger):
                    continue
                sutun = [t[hi].strip() for ti, t in enumerate(tablo)
                         if ti != si and hi < len(t)]
                yeni = next((s for s in sutun if _ARALIK_HUCRE_RE.fullmatch(s)
                             and re.sub(r"\D", "", s) == deger), None)
                if yeni is None and len(deger) == 8 and any(
                        _ARALIK_HUCRE_RE.fullmatch(x.strip()) for x in hucreler):
                    a, b = int(deger[:4]), int(deger[4:])
                    sayilar = [v for v in map(_hucre_sayisi, sutun) if v and v >= 100]
                    if (sayilar and a < b <= a * ARALIK_ORANI
                            and max(sayilar) < 10000
                            and min(sayilar) / ARALIK_ORANI <= a
                            and b <= max(sayilar) * ARALIK_ORANI):
                        yeni = "%d%s%d" % (a, _TIRE, b)
                if yeni is None:
                    supheli.append(TaramaKaydi(i + si + 1, "sayi", deger, ""))
                    continue
                hucreler[hi] = h.replace(deger, yeni, 1)
                satirlar[i + si] = "|".join(hucreler)
                kayit.append(TaramaKaydi(i + si + 1, "aralik", deger, yeni))
                degisti = True
        i = j
    return "\n".join(satirlar) if degisti else md


# --- Kimyasal formül --------------------------------------------------------

_BILESIK_RE = re.compile(
    r"(?<![A-Za-z\\])(?:[A-Z][a-z]?(?:\s*(?:\\,)?\s*_\s*(?:\{\s*\d\s*\}|\d))?\s*(?:\\,)?\s*){2,5}"
    r"(?![\s_]*_)")
# "A1_2O_3": alüminyumun "l" harfi rakam okunmuş.
_A1_RE = re.compile(
    r"(?<![A-Za-z\\])[AА]1(?P<n>\s*_\s*(?:\{\s*\d\s*\}|\d))(?P<ara>\s*(?:\\,)?\s*)"
    r"(?P<o>O\s*_\s*\{?\s*(?P<m>\d))")
# "K_{B,O_3}": alt simge "2" virgül okunmuş. Yalnız indiste ve boşluksuz:
# "H, O_2" iki ayrı maddenin sıralanışıdır.
_VIRGUL_OKSIT_RE = re.compile(
    r"(?<=_\{)(?P<x>[A-Z][a-z]?),O(?P<m>\s*_\s*(?:\{\s*(?P<m1>\d)\s*\}|(?P<m2>\d)))?(?=\s*\})")
# "p_B^2 p_0^3": kısmi basınç çarpımında oksijenin "O"su sıfır okunmuş.
_KISMI_BASINC_RE = re.compile(
    r"(?P<s>[pNC])_\{?(?P<x>[A-Z][a-z]?)\}?\^\{?(?P<a>\d)\}?(?P<ara>\s*)(?P=s)_(?P<sifir>0|\{0\})(?=\^\{?(?P<b>\d))")


def _kitap_bilesikleri(md: str, bolgeler: Sequence[Tuple[int, int]]) -> Set[str]:
    """Kitapta en az iki kez geçen, alt simgeli kimyasal formüller (Al2O3)."""
    say: Dict[str, int] = {}
    for bas, son in bolgeler:
        for m in _BILESIK_RE.finditer(md, bas, son):
            s = re.sub(r"\\,|[\s_{}]", "", m.group(0))
            if re.search(r"\d", s):
                say[s] = say.get(s, 0) + 1
    return {k for k, v in say.items() if v >= 2}


def _kimya_gecisi(md: str, kayit: List[TaramaKaydi],
                  supheli: List[TaramaKaydi]) -> str:
    """Bozuk oksit formülünü ve kısmi basınç indisini onar; yalnız doğru
    biçimi kitapta geçen bileşikler."""
    bolgeler = matematik_bolgeleri(md)
    bilesik = _kitap_bilesikleri(md, bolgeler)
    if not bilesik:
        return md
    duzen: List[Tuple[int, int, str]] = []

    def ekle(a: int, b: int, yeni: str) -> None:
        kayit.append(TaramaKaydi(_satir_no(md, a), "kimya", md[a:b], yeni))
        duzen.append((a, b, yeni))
    for bas, son in bolgeler:
        for m in _A1_RE.finditer(md, bas, son):
            n = re.sub(r"\D", "", m.group("n"))
            if "Al%sO%s" % (n, m.group("m")) in bilesik:
                ekle(m.start(), m.start("n"), "Al")
        for m in _VIRGUL_OKSIT_RE.finditer(md, bas, son):
            adet = m.group("m1") or m.group("m2") or ""
            uyan = sorted(b for b in bilesik if re.fullmatch(
                re.escape(m.group("x")) + r"\dO" + adet, b))
            if len(uyan) == 1:
                ekle(m.start(), m.end(), "%s_%sO%s" % (
                    m.group("x"), uyan[0][len(m.group("x"))], (m.group("m") or "").strip()))
            else:
                supheli.append(TaramaKaydi(_satir_no(md, m.start()), "kimya", m.group(0), ""))
        for m in _KISMI_BASINC_RE.finditer(md, bas, son):
            if "%s%sO%s" % (m.group("x"), m.group("a"), m.group("b")) in bilesik:
                ekle(m.start("sifir"), m.end("sifir"), "O")
    return _uygula(md, duzen) if duzen else md


# --- tg / lg ve Mach sayısı --------------------------------------------------

# Bağımsız değişkeni açı olan Yunan simgeler.
_ACI_SIMGELERI: FrozenSet[str] = frozenset((
    r"\alpha", r"\beta", r"\gamma", r"\theta", r"\vartheta", r"\varphi",
    r"\phi", r"\delta", r"\omega", r"\psi"))
_LG_RE = re.compile(r"\\lg(?![A-Za-z])(?=\s*[({]?\s*(?P<arg>\\[A-Za-z]+))")
_TG_RE = re.compile(
    r"\\(?:operatorname|text|mathrm)\s*\{\s*tg\s*\}\s*[({]?\s*(?P<arg>\\[A-Za-z]+)")
# Aynı açı için kitapta en az bu kadar "tg" geçmeli ve "lg"yi bu katla aşmalı.
TG_ESIGI = 3
TG_ORANI = 2
_MACH_SAPMA_RE = re.compile(r"\\(?:mathbb|mathfrak|mathcal|mathscr)\s*(?:\{\s*M\s*\}|M(?![A-Za-z]))")
_MACH_KALIN_RE = re.compile(r"\\mathbf\s*\{\s*M\s*\}|\{\s*\\bf\s+M\s*\}")
MACH_ESIGI = 5
MACH_ORANI = 3


def _islev_gecisi(md: str, kayit: List[TaramaKaydi]) -> str:
    """Rus gösterimindeki ``tg``'nin ``\\lg`` okunduğu yerleri ve Mach
    sayısının tek tük yazı tipi sapmalarını kitabın çoğunluğuna indir.
    Basınç, oran ve sayı logaritmaları (``\\lg p``, ``\\lg \\frac``,
    ``\\lg \\lambda``) olduğu gibi kalır."""
    tg: Dict[str, int] = {}
    lg: Dict[str, int] = {}
    for m in _TG_RE.finditer(md):
        tg[m.group("arg")] = tg.get(m.group("arg"), 0) + 1
    for m in _LG_RE.finditer(md):
        lg[m.group("arg")] = lg.get(m.group("arg"), 0) + 1

    def tg_yap(m: "re.Match[str]") -> str:
        arg = m.group("arg")
        if arg not in _ACI_SIMGELERI or tg.get(arg, 0) < max(
                TG_ESIGI, TG_ORANI * lg.get(arg, 0)):
            return m.group(0)
        kayit.append(TaramaKaydi(_satir_no(md, m.start()), "tg",
                                 m.group(0) + " " + arg, r"\operatorname{tg} " + arg))
        return r"\operatorname{tg}"
    if any(a in _ACI_SIMGELERI for a in lg):
        md = _LG_RE.sub(tg_yap, md)
    sapma = len(_MACH_SAPMA_RE.findall(md))
    if sapma and len(_MACH_KALIN_RE.findall(md)) >= max(MACH_ESIGI, MACH_ORANI * sapma):
        def mach(m: "re.Match[str]") -> str:
            kayit.append(TaramaKaydi(_satir_no(md, m.start()), "mach",
                                     m.group(0), r"\mathbf{M}"))
            return r"\mathbf{M}"
        md = _MACH_SAPMA_RE.sub(mach, md)
    return md


# --- Karışık alfabeli sözcük -------------------------------------------------

# Görünüşü birebir aynı Latin -> Kiril (dönüşüm basılı metni değiştirmez).
_ES_HARF: Dict[str, str] = dict(zip(
    "ABCEHKMOPTXaceopxy", "АВСЕНКМОРТХасеорху"))
# Görünüşü yakın harfler: yalnız sonuç kitabın sözcüğüyse kullanılır.
_YAKIN_HARF: Dict[str, Tuple[str, ...]] = {
    "©": ("О",), "Y": ("У", "Ч"), "V": ("У",), "I": ("Г", "П"), "3": ("З",),
    "0": ("О",), "4": ("Ч",), "6": ("б",), "m": ("т",), "n": ("п",),
    "u": ("и",), "d": ("д",), "r": ("г",), "k": ("к",), "b": ("ь", "в"),
    "t": ("т",), "g": ("д",), "h": ("н",), "M": ("М",),
}
_KARISIK_RE = re.compile(r"(?<![\w©\\])[A-Za-z0-9А-Яа-яЁё©]{2,}(?![\w©])")
_BASLIK_SATIRI_RE = re.compile(r"^\s*#{1,6}\s")
# Tümü Latin görünen başlık sözcüğü en az bu kadar harfliyse denenir.
LATIN_SOZCUK_ENAZ = 4
# Tek harf uzaklıkta düzeltme için en kısa sözcük.
TEK_HARF_ENAZ = 5


def _tek_harf_yakini(adaylar: Sequence[str], say: Dict[str, int]) -> Optional[str]:
    """Adaylardan birine aynı uzunlukta ve tek harf uzak olan kitap sözcüğü;
    böyle tek sözcük yoksa ``None``."""
    if len(adaylar[0]) < TEK_HARF_ENAZ:
        return None
    yakin = {(w, a) for a in adaylar for w, n in say.items()
             if n >= SOZCUK_ESIGI and len(w) == len(a)
             and sum(x != y for x, y in zip(w, a.lower())) == 1}
    if len({w for w, _a in yakin}) != 1:
        return None
    w, a = sorted(yakin)[0]
    return w.upper() if a.isupper() else (w.capitalize() if a[0].isupper() else w)


def _karisik_coz(s: str, say: Dict[str, int], baslik: bool) -> Optional[str]:
    kiril = len(_KIRIL_RE.findall(s))
    latin = [c for c in s if not _KIRIL_RE.fullmatch(c)]
    if not latin or s in KIMYASAL:
        return None
    if kiril and all(c in _ES_HARF for c in latin):
        duz = "".join(_ES_HARF.get(c, c) for c in s)
        # Başlıkta kitapta geçmeyen sonuç bir harf yanlış olabilir (aşağıda).
        if not baslik or duz.lower() in say:
            return duz
        return _tek_harf_yakini([duz], say) or duz
    if not kiril and not (baslik and len(s) >= LATIN_SOZCUK_ENAZ
                          and re.fullmatch(r"[A-Z0-9©]+", s)
                          and len(re.findall(r"[A-Z]", s)) >= 3):
        return None
    secenek: List[Tuple[str, ...]] = []
    toplam = 1
    for c in s:
        if c.isdigit() and not baslik:
            return None                      # "Т0" bir simge olabilir
        h: Tuple[str, ...] = (c,) if _KIRIL_RE.fullmatch(c) else tuple(
            dict.fromkeys(((_ES_HARF[c],) if c in _ES_HARF else ())
                          + _YAKIN_HARF.get(c, ())))
        if not h:
            return None
        toplam *= len(h)
        if toplam > ENCOK_ADAY:
            return None
        secenek.append(h)
    adaylar = ["".join(p) for p in itertools.product(*secenek)]
    uyan = [a for a in adaylar if say.get(a.lower(), 0) >= SOZCUK_ESIGI]
    if len(uyan) == 1:
        return uyan[0]
    return None if uyan or not baslik else _tek_harf_yakini(adaylar, say)


def _karisik_gecisi(md: str, kayit: List[TaramaKaydi]) -> str:
    """Kiril sözcüğe karışmış Latin benzerlerini onar: ``©CH©BЫ TEOPИИ И
    PACYETA`` -> ``ОСНОВЫ ТЕОРИИ И РАСЧЕТА``. Tümü Latin olan sözcük yalnız
    başlıkta ve ancak kitabın sözcüğüne çözülüyorsa çevrilir; gerçek Latin
    ad ("Saturn") olduğu gibi kalır."""
    bolgeler = matematik_bolgeleri(md)
    say = _kitap_sozcukleri(md, bolgeler)
    duzen: List[Tuple[int, int, str]] = []
    bi = 0
    konum = 0
    kod = False
    for satir in md.split("\n"):
        bas = konum
        konum += len(satir) + 1
        if re.match(r"^\s*(```|~~~)", satir):
            kod = not kod
            continue
        if kod or "![" in satir or not re.search(r"[A-Za-z©]", satir):
            continue
        baslik = bool(_BASLIK_SATIRI_RE.match(satir)) and bool(_KIRIL_RE.search(satir))
        for m in _KARISIK_RE.finditer(satir):
            a, b = bas + m.start(), bas + m.end()
            while bi < len(bolgeler) and bolgeler[bi][1] <= a:
                bi += 1
            if bi < len(bolgeler) and bolgeler[bi][0] < b:
                continue
            if satir[max(0, m.start() - 1):m.start()] in ("/", "@", "<", "."):
                continue                     # adres, etiket
            yeni = _karisik_coz(m.group(0), say, baslik)
            if yeni and yeni != m.group(0):
                kayit.append(TaramaKaydi(_satir_no(md, a), "karisik_alfabe",
                                         m.group(0), yeni))
                duzen.append((a, b, yeni))
    return _uygula(md, duzen) if duzen else md


def tarama_onar(markdown: str, zorla: Optional[bool] = None
                ) -> Tuple[str, List[TaramaKaydi], List[TaramaKaydi]]:
    """Taranmış Kiril kitabın düzyazı, birim, numara, kimya ve işlev adı
    onarımları (bkz. bölüm başı). Döner: ``(markdown, onarılan, şüpheli)``.
    Belge Kiril değilse hiçbir şey değişmez."""
    kayit: List[TaramaKaydi] = []
    supheli: List[TaramaKaydi] = []
    if not markdown or not (kiril_belge_mi(markdown) if zorla is None else zorla):
        return markdown, kayit, supheli
    md = _karisik_gecisi(markdown, kayit)
    md = _duzyazi_sozcukleri(md, kayit)
    md = _birim_gecisi(md, kayit)
    md = _bolum_no_gecisi(md, kayit, supheli)
    md = _aralik_gecisi(md, kayit, supheli)
    md = _kimya_gecisi(md, kayit, supheli)
    md = _islev_gecisi(md, kayit)
    return md, kayit, supheli


def tarama_onar_guvenli(markdown: str) -> Tuple[
        str, List[TaramaKaydi], List[TaramaKaydi]]:
    """``tarama_onar``; hata durumunda Markdown aynen döner."""
    try:
        return tarama_onar(markdown)
    except Exception as exc:  # noqa: BLE001 - onarım boru hattını durdurmaz
        logger.warning("Taranmış kitap onarımı atlandı (%s): %s",
                       type(exc).__name__, exc, exc_info=True)
        return markdown, [], []


# ---------------------------------------------------------------------------
# Markdown geçişi
# ---------------------------------------------------------------------------

def onar_raporlu(markdown: str, zorla: Optional[bool] = None
                 ) -> Tuple[str, IndisRaporu]:
    """Kiril belgede formül indislerini ve matematiğe düşmüş düzyazı
    kısaltmalarını onar (bkz. modül belgesi).

    ``zorla``: ``True``/``False`` belge dili sınamasını atlar (testler);
    ``None`` ise ``kiril_belge_mi`` karar verir.
    """
    rapor = IndisRaporu()
    if not markdown or "$" not in markdown:
        return markdown, rapor
    rapor.uygulandi = kiril_belge_mi(markdown) if zorla is None else zorla
    if not rapor.uygulandi:
        return markdown, rapor
    sozluk = set(KISALTMALAR) | kitap_kisaltmalari(markdown)
    parcalar: List[str] = []
    imlec = 0
    for bas, son in matematik_bolgeleri(markdown):
        tex = markdown[bas:son]
        if "_" not in tex:
            continue
        yeni = _indisleri_onar(tex, sozluk, rapor)
        if yeni != tex:
            parcalar.append(markdown[imlec:bas])
            parcalar.append(yeni)
            imlec = son
    if parcalar:
        parcalar.append(markdown[imlec:])
        markdown = _tutarlilik_gecisi("".join(parcalar), rapor)
    markdown = _duzyazi_gecisi(markdown, rapor)
    if rapor.degisen or rapor.duzyazi or rapor.sekil_harfi:
        logger.info(
            "Kiril indis onarımı: %d indis (%d biçim; %d kitap içi tutarlılıkla) "
            "onarıldı, %d biçim çözülemedi (denetlenen %d); düzyazıya dönen "
            "kısaltma %d, alt şekil harfi %d", rapor.toplam, len(rapor.degisen),
            rapor.tutarlilik, len(rapor.cozulemeyen), rapor.denetlenen,
            sum(rapor.duzyazi.values()), rapor.sekil_harfi)
    return markdown, rapor


def onar_raporlu_guvenli(markdown: str) -> Tuple[str, IndisRaporu]:
    """``onar_raporlu``; hata durumunda Markdown aynen ve boş rapor döner."""
    try:
        return onar_raporlu(markdown)
    except Exception as exc:  # noqa: BLE001 - onarım boru hattını durdurmaz
        logger.warning("Kiril indis onarımı atlandı (%s): %s",
                       type(exc).__name__, exc, exc_info=True)
        return markdown, IndisRaporu()
