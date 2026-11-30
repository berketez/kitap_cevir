# -*- coding: utf-8 -*-
"""Matematik derlenebilirlik bekçisi (BUG_CORPUS P23, 10 Kasım 2026).

Taranmış kitapta formül OCR'ı (Surya/texify) yapıca bozuk matematik
üretebiliyor; her biri XeLaTeX'te derleme hatasıdır ve çevirmenin önüne
bozuk kaynak koyar. Ölçüm (JRD Kitap 1, 386 sayfa tarama): çevrilmemiş
çıkarım olduğu gibi derlenince 12 yerde 32 TeX hatası.

Bu modül her matematik bölgesini (``$…$`` ve ``$$…$$``) yapıca denetler ve
yalnız **görünür içeriği değiştirmeyen** onarımları yapar:

1. ``tekrar``        Art arda en az ``TEKRAR_ESIGI`` kez yinelenen aralık komutu
                     (``\\!\\!\\!…``) tek komuta iner.
2. ``yunan_bitisik`` Büyük Yunan komutuna yapışmış büyük harf
                     (``\\PiC`` -> ``\\Pi C``; tanımsız komut hatası).
3. ``ortam``         Kapanmamış ``\\begin{X}``: ardında görünür içerik yoksa
                     (boş ``\\begin{array}{llll…``) komut atılır, varsa
                     ``\\end{X}`` eklenir. Sahipsiz ``\\end{X}`` atılır.
                     ``array`` sütun tanımı satırlardaki ``&`` sayısına
                     yetmiyorsa genişletilir.
4. ``ayrac``         Fazla ``}`` atılır, kapanmamış ``{`` bölge sonunda
                     (varsa ``\\tag``'den önce) kapatılır.
5. ``left_right``    Aynı grupta eşi olmayan ``\\left``/``\\right`` boyut
                     komutu atılır, ayraç karakteri kalır (``\\left.`` ve
                     ``\\right.`` görünmez olduğu için tümüyle atılır).
6. ``yunan_dik``     Dik/kalın yazı sarmalı içindeki Yunan harfi
                     (``\\mathbf{\\tau}``, ``\\mathrm{y,\\mu}``, ``\\rm p, \\varphi``):
                     unicode-math'te sarmal metin yazı tipini seçer, o yazı
                     tipinde matematik Yunan glifi yoktur (PDF'de boş kutu).
                     Yunan harfi sarmalın dışına alınır; ``\\mathbf`` için
                     ``\\bm`` (şablonda ``\\symbf``) ile kalın kalır.
7. ``cift_simge``    Çift alt/üst simge (``B_2O_3_{x}``): ikinci simgenin
                     önüne boş çekirdek ``{}`` konur.
8. ``bos``           Onarımdan sonra hiç görünür atomu kalmayan bölge
                     (``$_{_{_{…$``) silinir.

Kayıpsızlık: hiçbir onarım harf, rakam ya da simge silmez; yalnız yapı
belirteçleri (``{``, ``}``, ``\\left``, ``\\right``, ``\\begin``/``\\end``,
aralık komutu) eklenir ya da atılır. ``_gorunur`` denetimi her bölgede
bunu sınar; tutmazsa o bölge olduğu gibi bırakılır.

Onarılan her bölge rapora yazılır (``BekciRaporu.kayitlar``): OCR orada
yanılmıştır, formülün kendisi de yanlış olabilir. Çevirmen ya da okur bu
yerleri kaynak sayfayla karşılaştırmalıdır.

Sözleşme: ``onar_raporlu(markdown) -> (markdown, BekciRaporu)``; PDF
gerektirmez. Dönüştürücüde ham Markdown üzerinde, ``matematik_onarim``'dan
hemen sonra çağrılır.
"""
from __future__ import annotations

import logging
import re
from dataclasses import dataclass, field
from typing import Dict, List, Optional, Tuple

from latex_pipeline.matematik_onarim import matematik_bolgeleri

logger = logging.getLogger(__name__)

# ---------------------------------------------------------------------------
# Sabitler
# ---------------------------------------------------------------------------

# Bu kadar ya da daha çok art arda yinelenen aralık komutu OCR çöpüdür.
TEKRAR_ESIGI = 6
_ARALIK_KOMUTLARI = ("!", ",", ";", ":", "quad", "qquad", " ")
_TEKRAR_RE = re.compile(
    r"((?:\\(?:[!,;: ]|q?quad(?![A-Za-z]))\s*){%d,})" % TEKRAR_ESIGI)

_BUYUK_YUNAN = ("Gamma", "Delta", "Theta", "Lambda", "Xi", "Pi", "Sigma",
                "Upsilon", "Phi", "Psi", "Omega")
# "\PiC", "\GammaG": büyük Yunan + 1-3 büyük Latin harf. Bu biçimde bilinen
# bir LaTeX komutu yok (küçük harfle süren "\Pisymbol" eşleşmez).
_YUNAN_BITISIK_RE = re.compile(
    r"\\(%s)([A-Z]{1,3})(?![A-Za-z])" % "|".join(_BUYUK_YUNAN))

_BEGIN_RE = re.compile(r"\\(begin|end)\{([A-Za-z*]+)\}")
# Görünür içerik sayılmayan belirteçler (boşluk denetimi için).
_GORUNMEZ_RE = re.compile(
    r"\\(?:begin|end)\{[A-Za-z*]+\}|\\(?:left|right)(?![A-Za-z])\s*\.?"
    r"|\\(?:big|Big|bigg|Bigg)[lrm]?(?![A-Za-z])"
    r"|\\(?:[!,;: ]|q?quad|hfill|displaystyle|textstyle|scriptstyle|limits|nolimits"
    r"|mathrm|mathbf|mathit|mathsf|mathtt|mathcal|mathbb|mathfrak|boldsymbol|bm|rm|bf|it"
    r"|text|textrm|textbf|textit|operatorname|hline|\\)(?![A-Za-z])"
    r"|[{}_^&\s]")
# Sütun tanımı alan ortamın açılışı (tanım kapanmamış olabilir).
_SUTUN_TANIMI_RE = re.compile(
    r"\\begin\{(?:array|subarray|alignedat|tabular)\}\s*\{[^{}]*\}?")
_SATIR_ICI_ORTAMLAR = frozenset((
    "array", "matrix", "pmatrix", "bmatrix", "Bmatrix", "vmatrix", "Vmatrix",
    "smallmatrix", "cases", "aligned", "alignedat", "gathered", "split",
    "subarray", "multline*", "multline", "align*", "align", "gather*",
    "gather", "equation*", "equation", "dcases", "rcases"))
_TAG_SONU_RE = re.compile(r"\s*\\tag\{[^{}]*\}\s*$")
# \left / \right ardından gelen ayraç belirteci.
_AYRAC_RE = re.compile(
    r"\s*(\\[{}|]|\\[A-Za-z]+(?![A-Za-z])|[()\[\]|/.<>])")
_ACI_AYRAC = {"<": r"\langle", ">": r"\rangle"}


# ---------------------------------------------------------------------------
# Rapor
# ---------------------------------------------------------------------------

@dataclass
class BekciKaydi:
    satir: int          # Markdown satır numarası (1 tabanlı)
    turler: List[str]   # uygulanan onarım türleri
    once: str           # bölgenin onarımdan önceki hâli (kısaltılmış)
    sonra: str          # onarımdan sonraki hâli (kısaltılmış; silindiyse "")


@dataclass
class BekciRaporu:
    kayitlar: List[BekciKaydi] = field(default_factory=list)
    atlanan: Dict[str, int] = field(default_factory=dict)
    denetlenen: int = 0

    def atla(self, neden: str) -> None:
        self.atlanan[neden] = self.atlanan.get(neden, 0) + 1

    def sayim(self) -> Dict[str, int]:
        s: Dict[str, int] = {}
        for k in self.kayitlar:
            for t in k.turler:
                s[t] = s.get(t, 0) + 1
        return s


# ---------------------------------------------------------------------------
# Belirteç taraması
# ---------------------------------------------------------------------------

def _belirtecler(tex: str) -> List[Tuple[str, int, int]]:
    """``tex``'i kaba belirteçlere ayır: [(tür, bas, son)].

    Türler: ``ac`` ``{``, ``kapa`` ``}``, ``komut`` (``\\ad`` ya da tek
    karakterli ``\\{``), ``alt`` ``_``, ``ust`` ``^``, ``bosluk``, ``diger``
    (tek karakter).
    """
    out: List[Tuple[str, int, int]] = []
    i, n = 0, len(tex)
    while i < n:
        c = tex[i]
        if c == "\\":
            j = i + 1
            if j < n and tex[j].isalpha():
                while j < n and tex[j].isalpha():
                    j += 1
            else:
                j = min(n, j + 1)
            out.append(("komut", i, j))
            i = j
        elif c == "{":
            out.append(("ac", i, i + 1))
            i += 1
        elif c == "}":
            out.append(("kapa", i, i + 1))
            i += 1
        elif c == "_":
            out.append(("alt", i, i + 1))
            i += 1
        elif c == "^":
            out.append(("ust", i, i + 1))
            i += 1
        elif c.isspace():
            j = i
            while j < n and tex[j].isspace():
                j += 1
            out.append(("bosluk", i, j))
            i = j
        else:
            out.append(("diger", i, i + 1))
            i += 1
    return out


def _gorunur(tex: str) -> str:
    """Kayıpsızlık karşılaştırması için görünür içerik: yapı belirteçleri
    (ayraç boyut komutları, ``{}``, ortam sınırları, aralık komutları,
    boşluk) atılmış metin. ``\\langle``/``\\rangle`` ``<``/``>`` sayılır
    (eşi olmayan ``\\left<`` açılımı)."""
    s = tex.replace(r"\langle", "<").replace(r"\rangle", ">")
    s = _SUTUN_TANIMI_RE.sub("", s)
    s = re.sub(r"\\(?:begin|end)\{[A-Za-z*]+\}", "", s)
    s = re.sub(r"\\(?:left|right)(?![A-Za-z])\s*\.?", "", s)
    s = re.sub(r"\\(?:[!,;: ]|q?quad(?![A-Za-z]))", "", s)
    s = re.sub(r"\\(?:mathrm|mathbf|mathsf|mathit|bm|rm|bf)(?![A-Za-z])", "", s)
    return re.sub(r"[{}\s]", "", s)


def _bos_mu(tex: str) -> bool:
    """Bölgede hiç görünür atom yok mu?"""
    return not _GORUNMEZ_RE.sub("", tex)


# ---------------------------------------------------------------------------
# Onarım adımları (her biri: tex -> (tex, değişti_mi))
# ---------------------------------------------------------------------------

def _tekrar_daralt(tex: str) -> Tuple[str, bool]:
    def tek(m: "re.Match[str]") -> str:
        ilk = re.match(r"\\(?:[!,;: ]|q?quad)", m.group(1))
        return ilk.group(0) if ilk else m.group(1)
    yeni = _TEKRAR_RE.sub(tek, tex)
    return yeni, yeni != tex


def _yunan_ayir(tex: str) -> Tuple[str, bool]:
    yeni = _YUNAN_BITISIK_RE.sub(lambda m: "\\%s %s" % (m.group(1), m.group(2)), tex)
    return yeni, yeni != tex


def _sutun_sayisi(spec: str) -> int:
    """``array`` sütun tanımındaki sütun sayısı (``|`` ve ``@{…}`` sayılmaz)."""
    spec = re.sub(r"[@!]\{[^{}]*\}", "", spec)
    spec = re.sub(r"[pmb]\{[^{}]*\}", "p", spec)
    return len(re.findall(r"[lcrpmbXSCLR]", spec))


def _ortam_onar(tex: str) -> Tuple[str, bool]:
    """Kapanmamış ``\\begin`` / sahipsiz ``\\end`` ve dar ``array`` tanımı."""
    degisti = False
    # 1) Eşleştirme: yığınla; eşi olmayanları topla.
    yigin: List[Tuple[str, "re.Match[str]"]] = []
    sahipsiz_end: List["re.Match[str]"] = []
    for m in _BEGIN_RE.finditer(tex):
        if m.group(1) == "begin":
            yigin.append((m.group(2), m))
        else:
            for k in range(len(yigin) - 1, -1, -1):
                if yigin[k][0] == m.group(2):
                    del yigin[k:]
                    break
            else:
                sahipsiz_end.append(m)
    # Yığını yeniden kur: yukarıdaki silme, araya giren kapanmamışları da
    # atıyor; kapanmamış olanlar ayrıca bulunur.
    acik: List["re.Match[str]"] = []
    derin: List[Tuple[str, "re.Match[str]"]] = []
    for m in _BEGIN_RE.finditer(tex):
        if m.group(1) == "begin":
            derin.append((m.group(2), m))
        else:
            for k in range(len(derin) - 1, -1, -1):
                if derin[k][0] == m.group(2):
                    acik.extend(mm for _, mm in derin[k + 1:])
                    del derin[k:]
                    break
    acik.extend(mm for _, mm in derin)

    duz: List[Tuple[int, int, str]] = []
    for m in sahipsiz_end:
        duz.append((m.start(), m.end(), ""))
    ek_son: List[str] = []
    for m in sorted(acik, key=lambda mm: mm.start()):
        ad = m.group(2)
        # Sütun tanımı (kapanmamış olabilir): "{lll…" bölge sonuna dek.
        son = m.end()
        sm = re.match(r"\s*\{([^{}]*)\}?", tex[son:]) if ad in (
            "array", "subarray", "alignedat") else None
        govde_bas = son + (sm.end() if sm else 0)
        if _bos_mu(tex[govde_bas:]):
            # Ardında içerik yok: komut (ve tanımı) atılır.
            duz.append((m.start(), govde_bas, ""))
        else:
            ek_son.insert(0, "\\end{%s}" % ad)
    if duz or ek_son:
        degisti = True
        duz.sort()
        parca, imlec = [], 0
        for a, b, yeni in duz:
            if a < imlec:
                continue
            parca.append(tex[imlec:a])
            parca.append(yeni)
            imlec = b
        parca.append(tex[imlec:])
        tex = "".join(parca)
        if ek_son:
            tm = _TAG_SONU_RE.search(tex)
            kes = tm.start() if tm else len(tex.rstrip())
            tex = tex[:kes] + "".join(ek_son) + tex[kes:]

    # 2) Dar array tanımı: satırlardaki en çok "&" + 1 > sütun sayısı.
    def genislet(m: "re.Match[str]") -> str:
        nonlocal degisti
        spec, govde = m.group(1), m.group(2)
        if "\\begin{" in govde:      # iç içe ortam: sayım güvenilmez
            return m.group(0)
        sutun = _sutun_sayisi(spec)
        en_cok = 0
        for satir in re.split(r"\\\\", govde):
            en_cok = max(en_cok, len(re.findall(r"(?<!\\)&", satir)) + 1)
        if sutun and en_cok > sutun:
            degisti = True
            return "\\begin{array}{%s%s}%s\\end{array}" % (
                spec, "c" * (en_cok - sutun), govde)
        return m.group(0)
    tex = re.sub(r"\\begin\{array\}\{([^{}]*)\}(.*?)\\end\{array\}", genislet,
                 tex, flags=re.S)
    return tex, degisti


def _ayrac_dengele(tex: str) -> Tuple[str, bool]:
    """Fazla ``}`` at, kapanmamış ``{`` kapat."""
    sil: List[int] = []
    derinlik = 0
    for tur, a, _b in _belirtecler(tex):
        if tur == "ac":
            derinlik += 1
        elif tur == "kapa":
            if derinlik == 0:
                sil.append(a)
            else:
                derinlik -= 1
    if not sil and not derinlik:
        return tex, False
    if sil:
        ss = set(sil)
        tex = "".join(c for i, c in enumerate(tex) if i not in ss)
    if derinlik:
        tm = _TAG_SONU_RE.search(tex)
        kes = tm.start() if tm else len(tex.rstrip())
        tex = tex[:kes] + "}" * derinlik + tex[kes:]
    return tex, True


def _left_right_dengele(tex: str) -> Tuple[str, bool]:
    """Aynı grupta eşi olmayan ``\\left``/``\\right`` boyut komutunu at."""
    bel = _belirtecler(tex)
    # Her grup düzeyi için açık \left yığını (belirteç indeksleri).
    yiginlar: List[List[int]] = [[]]
    essiz: List[int] = []
    for k, (tur, a, b) in enumerate(bel):
        if tur == "ac":
            yiginlar.append([])
        elif tur == "kapa":
            if len(yiginlar) > 1:
                essiz.extend(yiginlar.pop())
        elif tur == "komut":
            ad = tex[a:b]
            if ad == r"\left":
                yiginlar[-1].append(k)
            elif ad == r"\right":
                if yiginlar[-1]:
                    yiginlar[-1].pop()
                else:
                    essiz.append(k)
            elif ad in (r"\begin", r"\end"):
                # Ortam sınırı grup sınırıdır.
                if ad == r"\begin":
                    yiginlar.append([])
                elif len(yiginlar) > 1:
                    essiz.extend(yiginlar.pop())
    while yiginlar:
        essiz.extend(yiginlar.pop())
    if not essiz:
        return tex, False
    duz: List[Tuple[int, int, str]] = []
    for k in essiz:
        _tur, a, b = bel[k]
        m = _AYRAC_RE.match(tex, b)
        if not m:
            duz.append((a, b, ""))
            continue
        ayrac = m.group(1)
        if ayrac == ".":
            duz.append((a, m.end(), ""))
        elif ayrac in _ACI_AYRAC:
            duz.append((a, m.end(), _ACI_AYRAC[ayrac] + " "))
        else:
            duz.append((a, m.start(1), ""))
    duz.sort()
    parca, imlec = [], 0
    for a, b, yeni in duz:
        if a < imlec:
            continue
        parca.append(tex[imlec:a])
        parca.append(yeni)
        imlec = b
    parca.append(tex[imlec:])
    return "".join(parca), True


_YUNAN_ADLARI = (
    "alpha|beta|gamma|delta|epsilon|varepsilon|zeta|eta|theta|vartheta|iota"
    "|kappa|lambda|mu|nu|xi|pi|varpi|rho|varrho|sigma|varsigma|tau|upsilon"
    "|phi|varphi|chi|psi|omega|Gamma|Delta|Theta|Lambda|Xi|Pi|Sigma|Upsilon"
    "|Phi|Psi|Omega")
_YUNAN_KOMUT_RE = re.compile(r"\\(?:%s)(?![A-Za-z])" % _YUNAN_ADLARI)
# İç içe ayraçsız dik/kalın sarmal: \mathrm{…}, \mathbf{…}, \mathsf{…}
_DIK_SARMAL_RE = re.compile(r"\\(mathrm|mathbf|mathsf|mathit)\s*\{([^{}]*)\}")
# Bildirim biçimi: grubun başında "\rm" / "\bf", grup sonuna dek geçerli.
_DIK_BILDIRIM_RE = re.compile(r"\{(\s*)\\(rm|bf)(?![A-Za-z])([^{}]*)\}")


def _yunan_disari(komut: str, icerik: str) -> Optional[str]:
    """Sarmal içeriğini Yunan komutlarında böl: Yunan dışarı, kalan parçalar
    yine sarmal içinde. Yunan yoksa ``None``."""
    if not _YUNAN_KOMUT_RE.search(icerik):
        return None
    kalin = komut in ("mathbf", "bf")
    sarmal = "mathbf" if kalin else ("mathrm" if komut in ("rm",) else komut)
    out: List[str] = []
    imlec = 0
    for m in _YUNAN_KOMUT_RE.finditer(icerik):
        once = icerik[imlec:m.start()]
        if once.strip():
            out.append("\\%s{%s}" % (sarmal, once.strip()))
        out.append("\\bm{%s}" % m.group(0) if kalin else m.group(0) + " ")
        imlec = m.end()
    kalan = icerik[imlec:]
    if kalan.strip():
        out.append("\\%s{%s}" % (sarmal, kalan.strip()))
    return "".join(out).rstrip()


def _yunan_dik(tex: str) -> Tuple[str, bool]:
    degisti = False

    def sarmal(m: "re.Match[str]") -> str:
        nonlocal degisti
        yeni = _yunan_disari(m.group(1), m.group(2))
        if yeni is None:
            return m.group(0)
        degisti = True
        return yeni

    def bildirim(m: "re.Match[str]") -> str:
        nonlocal degisti
        yeni = _yunan_disari(m.group(2), m.group(3))
        if yeni is None:
            return m.group(0)
        degisti = True
        return "{" + yeni + "}"

    tex = _DIK_SARMAL_RE.sub(sarmal, tex)
    tex = _DIK_BILDIRIM_RE.sub(bildirim, tex)
    return tex, degisti


# Simge argümanı olarak tek belirteç sayılmayan, ardındaki grubu da alan
# komutlar (değer: aldığı grup sayısı).
_ARGUMANLI_KOMUTLAR = {
    r"\text": 1, r"\mathrm": 1, r"\mathbf": 1, r"\mathit": 1, r"\textrm": 1,
    r"\operatorname": 1, r"\boldsymbol": 1, r"\mathcal": 1, r"\mathbb": 1,
    r"\bar": 1, r"\hat": 1, r"\tilde": 1, r"\dot": 1, r"\vec": 1,
    r"\overline": 1, r"\sqrt": 1, r"\mathsf": 1, r"\mathtt": 1,
    r"\mathfrak": 1, r"\bm": 1, r"\textbf": 1, r"\textit": 1,
    r"\frac": 2, r"\dfrac": 2, r"\tfrac": 2,
}


def _cift_simge(tex: str) -> Tuple[str, bool]:
    """Çift alt/üst simgenin ikincisinin önüne boş çekirdek ``{}`` koy
    (``B_2O_3_{x}`` -> ``B_2O_3{}_{x}``). Her grup kendi çekirdek
    durumunu taşır; simge argümanı olan grup kapanınca dıştaki çekirdeğin
    durumu geri gelir."""
    ekle: List[int] = []
    # Yığın: (alt_var, ust_var, simge_grubu_mu)
    yigin: List[Tuple[bool, bool, bool]] = []
    alt_var = ust_var = False
    bekleyen = False        # "_" / "^" görüldü, argümanı bekleniyor
    simge_grubu = 0         # sıradaki bu kadar grup simge argümanının parçası
    for tur, a, b in _belirtecler(tex):
        if tur == "bosluk":
            continue
        if tur in ("alt", "ust"):
            if (tur == "alt" and alt_var) or (tur == "ust" and ust_var):
                ekle.append(a)
                alt_var = ust_var = False
            if tur == "alt":
                alt_var = True
            else:
                ust_var = True
            bekleyen = True
            simge_grubu = 0
            continue
        if tur == "ac":
            simge = bekleyen or simge_grubu > 0
            if simge_grubu > 0:
                simge_grubu -= 1
            bekleyen = False
            yigin.append((alt_var, ust_var, simge))
            alt_var = ust_var = False
            continue
        if tur == "kapa":
            bekleyen = False
            if yigin:
                onceki_alt, onceki_ust, simge = yigin.pop()
                if simge:
                    alt_var, ust_var = onceki_alt, onceki_ust
                else:
                    alt_var = ust_var = False   # grup yeni bir çekirdektir
            continue
        if bekleyen:
            # Tek belirteçli argüman; argümanlı komutsa grupları da onundur.
            bekleyen = False
            if tur == "komut":
                simge_grubu = _ARGUMANLI_KOMUTLAR.get(tex[a:b], 0)
            continue
        simge_grubu = 0
        if tur == "diger" and tex[a] == "'":
            continue        # asal işareti çekirdeği değiştirmez
        alt_var = ust_var = False
    if not ekle:
        return tex, False
    parca, imlec = [], 0
    for a in ekle:
        parca.append(tex[imlec:a])
        parca.append("{}")
        imlec = a
    parca.append(tex[imlec:])
    return "".join(parca), True


_ADIMLAR = (
    ("tekrar", _tekrar_daralt),
    ("yunan_bitisik", _yunan_ayir),
    ("ortam", _ortam_onar),
    ("ayrac", _ayrac_dengele),
    ("left_right", _left_right_dengele),
    ("yunan_dik", _yunan_dik),
    ("cift_simge", _cift_simge),
)


def bolge_onar(tex: str) -> Tuple[Optional[str], List[str]]:
    """Tek matematik gövdesini onar.

    Döner: ``(yeni_gövde, türler)``. Onarım gerekmiyorsa ``(tex, [])``;
    görünür atomu kalmayan bölge için ``(None, [..., "bos"])``.
    """
    turler: List[str] = []
    yeni = tex
    for ad, adim in _ADIMLAR:
        yeni, degisti = adim(yeni)
        if degisti:
            turler.append(ad)
    if not turler:
        return tex, []
    if _bos_mu(yeni):
        # Onarımdan sonra görünür atom kalmadı. Özgün bölgede de (sütun
        # tanımı dışında) görünür atom yoksa bölge silinir; varsa dokunulmaz.
        if not _bos_mu(_SUTUN_TANIMI_RE.sub("", tex)):
            return tex, []
        return None, turler + ["bos"]
    return yeni, turler


def _kayipsiz_mi(once: str, sonra: Optional[str]) -> bool:
    if sonra is None:
        return True
    return _gorunur(once) == _gorunur(sonra)


# ---------------------------------------------------------------------------
# Markdown geçişi
# ---------------------------------------------------------------------------

def onar_raporlu(markdown: str) -> Tuple[str, BekciRaporu]:
    """Bütün matematik bölgelerini denetle ve onar (bkz. modül belgesi)."""
    rapor = BekciRaporu()
    if not markdown or "$" not in markdown:
        return markdown, rapor
    bolgeler = matematik_bolgeleri(markdown)
    rapor.denetlenen = len(bolgeler)
    parcalar: List[str] = []
    imlec = 0
    for bas, son in bolgeler:
        tex = markdown[bas:son]
        yeni, turler = bolge_onar(tex)
        if not turler:
            continue
        if not _kayipsiz_mi(tex, yeni):
            rapor.atla("kayipsizlik_denetimi")
            continue
        satir = markdown.count("\n", 0, bas) + 1
        if yeni is None:
            # Sınırlayıcılarıyla birlikte sil ("$…$" ya da "$$…$$").
            gorunum = markdown.startswith("$$", bas - 2) and bas >= 2
            sinir = 2 if gorunum else 1
            a, b = bas - sinir, son + sinir
            parcalar.append(markdown[imlec:a])
            imlec = b
            rapor.kayitlar.append(BekciKaydi(satir, turler, tex[:200], ""))
            continue
        parcalar.append(markdown[imlec:bas])
        parcalar.append(yeni)
        imlec = son
        rapor.kayitlar.append(BekciKaydi(satir, turler, tex[:200], yeni[:200]))
    if not rapor.kayitlar:
        return markdown, rapor
    parcalar.append(markdown[imlec:])
    logger.info("Matematik bekçisi: %d bölge onarıldı %s (denetlenen %d)",
                len(rapor.kayitlar), rapor.sayim(), rapor.denetlenen)
    return "".join(parcalar), rapor


def onar_raporlu_guvenli(markdown: str) -> Tuple[str, BekciRaporu]:
    """``onar_raporlu``; hata durumunda Markdown aynen ve boş rapor döner."""
    try:
        return onar_raporlu(markdown)
    except Exception as exc:  # noqa: BLE001 - onarım boru hattını durdurmaz
        logger.warning("Matematik bekçisi atlandı (%s): %s",
                       type(exc).__name__, exc, exc_info=True)
        return markdown, BekciRaporu()
