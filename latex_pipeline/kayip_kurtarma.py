# -*- coding: utf-8 -*-
"""Marker'ın düşürdüğü metni kaynak PDF'in metin katmanından kurtarma.

Kulvar FX2 (2026-10-05; okuma bulgusu, 2026-09-30): bir ara başlık ne Marker
Markdown'ında ne yer iminde vardı, PDF'in metin katmanında ise sayfanın son
gövde satırıydı. Kayıpsızlık kuralı gereği PDF'te olup Markdown'da HİÇ
bulunmayan satırlar doğru yere geri konur.

Yöntem:

1. PDF satırları (PyMuPDF "dict", görünmez metin hariç) okunur, her satır
   G1c'nin karşılaştırma biçimine (``pdf_metin_onarim._norm_karakter``)
   çevrilir. Markdown da aynı biçime çevrilir; burada kod blokları ve HTML
   etiketine benzeyen düz metin ("<bir not>") METİN sayılır (G1c onları
   yok sayar), gerçek etiketler (``<sup>``, ``<span id=…>``) atlanır,
   matematik, görsel ve bağlantı adresi engel olur.
2. PDF satırları sırayla Markdown'da aranır (kayan pencere; bulunamayan uzun
   satır için bütün belge). Satır Markdown'da hiç yoksa ve 16 karakterlik
   hiçbir parçası da yoksa "kayıp aday"dır.
3. Aday ancak şu koşullarla eklenir (muhafazakâr; emin olunmayan dokunulmaz):
   - sayfa üst/alt bilgisi, sayfa numarası (KARAR 32), sayfa kenarındaki
     satır, dikey yazı ve şekil içi yazı (görsel ya da Marker şekil kırpımı
     içinde) DEĞİL;
   - PDF'te adaydan önceki ve sonraki güvenilir satırlar (uzun, Markdown'da
     tek kez geçen) Markdown'da arada BAŞKA HİÇBİR ŞEY olmadan bitişik:
     aday tam olarak o boşluktan düşmüştür;
   - boşluk paragraf sınırıysa aday ayrı paragraf (stili Markdown'daki aynı
     yazı tipli bir başlıkla eşleşirse o düzeyde başlık) olur; paragraf
     içiyse satır içine sözcük boşluğuyla girer; ikisi de değilse dokunulmaz.
4. Güvenlik ağı: çıktının karşılaştırma dizgisi, girdininkine yalnız eklenen
   satırların PDF'teki metni eklenmiş hâli olmalıdır; değilse hiçbir ekleme
   yapılmaz.

Sözleşme: ``onar(markdown, pdf_path, sekil_bolgeleri=None) -> str``. PDF
yoksa, açılamazsa, metin katmanı yoksa ya da beklenmeyen bir hata olursa
Markdown aynen döner. ``sekil_bolgeleri`` (sayfa -> PDF pt kutuları) Marker'ın
şekil görsellerinin sayfadaki yerleridir (``sekil_kirpma`` raporu); bu
alanlardaki yazı görselin içindedir, metin olarak eklenmez.

Taranmış (metin katmansız) PDF'te aynı işi ``taranmis_denetle`` yapar: kaynak,
sayfaların ikinci okumasıdır (``sayfa_gozu``); bkz. dosyanın son bölümü.
"""
from __future__ import annotations

import html
import logging
import re
import unicodedata as _ud
from collections import Counter, defaultdict
from dataclasses import dataclass, field
from pathlib import Path
from typing import Dict, List, Optional, Sequence, Tuple

import numpy as np

from latex_pipeline import pdf_metin_onarim as _pmo

logger = logging.getLogger(__name__)

# ---------------------------------------------------------------------------
# Sabitler (ölçüm: 5 Eki 2026, korpustaki 18 kitap; gerekçeler FX2/RAPOR.md)
# ---------------------------------------------------------------------------

# Arama penceresi (karşılaştırma karakteri): Marker sırası PDF'e yakındır;
# dipnot/altyazı gibi yer değiştiren parçalar pencere dışında bütün belgede
# aranır.
PENCERE_GERI = 2000
PENCERE_ILERI = 8000
# İmleci ilerletecek ve çapa olabilecek en kısa satır (karakter).
CAPA_EN_KISA = 12
# Bundan kısa satır aday olmaz ve yer belirlemede kullanılmaz ("1", "a)").
ADAY_EN_KISA = 4
# Kısmi varlık: satırın bu uzunluktaki bir parçası imlecin hemen yakınında
# (önceki satırın bittiği yer) bulunursa satır yerindedir, kayıp değildir
# (içinde matematik, farklı bölünme vb. var). Yakınlık dar ve İLERİ yönlü
# tutulur: başlık, hemen önceki paragrafın bir ifadesini yineleyebilir.
PARCA_PENCERE = 12
PARCA_ADIM_PENCERE = 6
PARCA_YAKIN_GERI = 20
PARCA_YAKIN_ILERI = 1500
# Uzun satırın 16 karakterlik parçalarının en az yarısı belgenin başka bir
# yerinde varsa satır kayıp sayılmaz (Marker taşıyıp değiştirmiş olabilir;
# yinelenme tehlikesi). Kısa satır için tam eşleşme denetimi yeter: taşınmış
# ya da paragrafa yapışmış kısa satır zaten aynen bulunur.
PARCA_BELGE = 16
PARCA_ADIM_BELGE = 8
PARCA_BELGE_EN_KISA_SATIR = 40
PARCA_BELGE_ORANI = 0.5
# Ekleme yerinin bu kadar (karşılaştırma karakteri) yakınında adayın en az
# bu oranı (12 karakterlik pencerelerle örtülen) varsa eklenmez: yer
# değiştirmiş biçimde duruyor. Ölçülen: bir test kitabında tablo hücresi (dipnot
# işareti hücre başına taşınmış) %92; önceki cümleyle ifade paylaşan başlık
# %71.
YAKIN_PARCA_PAYI = 400
YAKIN_PARCA_ORTUSU = 0.8
# Kayıp öbeği ile çapalar arasında en çok bu kadar PDF satırı olabilir.
OBEK_EN_UZUN = 12
# Üst/alt bilgi: rakamları maskelenmiş aynı satır en az bu kadar sayfanın ilk
# ya da son SAYFA_UC_SATIR satırında geçiyorsa sayfalama artığıdır.
UST_ALT_EN_AZ_SAYFA = 3
SAYFA_UC_SATIR = 2
# Sayfa numarası bandı: sayfanın en üst/en alt satırı olan sayfa numaraları
# (en az KENAR_BANDI_EN_AZ tane) üst ve alt bilgi bandını belirler; bandın
# içindeki satır sayfalama artığıdır. Band sınırı, numaraların dikey
# konumlarının uç yüzdeliğinden (KENAR_BANDI_YUZDELIK) KENAR_BANDI_PAYI
# (sayfa yüksekliği oranı) kadar içeridedir. Ölçülen: bir test kitabında numaralar 742 pt
# (0,937), sayfa sonundaki kayıp başlık 707 pt (0,893).
KENAR_BANDI_EN_AZ = 3
KENAR_BANDI_YUZDELIK = 0.1
KENAR_BANDI_PAYI = 0.01
# Gövde puntosu sayılan punto aralığı (en yaygın puntoya göre oran). Dar:
# 10 pt üst bilgi 11 pt gövdenin çerçevesine sayılmamalı (ölçüm: bir test
# kitabında %12'lik pay üst bilgiyi gövde çerçevesine katıyordu).
GOVDE_PUNTO_PAYI = 0.05
# Başlık adayı: tek satır, en çok bu kadar karakter. Düzeyi, aynı yazı
# tipi/punto/kalınlıktaki satırların Markdown'daki başlık düzeyinden gelir;
# eşleşme yoksa kalın satır kalın paragraf olur.
BASLIK_EN_UZUN = 150
# Başlık stili eşleştirmede punto toleransı (pt).
STIL_PUNTO_TOLERANSI = 0.25
# Satır başındaki madde imleri karşılaştırmada yok sayılır (Markdown'da liste
# imi "-" olur).
MADDE_IMLERI = frozenset("○◦●•▪■□◆◇►▸‣⁃∙·–")
# Gerçek HTML etiketi: bilinen ad + yalnız ad=değer öznitelikleri. "<a command
# that …>" ya da "<the same issue>" düz metindir.
_HTML_ADLARI = ("sup|sub|br|span|a|i|b|u|em|strong|p|div|small|s|del|ins|mark|"
                "code|pre|img|table|tr|td|th|thead|tbody|ol|ul|li|hr|math|"
                "blockquote|h[1-6]")
_GERCEK_ETIKET_RE = re.compile(
    r"</?(?:" + _HTML_ADLARI + r")(?:\s+[\w:-]+\s*=\s*(?:\"[^\"\n]*\"|'[^'\n]*'"
    r"|[^\s\"'>]+))*\s*/?>", re.IGNORECASE)
_VARLIK_RE = re.compile(r"&(?:#\d{1,6}|#x[0-9A-Fa-f]{1,5}|[A-Za-z]{2,8});")
_GORSEL_RE = re.compile(r"!\[[^\]\n]*\]\([^)\n]*\)")
_TABLO_AYRAC_RE = re.compile(r"^\s*\|?\s*:?-{3,}")
_LISTE_IMI_RE = re.compile(r"^[ \t]*(?:[-+*]|\d{1,3}[.)])(?=[ \t])")
_BASLIK_IMI_RE = re.compile(r"^[ \t]*(#{1,6})[ \t]+")
_ALINTI_IMI_RE = re.compile(r"^[ \t]*(?:>[ \t]?)+")
_SAYFA_NO_RE = re.compile(r"^[\s\divxlcdmIVXLCDM.,:;\-–—()\[\]/|]+$")
_SAYFA_NO_KESIN_RE = re.compile(r"^\s*(?:\d{1,4}|[ivxlcdm]{1,7}|[IVXLCDM]{1,7})\s*$")
_ENGEL = "\x00"
# Eklenen metinde Markdown/TeX anlamı olan işaretler Marker gibi kaçışlanır
# (dönüştürücü bunları geri alır: _MD_ESCAPED_SPECIALS, kaçışlı yıldız).
_KACISLANAN = "\\*_$#"


# ---------------------------------------------------------------------------
# Veri
# ---------------------------------------------------------------------------

@dataclass
class _Satir:
    sayfa: int
    blok: int
    metin: str
    norm: str
    kutu: Tuple[float, float, float, float]
    yatay: bool
    punto: float
    kalin: bool
    font: str
    yukseklik: float                 # sayfa yüksekliği
    durum: str = ""                  # var / kismi / yok / kisa / var_coklu
    md: Tuple[int, int] = (-1, -1)   # Markdown norm aralığı
    neden: str = ""                  # dışlanma nedeni


@dataclass
class Ekleme:
    sayfa: int                        # 0 tabanlı PDF sayfası
    satirlar: List[str]               # PDF satırları (özgün metin)
    bicim: str                        # baslik / paragraf / satir_ici
    eklenen: str                      # Markdown'a giren metin
    md_ofset: int = -1                # girdideki ekleme ofseti
    md_satir: int = 0                 # girdideki satır numarası (1 tabanlı)
    once: str = ""                    # ekleme yerinden önceki 40 karakter
    sonra: str = ""


@dataclass
class KurtarmaRaporu:
    pdf_var: bool = False
    eklemeler: List[Ekleme] = field(default_factory=list)
    atlanan: Dict[str, int] = field(default_factory=dict)
    # Eklenmeyen adaylar (sayfa, metin, neden) — doğrulama ve rapor için.
    eklenmeyen: List[Tuple[int, str, str]] = field(default_factory=list)

    def atla(self, neden: str) -> None:
        self.atlanan[neden] = self.atlanan.get(neden, 0) + 1


# ---------------------------------------------------------------------------
# Normalleştirme
# ---------------------------------------------------------------------------

def _satir_normu(metin: str) -> str:
    t = metin.lstrip(" \t​ ")
    while t and t[0] in MADDE_IMLERI:
        t = t[1:].lstrip(" \t​ ")
    return "".join(_pmo._norm_karakter(c) for c in t)


def _md_akisi(md: str) -> Tuple[str, List[int], List[int]]:
    """Markdown -> (norm, başlangıç ofsetleri, bitiş ofsetleri).

    Kod blokları ve etikete benzeyen düz metin METİNDİR; gerçek HTML
    etiketi, kod çiti, tablo ayracı, satır başı işaretleri (liste, başlık,
    alıntı), bağlantı adresi atlanır; matematik ve görsel engeldir."""
    parcalar: List[str] = []
    bas: List[int] = []
    son: List[int] = []
    n = len(md)
    i = 0
    satir_basi = True

    def ekle(ch: str, a: int, b: int) -> None:
        parcalar.append(ch)
        bas.append(a)
        son.append(b)

    while i < n:
        c = md[i]
        if c == "\n":
            satir_basi = True
            i += 1
            continue
        if satir_basi:
            satir_basi = False
            e = md.find("\n", i)
            e = n if e < 0 else e
            satir = md[i:e]
            if satir.lstrip().startswith("```") or _TABLO_AYRAC_RE.match(satir):
                i = e
                continue
            m = _ALINTI_IMI_RE.match(satir)
            if m and m.end() > 0:
                i += m.end()
                satir = md[i:e]
            m = _BASLIK_IMI_RE.match(satir) or _LISTE_IMI_RE.match(satir)
            if m:
                i += m.end()
                continue
        if c == "$" and not (i > 0 and md[i - 1] == "\\"):
            if md.startswith("$$", i):
                kap = md.find("$$", i + 2)
                j = n if kap < 0 else kap + 2
            else:
                kap = i + 1
                while True:
                    kap = md.find("$", kap)
                    if kap < 0 or md[kap - 1] != "\\":
                        break
                    kap += 1
                satir_sonu = md.find("\n", i)
                if kap < 0 or (0 <= satir_sonu < kap):
                    kap = -1
                j = i + 1 if kap < 0 else kap + 1
            if j > i + 1:
                ekle(_ENGEL, i, j)
                i = j
                continue
        if c == "!" and md.startswith("![", i):
            m = _GORSEL_RE.match(md, i)
            if m:
                ekle(_ENGEL, i, m.end())
                i = m.end()
                continue
        if c == "]" and md.startswith("](", i):
            derinlik = 0
            j = i + 1
            while j < n and md[j] != "\n":
                if md[j] == "(":
                    derinlik += 1
                elif md[j] == ")":
                    derinlik -= 1
                    if derinlik == 0:
                        break
                j += 1
            i = j + 1
            continue
        if c == "<":
            m = _GERCEK_ETIKET_RE.match(md, i)
            if m:
                i = m.end()
                continue
        if c == "&":
            m = _VARLIK_RE.match(md, i)
            if m:
                cozum = html.unescape(m.group(0))
                if cozum != m.group(0):
                    for ch in "".join(_pmo._norm_karakter(x) for x in cozum):
                        ekle(ch, i, m.end())
                    i = m.end()
                    continue
        for ch in _pmo._norm_karakter(c):
            ekle(ch, i, i + 1)
        i += 1
    return "".join(parcalar), bas, son


# ---------------------------------------------------------------------------
# PDF satırları
# ---------------------------------------------------------------------------

def _gorunmez(span: dict) -> bool:
    try:
        return int(span.get("alpha", 255)) == 0 or int(span.get("color", 0)) == 0xFFFFFF
    except (TypeError, ValueError):
        return False


def _pdf_satirlari(doc) -> List[_Satir]:
    out: List[_Satir] = []
    for pno, page in enumerate(doc):
        try:
            d = _pmo.gorselsiz_dict(page)
        except Exception:  # noqa: BLE001 - okunamayan sayfa atlanır
            continue
        yuk = float(page.rect.height) or 1.0
        for bno, blk in enumerate(d.get("blocks", [])):
            if blk.get("type") != 0:
                continue
            for ln in blk.get("lines", []):
                spans = [s for s in ln.get("spans", []) if not _gorunmez(s)]
                metin = "".join(s.get("text", "") for s in spans)
                if not metin.strip():
                    continue
                yazili = [s for s in spans if s.get("text", "").strip()]
                fontlar = Counter()
                for s in yazili:
                    fontlar[(str(s.get("font", "")), round(float(s.get("size", 0)), 1))] += \
                        len(s.get("text", "").strip())
                (font, punto), _ = fontlar.most_common(1)[0]
                kalin = all((int(s.get("flags", 0)) & 16) or "bold" in str(s.get("font", "")).lower()
                            for s in yazili)
                yon = tuple(round(v, 2) for v in ln.get("dir", (1, 0)))
                out.append(_Satir(pno, bno, metin, _satir_normu(metin),
                                  tuple(ln.get("bbox", (0, 0, 0, 0))), yon == (1.0, 0.0),
                                  punto, kalin, font, yuk))
    return out


def _kesisim_alani(a, b) -> float:
    return max(0.0, min(a[2], b[2]) - max(a[0], b[0])) * max(0.0, min(a[3], b[3]) - max(a[1], b[1]))


def _govde_puntosu(satirlar: Sequence[_Satir]) -> float:
    sayim: Counter = Counter()
    for s in satirlar:
        if s.yatay:
            sayim[s.punto] += len(s.norm)
    return sayim.most_common(1)[0][0] if sayim else 0.0


def _kenar_bantlari(satirlar: Sequence[_Satir]) -> Tuple[float, float]:
    """(üst bandın alt sınırı, alt bandın üst sınırı) — sayfa yüksekliği
    oranı. Sayfanın en üst ya da en alt satırı olan sayfa numaralarından
    (yalnız rakam/Roma rakamı) bulunur; yeterli numara yoksa band yoktur
    (0, 1)."""
    en_ust: Dict[int, _Satir] = {}
    en_alt: Dict[int, _Satir] = {}
    for s in satirlar:
        if not s.yatay:
            continue
        if s.sayfa not in en_ust or s.kutu[1] < en_ust[s.sayfa].kutu[1]:
            en_ust[s.sayfa] = s
        if s.sayfa not in en_alt or s.kutu[3] > en_alt[s.sayfa].kutu[3]:
            en_alt[s.sayfa] = s
    # Yalnız gerçek numara (rakam ya da Roma rakamı), sayfanın kendi yarısında
    # (yalnız üst bilgisi olan boş sayfada en alt satır da üsttedir).
    ustler = sorted(s.kutu[3] / s.yukseklik for s in en_ust.values()
                    if _SAYFA_NO_KESIN_RE.match(s.metin) and s.kutu[3] < 0.5 * s.yukseklik)
    altlar = sorted(s.kutu[1] / s.yukseklik for s in en_alt.values()
                    if _SAYFA_NO_KESIN_RE.match(s.metin) and s.kutu[1] > 0.5 * s.yukseklik)
    ust = alt = None
    if len(ustler) >= KENAR_BANDI_EN_AZ:
        ust = ustler[len(ustler) - 1 - int(KENAR_BANDI_YUZDELIK * len(ustler))] + KENAR_BANDI_PAYI
    if len(altlar) >= KENAR_BANDI_EN_AZ:
        alt = altlar[int(KENAR_BANDI_YUZDELIK * len(altlar))] - KENAR_BANDI_PAYI
    return (ust if ust is not None else 0.0), (alt if alt is not None else 1.0)


def _sayfa_govde_araliklari(satirlar: Sequence[_Satir], govde: float
                            ) -> Dict[int, Tuple[float, float]]:
    """Sayfa -> gövde satırlarının (gövde puntolu, uzun) dikey aralığı."""
    out: Dict[int, Tuple[float, float]] = {}
    for s in satirlar:
        if s.yatay and govde and abs(s.punto - govde) <= GOVDE_PUNTO_PAYI * govde \
                and len(s.norm) >= CAPA_EN_KISA:
            a, b = out.get(s.sayfa, (s.kutu[1], s.kutu[3]))
            out[s.sayfa] = (min(a, s.kutu[1]), max(b, s.kutu[3]))
    return out


def _govde_disinda_kucuk(s: _Satir, aralik: Optional[Tuple[float, float]],
                         govde: float) -> bool:
    """Satır, sayfasındaki bütün gövde satırlarının üstünde ya da altında ve
    gövdeden küçük puntolu mu? (Üst/alt bilgi; aynı ya da büyük puntolu
    başlık sayfa sonunda da olabilir, ona dokunulmaz.)"""
    if aralik is None or not govde or s.punto >= govde * (1 - GOVDE_PUNTO_PAYI):
        return False
    return s.kutu[3] <= aralik[0] + 0.5 or s.kutu[1] >= aralik[1] - 0.5


_SAYI_BELIRTECI_RE = re.compile(r"\d+|\b[ivxlcdm]+\b|\b[IVXLCDM]+\b")


def _maske(s: _Satir) -> str:
    """Sayfa numarası (Arap ya da Roma rakamı) maskelenmiş karşılaştırma
    biçimi ("xiv ◾ Harbour Notes" ile "xv ◾ Harbour Notes" aynı olur)."""
    return _satir_normu(_SAYI_BELIRTECI_RE.sub("#", s.metin))


def _ust_alt_bilgi(satirlar: Sequence[_Satir]) -> set:
    """Sayfanın ilk/son satırlarında, sayıları maskeli aynı metinle en az
    UST_ALT_EN_AZ_SAYFA sayfada geçen satırların indeksleri."""
    sayfa_satir: Dict[int, List[int]] = defaultdict(list)
    for i, s in enumerate(satirlar):
        sayfa_satir[s.sayfa].append(i)
    uclar: Dict[int, List[int]] = {}
    gecis: Dict[str, set] = defaultdict(set)
    for p, idx in sayfa_satir.items():
        u = idx[:SAYFA_UC_SATIR] + idx[-SAYFA_UC_SATIR:]
        uclar[p] = u
        for i in u:
            gecis[_maske(satirlar[i])].add(p)
    out = set()
    for p, u in uclar.items():
        for i in u:
            if len(gecis[_maske(satirlar[i])]) >= UST_ALT_EN_AZ_SAYFA:
                out.add(i)
    return out


# ---------------------------------------------------------------------------
# Eşleme
# ---------------------------------------------------------------------------

def _tek_mi(M: str, w: str) -> bool:
    j = M.find(w)
    return j >= 0 and M.find(w, j + 1) < 0


def _eslestir(satirlar: Sequence[_Satir], M: str) -> None:
    imlec = 0
    for s in satirlar:
        n = s.norm
        if len(n) < ADAY_EN_KISA:
            s.durum = "kisa"
            continue
        lo = max(0, imlec - PENCERE_GERI)
        hi = min(len(M), imlec + PENCERE_ILERI)
        j = M.find(n, lo, hi)
        if j >= 0:
            s.durum, s.md = "var", (j, j + len(n))
            if len(n) >= CAPA_EN_KISA:
                imlec = j + len(n)
            continue
        kismi = False
        y_lo = max(0, imlec - PARCA_YAKIN_GERI)
        y_hi = min(len(M), imlec + PARCA_YAKIN_ILERI)
        for k in range(0, max(1, len(n) - PARCA_PENCERE + 1), PARCA_ADIM_PENCERE):
            parca = n[k:k + PARCA_PENCERE]
            if len(parca) == PARCA_PENCERE and M.find(parca, y_lo, y_hi) >= 0:
                kismi = True
                break
        if kismi:
            s.durum = "kismi"
            continue
        if len(n) >= CAPA_EN_KISA:
            j = M.find(n)
            if j >= 0:
                if M.find(n, j + 1) < 0:
                    s.durum, s.md = "var", (j, j + len(n))
                    imlec = j + len(n)
                else:
                    s.durum = "var_coklu"
                continue
        s.durum = "yok"


def _baska_yerde(n: str, M: str) -> Optional[str]:
    if M.find(n) >= 0:
        return "baska_yerde"
    if len(n) <= PARCA_BELGE_EN_KISA_SATIR:
        return None
    parcalar = [n[k:k + PARCA_BELGE]
                for k in range(0, len(n) - PARCA_BELGE + 1, PARCA_ADIM_BELGE)]
    bulunan = sum(1 for p in parcalar if M.find(p) >= 0)
    if parcalar and bulunan >= PARCA_BELGE_ORANI * len(parcalar):
        return "parca_baska_yerde"
    return None


# ---------------------------------------------------------------------------
# Ekleme metni
# ---------------------------------------------------------------------------

def _kacisla(metin: str) -> str:
    out = []
    for c in metin:
        if c in _KACISLANAN:
            out.append("\\" + c)
        else:
            out.append(c)
    return "".join(out)


def _satirlari_birlestir(satirlar: Sequence[_Satir]) -> str:
    """PDF satırlarını tek paragraf metnine çevir (satır sonu tiresi + küçük
    harfle başlayan sonraki satır birleşir; madde imi korunur)."""
    out = ""
    for s in satirlar:
        t = " ".join(s.metin.replace("​", " ").split())
        if not out:
            out = t
        elif out.endswith("-") and t[:1].islower():
            out = out[:-1] + t
        else:
            out = out + " " + t
    return out


def _baslik_duzeyi(satir: _Satir, satirlar: Sequence[_Satir], basliklar: Dict[str, int]
                   ) -> Optional[int]:
    """Aynı yazı tipi/puntodaki PDF satırlarından Markdown'da başlık olanların
    en yaygın düzeyi."""
    sayim: Counter = Counter()
    for s in satirlar:
        if s is satir or s.font != satir.font or s.kalin != satir.kalin \
                or abs(s.punto - satir.punto) > STIL_PUNTO_TOLERANSI:
            continue
        duzey = basliklar.get(s.norm)
        if duzey:
            sayim[duzey] += 1
    return sayim.most_common(1)[0][0] if sayim else None


def _md_basliklari(md: str) -> Dict[str, int]:
    out: Dict[str, int] = {}
    for ln in md.split("\n"):
        m = _BASLIK_IMI_RE.match(ln)
        if not m:
            continue
        govde = ln[m.end():]
        norm, _, _ = _md_akisi(govde)
        if norm and _ENGEL not in norm:
            out.setdefault(norm, len(m.group(1)))
    return out


# ---------------------------------------------------------------------------
# Genel giriş
# ---------------------------------------------------------------------------

def onar_raporlu(markdown: str, pdf_path: Optional[str],
                 sekil_bolgeleri: Optional[Dict[int, Sequence[Sequence[float]]]] = None
                 ) -> Tuple[str, KurtarmaRaporu]:
    """``onar`` + rapor."""
    rapor = KurtarmaRaporu()
    if not markdown or not pdf_path:
        return markdown, rapor
    p = Path(str(pdf_path))
    if p.suffix.lower() != ".pdf" or not p.is_file():
        return markdown, rapor
    try:
        import fitz  # PyMuPDF
    except ImportError:  # pragma: no cover - venv'de kurulu
        return markdown, rapor
    try:
        doc = fitz.open(str(p))
    except Exception as exc:  # noqa: BLE001 - bozuk PDF: Markdown aynen
        logger.info("FX2: PDF açılamadı (%s): %s", p, exc)
        return markdown, rapor
    try:
        if getattr(doc, "needs_pass", False):
            return markdown, rapor
        satirlar = _pdf_satirlari(doc)
        gorseller: Dict[int, List[Tuple[float, float, float, float]]] = defaultdict(list)
        for pno, page in enumerate(doc):
            try:
                for info in page.get_image_info():
                    gorseller[pno].append(tuple(info.get("bbox", (0, 0, 0, 0))))
            except Exception:  # noqa: BLE001
                continue
    finally:
        doc.close()
    if sum(len(s.norm) for s in satirlar) < _pmo.EN_AZ_PDF_METNI:
        return markdown, rapor
    rapor.pdf_var = True
    for pno, kutular in (sekil_bolgeleri or {}).items():
        gorseller[int(pno)].extend(tuple(k) for k in kutular)

    M, md_bas, md_son = _md_akisi(markdown)
    _eslestir(satirlar, M)
    govde = _govde_puntosu(satirlar)
    ust_sinir, alt_sinir = _kenar_bantlari(satirlar)
    ust_alt = _ust_alt_bilgi(satirlar)
    sayfa_govde = _sayfa_govde_araliklari(satirlar, govde)

    # Dışlama ve aday belirleme.
    for i, s in enumerate(satirlar):
        if s.durum != "yok":
            continue
        if not s.yatay:
            s.neden = "dikey"
        elif _SAYFA_NO_RE.match(s.metin):
            s.neden = "sayfa_no"
        elif i in ust_alt:
            s.neden = "ust_alt_bilgi"
        elif s.kutu[3] / s.yukseklik <= ust_sinir or s.kutu[1] / s.yukseklik >= alt_sinir:
            s.neden = "sayfa_kenari"
        elif _govde_disinda_kucuk(s, sayfa_govde.get(s.sayfa), govde):
            s.neden = "sayfa_kenari"
        elif any(_kesisim_alani(s.kutu, g) >= 0.5 * max(
                (s.kutu[2] - s.kutu[0]) * (s.kutu[3] - s.kutu[1]), 1e-6)
                for g in gorseller.get(s.sayfa, ())):
            s.neden = "sekil_ici"
        else:
            s.neden = _baska_yerde(s.norm, M) or ""
        if s.neden:
            rapor.atla(s.neden)

    artik = ("sayfa_no", "ust_alt_bilgi", "sayfa_kenari", "dikey", "sekil_ici")
    basliklar = _md_basliklari(markdown)
    eklemeler: List[Tuple[int, int, str, Ekleme, str]] = []   # (norm_konum, sıra, metin, kayıt, eklenen_norm)
    i = 0
    n_sat = len(satirlar)
    while i < n_sat:
        s = satirlar[i]
        if not (s.durum == "yok" and not s.neden):
            i += 1
            continue
        # Öbek: adaylar + araya giren sayfalama artıkları.
        j = i
        while j + 1 < n_sat and (
                (satirlar[j + 1].durum == "yok" and satirlar[j + 1].neden in ("",) + artik)):
            j += 1
        obek = list(range(i, j + 1))
        adaylar = [k for k in obek if not satirlar[k].neden]
        i = j + 1
        # Çapalar: önce/sonra güvenilir satır (Markdown'da bulunan uzun
        # satır). Aradakiler yalnız kısa satır (Markdown'da olabilir) ya da
        # sayfalama artığı (Markdown'da yok) olabilir.
        P, ara_once = _capa(satirlar, obek[0] - 1, -1, artik)
        N, ara_sonra = _capa(satirlar, obek[-1] + 1, +1, artik)
        metinler = [satirlar[k].metin for k in adaylar]
        if P is None or N is None:
            for k in adaylar:
                rapor.eklenmeyen.append((satirlar[k].sayfa, satirlar[k].metin, "capa_yok"))
            rapor.atla("capa_yok")
            continue
        sp, sn = satirlar[P], satirlar[N]
        if not (_tek_mi(M, sp.norm) and _tek_mi(M, sn.norm)):
            for k in adaylar:
                rapor.eklenmeyen.append((satirlar[k].sayfa, satirlar[k].metin, "capa_tek_degil"))
            rapor.atla("capa_tek_degil")
            continue
        arada = M[sp.md[1]:sn.md[0]] if sp.md[1] <= sn.md[0] else None
        # Aradaki bulunmuş kısa satırlar da çapaların arasında olmalı.
        ara_tutarli = arada is not None and all(
            sp.md[1] <= satirlar[k].md[0] and satirlar[k].md[1] <= sn.md[0]
            for k in ara_once + ara_sonra
            if satirlar[k].durum == "var" and satirlar[k].md[0] >= 0)
        konum = _ara_konumu(arada, [satirlar[k] for k in reversed(ara_once)],
                            [satirlar[k] for k in ara_sonra]) if ara_tutarli else None
        if konum is not None:
            konum += sp.md[1]
            if _yakinda_parca(M, konum, [satirlar[k].norm for k in adaylar]):
                for k in adaylar:
                    rapor.eklenmeyen.append((satirlar[k].sayfa, satirlar[k].metin, "yakinda_parca"))
                rapor.atla("yakinda_parca")
                continue
        else:
            for k in adaylar:
                rapor.eklenmeyen.append((satirlar[k].sayfa, satirlar[k].metin, "bitisik_degil"))
            rapor.atla("bitisik_degil")
            continue
        if konum <= 0 or konum >= len(M):
            rapor.atla("konum_yok")
            continue
        a, b = md_son[konum - 1], md_bas[konum]
        bosluk = markdown[a:b]
        aday_sat = [satirlar[k] for k in adaylar]
        gruplar: List[List[_Satir]] = []
        for st in aday_sat:
            if gruplar and (gruplar[-1][-1].sayfa, gruplar[-1][-1].blok) == (st.sayfa, st.blok):
                gruplar[-1].append(st)
            else:
                gruplar.append([st])
        p_blok = (sp.sayfa, sp.blok)
        n_blok = (sn.sayfa, sn.blok)
        ilk_blok = (gruplar[0][0].sayfa, gruplar[0][0].blok)
        son_blok = (gruplar[-1][-1].sayfa, gruplar[-1][-1].blok)
        bosluk_var = any(ch.isspace() for ch in bosluk)
        if len(gruplar) == 1 and ilk_blok == p_blok and bosluk_var:
            # Önceki çapanın paragrafının devamı (ör. paragrafın son satırı
            # düşmüş): paragrafın sonuna, ilk boşluk karakterinden önce.
            bicim = "satir_ici"
            k = next(x for x, ch in enumerate(bosluk) if ch.isspace())
            ofset = a + k
            eklenen = " " + _kacisla(_satirlari_birlestir(aday_sat))
        elif len(gruplar) == 1 and son_blok == n_blok and bosluk_var:
            # Sonraki çapanın paragrafının başı: boşluktaki son boşluk
            # karakterinden sonra (satır başı işaretlerinden sonra, açılan
            # vurgu işaretinden önce).
            bicim = "satir_ici"
            k = max(x for x, ch in enumerate(bosluk) if ch.isspace())
            ofset = a + k + 1
            eklenen = _kacisla(_satirlari_birlestir(aday_sat)) + " "
        elif "\n\n" in bosluk and ilk_blok != p_blok and son_blok != n_blok:
            # Ayrı blok(lar): paragraf ya da başlık olarak paragraf sınırına.
            paragraflar = []
            bicim = "paragraf"
            for g in gruplar:
                metin = _satirlari_birlestir(g)
                tek = len(g) == 1 and len(metin) <= BASLIK_EN_UZUN
                duzey = _baslik_duzeyi(g[0], satirlar, basliklar) if tek else None
                if duzey:
                    # Aynı yazı tipi/punto/kalınlıktaki satırlar Markdown'da
                    # bu düzeyde başlık: kayıp satır da başlıktır.
                    paragraflar.append("#" * duzey + " " + _kacisla(metin))
                    bicim = "baslik"
                    continue
                if tek and g[0].kalin and not (govde and g[0].punto < govde * (1 - GOVDE_PUNTO_PAYI)):
                    paragraflar.append("**" + _kacisla(metin) + "**")
                    continue
                paragraflar.append(_kacisla(metin))
            k = bosluk.index("\n\n")
            ofset = a + k
            eklenen = "\n\n" + "\n\n".join(paragraflar)
        else:
            for st in aday_sat:
                rapor.eklenmeyen.append((st.sayfa, st.metin, "yer_belirsiz"))
            rapor.atla("yer_belirsiz")
            continue
        kayit = Ekleme(aday_sat[0].sayfa, metinler, bicim, eklenen, ofset,
                       markdown.count("\n", 0, ofset) + 1,
                       markdown[max(0, ofset - 40):ofset], markdown[ofset:ofset + 40])
        eklemeler.append((ofset, len(eklemeler), eklenen, kayit,
                          "".join(st.norm for st in aday_sat)))

    if not eklemeler:
        return markdown, rapor
    # Sondan başa uygula.
    md = markdown
    for ofset, _sira, eklenen, _kayit, _n in sorted(eklemeler, key=lambda e: (e[0], e[1]), reverse=True):
        md = md[:ofset] + eklenen + md[ofset:]
    # Güvenlik ağı: çıktının normu = girdinin normu + eklenenlerin PDF normu.
    beklenen = M
    for ofset, _sira, _eklenen, _kayit, n_ek in sorted(eklemeler, key=lambda e: (e[0], e[1]), reverse=True):
        # ofset, M'de hangi konuma düşüyor: ofsetten önce biten karakter sayısı.
        konum = _konum(md_son, ofset)
        beklenen = beklenen[:konum] + n_ek + beklenen[konum:]
    cikti_norm, _, _ = _md_akisi(md)
    if cikti_norm != beklenen:
        fark = next((x for x, (u, v) in enumerate(zip(cikti_norm, beklenen)) if u != v),
                    min(len(cikti_norm), len(beklenen)))
        logger.warning("FX2: kayıp metin güvenlik ağı tutmadı; %d ekleme geri alındı "
                       "(ilk fark %d: %r / %r)", len(eklemeler), fark,
                       cikti_norm[max(0, fark - 30):fark + 30],
                       beklenen[max(0, fark - 30):fark + 30])
        rapor.atla("guvenlik_agi")
        return markdown, rapor
    rapor.eklemeler = [e[3] for e in sorted(eklemeler, key=lambda e: (e[0], e[1]))]
    logger.info("FX2: PDF metin katmanından %d kayıp parça Markdown'a eklendi",
                len(rapor.eklemeler))
    return md, rapor


def _capa(satirlar: Sequence[_Satir], k: int, yon: int, artik: Sequence[str]
          ) -> Tuple[Optional[int], List[int]]:
    """k'dan yon yönünde ilk güvenilir satır ve aradaki satırlar.

    Aradaki satır kısa (Markdown'da bulunsun bulunmasın) ya da sayfalama
    artığı olmalı; başka bir satıra (kısmi, çok geçen, başka yerde bulunan)
    rastlanırsa çapa yoktur. En çok OBEK_EN_UZUN satır geriye/ileriye bakılır."""
    ara: List[int] = []
    adim = 0
    while 0 <= k < len(satirlar) and adim <= OBEK_EN_UZUN:
        s = satirlar[k]
        if s.durum == "var" and len(s.norm) >= CAPA_EN_KISA:
            return k, ara
        if s.durum == "kisa" or (s.durum == "var" and len(s.norm) < CAPA_EN_KISA) \
                or (s.durum == "yok" and s.neden in artik):
            ara.append(k)
            k += yon
            adim += 1
            continue
        return None, ara
    return None, ara


def _yakinda_parca(M: str, konum: int, normlar: Sequence[str]) -> bool:
    """Adayın büyük kısmı ekleme yerinin yakınında zaten var mı?

    Yakın bölgede bulunan 12 karakterlik pencerelerin örttüğü karakterler
    sayılır; bir adayın en az YAKIN_PARCA_ORTUSU kadarı örtülüyorsa içerik
    Markdown'da başka biçimde (yer değiştirmiş dipnot işareti, farklı
    bölünmüş hücre) duruyordur: eklenmez. Başlığın, hemen önceki cümledeki
    bir ifadeyi yinelemesi ("… from the old harbour") bu oranın altında kalır."""
    bolge = M[max(0, konum - YAKIN_PARCA_PAYI):konum + YAKIN_PARCA_PAYI]
    for n in normlar:
        if len(n) < PARCA_PENCERE:
            continue
        ortulu = [False] * len(n)
        for k in range(0, len(n) - PARCA_PENCERE + 1):
            if n[k:k + PARCA_PENCERE] in bolge:
                for t in range(k, k + PARCA_PENCERE):
                    ortulu[t] = True
        if sum(ortulu) >= YAKIN_PARCA_ORTUSU * len(n):
            return True
    return False


def _ara_konumu(arada: Optional[str], once: Sequence[_Satir], sonra: Sequence[_Satir]
                ) -> Optional[int]:
    """Çapalar arasındaki Markdown dizgisi ``arada``, aradaki kısa/artık
    satırların (PDF sırasıyla) bir alt dizisinin birleşimi mi? Öyleyse
    ekleme konumu (``arada`` içinde, öbekten önceki satırların sonu); değilse
    None. Kısa satır Markdown'da bulunmayabilir (sayfa numarası "86"), tablo
    hücresi "1" ise bulunur; açgözlü eşleme yeter (aradaki satır sayısı az)."""
    if arada is None or _ENGEL in arada:
        return None
    i = 0
    for s in once:
        if s.norm and arada.startswith(s.norm, i):
            i += len(s.norm)
    konum = i
    for s in sonra:
        if s.norm and arada.startswith(s.norm, i):
            i += len(s.norm)
    return konum if i == len(arada) else None


def _konum(md_son: Sequence[int], ofset: int) -> int:
    """Ham ofsetten önce biten norm karakteri sayısı (ikili arama)."""
    lo, hi = 0, len(md_son)
    while lo < hi:
        mid = (lo + hi) // 2
        if md_son[mid] <= ofset:
            lo = mid + 1
        else:
            hi = mid
    return lo


def onar(markdown: str, pdf_path: Optional[str],
         sekil_bolgeleri: Optional[Dict[int, Sequence[Sequence[float]]]] = None) -> str:
    """Kaynak PDF'te olup Markdown'da bulunmayan satırları geri koy.

    PDF yoksa / açılamıyorsa / metinsizse ya da hata olursa Markdown aynen
    döner (onarım isteğe bağlı bir iyileştirmedir; boru hattını durdurmaz).
    """
    try:
        return onar_raporlu(markdown, pdf_path, sekil_bolgeleri)[0]
    except Exception as exc:  # noqa: BLE001 - onarım boru hattını durdurmaz
        logger.warning("FX2: kayıp metin kurtarma atlandı (%s): %s",
                       type(exc).__name__, exc, exc_info=True)
        return markdown


# ---------------------------------------------------------------------------
# Taranmış PDF: sayfaların ikinci okumasıyla kayıp denetimi
# ---------------------------------------------------------------------------
#
# Taranmış kitapta metin katmanı yoktur; karşılaştırma kaynağı sayfaların
# bağımsız ikinci okumasıdır (``sayfa_gozu``). İki okuma da harf hatası yapar,
# bu yüzden satırlar burada aynen değil YAKLAŞIK aranır: satırın kısa harf
# öbekleri Markdown'da aynı yerde toplanıyor mu? Yalnız eminsek metin geri
# konur; kalan her şey listelenir, uydurulmaz.

# Yaklaşık aramada harf öbeği uzunluğu. 5'te yaygın ekler her yerde bulunur,
# 8'de tek harf hatası satırın yarısını eşleşmez yapar.
OBEK_BOYU = 6
# Bir öbek belgede bundan çok geçiyorsa yer belirlemede kullanılmaz.
OBEK_EN_COK = 400
# Satır için denenen farklı yer sayısı (en çok ortak öbeği olandan başlayarak).
ADAY_YER = 6
# Satırın bulunduğu bölge: Markdown'da araya giren formül yazımı için pay
# (satır uzunluğuna oran + sabit).
BOLGE_PAYI = 0.5
BOLGE_SABITI = 25
# Örtülme oranı (satır harflerinin Markdown'da aynı bölgede bulunan payı):
# bunun üstü "var", altı "yok"; arası belirsizdir, dokunulmaz ve listelenmez.
# Ölçüm (386 sayfalık taranmış kitap, en az 25 harfli 9928 düzyazı satırı):
# 9409'u 0,9'un üstünde, yalnız 29'u 0,6'nın altında.
ORTU_VAR = 0.6
ORTU_YOK = 0.45
# Bunun üstünde satır tam bulunmuştur (birkaç harf farkı iki okumanın hatası).
ORTU_TAM = 0.9
# ORTU_YOK ile bunun arasında harf örtülmesi karar vermez: yaygın söz öbekleri
# ("the distance of the planets") belgede olmayan satırı da kısmen örter. O
# zaman satırın oturduğu yerdeki sözcüklerine bakılır; en az SOZCUK_KANITI
# sözcüğünün SOZCUK_PAYI'ndan azı oradaysa satır belgede yoktur. Ölçüm (386
# sayfa Rusça, 24 sayfa İngilizce tarama; bilerek silinen paragraflar): bu
# aralıktaki 211 silinmiş satırın 181'i böyle bulunuyor; duran 9941 satırda
# yanlış alarm yok.
ORTU_BELIRSIZ = 0.75
SOZCUK_PAYI = 0.5
SOZCUK_KANITI = 3
SOZCUK_HARF = 4
# Sayfanın penceresi dışında bulunan satır ancak bu orandan sonra "başka
# yerde var" sayılır (yaygın söz öbekleri kısmî eşleşir).
ORTU_BASKA_YER = 0.6
# Sayfanın Markdown'daki yerini belirleyen satır: en az bu uzunlukta ve oranda.
YER_EN_KISA = 25
YER_ORTU = 0.75
# Sayfa penceresinin iki yanındaki pay (karşılaştırma karakteri).
SAYFA_PAYI = 1500
# Düzyazı satırı: en az bu kadar harf, bu kadar sözcük, harf oranı ve Vision
# güveni (Vision güveni 0,3 / 0,5 / 1,0 değerlerini alır; 0,3 = tahmin).
DUZYAZI_EN_KISA = 18
DUZYAZI_SOZCUK = 3
DUZYAZI_KUCUK = 2
DUZYAZI_HARF_ORANI = 0.85
DUZYAZI_GUVEN = 0.5
# İçinde formül olan cümlede harf ve boşluk oranı (altı: satırın kendisi formül).
KARISIK_HARF_ORANI = 0.75
# Gövde satırı sütunun en az bu kadarını kaplar; paragrafın kısa son satırı
# ancak böyle bir satırın hemen altındaysa düzyazıdır (şekil içi etiketler
# kısadır ve dağınıktır).
SUTUN_ORANI = 0.6
# Gövde satırlarının sağ kenarı en çok bu kadar oynar (sayfa genişliğine oran).
HIZA_PAYI = 0.04
# Aynı paragrafın ardışık iki satırı arasında en çok bu kadar satır
# yüksekliği boşluk olur.
SATIR_ARASI = 1.3
# İki satır aynı yere oturuyor: ortak payları kısa satırın en az bu kadarı,
# örtülmeleri arasındaki fark en az bu kadar.
CAKISMA_ORANI = 0.6
CAKISMA_FARKI = 0.05
CAKISMA_BOLGESI = 150
# Kayıp kanıtı sayılan sözcük: en az bu kadar harf; aranan kökü.
KANIT_SOZCUK = 5
KANIT_KOK = 9
KANIT_ORANI = 0.5
# Kayıp öbekten sonraki kaç çapaya bakılır (ilki yanlış yere oturmuş olabilir).
SONRAKI_CAPA = 4
# Satır içinde düşen sözcük: en az bu kadar harf; iki yanında Markdown'da
# aynen bulunan en az bu kadar harf olmalı.
SOZCUK_EN_KISA = 4
SOZCUK_YAN = 8
# Birlikte düşen birkaç sözcük: öbek en az bu kadar harf; başı ardındaki
# metinle, sonu önündekiyle bu kadar harf aynıysa yeri belirsizdir.
OBEK_KANITI = 10
OBEK_ESI = 4
# Tablo: ızgarada en az bu kadar sayı varken sayıların en az TABLO_KAYIP_ORANI
# kadarı Markdown'daki sayfa bölgesinde yoksa ya da kitapta komşu duran
# sayıların TABLO_UYUMU'ndan azı orada da komşuysa tablo kaybı yazılır.
# Ölçüm: sağlam çıkmış tablolarda uyum 0,60–1,00; düşen ya da satırı sütunu
# karışan tablolarda 0,04–0,51.
TABLO_EN_AZ_SAYI = 12
TABLO_KAYIP_ORANI = 0.25
TABLO_UYUMU = 0.55
# Alt alta iki sayı aynı sütunda sayılır (sayfa genişliğine oran).
TABLO_SUTUN_PAYI = 0.03
# Metin katmanlı kitabın içindeki taranmış sayfa ancak bu kadar düzyazı satırı
# ya da bir tabloluk sayı taşıyorsa denetlenir: kapak ve tam sayfa fotoğraf da
# görüntüden ibarettir, üstlerindeki yazı kitabın metni değildir.
KARMA_EN_AZ_DUZYAZI = 5
# Denetlenen sayfanın yerini bulmak için iki yanındaki bu kadar sayfa yeter.
KARMA_KOMSU = 3
# Kaydın "metin" alanı en çok bu kadar karakterdir (tablo örneği).
TABLO_ORNEK = 12
# Sayfa numarası bandı kenardan en çok bu kadar içeri girer (sayfa oranı).
KENAR_AZAMI = 0.1

# Kiril ve Latin'de aynı görünen harfler: iki OCR bunları farklı alfabeden
# yazabilir ("с" / "c"), karşılaştırmada birleştirilir.
_BENZER_HARF = str.maketrans("авекмнорстухіѕјё", "abekmhopctyxisje")
_ATLANAN_RE = re.compile(
    r"!\[[^\]\n]*\]\([^)\n]*\)|" + _GERCEK_ETIKET_RE.pattern
    + r"|(?<=\])\([^)\n]*\)|\\(?:begin|end)\{[^}\n]*\}"
    r"|\\(?!(?:arc)?(?:cos|sin|tan|ln|lg|log|exp|max|min|lim)(?![a-z]))[A-Za-z]+|&[A-Za-z]{2,8};",
    re.IGNORECASE)
_DENKLEM_NO_RE = re.compile(r"\((\d{1,2})\s?[.,]\s?(\d{1,3})\s?([a-zа-я]?)\)\s*[.,;]?\s*$")
_ALTYAZI_RE = re.compile(
    r"^\W{0,3}(Рис|Фиг|Таблица|Табл|Figure|Fig|Table|Abbildung|Abb|Bild|Tabelle|Tab"
    r"|Tableau|Figura|Tabla|Tabella)\s?[.,]?\s{0,2}(\d{1,3}(?:\s?[.,\s]\s?\d{1,3})?)\s?[.,:]?"
    r"(?=\s|$)\s*(.*)$")
# Çıkarılan metinde altyazı etiketi bozuk okunmuş olabilir ("Таблипа 8.1").
_MD_ALTYAZI_RE = re.compile(
    r"^\W{0,3}([^\W\d_]{2,10})\s?[.,]?\s{0,2}(\d{1,3}(?:\s?[.,\s]\s?\d{1,3})?)(?!\d)")
_SAYI_RE = re.compile(r"(?<![\w.,])\d+(?:[.,]\d+)?(?![\w])")
_FORMUL_IZI_RE = re.compile(r"[=<>≤≥±×÷√∑∫^_{}\\|~∞≈°]|[Α-Ωα-ω]|\d\s*/\s*\d|[A-Za-zА-Яа-я]\d")


# Tek harfli gerçek sözcükler (altı kaynak dil); öteki tek harf simgedir.
_TEK_HARFLI = frozenset("aàeèioyuвиксуоя")


@dataclass
class _GozSatiri:
    """İkinci okumanın bir satırı (kutu: sol üst köşeden, 0–1 arası)."""
    sayfa: int
    metin: str
    guven: float
    kutu: Tuple[float, float, float, float]
    norm: str = ""
    ortu: float = 0.0                 # sayfanın Markdown bölgesinde örtülme
    ortu_genel: float = 0.0           # belgenin herhangi bir yerinde
    yer: int = -1                     # Markdown normundaki yer
    artik: bool = False               # üst/alt bilgi, sayfa numarası
    yok: bool = False                 # belgede bulunmuyor (bkz. _belgede_yok)
    duzyazi: bool = False
    karisik: bool = False             # içinde formül olan cümle satırı
    golge: bool = False               # aynı yere daha iyi uyan başka satır var
    cakisan: bool = False             # gölgede ve kendi sözcüğü orada yok: kayıp


@dataclass
class SayfaDenetimi:
    """Taranmış kitabın kayıp denetimi sonucu (``sayfa_denetimi.json``)."""
    sayfa: int = 0
    denetlenen: int = 0
    kayip: List[Dict[str, object]] = field(default_factory=list)
    kurtarilan: List[Dict[str, object]] = field(default_factory=list)
    dondurulen: List[int] = field(default_factory=list)
    # Satırları açılan tablolar (tablo_izgara.KurulanTablo).
    tablolar: List[object] = field(default_factory=list)


def _sade(metin: str) -> str:
    """Yaklaşık karşılaştırma biçimi: küçük harf, yalnız harf ve rakam,
    benzer Kiril/Latin harfleri bir."""
    t = _ud.normalize("NFKD", metin.lower()).translate(_BENZER_HARF)
    return "".join(c for c in t if c.isalnum())


def _sade_akis(md: str) -> Tuple[str, np.ndarray]:
    """Markdown -> (``_sade`` biçimi, her karakterin Markdown ofseti). TeX
    komut adları, etiketler ve görsel yolları metin sayılmaz; matematiğin
    harf ve rakamları sayılır."""
    parcalar: List[str] = []
    ofsetler: List[int] = []
    bellek: Dict[str, str] = {}

    def ekle(a: int, b: int) -> None:
        for i in range(a, b):
            c = md[i]
            n = bellek.get(c)
            if n is None:
                n = bellek[c] = _sade(c)
            for x in n:
                parcalar.append(x)
                ofsetler.append(i)

    son = 0
    for m in _ATLANAN_RE.finditer(md):
        ekle(son, m.start())
        son = m.end()
    ekle(son, len(md))
    return "".join(parcalar), np.asarray(ofsetler, dtype=np.int64)


class _YaklasikDizin:
    """Belgede yaklaşık satır arama (harf öbeği dizini)."""

    def __init__(self, M: str):
        self.M = M
        self.alfabe = {c: i % 1023 + 1 for i, c in enumerate(sorted(set(M)))}
        g = self._obekler(M)
        self.sira = np.argsort(g, kind="stable")
        self.g = g[self.sira]

    def _obekler(self, metin: str) -> np.ndarray:
        kod = np.fromiter((self.alfabe.get(c, 0) for c in metin), dtype=np.int64,
                          count=len(metin))
        n = len(metin) - OBEK_BOYU + 1
        if n <= 0:
            return np.zeros(0, dtype=np.int64)
        g = np.zeros(n, dtype=np.int64)
        for k in range(OBEK_BOYU):
            g |= kod[k:k + n] << (10 * k)
        return g

    def ortu(self, n: str, yer: int) -> Tuple[float, int, int, int]:
        """Satırın ``yer`` çevresinde bulunan harflerinin payı; satırın
        Markdown normundaki başı ve sonu (ilk ve son bulunan öbekten; -1: yok).
        Son sayı: satırın, son bulunan öbekten sonra kalan harf sayısı (sonun
        ne kadarı tahmin)."""
        a = max(0, yer - BOLGE_SABITI)
        bolge = self.M[a:yer + int(len(n) * (1 + BOLGE_PAYI)) + BOLGE_SABITI]
        ortulu = bytearray(len(n))
        bulunan = []
        for k in range(len(n) - OBEK_BOYU + 1):
            j = bolge.find(n[k:k + OBEK_BOYU])
            if j >= 0:
                ortulu[k:k + OBEK_BOYU] = b"\x01" * OBEK_BOYU
                bulunan.append((k, j))
        if not bulunan:
            return 0.0, -1, -1, 0
        # Baş ve son: satırın geneliyle aynı hizadaki ilk ve son öbekten
        # (rastgele eşleşen tek öbek yeri kaydırmasın).
        hiza = sorted(j - k for k, j in bulunan)[len(bulunan) // 2]
        pay = OBEK_BOYU + int(len(n) * BOLGE_PAYI)
        uygun = [(k, j) for k, j in bulunan if abs(j - k - hiza) <= pay]
        bas = max(0, a + uygun[0][1] - uygun[0][0])
        kalan = len(n) - uygun[-1][0] - OBEK_BOYU
        son = a + uygun[-1][1] + OBEK_BOYU + kalan
        return sum(ortulu) / max(1, len(n)), bas, son, kalan

    def ara(self, n: str, lo: int = 0, hi: Optional[int] = None) -> Tuple[float, int]:
        """(en iyi örtülme, yer). Yer, satır başının Markdown normundaki yeri."""
        if len(n) < OBEK_BOYU:
            return 0.0, -1
        hi = len(self.M) if hi is None else hi
        q = self._obekler(n)
        sol = np.searchsorted(self.g, q, "left")
        sag = np.searchsorted(self.g, q, "right")
        kosegen = []
        for o, (a, b) in enumerate(zip(sol.tolist(), sag.tolist())):
            if a == b:
                continue
            p = self.sira[a:b]
            if lo or hi < len(self.M):
                p = p[(p >= lo) & (p <= hi)]
            if 0 < len(p) <= OBEK_EN_COK:
                kosegen.append(p - o)
        if not kosegen:
            return 0.0, -1
        d = np.sort(np.concatenate(kosegen))
        genislik = BOLGE_SABITI + int(len(n) * BOLGE_PAYI)
        adet = np.searchsorted(d, d + genislik, "right") - np.arange(len(d))
        en_iyi, yer = 0.0, -1
        denenen: List[int] = []
        for i in np.argsort(-adet, kind="stable").tolist():
            k = int(d[i])
            if any(abs(k - t) <= genislik for t in denenen):
                continue
            denenen.append(k)
            ortu, bas, _son, _kalan = self.ortu(n, max(0, k))
            if ortu > en_iyi:
                en_iyi, yer = ortu, bas
            if en_iyi >= 1.0 or len(denenen) >= ADAY_YER:
                break
        return en_iyi, yer


# -- satır sınıflandırma ----------------------------------------------------

_DUZ_SOZCUK_RE = re.compile(r"^[«\"“„(]?[^\W\d_]+(?:-[^\W\d_]+)*[-»\"”)]?[.,;:!?]?$")
_SERT_FORMUL_RE = re.compile(r"[=<>≤≥±×÷√∑∫^_{}\\|~∞≈€£¥$•·¿¡›‹]")


def _temiz_metin(metin: str) -> bool:
    """Satır düzyazı olarak güvenle yazılabilir mi: formül işareti yok ve
    bütün harfler Latin ya da Kiril (başka yazı = okunamamış formül)."""
    if _SERT_FORMUL_RE.search(metin):
        return False
    for c in metin:
        if c.isalpha() and not ("LATIN" in (ad := _ud.name(c, "")) or "CYRILLIC" in ad):
            return False
        if c.isalpha() and "WITH DOT BELOW" in _ud.name(c, ""):
            return False
    return True


def _duzyazi_mi(s: _GozSatiri) -> bool:
    """Satır cümle parçası mı (formül, tablo hücresi, eksen adı değil)?"""
    if s.guven < DUZYAZI_GUVEN or len(s.norm) < DUZYAZI_EN_KISA:
        return False
    if not _temiz_metin(s.metin):
        return False
    dolu = [c for c in s.metin if not c.isspace()]
    if sum(1 for c in dolu if c.isalpha()) < DUZYAZI_HARF_ORANI * len(dolu):
        return False
    # Cümlede küçük harfle başlayan sözcükler olur; harita ve şekil etiketleri
    # ("BELGIEN Limes GALLIEN") yalnız özel addır.
    kucuk = [w for w in re.findall(r"[^\W\d_]{3,}", s.metin) if w[0].islower()]
    return len(kucuk) >= DUZYAZI_KUCUK and \
        len(re.findall(r"[^\W\d_]{3,}", s.metin)) >= DUZYAZI_SOZCUK


def _alt_satirlar(satirlar: Sequence[_GozSatiri]) -> Dict[int, int]:
    """Sayfadaki her satırın hemen altındaki satır (aynı sütunda, en çok
    SATIR_ARASI satır yüksekliği boşlukla)."""
    out: Dict[int, int] = {}
    for i, a in enumerate(satirlar):
        en_iyi = None
        for j, b in enumerate(satirlar):
            if i == j or b.kutu[1] <= a.kutu[1] + 0.3 * (a.kutu[3] - a.kutu[1]):
                continue
            ortak = min(a.kutu[2], b.kutu[2]) - max(a.kutu[0], b.kutu[0])
            if ortak < 0.7 * min(a.kutu[2] - a.kutu[0], b.kutu[2] - b.kutu[0]):
                continue
            yuk = max(a.kutu[3] - a.kutu[1], b.kutu[3] - b.kutu[1])
            if b.kutu[1] - a.kutu[3] > SATIR_ARASI * yuk:
                continue
            if en_iyi is None or b.kutu[1] < satirlar[en_iyi].kutu[1]:
                en_iyi = j
        if en_iyi is not None:
            out[i] = en_iyi
    return out


def _goz_satirlari(okuma) -> Dict[int, List[_GozSatiri]]:
    """İkinci okuma -> sayfa satırları (yukarıdan aşağı); sayfalama artıkları
    işaretli (metin katmanındaki üst/alt bilgi kuralları kullanılır)."""
    sayfalar: Dict[int, List[_GozSatiri]] = {}
    hepsi: List[_Satir] = []
    esler: List[_GozSatiri] = []
    donuk = {s for s, k in okuma.sayfalar.items() if k.get("aci")}
    for s, kayit in sorted(okuma.sayfalar.items()):
        liste = [_GozSatiri(s, m, float(g), tuple(k), _sade(m))
                 for m, g, k in kayit["satir"] if str(m).strip()]
        liste.sort(key=lambda x: (x.kutu[1], x.kutu[0]))
        sayfalar[s] = liste
        # Yan yatık sayfanın üst satırı tablo sayısı olabilir; kenar bandını
        # ve üst bilgi sayımını bozmasın.
        for x in liste if s not in donuk else ():
            hepsi.append(_Satir(s, 0, x.metin, _satir_normu(x.metin), x.kutu,
                                True, 0.0, False, "", 1.0))
            esler.append(x)
    # Sayfanın kenar bandındaki ilk ya da son satır, sayıları maskelenince iki
    # sayfada yineleniyorsa üst/alt bilgidir (kısa kitapta üç sayfa bulunmaz).
    kenar: Dict[str, set] = defaultdict(set)
    for s, liste in sayfalar.items():
        for x in (liste[:1] + liste[-1:]) if s not in donuk else ():
            if x.kutu[3] <= KENAR_AZAMI or x.kutu[1] >= 1 - KENAR_AZAMI:
                kenar[_sade(re.sub(r"\d+", "", x.metin))].add(s)
    ust, alt = _kenar_bantlari(hepsi)
    ust, alt = ust if ust <= KENAR_AZAMI else 0.0, alt if alt >= 1 - KENAR_AZAMI else 1.0
    yineleyen = _ust_alt_bilgi(hepsi)
    for i, (a, x) in enumerate(zip(hepsi, esler)):
        # "Таблица 5.1" ve "(9.87)" sayılar maskelenince yinelenen satıra
        # benzer; sayfalama artığı değildir.
        x.artik = not _DENKLEM_NO_RE.search(x.metin) and not _altyazi_no(x.metin) and (
            i in yineleyen or bool(_SAYFA_NO_RE.match(x.metin))
            or a.kutu[3] <= ust or a.kutu[1] >= alt
            or (x.sayfa in kenar.get(_sade(re.sub(r"\d+", "", x.metin)), ())
                and len(kenar[_sade(re.sub(r"\d+", "", x.metin))]) > 1))
        x.duzyazi = not x.artik and _duzyazi_mi(x)
        x.karisik = (not x.artik and not x.duzyazi and x.guven >= DUZYAZI_GUVEN
                     and not _temiz_metin(x.metin)
                     and sum(1 for c in x.metin if c.isalpha() or c.isspace())
                     >= KARISIK_HARF_ORANI * len(x.metin)
                     and sum(1 for w in re.findall(r"[^\W\d_]{4,}", x.metin)
                             if w[0].islower()) >= DUZYAZI_SOZCUK)
    return sayfalar


def _sayfa_pencereleri(sayfalar: Dict[int, List[_GozSatiri]], dizin: _YaklasikDizin
                       ) -> Dict[int, Tuple[int, int]]:
    """Sayfa -> Markdown normundaki bölge. Sayfanın yeri, belgede güvenle
    bulunan satırlarının ortancasıdır; sırayı bozan sayfa (yanlış eşleşme)
    kullanılmaz, komşularının arası alınır."""
    orta: Dict[int, Tuple[int, int, int]] = {}
    for s, liste in sayfalar.items():
        yerler = sorted(x.yer for x in liste
                        if len(x.norm) >= YER_EN_KISA and x.ortu_genel >= YER_ORTU)
        if yerler:
            o = yerler[len(yerler) // 2]
            yakin = [y for y in yerler if abs(y - o) <= 4 * SAYFA_PAYI]
            orta[s] = (o, yakin[0], yakin[-1])
    # En uzun artan alt dizi: sayfa sırasıyla uyumlu ortancalar.
    anahtar = sorted(orta)
    en_iyi: List[int] = []
    onceki: Dict[int, Optional[int]] = {}
    boy: Dict[int, int] = {}
    for i, s in enumerate(anahtar):
        aday = [t for t in anahtar[max(0, i - 60):i] if orta[t][0] <= orta[s][0]]
        t = max(aday, key=lambda u: boy[u]) if aday else None
        onceki[s], boy[s] = t, 1 + (boy[t] if t is not None else 0)
    if boy:
        s = max(boy, key=lambda u: boy[u])
        while s is not None:
            en_iyi.append(s)
            s = onceki[s]
    zincir = sorted(en_iyi)
    out: Dict[int, Tuple[int, int]] = {}
    son = len(dizin.M)
    for s in sayfalar:
        geri = [t for t in zincir if t < s]
        ileri = [t for t in zincir if t > s]
        lo = orta[geri[-1]][2] if geri else 0
        hi = orta[ileri[0]][1] if ileri else son
        if s in zincir:
            lo, hi = min(lo, orta[s][1]), max(hi, orta[s][2])
        out[s] = (max(0, lo - SAYFA_PAYI), min(son, hi + SAYFA_PAYI))
    return out


# -- denklem numarası, altyazı, tablo ----------------------------------------

def _no(m: "re.Match[str]") -> Tuple[int, int, str]:
    return int(m.group(1)), int(m.group(2)), m.group(3)


def _eksik_denklem_nolari(sayfalar, pencereler, M_of: np.ndarray, md: str
                          ) -> List[Tuple[int, str]]:
    """Sayfanın sağında duran denklem numaralarından Markdown'da ne denklem
    etiketi ne de aynı bölgede düz numara olarak bulunanlar."""
    etiketli = set()
    for m in re.finditer(r"\\tag\*?\{\s*\(?\s*(\d{1,2})\s?[.,]\s?(\d{1,4})", md):
        etiketli.add((int(m.group(1)), m.group(2)))
    for m in re.finditer(r"\((\d{1,2})\s?[.,]\s?(\d{1,4})[^\d()\n]{0,14}\)[\s$.,;*]*$", md, re.M):
        etiketli.add((int(m.group(1)), m.group(2)))
    bulunan: List[Tuple[int, Tuple[int, int, str], str]] = []
    for s, liste in sorted(sayfalar.items()):
        for x in liste:
            m = _DENKLEM_NO_RE.search(x.metin)
            if m and not x.artik and x.kutu[2] >= 0.75 and x.guven >= DUZYAZI_GUVEN \
                    and len(re.findall(r"[^\W\d_]{4,}", x.metin)) < DUZYAZI_SOZCUK:
                bulunan.append((s, _no(m), m.group(0).strip()))
    out: List[Tuple[int, str]] = []
    for i, (s, (b, n, h), metin) in enumerate(bulunan):
        # Tek haneli etiket kuyruğu OCR'da harf yerine rakam olabilir
        # ("2.71б" -> "2.716"): numarayla BAŞLAYAN etiket de var sayılır.
        if (b, str(n)) in etiketli or (h and any(
                eb == b and en.startswith(str(n)) for eb, en in etiketli)):
            continue
        # Numara kitabın sırasına uymalı; uymuyorsa ikinci okuma yanılmıştır.
        once = bulunan[i - 1][1] if i else None
        sonra = bulunan[i + 1][1] if i + 1 < len(bulunan) else None
        if (once and once[:2] > (b, n)) or (sonra and sonra[:2] < (b, n)):
            continue
        if not (once and once[0] == b or sonra and sonra[0] == b):
            continue
        lo, hi = pencereler[s]
        if len(M_of) == 0:
            continue
        bolge = md[int(M_of[min(lo, len(M_of) - 1)]):int(M_of[min(hi, len(M_of) - 1)]) + 1]
        desen = re.compile(r"(?<![\d.,])%d\s?[.,]\s?%d(?!\d)" % (b, n))
        kitapta = sum(len(desen.findall(x.metin)) for x in sayfalar[s])
        if len(desen.findall(bolge)) >= max(1, kitapta):
            continue
        out.append((s, "(%d.%d%s)" % (b, n, h)))
    return out


def _altyazi_no(metin: str) -> Optional[Tuple[str, str]]:
    m = _ALTYAZI_RE.match(metin)
    return _altyazi_anahtari(m) if m else None


def _altyazi_anahtari(m: "re.Match[str]") -> Tuple[str, str]:
    """Etiketin ilk iki harfi + numaranın rakamları (noktayı iki okumadan biri
    düşürebilir: "Рис 113" = "Рис. 1.13")."""
    return _sade(m.group(1))[:2], "".join(re.findall(r"\d", m.group(2)))


def _md_altyazilari(md: str) -> set:
    out = set()
    for ln in md.split("\n"):
        t = re.sub(r"<[^>\n]*>|[*_#>]", "", ln).strip()
        m = _MD_ALTYAZI_RE.match(t[:60])
        if m:
            out.add(_altyazi_anahtari(m))
    return out


def _sayi_satirlari(liste: Sequence[_GozSatiri]) -> List[List[Tuple[str, float]]]:
    """Izgara tablonun sayı satırları: ``[(sayı, x), …]`` listeleri. Yan yana en
    az üç sayı hücresi olan en az üç satır aranır (eksen değerleri tek
    satırdır, ızgara sayılmaz); yoksa boş liste."""
    hucre = [x for x in liste if re.fullmatch(r"[\s\d.,;:—–\-+()]+", x.metin)
             and _SAYI_RE.search(x.metin)]
    siralar: List[List[_GozSatiri]] = []
    for x in sorted(hucre, key=lambda h: h.kutu[1] + h.kutu[3]):
        orta = (x.kutu[1] + x.kutu[3]) / 2
        if siralar and siralar[-1][-1].kutu[1] <= orta <= siralar[-1][-1].kutu[3]:
            siralar[-1].append(x)
        else:
            siralar.append([x])
    out = []
    for sira in siralar:
        sayilar = [(v.replace(",", "."), x.kutu[0])
                   for x in sorted(sira, key=lambda h: h.kutu[0])
                   for v in _SAYI_RE.findall(x.metin)]
        if len(sayilar) >= 3:
            out.append(sayilar)
    return out if len(out) >= 3 else []


def _tablo_kaybi(liste: Sequence[_GozSatiri], bolge: str) -> Optional[Dict[str, object]]:
    """Sayfadaki ızgara tablonun sayıları Markdown bölgesinde yoksa ya da
    komşulukları bozulmuşsa kayıt, yoksa ``None``.

    Sayının bölgede bulunması yetmez (komşu tabloda aynı sayı olabilir):
    kitapta yan yana duran sayılar çıkarımda da yan yana mı? Tablo devrik
    çıkmış olabileceği için satır ve sütun komşulukları ayrı ölçülür, iyisi
    alınır."""
    satirlar = _sayi_satirlari(liste)
    toplam = sum(len(r) for r in satirlar)
    if toplam < TABLO_EN_AZ_SAYI:
        return None
    dizi = [v.replace(",", ".") for v in _SAYI_RE.findall(bolge)]
    var = set(dizi)
    yakin = set()
    for d in (1, 2):
        for a, b in zip(dizi, dizi[d:]):
            yakin.add((a, b))
            yakin.add((b, a))
    yatay = [(r[i][0], r[i + 1][0]) for r in satirlar for i in range(len(r) - 1)]
    dikey = []
    for r, q in zip(satirlar, satirlar[1:]):
        for v, x in r:
            w, y = min(q, key=lambda h: abs(h[1] - x))
            if abs(y - x) < TABLO_SUTUN_PAYI:
                dikey.append((v, w))
    uyum = max(sum(1 for c in ciftler if c in yakin) / len(ciftler)
               for ciftler in (yatay, dikey) if ciftler)
    yok = [v for r in satirlar for v, _x in r if v not in var]
    if len(yok) < TABLO_KAYIP_ORANI * toplam and uyum >= TABLO_UYUMU:
        return None
    ornek = list(dict.fromkeys(yok))
    metin = ("Tabloda okunan %d sayının %d tanesi çıkarımda yok; yan yana duran "
             "sayıların %%%d kadarı çıkarımda da yan yana"
             % (toplam, len(yok), round(100 * uyum)))
    if ornek:
        metin += ". Olmayanlardan: " + "; ".join(ornek[:TABLO_ORNEK]) + (
            " …" if len(ornek) > TABLO_ORNEK else "")
    return {"tur": "tablo", "metin": metin, "sayi": toplam, "eksik_sayi": len(yok)}


# -- yerine koyma -------------------------------------------------------------

def _sade_md(parca: str) -> str:
    """Markdown parçasının karşılaştırma biçimi (görsel, etiket, TeX komutu yok)."""
    return _sade(_ATLANAN_RE.sub(" ", parca))


def _izliyor_mu(parca: str, izleyen: str) -> bool:
    """Markdown parçasının başı, kitapta kayıp öbekten sonra gelen metin mi?"""
    n = _sade_md(parca)[:BOLGE_SABITI + OBEK_BOYU]
    obek = [n[k:k + ADAY_EN_KISA] for k in range(len(n) - ADAY_EN_KISA + 1)]
    return bool(obek) and sum(1 for o in obek if o in izleyen) >= PARCA_BELGE_ORANI * len(obek)


def _ekleme_yeri(md: str, a: int, b: int, sayfa: int, izleyen: str = ""
                 ) -> Optional[Tuple[int, bool]]:
    """``a`` (önceki bulunan satırın sonu) ile ``b`` (sonraki bulunan satırın
    başı) arasında kayıp metnin yeri: (ofset, satır içi mi). Arada başka metin
    varsa ya da yer matematik/tablo içindeyse ``None``. ``izleyen``: kitapta
    kayıp öbekten sonra gelen metin (karşılaştırma biçimi)."""
    a += re.compile(r"(?:[^\S\n]*[.,;:!?»”\")]){0,3}").match(md, a).end() - a
    satir = md[md.rfind("\n", 0, a) + 1:a]
    if satir[:1] in ("|", "#") or satir.count("$") % 2 or md.count("$$", 0, a) % 2:
        return None
    # Yaklaşık eşleşmede sonraki satırın başı birkaç harf erken bulunabilir.
    if b < a and len(_sade_md(md[b:a])) > OBEK_BOYU:
        return None
    b = max(a, b)
    bosluk = re.compile(r"\s*").match(md, a).group(0)
    if not bosluk:
        return None
    if "\n\n" not in bosluk:
        return (a, True) if len(_sade_md(md[a:b])) <= OBEK_BOYU else None
    # Ayrı paragraf: arada yalnız görsel ya da kısa artık olabilir.
    ofset = a
    for m in _GORSEL_RE.finditer(md, a, b):
        # Metni görsel olarak çıkmış paragraf: metin görselin ardına.
        if ("_page_%d_" % sayfa) in m.group(0) and md[m.end():m.end() + 2] == "\n\n":
            ofset = m.end()
    if len(_sade_md(md[a:ofset])) > 3 * OBEK_BOYU:
        return None
    if len(_sade_md(md[ofset:b])) > 3 * OBEK_BOYU \
            and not _izliyor_mu(md[ofset:b], izleyen):
        return None
    return ofset, False


def _sozcukleri_yok(s: _GozSatiri, dizin: _YaklasikDizin) -> bool:
    """Satırın oturduğu yerde kendi sözcüklerinin yarıdan azı mı duruyor?"""
    if s.yer < 0:
        return False
    pay = int(BOLGE_PAYI * len(s.norm)) + BOLGE_SABITI
    bolge = dizin.M[max(0, s.yer - pay):s.yer + len(s.norm) + pay]
    sozcukler = [_sade(w)[:KANIT_KOK] for w in re.findall(r"[^\W\d_]+", s.metin)
                 if len(w) >= SOZCUK_HARF]
    return (len(sozcukler) >= SOZCUK_KANITI
            and sum(w in bolge for w in sozcukler) < SOZCUK_PAYI * len(sozcukler))


def _belgede_yok(s: _GozSatiri, dizin: _YaklasikDizin) -> bool:
    """Satır belgede yok mu? Harf örtülmesi düşükse yoktur; arada kalıyorsa
    oturduğu yerdeki sözcükler karar verir (``ORTU_BELIRSIZ`` notu)."""
    if s.ortu_genel <= ORTU_YOK and s.ortu < ORTU_VAR:
        return True
    return max(s.ortu, s.ortu_genel) < ORTU_BELIRSIZ and _sozcukleri_yok(s, dizin)


def _bolgede_yok(s: _GozSatiri, dizin: _YaklasikDizin, lo: int, hi: int) -> bool:
    """Satırın en az bir uzun sözcüğü sayfanın Markdown bölgesinde hiç yok mu?

    Formülle karışık okunmuş satırın düşük örtülmesi kayıp demek değildir;
    sözcükleri oradaysa satır da oradadır. Sözcüğün ekine takılmamak için
    baştan ``KANIT_KOK`` harfi aranır."""
    bolge = dizin.M[lo:hi]
    for w in re.findall(r"[^\W\d_]+", s.metin):
        n = _sade(w)[:KANIT_KOK]
        if len(w) < KANIT_SOZCUK or n in bolge:
            continue
        obek = [n[k:k + ADAY_EN_KISA] for k in range(len(n) - ADAY_EN_KISA + 1)]
        # Tek harfi yanlış okunmuş sözcük kayıp değildir.
        if sum(1 for o in obek if o in bolge) < KANIT_ORANI * len(obek):
            return True
    return False


def _cakisanlari_ayikla(liste: Sequence[_GozSatiri], dizin: _YaklasikDizin) -> None:
    """Aynı Markdown yerine oturan iki satırdan daha az örtüşeni kayıptır:
    benzer iki cümleden yalnız biri çıkarılmışsa ("… продольным колебаниям" /
    "… радиальным колебаниям") öteki onun yerinde bulunmuş görünür."""
    bulunan = sorted((x for x in liste if x.yer >= 0 and x.ortu >= ORTU_YOK),
                     key=lambda x: x.yer)
    for i, x in enumerate(bulunan):
        for y in bulunan[i + 1:]:
            if y.yer >= x.yer + len(x.norm):
                break
            kisa = min(len(x.norm), len(y.norm))
            ortak = min(x.yer + len(x.norm), y.yer + len(y.norm)) - y.yer
            az, cok = (x, y) if x.ortu < y.ortu else (y, x)
            if ortak >= CAKISMA_ORANI * kisa and az.ortu < ORTU_TAM + 0.02 \
                    and cok.ortu >= az.ortu + CAKISMA_FARKI:
                az.golge = True
                az.cakisan = az.cakisan or _bolgede_yok(
                    az, dizin, max(0, az.yer - CAKISMA_BOLGESI),
                    az.yer + len(az.norm) + CAKISMA_BOLGESI)
    for x in bulunan:
        if x.cakisan:
            x.ortu = x.ortu_genel = 0.0


def _obek_dustu(sozcukler: Sequence[str], orta: str, sol: str, sag: str,
                bolge: str, kitap: str) -> bool:
    """Birkaç sözcük birlikte mi düşmüş? Tek tek sayım burada yanıltır
    ("distance", "from" yakında bir daha geçebilir), öbeğin bütünü sayılır.
    Simge taşıyan öbek sınanmaz (formül iki okumada ayrı yazılır); aynı
    sözcükle başlayan ya da biten iki yan ("давления $p$ до давления") düşme
    olmadan da bitişik görünür. Çağıran ayrıca öbeğin bölgede yaklaşık olarak
    da bulunmadığını sınar (bir harfi ayrı okunmuş öbek düşmemiştir)."""
    return (len(sozcukler) > 1 and len(orta) >= OBEK_KANITI
            and not any(re.search(r"[^\W\d_]", w) is None or w != w.lower() for w in sozcukler)
            and not any(len(w) == 1 and w not in _TEK_HARFLI for w in sozcukler)
            and orta[:OBEK_ESI] != sag[:OBEK_ESI] and orta[-OBEK_ESI:] != sol[-OBEK_ESI:]
            and bolge.count(orta) < kitap.count(orta))


def _dusen_sozcukler(s: _GozSatiri, onceki: str, sonraki: str,
                     dizin: _YaklasikDizin) -> List[Tuple[str, int, bool, bool, bool]]:
    """Satır Markdown'da var ama içinden sözcük düşmüş mü: her düşme için
    (düşen sözcükler, Markdown normundaki yeri, satır başında mı, satır
    sonunda mı, kesin mi). Kesin değilse öbeğin her sözcüğü bölgede bir daha
    geçiyordur: çıkarım sözcüklerin yerini değiştirmiş olabilir, yerine
    konmaz, listelenir.

    İki koşul birden aranır: sözcüğün iki yanı Markdown'da BİTİŞİK duruyor ve
    sözcük bu bölgede kitaptakinden az geçiyor (yer değiştirmiş ya da yinelenen
    sözcük düşmüş sayılmaz). ``onceki`` / ``sonraki``: paragrafın komşu
    satırlarının karşılaştırma biçimi."""
    pay = 2 * BOLGE_SABITI
    a = max(0, s.yer - len(onceki) - pay)
    bolge = dizin.M[a:s.yer + int(len(s.norm) * (1 + BOLGE_PAYI)) + len(sonraki) + pay]
    kitap = onceki + s.norm + sonraki
    parcalar = [(m.group(0), _sade(m.group(0))) for m in re.finditer(r"\S+", s.metin)]
    out: List[Tuple[str, int, bool, bool, bool]] = []
    sonraki_i = 0
    for i in range(len(parcalar)):
        if i < sonraki_i:
            continue
        sol = (onceki + "".join(p[1] for p in parcalar[:i]))[-SOZCUK_YAN:]
        for j in range(i + 1, len(parcalar) + 1):
            if not _DUZ_SOZCUK_RE.match(parcalar[j - 1][0]):
                break                       # formül, sayı, kısaltma: sınanmaz
            orta = "".join(p[1] for p in parcalar[i:j])
            if len(orta) < SOZCUK_EN_KISA:
                continue
            sag = ("".join(p[1] for p in parcalar[j:]) + sonraki)[:SOZCUK_YAN]
            if len(sol) < SOZCUK_YAN or len(sag) < SOZCUK_YAN:
                continue
            yer = bolge.find(sol + sag)
            if yer < 0 or sol + orta in bolge or orta + sag in bolge:
                continue
            uzun = [p[1] for p in parcalar[i:j] if len(p[1]) >= SOZCUK_EN_KISA] or [orta]
            if all(bolge.count(w) < kitap.count(w) for w in uzun) or _obek_dustu(
                    [p[0] for p in parcalar[i:j]], orta, sol, sag, bolge, kitap) \
                    and dizin.ara(orta, a, a + len(bolge))[0] < ORTU_VAR:
                out.append((" ".join(p[0] for p in parcalar[i:j]), a + yer + len(sol),
                            i == 0, j == len(parcalar),
                            any(bolge.count(w) < kitap.count(w) for w in uzun)))
                sonraki_i = j
                break
    return out


def _sozcuk_ekleme(md: str, M_of: np.ndarray, yer: int, sozcuk: str,
                   onceki_tireli: bool, satir_sonu: bool) -> Optional[Tuple[int, str]]:
    """Düşen sözcüğün Markdown'a giriş noktası ve metni. İki yanı arasında
    boşluk ve noktalamadan başka bir şey varsa ``None``. Satır sonu tiresiyle
    bölünmüş sözcüğün düşen yarısı öteki yarısına bitişik yazılır."""
    if not 0 < yer < len(M_of):
        return None
    a, b = int(M_of[yer - 1]) + 1, int(M_of[yer])
    bosluk = md[a:b]
    if not re.fullmatch(r"[^\S\n]*[.,;:!?»”\")]{0,3}(?:[^\S\n]+|\n)?"
                        r"(?:\*{1,2}|\$)?[«“„\"(]?", bosluk):
        return None
    satir = md[md.rfind("\n", 0, a) + 1:a]
    if satir[:1] == "|" or satir.count("$") % 2:
        return None
    if onceki_tireli and not bosluk:
        return a, _kacisla(sozcuk) + " "
    k = max((i for i, c in enumerate(bosluk) if c.isspace()), default=-1)
    if k < 0:
        return None
    if satir_sonu and sozcuk.endswith("-"):
        return a + k + 1, _kacisla(sozcuk[:-1])
    return a + k, " " + _kacisla(sozcuk)


def _tablolari_ac(markdown: str, okuma) -> Tuple[str, List[object]]:
    """Satırları tek satıra sıkışmış tabloları sayfadan aç (``tablo_izgara``);
    açılamazsa Markdown aynen döner."""
    from latex_pipeline import sayfa_gozu, tablo_izgara
    try:
        return tablo_izgara.kur(markdown, okuma,
                                lambda sayfalar: sayfa_gozu.tablo_oku(okuma, sayfalar))
    except Exception as exc:  # noqa: BLE001 - kayıp denetimi yine de sürer
        logger.warning("Sıkışmış tablolar açılamadı (%s): %s", type(exc).__name__, exc)
        return markdown, []


def _yazili_sayfa(liste: Sequence[_GozSatiri]) -> bool:
    """Taranmış sayfa metin ya da tablo taşıyor mu (kapak, fotoğraf değil)?"""
    return (sum(1 for x in liste if x.duzyazi or x.karisik) >= KARMA_EN_AZ_DUZYAZI
            or sum(len(_SAYI_RE.findall(x.metin)) for x in liste if not x.artik)
            >= TABLO_EN_AZ_SAYI)


def taranmis_denetle(markdown: str, okuma, dondurulen: Sequence[int] = ()
                     ) -> Tuple[str, SayfaDenetimi]:
    """Taranmış kitabın Markdown'ını sayfaların ikinci okumasıyla karşılaştır.

    Önce satırları birbirine girmiş tablolar açılır. Dönüş: (kayıp düzyazısı
    geri konmuş Markdown, denetim sonucu). Yalnız
    formülsüz, belgede bulunmayan ve yeri iki yanındaki satırlarla kesin olan
    düzyazı eklenir; denklem numarası, altyazı, tablo ve yeri belirsiz metin
    ``kayip`` listesine yazılır. Kitabın yalnız bir bölümü taranmışsa
    (``okuma.taranan``) yalnız yazı taşıyan taranmış sayfalar denetlenir."""
    sonuc = SayfaDenetimi(okuma.sayfa_sayisi, len(okuma.sayfalar), [], [],
                          sorted(int(s) + 1 for s in dondurulen))
    sayfalar = _goz_satirlari(okuma)
    denetlenecek = set(sayfalar)
    if getattr(okuma, "taranan", None) is not None:
        denetlenecek = {s for s in okuma.taranan if _yazili_sayfa(sayfalar.get(s, ()))}
        sonuc.sayfa = sonuc.denetlenen = len(denetlenecek)
        if not denetlenecek:
            return markdown, sonuc
        sayfalar = {s: x for s, x in sayfalar.items()
                    if any(abs(s - t) <= KARMA_KOMSU for t in denetlenecek)}
    markdown, sonuc.tablolar = _tablolari_ac(markdown, okuma)
    M, M_of = _sade_akis(markdown)
    if len(M) < OBEK_BOYU:
        return markdown, sonuc
    dizin = _YaklasikDizin(M)
    for liste in sayfalar.values():
        for x in liste:
            if len(x.norm) >= CAPA_EN_KISA:
                x.ortu_genel, x.yer = dizin.ara(x.norm)
                x.ortu = x.ortu_genel
    pencereler = _sayfa_pencereleri(sayfalar, dizin)
    for s, liste in sayfalar.items():
        lo, hi = pencereler[s]
        for x in liste:
            if len(x.norm) >= CAPA_EN_KISA and not lo <= x.yer <= hi:
                x.ortu, x.yer = dizin.ara(x.norm, lo, hi)

    _cakisanlari_ayikla([x for s, liste in sayfalar.items() for x in liste
                         if not okuma.sayfalar[s].get("aci")], dizin)

    for liste in sayfalar.values():
        for x in liste:
            x.yok = len(x.norm) >= CAPA_EN_KISA and _belgede_yok(x, dizin)
    kayip = sonuc.kayip
    # Denklem numaraları.
    for s, no in _eksik_denklem_nolari(sayfalar, pencereler, M_of, markdown):
        if s in denetlenecek:
            kayip.append({"sayfa": s + 1, "tur": "denklem_no", "metin": no})

    md_altyazi = _md_altyazilari(markdown)
    sirali = [x for s in sorted(sayfalar) for x in sayfalar[s]]
    capalar = [x for x in sirali if not x.artik and x.ortu >= YER_ORTU
               and len(x.norm) >= YER_EN_KISA
               and sum(c.isalpha() for c in x.norm) >= SUTUN_ORANI * len(x.norm)]
    eklemeler: List[Tuple[int, str, Dict[str, object]]] = []
    for s, liste in sorted(sayfalar.items()):
        if s not in denetlenecek:
            continue
        alt = _alt_satirlar(liste)
        ust = {j: i for i, j in alt.items()}
        # Paragrafın iki satırı da başka satırların yerine oturmuş ve Markdown'da
        # birbirini izlemiyorsa paragraf orada değildir (benzer cümle).
        for i, j in alt.items():
            a, b = liste[i], liste[j]
            if a.golge and b.golge and abs(b.yer - a.yer - len(a.norm)) > CAKISMA_BOLGESI:
                for x in (a, b):
                    x.cakisan, x.ortu, x.ortu_genel = True, 0.0, 0.0
        islenen: set = set()
        genislik = max((x.kutu[2] - x.kutu[0] for x in liste if x.duzyazi), default=1.0)
        govde_sag = sorted(x.kutu[2] for x in liste if x.duzyazi and x.ortu >= ORTU_TAM
                           and x.kutu[2] - x.kutu[0] >= SUTUN_ORANI * genislik)
        # Altyazılar (birkaç satır sürebilir).
        for i, x in enumerate(liste):
            no = None if x.artik else _altyazi_no(x.metin)
            if not no or x.guven < DUZYAZI_GUVEN:
                continue
            grup = [i]
            while grup[-1] in alt and len(grup) < 6 and not _altyazi_no(
                    liste[alt[grup[-1]]].metin) and \
                    liste[alt[grup[-1]]].ortu < ORTU_TAM:
                grup.append(alt[grup[-1]])
            if no in md_altyazi or not re.match(r"\W{0,3}[A-ZА-ЯÄÖÜ]", x.metin):
                continue
            # Numara Markdown'da yok: altyazının metni de yoksa kayıptır
            # (metin varsa yalnız numara bozuk okunmuştur).
            metin = _satirlari_birlestir([liste[k] for k in grup])
            govde = _sade(_ALTYAZI_RE.match(metin).group(3))
            if len(govde) >= CAPA_EN_KISA and \
                    dizin.ara(govde, *pencereler[s])[0] >= ORTU_TAM:
                continue
            islenen.update(grup)
            kayip.append({"sayfa": s + 1, "tur": "altyazi", "metin": metin})
        # Yan yatık sayfada düzyazı aranmaz; orada yalnız tablo ve başlığı vardır.
        if not okuma.sayfalar[s].get("aci"):
            for i, x in enumerate(liste):
                if i in islenen or not (x.duzyazi or x.karisik):
                    continue
                # Sıradan sözcüklerden kurulu cümlenin her sözcüğü sayfanın bir
                # yerinde geçebilir: düz satırda oturduğu yerdeki pay da kanıttır.
                if not (x.cakisan or x.yok and (
                        x.duzyazi and _sozcukleri_yok(x, dizin)
                        or _bolgede_yok(x, dizin, *pencereler[s]))):
                    continue
                # Paragrafın kayıp satırları: yukarı ve aşağı komşular.
                grup = _kayip_paragraf(i, liste, alt, ust)
                j = alt.get(grup[-1])
                if j is not None and len(liste[j].norm) < CAPA_EN_KISA and \
                        not liste[j].artik and _temiz_metin(liste[j].metin) and \
                        re.search(r"[^\W\d_]{2}", liste[j].metin):
                    grup.append(j)   # paragrafın kısa son satırı
                islenen.update(grup)
                satirlar = [liste[k] for k in grup]
                metin = _satirlari_birlestir(satirlar)
                kayit = {"sayfa": s + 1, "tur": "duzyazi", "metin": metin}
                yer = _grup_yeri(markdown, dizin, M_of, capalar, liste, satirlar, s) \
                    if all(_temiz_metin(y.metin) for y in satirlar) \
                    and _govde_hizasinda(satirlar, govde_sag, genislik) else None
                if yer is None:
                    kayip.append(kayit)
                    continue
                ofset, satir_ici = yer
                kacisli = _kacisla(metin)
                eklemeler.append((ofset, (" " if satir_ici else "\n\n") + kacisli, kayit))
            # Satır içinden düşen sözcükler.
            for i, x in enumerate(liste):
                if i in islenen or not x.duzyazi or x.guven < 1.0 or x.ortu < ORTU_YOK:
                    continue
                eksik = _dusen_sozcukler(
                    x, liste[ust[i]].norm if i in ust else "",
                    liste[alt[i]].norm if i in alt else "", dizin)
                for sozcuk, yer, basta, sonda, kesin in eksik:
                    kayit = {"sayfa": s + 1, "tur": "duzyazi", "metin": x.metin,
                             "eksik": sozcuk}
                    # Satırın geri kalanı bu yerde eksiksiz duruyorsa sözcüğün
                    # yeri kesindir; karışık okunmuş satıra dokunulmaz.
                    gerisi = x.norm
                    for diger in eksik:
                        gerisi = gerisi.replace(_sade(diger[0]), "", 1)
                    ek = _sozcuk_ekleme(
                        markdown, M_of, yer, sozcuk,
                        basta and i in ust and liste[ust[i]].metin.rstrip().endswith("-"),
                        sonda) if kesin and dizin.ortu(gerisi, x.yer)[0] >= ORTU_TAM \
                        else None
                    if ek is None:
                        kayip.append(kayit)
                    else:
                        eklemeler.append((ek[0], ek[1], kayit))
                if eksik:
                    continue
                if x.ortu < ORTU_VAR and x.kutu[2] - x.kutu[0] >= SUTUN_ORANI * genislik \
                        and _bolgede_yok(x, dizin, *pencereler[s]):
                    kayip.append({"sayfa": s + 1, "tur": "duzyazi", "metin": x.metin})
        lo, hi = pencereler[s]
        tablo = _tablo_kaybi(liste, markdown[int(M_of[min(lo, len(M_of) - 1)]):
                                             int(M_of[min(hi, len(M_of)) - 1]) + 1])
        if tablo:
            kayip.append({"sayfa": s + 1, **tablo})

    md = markdown
    for ofset, metin, kayit in sorted(eklemeler, key=lambda e: e[0], reverse=True):
        md = md[:ofset] + metin + md[ofset:]
    sonuc.kurtarilan = [e[2] for e in eklemeler]
    kayip.sort(key=lambda k: (k["sayfa"], k["tur"]))
    return md, sonuc


def _govde_hizasinda(satirlar: Sequence[_GozSatiri], govde_sag: Sequence[float],
                     genislik: float) -> bool:
    """Kayıp öbek gövde metni mi: gövde kadar geniş bir satırı var ve sağ
    kenarı sayfanın bulunan gövde satırlarınınkiyle aynı hizada (grafik başlığı
    ve şekil içi açıklama böyle durmaz)."""
    if not govde_sag:
        return False
    sag = govde_sag[len(govde_sag) // 2]
    return any(y.kutu[2] - y.kutu[0] >= SUTUN_ORANI * genislik
               and abs(y.kutu[2] - sag) <= HIZA_PAYI for y in satirlar)


def _kayip_paragraf(i: int, liste: Sequence[_GozSatiri], alt: Dict[int, int],
                    ust: Dict[int, int]) -> List[int]:
    """Kayıp ``i`` satırının paragrafındaki öteki kayıp satırlar (sırayla).

    Komşu satır belgede yoksa öbektedir. Komşu kısmen başka bir cümleyle
    örtüşüyorsa (yaygın söz öbeği) ancak onun ötesindeki satır da kayıpsa
    alınır."""
    def yok(k: int) -> bool:
        x = liste[k]
        return (not x.artik and len(x.norm) >= CAPA_EN_KISA and x.guven >= DUZYAZI_GUVEN
                and (x.yok or x.ortu < ORTU_VAR or x.golge) and not _altyazi_no(x.metin))

    def yuru(yon: Dict[int, int]) -> List[int]:
        out: List[int] = []
        k = i
        while k in yon:
            k = yon[k]
            if yok(k):
                out.append(k)
            elif (liste[k].ortu < ORTU_TAM and not liste[k].artik and k in yon
                  and yok(yon[k]) and liste[yon[k]].duzyazi):
                out += [k, yon[k]]
                k = yon[k]
            else:
                break
        return out

    return yuru(ust)[::-1] + [i] + yuru(alt)


def _grup_yeri(md: str, dizin: _YaklasikDizin, M_of: np.ndarray,
               capalar: Sequence[_GozSatiri], sayfa_satirlari: Sequence[_GozSatiri],
               grup: Sequence[_GozSatiri], sayfa: int) -> Optional[Tuple[int, bool]]:
    """Kayıp satır öbeğinin Markdown'daki yeri, okuma sırasında önceki ve
    sonraki güvenle bulunan gövde satırlarından."""
    ilk, son = grup[0], grup[-1]
    once = [c for c in capalar if (c.sayfa, c.kutu[1]) < (sayfa, ilk.kutu[1])]
    sonra = [c for c in capalar if (c.sayfa, c.kutu[1]) > (sayfa, son.kutu[1])]
    if not once or not sonra or once[-1].sayfa < sayfa - 1 or sonra[0].sayfa > sayfa + 1:
        return None
    p = once[-1]
    _oran, _bas, a, kalan = dizin.ortu(p.norm, p.yer)
    if a <= 0:
        return None
    # Satırın sonu formülse harfleri tutmayabilir: tahmin edilen son, bir
    # paragraf sınırını aşıyorsa satır o sınırda bitmiştir.
    kesin = int(M_of[max(0, min(a - kalan, len(M_of)) - 1)]) + 1
    sinir = md.find("\n\n", kesin, int(M_of[min(a, len(M_of)) - 1]) + 1)
    # Sonraki çapa öncekinin gerisinde bulunduysa yanlış yere oturmuştur.
    b = next((n.yer for n in sonra[:SONRAKI_CAPA] if n.yer >= a - OBEK_BOYU), -1)
    # Önceki çapa ile öbek arasındaki kısa satırlar ("окружающей среды.")
    # Markdown'da çapanın hemen ardındaysa yer onların sonudur.
    for x in sayfa_satirlari:
        if x.kutu[1] >= ilk.kutu[1] or (x.sayfa, x.kutu[1]) <= (p.sayfa, p.kutu[1]):
            continue
        if ADAY_EN_KISA <= len(x.norm) and sinir < 0:
            j = dizin.M.find(x.norm, max(0, a), max(0, a) + len(x.norm) + BOLGE_SABITI)
            if j >= 0:
                a = j + len(x.norm)
    if b < 0:
        return None
    izleyen = "".join(x.norm for x in sayfa_satirlari if x.kutu[1] > son.kutu[1])
    return _ekleme_yeri(md, sinir if sinir >= 0 else int(M_of[min(a, len(M_of)) - 1]) + 1,
                        int(M_of[min(b, len(M_of) - 1)]), sayfa, izleyen)
