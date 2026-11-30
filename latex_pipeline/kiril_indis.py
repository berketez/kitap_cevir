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
