# -*- coding: utf-8 -*-
"""Taranmış kitapta satırları birbirine girmiş tabloyu ikinci okumayla açma.

Marker uzun bir tablonun satırlarını tek satıra yığabiliyor: her sütunun
değerleri bir hücrede alt alta durur ("| 0,1<br>0,2 | 1125<br>2227 | …"),
arada değer düşer ya da yinelenir. Sütunların değer sayıları tutmayınca hangi
değerin hangi satıra ait olduğu Markdown'dan bilinemez; metin sütunlarında da
hücrenin ikinci satırı ("Не токси-" / "чен") alttaki satıra kayabilir.

Burada konum ikinci okumadan alınır: ``sayfa_gozu.tablo_oku`` tablonun
çizgilerinden sütunları, sütundaki mürekkepten yazı satırlarını bulur ve her
yazı satırını birbirinden bağımsız kesimlerle okur. Yapılan iş:

1. Tablonun sayfası sayılarından bulunur, Marker sütunları sayfadaki
   sütunlara sırayla eşlenir.
2. Sayı sütunlarındaki yazı satırlarından tablonun satırları kurulur.
3. Sayı hücresinde değer iki bağımsız okumayla seçilir (Marker ile ikinci
   okuma ya da ikinci okumanın iki ayrı kesimi). Çelişen ve tek okunan hücre
   yazılır ama ``supheli`` listesine girer; okunamayan hücre boş kalır ve
   listelenir. Değer uydurulmaz.
4. Metin sütununda Marker'ın sözcükleri aynen kalır, yalnız sayfada
   durdukları satıra taşınır.

Izgara güvenle kurulamıyorsa (sütunlar tutmuyor, kesin hücre oranı düşük, bir
sözcüğün satırı belirsiz) tabloya hiç dokunulmaz; dönüştürücü onu eskisi gibi
"tabloya bak" diye listeler.
"""
from __future__ import annotations

import logging
import re
import statistics
from collections import Counter
from dataclasses import dataclass, field
from difflib import SequenceMatcher, get_close_matches
from typing import Callable, Dict, List, Optional, Sequence, Tuple

from latex_pipeline.marker_onarim import (
    _CIT_RE, _HUCRE_BR_RE, _TABLO_RE, _ayrac_mi, _hucre_parcalari, _hucreler, _satir_yaz,
    _sayi_parcasi_mi)

logger = logging.getLogger(__name__)

# Tablonun sayfası: ikinci okumada en az SAYFA_EN_AZ sayısı bulunan ve en iyi
# sayfanın en az SAYFA_YAKIN katı kadar tutan sayfalar sınanır (devam tablosu
# ilk sütunu paylaşır; yan yatık sayfanın bütün hâlinde okunan sayı az
# olabilir). Sayılarının SAYFA_ZAYIF kadarı bile bulunmayan tabloda en iyi
# sayfanın komşuları da adaydır.
SAYFA_EN_AZ = 6
SAYFA_YAKIN = 0.3
SAYFA_ADAYI = 3
SAYFA_ZAYIF = 0.3
# Sayfa aramada kullanılan sayı en az bu kadar rakam taşır ("1", "20" her
# sayfada vardır).
SAYFA_RAKAM = 2
# Marker sütunu ile sayfa sütunu: öğelerin en az bu kadarı ortak olmalı.
SUTUN_UYUMU = 0.5
# İki okumanın aynı değeri görmesi: ikinci okumanın en az bu kadar oyu.
KESIN_OY = 2
# Aynı tablo satırı: yazı satırlarının ortaları en çok bu kadar ayrı (satır
# aralığına oran). İki satırın arasına ortalanmış etiket 0,5 uzaktadır.
SATIR_PAYI = 0.35
# Satır aralığı, sütunlardaki komşu yazı satırı uzaklıklarının bu yüzdeliğidir
# (çok satırlı hücrede satırlar arası daha geniştir, en dar aralık aranır).
ARALIK_YUZDELIGI = 0.2
# Hemen altındaki yazı satırı: en çok bu kadar satır aralığı uzakta.
BITISIK = 1.4
# Yazı satırları ancak sayı sütunlarının bu kadarında karşılığı varsa ayrı
# tablo satırıdır; azı üstteki satırın iki katlı hücresidir ("500" / "432").
SATIR_DESTEGI = 0.5
# Tablo ancak sayı hücrelerinin en az bu kadarında iki okuma aynı değeri
# görüyorsa açılır. Doğru eşlenmiş on tabloda oran hep 1,00 ölçüldü.
KESIN_ORANI = 0.9
# Marker'ın hiçbir satıra oturmayan (yineleme olmayan) sayıları en çok bu oranda.
ARTIK_ORANI = 0.05
# Sütunun okunan sayılarının en az bu kadarı virgüllüyse sütun ondalıklıdır.
ONDALIK_SUTUN = 0.9
# Benzer sözcük / sayı: harflerin en az bu kadarı aynı sırada.
BENZER = 0.5
BENZER_SAYI = 0.6
# Hizalama puanları: aynı öğe, atlanan öğe.
PUAN_AYNI = 3.0
PUAN_ATLA = -0.4
# En çok bu kadar harfli sözcükler ("O", "II") benzemese de sırayla eşlenir:
# metin tanıma tek harfi sık yanlış okur.
KISA_SOZCUK = 3
# Tablonun ondalık ayırıcısı: ötekinden en az bu kat sık geçen işaret (metin
# tanıma virgülü arada nokta okur).
AYIRICI_FARKI = 4
# Metin hücresinde iki kez çıkmış parça: atılınca hücre sayfadaki metne en az
# YINELEME_UYUMU kadar benzer ve atılmadan öncesinden daha iyi uyar.
YINELEME_UYUMU = 0.85
YINELEME_FARKI = 0.1
# Tablo başlığındaki en az UYDURMA_SOZCUK sözcüklü hücrenin hiçbir sözcüğü
# (en az üç harf) sayfada SOZCUK_BENZERI kadar benzeriyle okunmuyorsa metin
# uydurmadır: tanıma, tablonun kalın üst çizgisini yazı sanıp döngüye giriyor
# ("the state of the state of …"). Tablonun altındaki satırda bir sözcük yeter.
UYDURMA_SOZCUK = 3
SOZCUK_BENZERI = 0.7
# Raporda sütun adı ve silinen metin örneği en çok bu kadar karakterdir.
BASLIK_ADI = 120

_CIZGI_RE = re.compile(r"^[-–—−_]+$")
_TIRNAK_RE = re.compile(r"^[«»„“”\"‹›]+$|^''$")
_SAYI_RE = re.compile(r"^[-+±~<>]?\(?[-+]?\d[\d,]*(?:[-/÷…]\d[\d,]*)*-?\)?%?$")
# Alt alta yazılmış tek sütunlu dizi: "$\\begin{array}{c} -1 \\\\ 0 \\end{array}$".
_DIZI_RE = re.compile(r"^\$\s*\\begin\{(array|matrix|aligned|gathered)\}(?:\{[lcr|]*\})?"
                      r"([^&]*)\\end\{\1\}\s*\$$", re.DOTALL)
# Metin sütununun sözcüğü: matematik ve etiketler bölünmez.
_SOZCUK_RE = re.compile(r"(?:\$[^$]*\$|<(?!br)[^>]+>|[^\s<$]|<(?!br|/?[a-z]))+", re.IGNORECASE)
_KOMUT_RE = re.compile(r"\\[A-Za-z]+|<[^>]+>|&[A-Za-z]+;")


@dataclass
class KurulanTablo:
    """Açılan bir tablonun raporu (``sayfa_denetimi.json`` -> ``tablo``)."""
    sayfa: int
    satir: int
    sutun: int
    sayi_hucresi: int = 0
    kesin: int = 0                           # okumaların çelişmediği hücre
    eklenen: int = 0                         # Marker'da olmayan, sayfadan konan hücre
    supheli: List[Dict[str, object]] = field(default_factory=list)
    # Sayfada olmadığı için çıkarılan metin: uydurma başlık, iki kez yazılmış parça.
    silinen: List[Dict[str, str]] = field(default_factory=list)


@dataclass
class _YaziSatiri:
    """Sayfadaki bir sütunun bir yazı satırı."""
    y: float
    oy: Dict[str, int]                       # karşılaştırma biçimi -> oy
    yazim: Dict[str, str]                    # karşılaştırma biçimi -> okunan metin
    sira: int = -1                           # tablo satırı
    devam: bool = False                      # üstündeki yazı satırının devamı

    @property
    def anahtar(self) -> str:
        return max(self.oy, key=lambda k: self.oy[k]) if self.oy else ""


@dataclass
class _Oge:
    """Marker hücresinin taşınabilir parçası: sayı sütununda <br> ile ayrılmış
    değer, metin sütununda sözcük."""
    satir: int                               # Marker tablo satırı
    bas: int
    son: int
    metin: str
    anahtar: str
    parca: int = 0                           # hücrenin kaçıncı <br> parçası
    hedef: int = -1                          # yazı satırı


class _Kurulamadi(Exception):
    """Izgara güvenle kurulamadı; tabloya dokunulmaz."""


# ---------------------------------------------------------------------------
# Karşılaştırma biçimleri
# ---------------------------------------------------------------------------

def _sayi_bicimi(metin: str) -> str:
    """Sayının karşılaştırma biçimi: "$-3{,}5$", "- 3,5" ve "-3.5" aynıdır.
    Sayı değilse ``""``."""
    t = re.sub(r"[\s$*\\{}`]", "", metin)
    t = re.sub(r"[–—−]", "-", t)
    t = re.sub(r"-{2,}", "-", re.sub(r"(?<=\d)[.;:](?=\d)", ",", t)).strip(".,;:")
    return t if _SAYI_RE.match(t) else ""


def _isaret_bicimi(metin: str) -> str:
    """"Değer yok" çizgisi ve "yukarıdakinin aynısı" tırnağı; yoksa ``""``."""
    t = re.sub(r"[\s$*\\]", "", metin)
    if _CIZGI_RE.match(t):
        return "—"
    return "»" if _TIRNAK_RE.match(t) else ""


def _sozcuk_bicimi(metin: str) -> str:
    from latex_pipeline.kayip_kurtarma import _sade
    k = _isaret_bicimi(metin) or _sade(_KOMUT_RE.sub(" ", metin))
    return "0" if k == "o" else k           # tek duran O ile 0 ayırt edilemez


def _anahtar(metin: str) -> str:
    return _isaret_bicimi(metin) or _sayi_bicimi(metin) or _sozcuk_bicimi(metin)


def _benzerlik(a: str, b: str) -> float:
    if a == b:
        return 1.0
    return SequenceMatcher(None, a, b, autojunk=False).ratio() if a and b else 0.0


def _hizala(n: int, m: int, puan: Callable[[int, int], float]) -> List[Tuple[int, int]]:
    """Sırayı bozmayan en iyi eşleme: ``(i, j)`` çiftleri. Atlanan öğe
    PUAN_ATLA getirir; ``puan`` bundan kötüyse çift kurulmaz."""
    en = [[0.0] * (m + 1) for _ in range(n + 1)]
    iz = [[0] * (m + 1) for _ in range(n + 1)]
    for i in range(1, n + 1):
        en[i][0], iz[i][0] = i * PUAN_ATLA, 1
    for j in range(1, m + 1):
        en[0][j], iz[0][j] = j * PUAN_ATLA, 2
    for i in range(1, n + 1):
        for j in range(1, m + 1):
            en[i][j], iz[i][j] = max(
                (en[i - 1][j - 1] + puan(i - 1, j - 1), 0),
                (en[i - 1][j] + PUAN_ATLA, 1), (en[i][j - 1] + PUAN_ATLA, 2),
                key=lambda s: s[0])
    out: List[Tuple[int, int]] = []
    i, j = n, m
    while i or j:
        if i and j and iz[i][j] == 0:
            i, j = i - 1, j - 1
            out.append((i, j))
        elif i and iz[i][j] == 1:
            i -= 1
        else:
            j -= 1
    return out[::-1]


# ---------------------------------------------------------------------------
# Marker tablosu
# ---------------------------------------------------------------------------

def _tablo_bloklari(satirlar: Sequence[str]) -> List[Tuple[int, int]]:
    """Kod çiti dışındaki tablo blokları: ``(ilk satır, son satır + 1)``."""
    out: List[Tuple[int, int]] = []
    cit = False
    bas = -1
    for i, s in enumerate(list(satirlar) + [""]):
        if _CIT_RE.match(s):
            cit = not cit
        if not cit and _TABLO_RE.match(s):
            bas = i if bas < 0 else bas
        elif bas >= 0:
            out.append((bas, i))
            bas = -1
    return out


def _bol(satir: str) -> List[str]:
    """Tablo satırının hücreleri. Eşi olmayan ters tırnak kod parçası açmaz
    (metin tanıma "°C" yerine "`C" yazabiliyor); açsaydı satırın kalan
    hücreleri tek hücre sanılırdı."""
    if satir.count("`") % 2 == 0:
        return _hucreler(satir)
    return [h.replace("\x00", "`") for h in _hucreler(satir.replace("`", "\x00"))]


def _parcala(hucre: str) -> List[str]:
    """Hücrenin alt alta parçaları (<br>, "\\\\" ya da tek sütunlu dizi)."""
    m = _DIZI_RE.match(hucre.strip())
    if m:
        return ["$%s$" % p.strip() for p in m.group(2).split("\\\\") if p.strip()]
    return _hucre_parcalari(hucre)


def _sayi_yigini_mi(hucre: str) -> bool:
    """Hücrede alt alta birden çok sayı var mı?"""
    p = _parcala(hucre)
    return len(p) >= 2 and all(map(_sayi_parcasi_mi, p))


def _kaymis_metin(ust: Sequence[str], alt: Sequence[str]) -> bool:
    """Üst satırdaki hücre tireyle bölünmüş, devamı alt satırın hücresinde mi
    ("Очень ток-" / "сичен<br>То же")?"""
    return any(re.search(r"[^\W\d_]-$", a) and re.match(r"[^\W\d_A-ZА-ЯЁ]", b) and b[0].islower()
               for a, b in zip(ust, alt))


def _sikisik_mi(satirlar: Sequence[Sequence[str]]) -> List[int]:
    """Açılması gereken tablo satırlarının sıra numaraları."""
    out = [i for i, h in enumerate(satirlar) if any(map(_sayi_yigini_mi, h))]
    out += [i + 1 for i in range(len(satirlar) - 1)
            if _kaymis_metin(satirlar[i], satirlar[i + 1])]
    return sorted(set(out))


def _matematik_ayir(metin: str) -> List[str]:
    """Tek matematikte yan yana yazılmış alt alta satırlar: "$a=1 a=2$" ->
    ["$a=1$", "$a=2$"]. Ancak kalıp baştan sona aynen yineleniyorsa (yalnız
    sayılar değişiyorsa) bölünür."""
    m = re.fullmatch(r"\$([^$]+)\$", metin.strip())
    if not m:
        return [metin]
    parca = re.findall(r"\\[A-Za-z]+|\\.|\d+(?:[.,]\d+)?|\{|\}|\S", m.group(1))
    kalip = ["#" if p[0].isdigit() else p for p in parca]
    for boy in range(2, len(kalip) // 2 + 1):
        if len(kalip) % boy == 0 and "#" in kalip[:boy] and \
                kalip == kalip[:boy] * (len(kalip) // boy):
            break
    else:
        return [metin]
    yer, out = 0, []
    govde = m.group(1)
    for i in range(0, len(parca), boy):
        bas = yer
        for p in parca[i:i + boy]:
            yer = govde.index(p, yer) + len(p)
        out.append("$%s$" % govde[bas:yer].strip())
    return out if all(p.count("{") == p.count("}") for p in out) else [metin]


def _ogeler(tablo: Sequence[Sequence[str]], sutun: int, satirlar: Sequence[int],
            sayi: bool) -> List[_Oge]:
    """Sütunun öğeleri, yukarıdan aşağı."""
    out: List[_Oge] = []
    for r in satirlar:
        h = tablo[r][sutun] if sutun < len(tablo[r]) else ""
        if sayi:
            for k, p in enumerate(_parcala(h)):
                if p:
                    out.append(_Oge(r, -1, -1, p, _anahtar(p), k))
            continue
        yer = 0
        for k, p in enumerate(_HUCRE_BR_RE.split(h)):
            yer = h.index(p, yer)
            for m in _SOZCUK_RE.finditer(p):
                for alt in _matematik_ayir(m.group(0)):
                    out.append(_Oge(r, yer + m.start(), yer + m.end(), alt,
                                    _sozcuk_bicimi(alt), k))
            yer += len(p)
    return out


# ---------------------------------------------------------------------------
# Sayfadaki tablo
# ---------------------------------------------------------------------------

def _yazi_satirlari(ham: Sequence[Sequence[object]]) -> List[_YaziSatiri]:
    out = []
    for y0, y1, _x0, _x1, oylar in ham:
        oy: Dict[str, int] = {}
        yazim: Dict[str, str] = {}
        en_cok: Dict[str, int] = {}
        for metin, n in dict(oylar).items():
            k = _anahtar(metin)
            if not k:
                continue
            oy[k] = oy.get(k, 0) + n
            if n > en_cok.get(k, 0):
                en_cok[k], yazim[k] = n, metin
        out.append(_YaziSatiri((float(y0) + float(y1)) / 2, oy, yazim))
    return sorted(out, key=lambda s: s.y)


def _sayi_sutunu_mu(satirlar: Sequence[_YaziSatiri]) -> bool:
    """Sütunun okunan yazı satırları sayı mı ("—" ve "»" oy vermez)?"""
    dolu = [s for s in satirlar if s.oy and s.anahtar not in ("—", "»")]
    return bool(dolu) and sum(1 for s in dolu if _sayi_bicimi(s.yazim[s.anahtar])) \
        >= 0.7 * len(dolu)


def _aykiri_okumalari_at(satirlar: Sequence[_YaziSatiri]) -> None:
    """Sayı sütununda sayıya benzemeyen, ondalıklı sütunda virgülsüz okuma
    ("6650", "I,1268") yanlış okumadır; doğru biçimde bir okuma varken oy
    vermez."""
    sayilar = [ln.anahtar for ln in satirlar if ln.oy and _sayi_bicimi(ln.anahtar)]
    ondalik = sum("," in k for k in sayilar) >= ONDALIK_SUTUN * len(sayilar) > 0
    for ln in satirlar:
        uyan = [k for k in ln.oy if k in ("—", "»") or _sayi_bicimi(k)
                and ("," in k or not ondalik)]
        if uyan:
            ln.oy = {k: ln.oy[k] for k in uyan}


def _satir_araligi(sutunlar: Sequence[Sequence[_YaziSatiri]]) -> float:
    fark = sorted(b.y - a.y for s in sutunlar for a, b in zip(s, s[1:]))
    if not fark:
        raise _Kurulamadi("yazı satırı yok")
    return fark[int(ARALIK_YUZDELIGI * (len(fark) - 1))]


def _satirlari_kur(sutunlar: Sequence[List[_YaziSatiri]], sayi: Sequence[bool],
                   aralik: float) -> List[float]:
    """Tablo satırlarının ortaları (y); yazı satırlarının ``sira`` alanı dolar
    (satıra oturmayanın ``sira`` değeri -1 kalır).

    Tablo satırı, sayı sütunlarının en az SATIR_DESTEGI kadarında karşılığı
    olan yüksekliktir; ilk sütunu sayı olan tabloda yalnız etiketi dolu satır
    da sayılır. Tireyle biten değerin altındaki değer ("0,82—" / "0,85") yeni
    satır açmaz."""
    sayili = [i for i, s in enumerate(sutunlar) if sayi[i] and s]
    for i in sayili:
        for a, b in zip(sutunlar[i], sutunlar[i][1:]):
            b.devam = bool(re.search(r"\d-$", a.anahtar)) and b.y - a.y <= BITISIK * aralik
    ilk = max(sayili, key=lambda i: sum(not s.devam for s in sutunlar[i]))
    kume: List[List[Tuple[float, int]]] = []

    def ekle(i: int, kay: float) -> float:
        """Sütunu kümelere kat; sayfanın eğikliğinden doğan kaymayı izle."""
        noktalar = [s.y for s in sutunlar[i] if not s.devam]
        orta = [statistics.fmean(y for y, _ in k) for k in kume]

        def yakin(y: float) -> Tuple[float, int]:
            return min((abs(y - o), k) for k, o in enumerate(orta)) if orta else (9.0, -1)

        fark = [y - kay - orta[yakin(y - kay)[1]] for y in noktalar
                if yakin(y - kay)[0] <= SATIR_PAYI * aralik]
        kay += statistics.median(fark) if fark else 0.0
        for y in noktalar:
            uzak, k = yakin(y - kay)
            if uzak <= SATIR_PAYI * aralik:
                kume[k].append((y - kay, i))
            else:
                kume.append([(y - kay, i)])
        return kay

    kaymalar = {ilk: ekle(ilk, 0.0)}
    sira = sayili.index(ilk)
    for yon in (sayili[sira + 1:], sayili[:sira][::-1]):
        kay = 0.0
        for i in yon:
            kay = kaymalar[i] = ekle(i, kay)
    kume.sort(key=lambda k: statistics.fmean(y for y, _ in k))
    guclu = [statistics.fmean(y for y, _ in k) for k in kume
             if len({i for _, i in k}) >= max(2, SATIR_DESTEGI * len(sayili))]
    satir = list(guclu)
    for k in kume:
        o = statistics.fmean(y for y, _ in k)
        if o in guclu or not any(i == 0 for _, i in k):
            continue
        # Yalnız etiketi dolu satır: komşu satırlardan tam bir aralık uzakta.
        if all(abs(o - g) >= 0.75 * aralik for g in guclu):
            satir.append(o)
    satir.sort()
    if len(satir) < 2:
        raise _Kurulamadi("tablo satırları bulunamadı")
    for i, s in enumerate(sutunlar):
        # Metin sütununun kayması en yakın sayı sütunununkinden başlar (cilt
        # payında kıvrılan sayfada kenar sütunu ayrıca kayar).
        kay = kaymalar[min(kaymalar, key=lambda k: abs(k - i))]
        if i not in kaymalar:
            fark = [min((s_.y - kay - o for o in satir), key=abs) for s_ in s]
            fark = [f for f in fark if abs(f) <= SATIR_PAYI * aralik]
            kay += statistics.median(fark) if len(fark) >= 3 else 0.0
        for ln in s:
            ln.y -= kay
            uzak, k = min((abs(ln.y - o), k) for k, o in enumerate(satir))
            ln.sira = k if uzak <= SATIR_PAYI * aralik and not ln.devam else -1
    return satir


def _ortali_etiketler(satirlar: List[_YaziSatiri], orta: Sequence[float], aralik: float
                      ) -> None:
    """Birkaç tablo satırını kaplayan ve ortalarına yazılmış etiketleri
    kapladıkları ilk satıra ver. Etiketler satırları eksiksiz ve sırayla
    paylaşmıyorsa yerleri belirsizdir: ``sira`` -1 kalır."""
    if all(s.sira >= 0 or s.devam for s in satirlar):
        return
    ust = 0
    pay: List[int] = []
    for s in satirlar:
        if s.devam:
            return
        alt = min(range(len(orta)), key=lambda k: abs(orta[k] - (2 * s.y - orta[ust]))) \
            if ust < len(orta) else -1
        if alt < ust or abs((orta[ust] + orta[alt]) / 2 - s.y) > 0.5 * SATIR_PAYI * aralik:
            return
        pay.append(ust)
        ust = alt + 1
    if ust == len(orta):
        for s, k in zip(satirlar, pay):
            s.sira = k


# ---------------------------------------------------------------------------
# Eşleme
# ---------------------------------------------------------------------------

def _sutunlari_esle(tablo: Sequence[Sequence[str]], sutunlar: Sequence[List[_YaziSatiri]]
                    ) -> Dict[int, int]:
    """Sayfa sütunu -> Marker sütunu (sırayla). Dolu bir sütun karşılıksız
    kalıyorsa ızgara kurulamaz."""
    genis = max(map(len, tablo))
    marker = []
    for c in range(genis):
        ogeler = Counter(
            a for h in tablo if c < len(h) for p in _parcala(h[c])
            for w in ([p] if _sayi_bicimi(p) else [
                x for m in _SOZCUK_RE.findall(p) for x in _matematik_ayir(m)])
            if (a := _anahtar(w)))
        marker.append(ogeler)
    sayfa = []
    for s in sutunlar:
        ogeler = Counter()
        for ln in s:
            for k, metin in ln.yazim.items():
                ogeler.update({k} | {_sozcuk_bicimi(w) for w in metin.split()})
        sayfa.append(ogeler)

    def puan(g: int, c: int) -> float:
        toplam = sum(marker[c].values())
        ortak = sum(min(n, sayfa[g][k]) for k, n in marker[c].items())
        return PUAN_AYNI * ortak / toplam if toplam else PUAN_ATLA

    es = dict(_hizala(len(sutunlar), genis, puan))
    # Sütun sayısı aynıysa sıra bellidir; puan yalnız doğrular.
    if len(sutunlar) == genis:
        es = {g: g for g in range(genis)}
    for g, s in enumerate(sutunlar):
        if any(ln.oy for ln in s) and g not in es:
            raise _Kurulamadi("sayfadaki %d. sütun çıkarımda yok" % (g + 1))
    for c in range(genis):
        if marker[c] and c not in es.values() and sum(marker[c].values()) > 1:
            raise _Kurulamadi("çıkarımdaki %d. sütun sayfada yok" % (c + 1))
    return es


def _uyum(ogeler: Sequence[_Oge], satirlar: Sequence[_YaziSatiri]) -> float:
    """Marker'ın değişik öğelerinin sütunda aynen okunan payı (döngüye girmiş
    yineleme bir kez sayılır)."""
    var = Counter()
    for ln in satirlar:
        var.update({k for k in ln.oy} | {
            _sozcuk_bicimi(w) for m in ln.yazim.values() for w in m.split()})
    dolu = {o.anahtar for o in ogeler if o.anahtar}
    return len([a for a in dolu if a in var]) / len(dolu) if dolu else 1.0


def _sayilari_hizala(ogeler: List[_Oge], satirlar: Sequence[_YaziSatiri],
                     yer: Dict[int, Tuple[int, int]]) -> None:
    def puan(i: int, j: int) -> float:
        a, ln = ogeler[i].anahtar, satirlar[j]
        ceza = _yer_cezasi(yer, ogeler[i].satir, ln.sira, 0)
        if a and a in ln.oy:
            return PUAN_AYNI + ceza
        if not ln.oy:
            return ceza
        if any(a in satirlar[k].oy for k in (j - 1, j + 1) if 0 <= k < len(satirlar)):
            return 4 * PUAN_ATLA            # komşu satırın yinelenmiş değeri
        return 2 * max(_benzerlik(a, k) for k in ln.oy) - 1 + ceza

    for o in ogeler:
        o.hedef = -1
    for i, j in _hizala(len(ogeler), len(satirlar), puan):
        ogeler[i].hedef = j


def _yer_cezasi(yer: Dict[int, Tuple[int, int]], satir: int, sira: int, pay: int) -> float:
    """Öğenin Marker satırı sayfada bilinen yerdeyse o satırların (``pay`` kadar
    komşusuyla) dışına eşlenmesi aynı değeri bulmaktan pahalıdır."""
    if sira < 0 or satir not in yer or yer[satir][0] - pay <= sira <= yer[satir][1] + pay:
        return 0.0
    return -PUAN_AYNI - 1


def _marker_yerleri(sutunlar: Sequence[Tuple[Sequence[_Oge], Sequence[_YaziSatiri]]]
                    ) -> Dict[int, Tuple[int, int]]:
    """Marker satırı -> kapladığı tablo satırları (ilk, son): sayı
    sütunlarında aynen bulunan değerlerin çoğunluğundan."""
    say: Dict[int, Counter] = {}
    for ogeler, satirlar in sutunlar:
        for o in ogeler:
            if o.hedef >= 0 and o.anahtar in satirlar[o.hedef].oy and satirlar[o.hedef].sira >= 0:
                say.setdefault(o.satir, Counter())[satirlar[o.hedef].sira] += 1
    out = {}
    for r, c in say.items():
        yeterli = [k for k, n in c.items() if 2 * n >= max(c.values())]
        out[r] = (min(yeterli), max(yeterli))
    return out


def _sozcukleri_hizala(ogeler: List[_Oge], satirlar: Sequence[_YaziSatiri],
                       yer: Dict[int, Tuple[int, int]]) -> None:
    """Marker'ın sözcüklerini sayfadaki sözcüklere sırayla eşle. Karşılığı
    bulunmayan sözcük, aynı parçada iki yanındaki sözcüklerin satırındadır;
    komşuları ayrı satırlardaysa harflerini taşıyan satıra verilir, öyle tek
    bir satır yoksa yeri belirsiz kalır."""
    sayfa = [(j, _sozcuk_bicimi(w)) for j, ln in enumerate(satirlar)
             for w in (ln.yazim[ln.anahtar].split() if ln.oy else [""])]
    sayfa = [(j, k) for j, k in sayfa if k or not satirlar[j].oy]

    def puan(i: int, j: int) -> float:
        a, b = ogeler[i].anahtar, sayfa[j][1]
        ceza = _yer_cezasi(yer, ogeler[i].satir, satirlar[sayfa[j][0]].sira, 1)
        if a and a == b:
            return PUAN_AYNI + ceza
        kisa = len(a) <= KISA_SOZCUK
        if not b:                           # okunamamış yazı satırı
            return (0.0 if a and kisa else 3 * PUAN_ATLA) + ceza
        if kisa and len(b) <= KISA_SOZCUK:
            return PUAN_ATLA / 2 + ceza
        r = _benzerlik(a, b)
        # Aynı matematik iki okumada farklı yazılır ("\\delta_a = 250" /
        # "8 = 250"): sayıları aynıysa aynı öğedir.
        sayi = re.findall(r"\d{2,}", a)
        if r < BENZER and sayi and sayi == re.findall(r"\d{2,}", b):
            r = 1.0
        return 2 * r - 1 + ceza

    for i, j in _hizala(len(ogeler), len(sayfa), puan):
        if puan(i, j) > PUAN_ATLA:
            ogeler[i].hedef = sayfa[j][0]
    parcalar: Dict[Tuple[int, int], List[_Oge]] = {}
    for o in ogeler:
        parcalar.setdefault((o.satir, o.parca), []).append(o)
    for parca in parcalar.values():
        bilinen = [o.hedef for o in parca]
        for i, o in enumerate(parca):
            if o.hedef >= 0:
                continue
            a = next((k for k in range(i - 1, -1, -1) if bilinen[k] >= 0), None)
            b = next((k for k in range(i + 1, len(parca)) if bilinen[k] >= 0), None)
            if a is None or b is None or bilinen[a] == bilinen[b] or not o.anahtar:
                o.hedef = next((bilinen[k] for k in (a, b) if k is not None), -1)
                continue
            # Sayfada tek sözcük olan formül Marker'da boşlukla bölünmüştür.
            grup = "".join(x.anahtar for x in parca[a + 1:b])
            pay = sorted(((sum(m.size for m in SequenceMatcher(
                None, grup, satirlar[j].anahtar, autojunk=False).get_matching_blocks())
                / len(grup), j) for j in range(bilinen[a], bilinen[b] + 1)), reverse=True)
            if pay[0][0] >= BENZER and pay[0][0] > pay[1][0]:
                o.hedef = pay[0][1]


# ---------------------------------------------------------------------------
# Sayı hücresi: hangi değer yazılır
# ---------------------------------------------------------------------------

def _deger_sec(ln: _YaziSatiri, oge: Optional[_Oge], konum_kesin: bool, eksi_var: bool
               ) -> Tuple[str, bool, List[str]]:
    """``(yazılacak değer, kesin mi, öteki okumalar)``. Kesin: Marker ile
    ikinci okuma ya da ikinci okumanın bütün kesimleri aynı değeri gördü."""
    if oge is not None and oge.anahtar in ln.oy:
        return oge.metin, True, []
    sirali = sorted(ln.oy.items(), key=lambda kv: -kv[1])
    if not sirali:
        if oge is None:
            return "", False, []
        # İki yanındaki değerler yerinde ve arada tek boş hücre var.
        return (oge.metin, True, []) if konum_kesin else ("", False, [oge.metin])
    k, n = sirali[0]
    ikinci = sirali[1][1] if len(sirali) > 1 else 0
    okunan = [ln.yazim[a] for a, _ in sirali]
    if re.match(r"-\d", k) and not eksi_var:
        # Tabloda başka eksi değer yok: rakamın önündeki iz lekedir.
        return okunan[0].lstrip("-–—− "), False, okunan[:1] + (
            [oge.metin] if oge is not None and oge.anahtar != k[1:] else [])
    if oge is None:
        return okunan[0], n >= KESIN_OY and not ikinci, okunan[1:]
    if n >= KESIN_OY and n > ikinci or max(_benzerlik(oge.anahtar, a) for a in ln.oy) < BENZER:
        return okunan[0], False, [oge.metin] + okunan[1:]
    return oge.metin, False, okunan


def _konum_kesin(ogeler: Sequence[_Oge], i: int, satirlar: Sequence[_YaziSatiri]) -> bool:
    """Öğenin iki yanındaki aynen eşleşen değerler arasında öğe sayısı ile
    yazı satırı sayısı aynı mı?"""
    def cipa(yon: int) -> Tuple[int, int]:
        k = i + yon
        while 0 <= k < len(ogeler):
            o = ogeler[k]
            if o.hedef >= 0 and o.anahtar and o.anahtar in satirlar[o.hedef].oy:
                return k, o.hedef
            k += yon
        return (-1, -1) if yon < 0 else (len(ogeler), len(satirlar))

    (a, x), (b, y) = cipa(-1), cipa(1)
    return b - a == y - x and ogeler[i].hedef - x == i - a


# ---------------------------------------------------------------------------
# Metin sütunu: yazı satırı -> tablo satırı
# ---------------------------------------------------------------------------

def _metin_satirlari(satirlar: List[_YaziSatiri], ogeler: Sequence[_Oge], aralik: float
                     ) -> None:
    """Hücrenin alt alta yazı satırlarını tablo satırına bağla.

    Hücre satırları tireden ve küçük harfle başlamadan anlaşılır; öbeğin
    tablo satırı hizasındaki tek yazı satırı bütün öbeğin yerini belirler
    (sayı hücrenin ilk satırında da son satırında da durabilir). Hizasız ve
    bağsız satır, sütundaki öbekler hep aynı biçimdeyse o yana bağlanır."""
    def metin(j: int) -> str:
        w = [o.metin for o in ogeler if o.hedef == j]
        return " ".join(w) or (satirlar[j].yazim[satirlar[j].anahtar] if satirlar[j].oy else "")

    metinler = [re.sub(r"<[^>]+>|[$*]", "", metin(j)).strip() for j in range(len(satirlar))]
    obek: List[List[int]] = []
    for j, ln in enumerate(satirlar):
        bagli = False
        if obek and ln.y - satirlar[j - 1].y <= BITISIK * aralik:
            bagli = bool(re.search(r"[^\W\d_]-$", metinler[j - 1])
                         or re.match(r"[^\W\d_]", metinler[j]) and metinler[j][0].islower())
        if bagli:
            obek[-1].append(j)
        else:
            obek.append([j])
    yerler = [sorted({satirlar[j].sira for j in o if satirlar[j].sira >= 0}) for o in obek]
    bicim = {"ust" if satirlar[o[0]].sira >= 0 else "alt" if satirlar[o[-1]].sira >= 0 else "orta"
             for o, y in zip(obek, yerler) if len(o) > 1 and len(y) == 1}
    for i, (o, y) in enumerate(zip(obek, yerler)):
        if len(y) == 1:
            hedef = y[0]
        elif y:
            raise _Kurulamadi("bir hücre birden çok tablo satırına uzanıyor")
        elif bicim == {"ust"} and i and yerler[i - 1] and \
                satirlar[o[0]].y - satirlar[obek[i - 1][-1]].y <= BITISIK * aralik:
            hedef = yerler[i] = yerler[i - 1][-1:]
            hedef = hedef[0]
        elif bicim == {"alt"} and i + 1 < len(obek) and yerler[i + 1] and \
                satirlar[obek[i + 1][0]].y - satirlar[o[-1]].y <= BITISIK * aralik:
            hedef = yerler[i + 1][0]
        else:
            continue
        for j in o:
            satirlar[j].sira = hedef


# ---------------------------------------------------------------------------
# Tabloyu yeniden yazma
# ---------------------------------------------------------------------------

def _hucre_yaz(ogeler: Sequence[_Oge], ozgun: Sequence[Sequence[str]], sutun: int) -> str:
    """Satıra düşen öğelerden hücre metni: aynı özgün hücreden art arda gelen
    öğeler özgün aralarıyla, başka hücreden gelen parça <br> ile eklenir."""
    out = ""
    onceki: Optional[_Oge] = None
    for o in ogeler:
        metin = "—" if o.anahtar == "—" else o.metin
        if onceki is None:
            out = metin
        elif onceki.satir == o.satir and 0 <= onceki.son <= o.bas:
            out += ozgun[o.satir][sutun][onceki.son:o.bas] + metin
        else:
            out += "<br>" + metin
        onceki = o
    return _tire_birlestir(out)


def _tire_birlestir(hucre: str) -> str:
    """Hücre içinde satır sonunda bölünmüş sözcüğü birleştir ("Очень
    ток-<br>сичен"); tire ancak küçük harfle süren sözcükte kalkar."""
    return re.sub(r"(?<=[^\W\d_])-\s*<br\s*/?>\s*(?=([^\W\d_]))",
                  lambda m: "" if m.group(1).islower() else m.group(0), hucre)


def _yinelemeyi_at(ogeler: List[_Oge], okunan: str) -> Tuple[List[_Oge], List[_Oge]]:
    """Marker'ın iki kez yazdığı hücre parçasını ayır: ``(kalan, atılan)``.
    ``okunan``: hücrenin sayfada okunan metni (karşılaştırma biçimi)."""
    parcalar = {(o.satir, o.parca) for o in ogeler if o.satir >= 0}
    if len(parcalar) < 2 or not okunan:
        return ogeler, []

    def uyum(liste: Sequence[_Oge]) -> float:
        return _benzerlik("".join(o.anahtar for o in liste), okunan)

    tam = uyum(ogeler)
    for p in sorted(parcalar, reverse=True):
        kalan = [o for o in ogeler if (o.satir, o.parca) != p]
        if uyum(kalan) >= max(YINELEME_UYUMU, tam + YINELEME_FARKI):
            return kalan, [o for o in ogeler if (o.satir, o.parca) == p]
    return ogeler, []


def _baslik_adi(tablo: Sequence[Sequence[str]], ilk: int, sutun: int) -> str:
    """Sütunun rapordaki adı: başlık satırlarındaki son iki dolu hücre."""
    adlar = []
    for h in tablo[:ilk]:
        c = sutun
        # Birkaç sütunu kaplayan başlık yalnız ilk sütuna yazılır.
        while c > 0 and (c >= len(h) or not h[c]) and h is not tablo[ilk - 1]:
            c -= 1
        ad = re.sub(r"<[^>]+>", " ", _tire_birlestir(h[c] if c < len(h) else ""))
        ad = " ".join(ad.split())
        if ad and len(ad) <= BASLIK_ADI and (c == sutun or c > 0):
            adlar.append(ad)
    return " / ".join(adlar[-2:]) or "%d. sütun" % (sutun + 1)


class _Kurucu:
    """Bir Marker tablosunu sayfadaki çizgili tabloyla açar."""

    def __init__(self, tablo: List[List[str]], sikisik: Sequence[int],
                 goz: Dict[str, object], sayfa: int, sayfa_metni: Sequence[str] = ()):
        self.tablo, self.sikisik = tablo, sikisik
        self.sozcukler = sorted(set(_sozcukler(list(sayfa_metni) + [
            m for s in goz["satir"] for ln in s for m in ln[4]])))
        tum = [_yazi_satirlari(s) for s in goz["satir"]]
        self.es = _sutunlari_esle(tablo, tum)
        ust, alt = self._bolge(tum, goz)
        self.sutunlar = [[ln for ln in s if ust < ln.y < alt] for s in tum]
        self.sayi = [_sayi_sutunu_mu(s) for s in self.sutunlar]
        if sum(self.sayi) < 2:
            raise _Kurulamadi("sayı sütunu yok")
        for g, s in enumerate(self.sutunlar):
            if self.sayi[g]:
                _aykiri_okumalari_at(s)
        self.ilk, self.son = self._veri_satirlari(
            [[ln for ln in s if ln.y <= ust] for s in tum])
        self.aralik = _satir_araligi(self.sutunlar)
        self.orta = _satirlari_kur(self.sutunlar, self.sayi, self.aralik)
        self.yeni = [[""] * max(map(len, tablo)) for _ in self.orta]
        self.rapor = KurulanTablo(sayfa + 1, len(self.orta), len(self.es))
        self.artik = 0
        self.saglam = 0                      # iki okumanın aynı değeri gördüğü hücre
        self.ayirici, self.aralik_tiresi = _yazim_bicimi(tablo)

    def _bolge(self, tum: Sequence[List[_YaziSatiri]], goz: Dict[str, object]
               ) -> Tuple[float, float]:
        """Sıkışmış satırların sayfada durduğu yer: üstlerindeki yatay çizgi
        başlığın altıdır, altlarındaki tablonun sonu. Sütununda birden çok yerde
        okunan değer ("0" başlıkta da vardır) ancak başkası yoksa kullanılır."""
        tek: List[float] = []
        hepsi: List[float] = []
        for g, c in self.es.items():
            for o in _ogeler(self.tablo, c, self.sikisik, True):
                y = [ln.y for ln in tum[g] if o.anahtar in ln.oy] if _sayi_bicimi(o.metin) else []
                hepsi += y
                tek += y if len(y) == 1 else []
        yerler = tek or hepsi
        if not yerler:
            raise _Kurulamadi("sıkışmış satırların değerleri sayfada bulunamadı")
        cizgi = [float(c) for c in goz["cizgi"]]
        return (max([c for c in cizgi if c < min(yerler)], default=float(goz["ust"])),
                min([c for c in cizgi if c > max(yerler)], default=float(goz["alt"])))

    def _veri_satirlari(self, basliklar: Sequence[Sequence[_YaziSatiri]]) -> Tuple[int, int]:
        """Marker tablosunun bu bölgeye düşen satırları: ``(ilk, son + 1)``.

        Sayılarının çoğu bölgede aynen okunan satır veridir. Onlara bitişik
        satır, sayıları başlık bölgesinde okunmuyor ama buradakilere benziyorsa
        yanlış okunmuş veri satırıdır; dışarıda bırakılsa ızgaradaki satırının
        yanında ikinci kez kalırdı."""
        def say(r: int) -> Tuple[int, int, int, int]:
            n = ayni = benzer = baslik = 0
            for g, c in self.es.items():
                for o in _ogeler(self.tablo, c, [r], True) if self.sayi[g] else ():
                    if not _sayi_bicimi(o.metin):
                        continue
                    n += 1
                    ayni += any(o.anahtar in ln.oy for ln in self.sutunlar[g])
                    baslik += any(o.anahtar in ln.oy for ln in basliklar[g])
                    benzer += any(_benzerlik(o.anahtar, k) >= BENZER_SAYI
                                  for ln in self.sutunlar[g] for k in ln.oy)
            return n, ayni, benzer, baslik

        sayim = [say(r) for r in range(len(self.tablo))]
        veri = [r for r, (n, ayni, _b, _u) in enumerate(sayim)
                if r in self.sikisik or (ayni >= 2 and 2 * ayni >= n)]

        def yanlis_okunmus(r: int) -> bool:
            n, _ayni, benzer, baslik = sayim[r]
            return n > 0 and 2 * baslik < n and 2 * benzer >= n

        ilk, son = veri[0], veri[-1] + 1
        while ilk > 0 and yanlis_okunmus(ilk - 1):
            ilk -= 1
        while son < len(self.tablo) and yanlis_okunmus(son):
            son += 1
        # Yalnız metin taşıyan satır ara başlık olabilir; satırı sayılardan
        # bulunamaz. Üstteki hücrenin devamı olan metin ("телен") taşınır.
        for r in range(ilk, son):
            if sayim[r][0] or r in self.sikisik:
                continue
            for c, h in enumerate(self.tablo[r]):
                ust = self.tablo[r - 1][c] if r > ilk and c < len(self.tablo[r - 1]) else ""
                if _sozcuk_bicimi(h) and not re.match(r"[^\W\d_]", h) or (
                        re.match(r"[^\W\d_]", h) and not h[0].islower()
                        and not ust.endswith("-")):
                    raise _Kurulamadi("%d. satırda sayı yok" % (r + 1))
        return ilk, son

    def cevre(self) -> Tuple[List[List[str]], List[List[str]]]:
        """Açılan satırların üstündeki ve altındaki Marker satırları; sayfada
        hiç bulunmayan uydurma metin çıkar ve raporlanır."""
        def ayikla(satir: Sequence[str], en_az: int) -> List[str]:
            out = [_tire_birlestir(h) for h in satir]
            # Sayı taşıyan satır veri olabilir (tablonun öteki sayfadaki yarısı).
            uydurma = [] if any(map(_sayi_bicimi, out)) else [
                c for c, h in enumerate(out) if _uydurma_mi(h, self.sozcukler, en_az)]
            for c in uydurma:
                self.rapor.silinen.append({
                    "yer": "%s, %d. sütun" % ("tablo başlığı" if en_az > 1 else "tablonun altı",
                                               c + 1),
                    "metin": out[c][:BASLIK_ADI]})
            if uydurma:
                out = [h if c not in uydurma and re.search(r"\w", h) else ""
                       for c, h in enumerate(out)]
            return out

        ust = [ayikla(h, UYDURMA_SOZCUK) for h in self.tablo[:self.ilk]]
        alt = [ayikla(h, 1) for h in self.tablo[self.son:]]
        # Uydurması çıkınca boş kalan satır yazılmaz (Markdown tablosunun ilk
        # satırı gereklidir: tek başlık satırı boş da olsa kalır).
        def bosaldi(yeni: Sequence[str], eski: Sequence[str]) -> bool:
            return not any(yeni) and any(eski)

        ust_ = [h for h, e in zip(ust, self.tablo) if not bosaldi(h, e)]
        return ust_ or ust[:1], [h for h, e in zip(alt, self.tablo[self.son:])
                                 if not bosaldi(h, e)]

    def kur(self) -> Tuple[int, int, List[List[str]], KurulanTablo]:
        """``(ilk satır, son satır + 1, yeni satırlar, rapor)``."""
        ogeler = {g: _ogeler(self.tablo, c, range(self.ilk, self.son), self.sayi[g])
                  for g, c in self.es.items()}
        for g, c in self.es.items():
            if sum(bool(o.anahtar) for o in ogeler[g]) > 2 and \
                    _uyum(ogeler[g], self.sutunlar[g]) < SUTUN_UYUMU:
                raise _Kurulamadi("%d. sütunun değerleri sayfadakilerle tutmuyor" % (c + 1))
        sayili = [g for g in self.es if self.sayi[g]]
        for g in sayili:
            _ortali_etiketler(self.sutunlar[g], self.orta, self.aralik)
            _sayilari_hizala(ogeler[g], self.sutunlar[g], {})
        yer = _marker_yerleri([(ogeler[g], self.sutunlar[g]) for g in sayili])
        for g in sorted(self.es):
            if self.sayi[g]:
                _sayilari_hizala(ogeler[g], self.sutunlar[g], yer)
                self._sayi_sutunu(self.es[g], ogeler[g], self.sutunlar[g], yer)
            else:
                _sozcukleri_hizala(ogeler[g], self.sutunlar[g], yer)
                self._metin_sutunu(self.es[g], ogeler[g], self.sutunlar[g])
        # Değerlerinin çoğu yerleşmeyen Marker satırı bu bölgenin değildir
        # (tablonun başka sayfadaki satırı); açılırsa satır kaybolurdu.
        for r in range(self.ilk, self.son):
            degerler = {(g, o.anahtar): False for g in sayili for o in ogeler[g]
                        if o.satir == r and _sayi_bicimi(o.metin)}
            degerler.update({(g, o.anahtar): True for g in sayili for o in ogeler[g]
                             if o.satir == r and o.hedef >= 0 and (g, o.anahtar) in degerler})
            if 2 * sum(degerler.values()) < len(degerler):
                raise _Kurulamadi("%d. satırın değerleri sayfada yerleşmedi" % (r + 1))
        r = self.rapor
        if self.saglam < KESIN_ORANI * r.sayi_hucresi:
            raise _Kurulamadi("kesin hücre oranı düşük (%d/%d)" % (self.saglam, r.sayi_hucresi))
        if self.artik > ARTIK_ORANI * r.sayi_hucresi + 1:
            raise _Kurulamadi("çıkarımın %d değeri sayfada bulunamadı" % self.artik)
        return self.ilk, self.son, self.yeni, r

    def _yaz(self, deger: str) -> str:
        """Değerin tablodaki yazımı: ondalık ayırıcı ve aralık tiresi tablonun
        öteki değerlerininkiyle birdir ("12;4811" -> "12,4811")."""
        if _isaret_bicimi(deger) == "—":
            return "—"
        if self.ayirici:
            deger = re.sub(r"(?<=\d)[.,;:](?=\d)", self.ayirici, deger)
        deger = re.sub(r"^\s*[.,;:](?=\d+[.,]\d)", "", deger)      # rakamın önündeki leke
        return re.sub(r"(?<=\d)-+(?=\d)", self.aralik_tiresi, deger)

    def _listele(self, sira: int, c: int, yazilan: str, oteki: Sequence[str]) -> None:
        self.rapor.supheli.append({
            "satir": sira + 1, "etiket": self.yeni[sira][0] if sira >= 0 else "",
            "sutun": _baslik_adi(self.tablo, self.ilk, c),
            "yazilan": yazilan, "oteki": list(oteki)})

    def _sayi_sutunu(self, c: int, ogeler: List[_Oge], satirlar: List[_YaziSatiri],
                     yer: Dict[int, Tuple[int, int]]) -> None:
        eksi_var = sum(1 for g, s in enumerate(self.sutunlar) if self.sayi[g] for ln in s
                       if ln.anahtar.startswith("-")) > 1
        hedefli = {o.hedef: i for i, o in enumerate(ogeler) if o.hedef >= 0}
        sira = -1
        for j, ln in enumerate(satirlar):
            i = hedefli.get(j)
            if ln.sira < 0 and not ln.devam:
                if i is None and ln.anahtar in ("", "—", "»"):
                    continue                # satır aralarına düşmüş leke
                raise _Kurulamadi("%d. sütunda satırı belirsiz değer var" % (c + 1))
            sira = ln.sira if not ln.devam else sira
            if sira < 0:
                raise _Kurulamadi("%d. sütunda satırı belirsiz değer var" % (c + 1))
            oge = ogeler[i] if i is not None else None
            # Marker'da tek tablo satırı olan satırın hücresi zaten yerindedir.
            # Okunamayan hücreye komşusunun değeri düşüyorsa yineleme olabilir.
            konum = oge is not None and (yer.get(oge.satir) == (sira, sira) or (
                _konum_kesin(ogeler, i, satirlar) and not any(
                    oge.anahtar in satirlar[k].oy for k in (j - 1, j + 1)
                    if 0 <= k < len(satirlar))))
            deger, kesin, oteki = _deger_sec(ln, oge, konum, eksi_var)
            deger = self._yaz(deger)
            self.saglam += kesin or max(ln.oy.values(), default=0) >= KESIN_OY
            self.yeni[sira][c] += ("<br>" if self.yeni[sira][c] else "") + deger
            self.rapor.sayi_hucresi += 1
            self.rapor.kesin += kesin
            self.rapor.eklenen += oge is None and bool(deger)
            if not kesin:
                self._listele(sira, c, deger, oteki)
        gorulen = {k for ln in satirlar for k in ln.oy} | {"", "—"} | {
            o.anahtar for o in ogeler if o.hedef >= 0}
        for o in ogeler:
            if o.anahtar not in gorulen:
                gorulen.add(o.anahtar)
                self.artik += 1
                self._listele(-1, c, "", [o.metin])

    def _metin_sutunu(self, c: int, ogeler: List[_Oge], satirlar: List[_YaziSatiri]) -> None:
        # Marker'da hiç karşılığı olmayan, iki kesimde aynı okunmuş yazı satırı
        # düşmüş metindir; hücresine eklenir.
        def fazlasi(j: int) -> str:
            """Marker'ın ``j`` satırına düşen metni o satırdan uzunsa metin
            (içinde komşu satırın yazısı da vardır), değilse boş."""
            metin = "".join(o.anahtar for o in ogeler if o.hedef == j)
            uzun = 0 <= j < len(satirlar) and len(metin) > len(satirlar[j].anahtar) + KISA_SOZCUK
            return metin if uzun else ""

        dolu = {o.hedef for o in ogeler if o.anahtar}
        eklenen = []
        for j, ln in enumerate(satirlar):
            if j in dolu or not ln.oy:
                continue
            oylar = sorted(ln.oy.values(), reverse=True) + [0]
            if oylar[0] >= KESIN_OY and oylar[0] > oylar[1] and (
                    ln.anahtar in ("—", "»") or _duz_metin_mi(ln.yazim[ln.anahtar])
                    and ln.anahtar not in fazlasi(j - 1) + fazlasi(j + 1)):
                eklenen.append(_Oge(-1, -1, -1, ln.yazim[ln.anahtar], ln.anahtar, 0, j))
        # Satırın Marker'daki izi yalnız noktalamaysa (", ,") yerini metin alır.
        yeri = {o.hedef for o in eklenen}
        ogeler[:] = [o for o in ogeler if o.anahtar or o.hedef not in yeri] + eklenen
        _metin_satirlari(satirlar, ogeler, self.aralik)
        for o in ogeler:
            if o.hedef < 0 and o.anahtar:
                raise _Kurulamadi("%d. sütunda yeri bulunamayan metin: %s" % (c + 1, o.metin))
            if o.hedef >= 0 and satirlar[o.hedef].sira < 0:
                raise _Kurulamadi("%d. sütunda satırı belirsiz metin: %s" % (c + 1, o.metin))
        ogeler.sort(key=lambda o: o.hedef)
        for k in range(len(self.orta)):
            hucre = [o for o in ogeler if o.hedef >= 0 and satirlar[o.hedef].sira == k]
            hucre, atilan = _yinelemeyi_at(hucre, "".join(
                ln.anahtar for ln in satirlar if ln.sira == k and ln.oy))
            self.yeni[k][c] = _hucre_yaz(hucre, self.tablo, c)
            self.rapor.eklenen += any(o.satir < 0 for o in hucre)
            if atilan:
                self.rapor.silinen.append({
                    "yer": "%d. satır, %d. sütun" % (k + 1, c + 1),
                    "metin": " ".join(o.metin for o in atilan)[:BASLIK_ADI]})
        for ln in satirlar:
            if not ln.oy and ln.sira >= 0 and not self.yeni[ln.sira][c]:
                self._listele(ln.sira, c, "", [])


def _sozcukler(metinler: Sequence[str]) -> List[str]:
    """Metinlerdeki en az üç harfli sözcükler (karşılaştırma biçiminde)."""
    from latex_pipeline.kayip_kurtarma import _sade
    duz = " ".join(re.sub(r"\$[^$]*\$|<[^>]+>|\\[A-Za-z]+", " ", m) for m in metinler)
    return [_sade(w) for w in re.findall(r"[^\W\d_]{3,}", duz)]


def _uydurma_mi(hucre: str, sayfa: Sequence[str], en_az: int) -> bool:
    sozcukler = _sozcukler([hucre])
    return len(sozcukler) >= en_az and len(sayfa) >= UYDURMA_SOZCUK and not any(
        get_close_matches(w, sayfa, 1, SOZCUK_BENZERI) for w in set(sozcukler))


def _yazim_bicimi(tablo: Sequence[Sequence[str]]) -> Tuple[str, str]:
    """Tablonun ondalık ayırıcısı ("," ya da "."; belirgin değilse ``""``) ve
    sayı aralığı tiresi."""
    metin = "\n".join(h for s in tablo for h in s)
    say = Counter(re.findall(r"(?<=\d)[.,](?=\d)", metin)).most_common(2)
    tire = Counter(re.findall(r"(?<=\d)[-–—](?=\d)", metin)).most_common(1)
    belirgin = say and (len(say) == 1 or say[0][1] >= AYIRICI_FARKI * say[1][1])
    return say[0][0] if belirgin else "", tire[0][0] if tire else "-"


def _duz_metin_mi(metin: str) -> bool:
    """Yalnız sözcük ve noktalama: formül ve sayı karışık okunmuş olabilir."""
    return bool(re.fullmatch(r"[^\W\d_]+(?:[-\s.,;:()«»]+[^\W\d_]+)*[-.,;:)]?", metin)) \
        and len(metin) >= 2


# ---------------------------------------------------------------------------
# Genel arayüz
# ---------------------------------------------------------------------------

def _sayilar(metinler: Sequence[str]) -> Counter:
    out: Counter = Counter()
    for m in metinler:
        for p in re.split(r"<br\s*/?>|\s+|\|", m):
            k = _sayi_bicimi(p)
            if sum(ch.isdigit() for ch in k) >= SAYFA_RAKAM:
                out[k] += 1
    return out


def _sayfa_adaylari(aranan: Counter, sayfa_sayilari: Dict[int, Counter]) -> List[int]:
    """Tablonun bulunabileceği sayfalar, sayıları en çok tutandan başlayarak."""
    puan = sorted(((sum((aranan & v).values()), -s) for s, v in sayfa_sayilari.items()),
                  reverse=True)[:SAYFA_ADAYI]
    if not puan or puan[0][0] < SAYFA_EN_AZ:
        return []
    out = [-s for n, s in puan if n >= max(SAYFA_EN_AZ, SAYFA_YAKIN * puan[0][0])]
    if puan[0][0] < SAYFA_ZAYIF * sum(aranan.values()):
        out += [s for s in (out[0] - 1, out[0] + 1) if s in sayfa_sayilari and s not in out]
    return out


def kur(markdown: str, okuma, tablo_oku: Callable[[Sequence[int]], Dict[int, List[dict]]]
        ) -> Tuple[str, List[KurulanTablo]]:
    """Sıkışmış satırı olan tabloları aç: ``(yeni Markdown, açılanlar)``.

    ``okuma``: sayfaların ikinci okuması (``sayfa_gozu.Okuma``); ``tablo_oku``:
    sayfa numaralarından o sayfalardaki çizgili tabloları veren işlev
    (``sayfa_gozu.tablo_oku``). Açılamayan tablonun metni değişmez."""
    satirlar = markdown.split("\n")
    adaylar = []
    for bas, son in _tablo_bloklari(satirlar):
        govde = [i for i in range(bas, son) if not _ayrac_mi(satirlar[i])]
        if len(govde) == son - bas or len(govde) < 2:
            continue                        # ayracı olmayan satırlar tablo değildir
        tablo = [_bol(satirlar[i]) for i in govde]
        sikisik = [r for r in _sikisik_mi(tablo) if govde[r] > bas]
        if sikisik:
            adaylar.append((govde, tablo, sikisik))
    if not adaylar:
        return markdown, []
    sayfa_sayilari = {s: _sayilar([ln[0] for ln in k["satir"]])
                      for s, k in okuma.sayfalar.items()}
    yerli = []
    for aday in adaylar:
        aranan = _sayilar([h for r in aday[1] for h in r])
        yerli.append((aday, aranan, _sayfa_adaylari(aranan, sayfa_sayilari)))
    okunan = tablo_oku(sorted({s for _a, _n, sayfalar in yerli for s in sayfalar}))
    sonuc: List[KurulanTablo] = []
    degisen: Dict[int, List[str]] = {}
    for (govde, tablo, sikisik), aranan, sayfalar in yerli:
        gozler = [(-sum((aranan & _sayilar([m for su in t["satir"] for ln in su for m in ln[4]])
                         ).values()), s, k) for s in sayfalar
                  for k, t in enumerate(okunan.get(s, []))]
        en_iyi = None
        neden = "sayfada çizgili tablo yok" if sayfalar else "sayfası bulunamadı"
        for _puan, s, k in sorted(gozler)[:1]:
            try:
                # Komşu sayfalar da: tablonun kalan yarısı orada olabilir.
                kurucu = _Kurucu(tablo, sikisik, okunan[s][k], s, [
                    ln[0] for t in (s - 1, s, s + 1) if t in okuma.sayfalar
                    for ln in okuma.sayfalar[t]["satir"]])
                en_iyi = kurucu.kur()
            except _Kurulamadi as exc:
                neden = "s. %d: %s" % (s + 1, exc)
        if en_iyi is None:
            logger.info("Tablo açılamadı (Markdown satırı %d): %s", govde[0] + 1, neden)
            continue
        ilk, son, yeni, rapor = en_iyi
        eski = [tablo[r] for r in range(ilk, son)]
        if [[_anahtar(h) for h in r] for r in eski] == [[_anahtar(h) for h in r] for r in yeni]:
            continue                        # tablo zaten doğru
        ust, alt = kurucu.cevre()
        metin = [_satir_yaz(h) for h in ust + yeni + alt]
        # Marker verinin ilk satırını tablo başlığı yapmış olabilir: ayraç her
        # durumda ilk satırın altındadır.
        ayrac = next(i for i in range(govde[0], govde[-1] + 1) if _ayrac_mi(satirlar[i]))
        for i in range(govde[0], govde[-1] + 1):
            degisen[i] = []
        degisen[govde[0]] = metin[:1] + [satirlar[ayrac]] + metin[1:]
        sonuc.append(rapor)
    if not sonuc:
        return markdown, []
    out: List[str] = []
    for i, s in enumerate(satirlar):
        out.extend(degisen.get(i, [s]))
    return "\n".join(out), sonuc
