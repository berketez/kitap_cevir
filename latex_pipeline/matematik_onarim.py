# -*- coding: utf-8 -*-
"""Marker matematiği onarımı (17 Ekim 2026).

Dayanak: yerel model çıktılarının okunmasında bulunan matematik kusurları ve
aynı kusurların çevrilmiş kitaplar külliyatındaki sayımı.
Marker'ın formül tanıması (texify/Surya) iki biçim bozukluğu
üretiyor; ikisi de XeLaTeX'te denklemi dağıtıyor ya da derlemeyi kırıyor:

1. **Kaçışı yenmiş ``\\begin``.** Bir çıktıda ``\\begin{subarray}``, "\\b"
   kaybıyla ``egin{subarray}`` geldi (Python kaçışı: "\\b" geri silme
   karakterine dönüşüyor; çıkarıcı C0 kontrol karakterlerini atıyor).
   Matematik bölgesinde önünde harf ya da ters bölü olmayan ``egin{X}``
   (isteğe bağlı ``\\x08`` kalıntısıyla), aynı bölgede eşleşen bir
   ``\\end{X}`` varsa ``\\begin{X}`` olur. Korpusta başka kaçış yiyen komut
   ölçülmedi (``rac{``, ``lpha``, ``heta``, ``abla``, ``ec{`` … hepsi 0;
   matematikte TAB/kontrol karakteri 0): onlara dokunulmaz.

2. **Tek ters bölüye inmiş satır ayırıcı.** Ortam içinde ``\\\\`` yerine
   "ters bölü + boşluk" (``j=1 \\ j \\neq i``). ``\\ `` gerçek boşluk komutu
   da olabildiği için (korpusta ``split`` içinde 15 gerçek boşluk) yalnız iki
   kesin durumda ``\\\\`` yapılır:

   A) Sütunlu ortam (matrix ailesi, en az iki sütunlu ``array``, ``cases``):
      gövdede hiç ``\\\\`` yok ve en dış düzeydeki ``\\ `` gövdeyi en az iki
      satıra, her satırda AYNI sayıda ``&`` olacak biçimde bölüyor
      (``array``'de sütun tanımı - 1, ``cases``'te 1).
   B) Büyük işlecin sınırındaki tek sütunlu yığın (``\\sum_{\\substack{…}}``,
      ``_{\\begin{subarray}{c}…}``, ``_{\\begin{array}{c}…}``): gövdede hiç
      ``\\\\`` yok ve ``\\ `` ile ayrılan HER parça bir bağıntı (``=``, ``<``,
      ``\\neq``, ``\\in``, ``\\le`` …) içeriyor.

   Karışık (hem ``\\\\`` hem ``\\ ``), tutarsız sütunlu, sınırda olmayan tek
   sütunlu yığın ve başka ortamlar (``split``, ``aligned`` …) -> dokunulmaz.

Kayıpsızlık: iki onarım da yalnız ters bölü ekler (görünür metin aynı).

Sözleşme: ``onar_raporlu(markdown) -> (markdown, MatematikRaporu)``; PDF
gerektirmez. Dönüştürücüde (``MarkdownToLatex.convert``) ham Markdown
üzerinde, PDF onarımlarından ÖNCE çağrılır.
"""
from __future__ import annotations

import logging
import re
from dataclasses import dataclass, field
from typing import Dict, List, Optional, Sequence, Tuple

# G1c'nin PDF metin katmanı sabitleri (aynı kavram tek yerde: KURAL §11).
from latex_pipeline.pdf_metin_onarim import (
    EN_BUYUK_KAYMA, GUVENILMEZ_HARF_FONT_RE, KUCUK_PUNTO_ORANI)

logger = logging.getLogger(__name__)

# ---------------------------------------------------------------------------
# Sabitler
# ---------------------------------------------------------------------------

# Kural A: sütunlu ortamlar. Değer: her satırdaki beklenen "&" sayısı
# (None = gövdedeki satırlar arasında tutarlı olsun yeter; array'de sütun
# tanımından hesaplanır).
SUTUNLU_ORTAMLAR: Dict[str, Optional[int]] = {
    "matrix": None, "pmatrix": None, "bmatrix": None, "Bmatrix": None,
    "vmatrix": None, "Vmatrix": None, "smallmatrix": None,
    "array": None, "cases": 1, "dcases": 1, "rcases": 1,
}
# Kural B: tek sütunlu yığın ortamları (sınır konumunda).
YIGIN_ORTAMLARI = frozenset(("subarray", "array"))
# Kural B'deki büyük işleçler (alt/üst sınırı yığın alabilen).
BUYUK_ISLECLER = (
    "sum", "prod", "coprod", "bigcup", "bigcap", "bigsqcup", "bigvee",
    "bigwedge", "bigoplus", "bigotimes", "bigodot", "biguplus", "int",
    "iint", "iiint", "oint", "lim", "limsup", "liminf", "max", "min", "sup",
    "inf", "argmax", "argmin", "det", "Pr", "gcd",
)
# Bir yığın satırını "koşul" sayan bağıntılar.
_BAGINTI_RE = re.compile(
    r"(?<!\\)[=<>]|[≤≥≠∈∉⊂⊆⊃⊇≈≡→↦≪≫∼≃]"
    r"|\\(?:neq?|leq?|geq?|leqslant|geqslant|in|notin|ni|subset(?:eq)?"
    r"|supset(?:eq)?|sim|simeq|approx|equiv|cong|to|mapsto|ll|gg"
    r"|prec(?:eq)?|succ(?:eq)?|perp|mid|parallel|propto)(?![A-Za-z])")
_SINIR_ONCESI_RE = re.compile(
    r"\\(?:" + "|".join(BUYUK_ISLECLER) + r")(?![A-Za-z])\s*"
    r"(?:\\(?:no)?limits\s*)?"
    r"(?:[\^_]\s*(?:\{[^{}]*\}|\\?[A-Za-z0-9]+)\s*)?"
    r"[_^]\s*\{\s*$")

_EGIN_RE = re.compile(r"(?<![A-Za-z\\])(\x08?)egin\{([A-Za-z]+\*?)\}")
_ORTAM_ACILIS_RE = re.compile(
    r"\\begin\{(" + "|".join(sorted(set(SUTUNLU_ORTAMLAR) | YIGIN_ORTAMLARI,
                                  key=len, reverse=True)) + r")\}")
_SUBSTACK_RE = re.compile(r"\\substack\s*\{")
_KOMUT_RE = re.compile(r"\\([A-Za-z]+)")
_KOD_CITI_RE = re.compile(r"^\s*(?:```|~~~)")
_BOSLUK_KARAKTERLERI = " \t\n"


# ---------------------------------------------------------------------------
# Rapor
# ---------------------------------------------------------------------------

@dataclass
class MatematikDegisiklik:
    tur: str            # "kacis_begin" | "satir_ayirici"
    md_bas: int         # o geçişteki Markdown'da ofset
    md_son: int
    once: str
    sonra: str
    satir: int = 0      # o geçişteki Markdown satır numarası (1 tabanlı)
    baglam: str = ""    # değişen matematiğin kısaltılmış hâli (rapor için)


@dataclass
class MatematikRaporu:
    degisiklikler: List[MatematikDegisiklik] = field(default_factory=list)
    atlanan: Dict[str, int] = field(default_factory=dict)

    def atla(self, neden: str) -> None:
        self.atlanan[neden] = self.atlanan.get(neden, 0) + 1

    def sayim(self) -> Dict[str, int]:
        s: Dict[str, int] = {}
        for d in self.degisiklikler:
            s[d.tur] = s.get(d.tur, 0) + 1
        return s


# ---------------------------------------------------------------------------
# Markdown matematik bölgeleri
# ---------------------------------------------------------------------------

def matematik_bolgeleri(md: str) -> List[Tuple[int, int]]:
    """Markdown'daki matematik gövdeleri [(bas, son)]: ``$$…$$`` (çok satırlı
    olabilir) ve ``$…$`` (tek satır). Kod çiti içi atlanır; ``\\$`` kaçışı
    sınırlayıcı sayılmaz."""
    out: List[Tuple[int, int]] = []
    n = len(md)
    i = 0
    satir_basi = True
    kod = False
    while i < n:
        if satir_basi:
            son = md.find("\n", i)
            son = n if son < 0 else son
            if _KOD_CITI_RE.match(md[i:son]):
                kod = not kod
                i = son + 1
                continue
            if kod:
                i = son + 1
                continue
            satir_basi = False
        c = md[i]
        if c == "\n":
            satir_basi = True
            i += 1
            continue
        if c == "\\":
            i += 2
            continue
        if c == "$":
            if md.startswith("$$", i):
                kap = md.find("$$", i + 2)
                if kap < 0:
                    i += 2
                    continue
                out.append((i + 2, kap))
                i = kap + 2
                continue
            j = i + 1
            while j < n and md[j] not in "$\n":
                j += 2 if md[j] == "\\" else 1
            if j < n and md[j] == "$" and j > i + 1:
                out.append((i + 1, j))
                i = j + 1
                continue
        i += 1
    return out


# ---------------------------------------------------------------------------
# LaTeX gövde yardımcıları
# ---------------------------------------------------------------------------

def _grup_sonu(tex: str, i: int, son: Optional[int] = None) -> int:
    """tex[i] == "{" ise eşleşen "}"dan sonraki indeks; yoksa -1."""
    son = len(tex) if son is None else son
    derinlik = 0
    j = i
    while j < son:
        c = tex[j]
        if c == "\\":
            j += 2
            continue
        if c == "{":
            derinlik += 1
        elif c == "}":
            derinlik -= 1
            if derinlik == 0:
                return j + 1
        j += 1
    return -1


def _ortam_sonu(tex: str, ad: str, govde_bas: int, son: Optional[int] = None) -> int:
    """govde_bas'tan sonra eşleşen ``\\end{ad}``'in başı (aynı adlı iç içe
    ortamlar sayılır); yoksa -1."""
    son = len(tex) if son is None else son
    acilis, kapanis = "\\begin{" + ad + "}", "\\end{" + ad + "}"
    derinlik = 1
    j = govde_bas
    while True:
        b = tex.find(kapanis, j, son)
        if b < 0:
            return -1
        a = tex.find(acilis, j, b)
        if a >= 0:
            derinlik += 1
            j = a + len(acilis)
            continue
        derinlik -= 1
        if derinlik == 0:
            return b
        j = b + len(kapanis)


def _govde_tara(tex: str, bas: int, son: int
                ) -> Tuple[int, List[int], List[int]]:
    """Gövdenin EN DIŞ düzeyinde (parantez ve iç içe ortam dışında):
    ``\\\\`` sayısı, ``\\ `` (ters bölü + boşluk) konumları, ``&`` konumları."""
    cift = 0
    bosluklar: List[int] = []
    ampersandlar: List[int] = []
    derinlik = 0
    i = bas
    while i < son:
        c = tex[i]
        if c == "\\":
            nx = tex[i + 1] if i + 1 < son else ""
            if nx == "\\":
                if derinlik == 0:
                    cift += 1
                i += 2
                continue
            if nx.isalpha():
                m = _KOMUT_RE.match(tex, i, son)
                i = m.end()
                if m.group(1) == "begin" and i < son and tex[i] == "{":
                    k = _grup_sonu(tex, i, son)
                    if k < 0:
                        return cift, bosluklar, ampersandlar
                    ic_ad = tex[i + 1:k - 1]
                    e = _ortam_sonu(tex, ic_ad, k, son)
                    if e < 0:
                        return cift, bosluklar, ampersandlar
                    i = e + len("\\end{" + ic_ad + "}")
                continue
            if nx and nx in _BOSLUK_KARAKTERLERI and derinlik == 0:
                bosluklar.append(i)
            i += 2
            continue
        if c == "{":
            derinlik += 1
        elif c == "}":
            derinlik -= 1
        elif c == "&" and derinlik == 0:
            ampersandlar.append(i)
        i += 1
    return cift, bosluklar, ampersandlar


def _sutun_say(spec: str) -> Optional[int]:
    """array sütun tanımındaki sütun sayısı; çözülemezse None."""
    n = 0
    i = 0
    while i < len(spec):
        c = spec[i]
        if c in " |":
            i += 1
        elif c in "lcrXS":
            n += 1
            i += 1
        elif c in "pmb@!<>":
            j = i + 1
            while j < len(spec) and spec[j] == " ":
                j += 1
            if j >= len(spec) or spec[j] != "{":
                return None
            k = _grup_sonu(spec, j)
            if k < 0:
                return None
            if c in "pmb":
                n += 1
            i = k
        else:
            return None   # "*{3}{c}" gibi yinelemeler, bilinmeyen tür
    return n or None


def _parcalar(bas: int, son: int, bosluklar: Sequence[int]) -> List[Tuple[int, int]]:
    """Gövde [bas, son), ``\\ `` konumlarından parçalara bölünür."""
    out = []
    onceki = bas
    for p in bosluklar:
        out.append((onceki, p))
        onceki = p + 2
    out.append((onceki, son))
    return out


# ---------------------------------------------------------------------------
# 1) Kaçışı yenmiş \begin
# ---------------------------------------------------------------------------

def _kacis_duzenlemeleri(tex: str, rapor: MatematikRaporu
                         ) -> List[Tuple[int, int, str, str]]:
    out = []
    for m in _EGIN_RE.finditer(tex):
        ad = m.group(2)
        if _ortam_sonu(tex, ad, m.end()) < 0:
            rapor.atla("kacis_eslesen_end_yok")
            continue
        son = m.start() + len(m.group(1)) + len("egin")
        out.append((m.start(), son, "\\begin", "kacis_begin"))
    return out


# ---------------------------------------------------------------------------
# 2) Satır ayırıcı
# ---------------------------------------------------------------------------

def _sinir_konumunda_mi(tex: str, yapi_bas: int, yapi_son: int) -> bool:
    """Yapı, büyük işlecin alt/üst sınır grubunun TEK içeriği mi?
    (``\\sum_{ YAPI }``, ``\\max\\limits_{ YAPI }``, ``\\sum^{N}_{ YAPI }``)"""
    if not tex[yapi_son:].lstrip().startswith("}"):
        return False
    return bool(_SINIR_ONCESI_RE.search(tex[:yapi_bas]))


def _ayirici_karar(tex: str, govde_bas: int, govde_son: int,
                   beklenen_amp: Optional[int], yigin: bool,
                   yapi: Tuple[int, int], rapor: MatematikRaporu) -> List[int]:
    """Düzeltilecek ``\\ `` konumları (boş liste = dokunma)."""
    cift, bosluklar, ampersandlar = _govde_tara(tex, govde_bas, govde_son)
    if not bosluklar:
        return []
    if cift:
        rapor.atla("ayirici_karisik")
        return []
    parcalar = _parcalar(govde_bas, govde_son, bosluklar)
    if any(not tex[a:b].strip() for a, b in parcalar):
        rapor.atla("ayirici_bos_parca")
        return []
    if yigin:
        if not _sinir_konumunda_mi(tex, *yapi):
            rapor.atla("ayirici_tek_sutun_sinir_degil")
            return []
        if ampersandlar or not all(_BAGINTI_RE.search(tex[a:b]) for a, b in parcalar):
            rapor.atla("ayirici_baginti_yok")
            return []
        return bosluklar
    sayilar = [sum(1 for p in ampersandlar if a <= p < b) for a, b in parcalar]
    if len(set(sayilar)) != 1 or sayilar[0] < 1 or (
            beklenen_amp is not None and sayilar[0] != beklenen_amp):
        rapor.atla("ayirici_sutun_tutarsiz")
        return []
    return bosluklar


def _ayirici_duzenlemeleri(tex: str, rapor: MatematikRaporu
                           ) -> List[Tuple[int, int, str, str]]:
    konumlar: List[int] = []
    for m in _ORTAM_ACILIS_RE.finditer(tex):
        ad = m.group(1)
        govde_bas = m.end()
        beklenen = SUTUNLU_ORTAMLAR.get(ad)
        yigin = ad == "subarray"
        if ad in ("array", "subarray"):
            j = govde_bas
            while j < len(tex) and tex[j] in _BOSLUK_KARAKTERLERI:
                j += 1
            if tex.startswith("[", j):
                k = tex.find("]", j)
                if k < 0:
                    continue
                j = k + 1
                while j < len(tex) and tex[j] in _BOSLUK_KARAKTERLERI:
                    j += 1
            if j >= len(tex) or tex[j] != "{":
                continue
            k = _grup_sonu(tex, j)
            if k < 0:
                continue
            govde_bas = k
            if ad == "array":
                sutun = _sutun_say(tex[j + 1:k - 1])
                if sutun is None:
                    rapor.atla("ayirici_sutun_tanimi_belirsiz")
                    continue
                yigin = sutun == 1
                beklenen = sutun - 1
        govde_son = _ortam_sonu(tex, ad, govde_bas)
        if govde_son < 0:
            continue
        yapi = (m.start(), govde_son + len("\\end{" + ad + "}"))
        konumlar.extend(_ayirici_karar(tex, govde_bas, govde_son, beklenen,
                                       yigin, yapi, rapor))
    for m in _SUBSTACK_RE.finditer(tex):
        k = _grup_sonu(tex, m.end() - 1)
        if k < 0:
            continue
        konumlar.extend(_ayirici_karar(tex, m.end(), k - 1, None, True,
                                       (m.start(), k), rapor))
    return [(p, p + 1, "\\\\", "satir_ayirici") for p in sorted(set(konumlar))]


# ---------------------------------------------------------------------------
# Uygulama
# ---------------------------------------------------------------------------

def _gecis(md: str, uret, rapor: MatematikRaporu) -> str:
    """Her matematik bölgesine ``uret(tex, rapor)`` düzenlemelerini uygula."""
    duz: List[Tuple[int, int, str, str, int, int]] = []
    for bas, son in matematik_bolgeleri(md):
        tex = md[bas:son]
        for a, b, yeni, tur in uret(tex, rapor):
            duz.append((bas + a, bas + b, yeni, tur, bas, son))
    if not duz:
        return md
    duz.sort()
    parcalar: List[str] = []
    imlec = 0
    for a, b, yeni, tur, bas, son in duz:
        if a < imlec:
            rapor.atla("cakisan_duzenleme")
            continue
        once = md[a:b + 1] if tur == "satir_ayirici" else md[a:b]
        sonra = yeni + md[b] if tur == "satir_ayirici" else yeni
        rapor.degisiklikler.append(MatematikDegisiklik(
            tur, a, b, once, sonra, md.count("\n", 0, a) + 1,
            md[bas:son][:160]))
        parcalar.append(md[imlec:a])
        parcalar.append(yeni)
        imlec = b
    parcalar.append(md[imlec:])
    return "".join(parcalar)


def onar_raporlu(markdown: str) -> Tuple[str, MatematikRaporu]:
    """``onar`` + değişiklik raporu (korpus farksalı ve testler için)."""
    rapor = MatematikRaporu()
    if not markdown or ("egin{" not in markdown and "\\ " not in markdown
                        and "\\\n" not in markdown and "\\\t" not in markdown):
        return markdown, rapor
    md = _gecis(markdown, _kacis_duzenlemeleri, rapor)
    md = _gecis(md, _ayirici_duzenlemeleri, rapor)
    if md is not markdown and not _gorunur_ayni_mi(markdown, md):
        logger.warning("A4: matematik onarımında kayıpsızlık denetimi tutmadı; "
                       "%d düzenleme geri alındı", len(rapor.degisiklikler))
        rapor.atla("kayipsizlik_denetimi")
        rapor.degisiklikler.clear()
        return markdown, rapor
    if rapor.degisiklikler:
        logger.info("A4: Marker matematiği onarıldı %s", rapor.sayim())
    return md, rapor


def _gorunur_ayni_mi(once: str, sonra: str) -> bool:
    """Görünür içerik aynı mı? İki onarım yalnız ters bölü ekler ve
    ``\\x08`` kalıntısını (görünmez) "\\b"ye çevirir: ters bölü, ``\\x08``
    ve "\\begin"in "b"si atılınca iki metin birebir aynı olmalı."""
    def norm(s: str) -> str:
        return s.replace("\\begin", "\\egin").replace("\\", "").replace("\x08", "")
    return norm(once) == norm(sonra)


def onar_raporlu_guvenli(markdown: str) -> Tuple[str, MatematikRaporu]:
    """``onar_raporlu``; hata durumunda Markdown aynen ve boş rapor döner
    (onarım isteğe bağlı bir iyileştirmedir; boru hattını durdurmaz)."""
    try:
        return onar_raporlu(markdown)
    except Exception as exc:  # noqa: BLE001 - onarım boru hattını durdurmaz
        logger.warning("A4: matematik onarımı atlandı (%s): %s",
                       type(exc).__name__, exc, exc_info=True)
        return markdown, MatematikRaporu()


def onar(markdown: str) -> str:
    """Marker matematiğindeki kesin biçim bozukluklarını onar (bkz. modül
    belgesi). Hata durumunda Markdown aynen döner."""
    return onar_raporlu_guvenli(markdown)[0]


# ---------------------------------------------------------------------------
# 3) Matematik doğrulama algılayıcısı (kaynak PDF'in metin katmanı)
# ---------------------------------------------------------------------------
#
# Her matematik bölgesi ($…$ ve $$…$$), PDF'teki karşılığıyla (iki yanlı
# benzersiz bağlamla bulunan bölge: pdf_metin_onarim._matematik_bolgeleri)
# alfasayısal karakter dizisi olarak karşılaştırılır:
# - rakam farkı ("km^3 s^{-2}2": fazladan / eksik / farklı rakam);
# - harf farkı (az sayıda; çoğunu G1c'nin denklem harfi adımı onarır);
# - yeri değişmiş üs (μ³/r ↔ μ/r³): LaTeX'teki üst simge rakamının tabanı ile
#   PDF'te o rakamın geometrik tabanı (solundaki, taban çizgisi bir üst simge
#   kayması kadar aşağıda olan büyük karakter) farklı mı?
# Kesin onarım: yalnız 1'e 1 rakam ikamesi (bkz. dogrula_ve_onar). Geri kalan
# her bulgu kitap klasöründe matematik_supheli.json'a yazılır; metin
# değişmez (kayıpsızlık).

SUPHELI_DOSYA_ADI = "matematik_supheli.json"
# Bölgenin PDF'le "aynı denklem" sayılması için en az bu kadar alfasayısal
# karakter aynen eşleşmeli; fark toplamı en çok DOGRULAMA_EN_COK_FARK olur.
# Daha büyük fark, bölgenin yanlış yere eşlendiğini ya da PDF metin
# katmanının matematiği okunamaz verdiğini gösterir ("bolge_tutmadi").
DOGRULAMA_EN_AZ_ESLESEN = 4
DOGRULAMA_EN_COK_FARK = 3
# Üst simge kayması (taban çizgisi farkı / taban karakter yüksekliği) en az:
# TeX'te kesrin üssü payın çizgisine çok yakındır (ölçüm, astro s. 6:
# 1,6/10,9 = 0,15); G1c'nin satır içi eşiği (UST_SIMGE_KAYMA = 0,18) bunu
# kaçırır, o yüzden ayrı ve daha düşük. Üst sınır G1c'nin EN_BUYUK_KAYMA'sı,
# boy oranı KUCUK_PUNTO_ORANI (pdf_metin_onarim'dan).
US_KAYMA_EN_AZ = 0.1
# Üst simgenin tabanına yatay uzaklığı (taban boyunun katı): bitişik olmalı.
US_TABAN_ARALIGI = 0.6
# Rakam ikamesinde ikamenin iki yanında en az bu kadar karakter aynen
# eşleşmeli (tek fark, bağlamı tutan bir denklemde).
RAKAM_IKAME_BAGLAM = 3
# TeX matematik uzantı yazı tipleri: glifleri metin katmanında harf koduyla
# gelir (ölçüm, astro PDF'i: CMEX10'da kök "r"/"s"/"q"/"p", toplam "X",
# integral "Z", köşeli ayraç "h"/"i"); karşılaştırmaya girmez.
UZANTI_FONT_RE = re.compile(
    r"(?:^|\+)(?:CMEX|LMMathExtension|MTEX|EUEX|MSAM)\w*|STIXSize|Size\d+Sym",
    re.IGNORECASE)

# Metin katmanında harfi/rakamı kendi kodlamasıyla veren simge yazı tipleri
# (ölçüm, 17 Eki: saat kitabında AdvP4C4E74 "=" -> "¼", "+" -> "þ",
# "(" -> "ð"; AdvTir_symb "×" -> "9"; roket kitabında SymbolMT "≥" -> "³",
# "″" -> "²"; NFKC bunları rakama çevirir). G1c'nin güvenilmez yazı tipi
# listesi + Springer'in kendi kodlamalı simge yazı tipleri.
GUVENSIZ_KODLAMA_FONT_RE = re.compile(
    GUVENILMEZ_HARF_FONT_RE.pattern + r"|AdvP[0-9A-F]{4,}|Adv\w*symb", re.IGNORECASE)
# Karşılaştırmada eşdeğer sayılan karakterler: TeX'in \\Delta'sı PDF metin
# katmanında çoğu zaman U+2206 ARTIŞ ("∆"; harf değil) olarak gelir (ölçüm,
# astrodinamik PDF'i).
_ATOM_ESDEGER = {"∆": "Δ", "Ω": "Ω", "∏": "Π"}
# Farklı bölgede sıra benzerliği (difflib oranı) bundan düşükse metin
# katmanının okuma sırası bozuktur (ölçüm, roket kitabı MathType
# denklemleri: 0,3–0,6; TeX PDF'lerinde farklı bölgeler 0,9 üstü).
DOGRULAMA_SIRA_ORANI = 0.75
# Bölge dışında kalan parçanın aranacağı çevre (bölge kutusu yüksekliğinin katı).
KOMSU_PAYI = 1.5
# Görünür harf veren komutlar (karşılaştırma için).
_KOMUT_HARFI = {
    "hbar": "ℏ", "ell": "ℓ", "aleph": "ℵ", "imath": "ı", "jmath": "ȷ",
}
# İçindeki metin olduğu gibi görünen komutlar (grup içeriği harf harf).
_METIN_KOMUTLARI = frozenset((
    "text", "textrm", "textit", "textbf", "textsf", "texttt", "mathrm",
    "mathit", "mathbf", "mathsf", "mathtt", "operatorname", "mbox", "hbox",
    "textnormal"))
# Argümanı görünmeyen komutlar (grup atlanır).
# Sütun tanımı alan ortamlar (tanım harfleri görünmez: "{ccc}").
_SUTUN_TANIMLI = frozenset(("array", "subarray", "tabular", "tabular*"))
_GORUNMEZ_ARGUMANLI = frozenset(("label", "hspace", "vspace", "phantom",
                                 "hphantom", "vphantom", "color", "ref",
                                 "eqref", "begin", "end"))


@dataclass
class _Atom:
    ch: str                 # normalleştirilmiş karakter
    ofset: int              # tex içi ofset (komuttan gelen harf: -1)
    us: bool = False        # üst simge içinde mi
    taban: int = -1         # üst simgeyse tabanının atom indeksi (-1: yok/grup)


def _latex_atomlari(tex: str) -> List[_Atom]:
    """LaTeX'teki görünür alfasayısal karakterler, sırayla; üst simgelerin
    tabanı (yalnız tek karakterlik taban: ``\\mu^3``, ``r^{3}``)."""
    from latex_pipeline.pdf_metin_onarim import (
        _LATEX_FONKSIYON, _LATEX_YUNAN, _norm_karakter)
    atomlar: List[_Atom] = []

    def ekle(c: str, ofset: int, us: bool, taban: int) -> None:
        for ch in _norm_karakter(c) or "":
            ch = _ATOM_ESDEGER.get(ch, ch)
            if ch.isalnum():
                atomlar.append(_Atom(ch, ofset, us, taban))

    def coz(i: int, son: int, us: bool) -> None:
        """tex[i:son] aralığını çöz."""
        son_atom = -1        # son tek karakterlik atom (üst simge tabanı adayı)
        while i < son:
            c = tex[i]
            if c == "\\":
                m = _KOMUT_RE.match(tex, i, son)
                if not m:
                    i += 2
                    son_atom = -1
                    continue
                ad = m.group(1)
                i = m.end()
                if ad in _LATEX_YUNAN or ad in _KOMUT_HARFI:
                    ekle(_LATEX_YUNAN.get(ad) or _KOMUT_HARFI[ad], -1, us, -1)
                    son_atom = len(atomlar) - 1
                    continue
                if ad in _LATEX_FONKSIYON:
                    for ch in ad:
                        ekle(ch, -1, us, -1)
                    son_atom = -1
                    continue
                j = i
                while j < son and tex[j] == " ":
                    j += 1
                if ad in _GORUNMEZ_ARGUMANLI and j < son and tex[j] == "{":
                    k = _grup_sonu(tex, j, son)
                    k = k if k > 0 else son
                    if ad == "begin" and tex[j + 1:k - 1] in _SUTUN_TANIMLI:
                        # "\begin{array}[t]{ccc}": konum ve sütun tanımı görünmez.
                        while k < son and tex[k] == " ":
                            k += 1
                        if k < son and tex[k] == "[":
                            kk = tex.find("]", k, son)
                            k = kk + 1 if kk > 0 else k
                        while k < son and tex[k] == " ":
                            k += 1
                        if k < son and tex[k] == "{":
                            kk = _grup_sonu(tex, k, son)
                            k = kk if kk > 0 else son
                    i = k
                    son_atom = -1
                    continue
                if ad in _METIN_KOMUTLARI and j < son and tex[j] == "{":
                    k = _grup_sonu(tex, j, son)
                    k = k if k > 0 else son
                    bas_atom = len(atomlar)
                    coz(j + 1, k - 1, us)
                    son_atom = bas_atom if len(atomlar) == bas_atom + 1 else -1
                    i = k
                    continue
                son_atom = -1
                continue
            if c in "^_":
                taban = son_atom
                i += 1
                while i < son and tex[i] == " ":
                    i += 1
                if i >= son:
                    break
                ust = us or c == "^"
                if tex[i] == "{":
                    k = _grup_sonu(tex, i, son)
                    k = k if k > 0 else son
                    bas_atom = len(atomlar)
                    coz(i + 1, k - 1, ust)
                    i = k
                elif tex[i] == "\\":
                    m = _KOMUT_RE.match(tex, i, son)
                    k = m.end() if m else i + 2
                    bas_atom = len(atomlar)
                    coz(i, k, ust)
                    i = k
                else:
                    bas_atom = len(atomlar)
                    ekle(tex[i], i, ust, -1)
                    i += 1
                if c == "^":
                    # İç içe üssün kendi tabanı korunur ("e^{-t^2}": 2'nin tabanı t).
                    for a in atomlar[bas_atom:]:
                        if a.taban < 0:
                            a.taban = taban
                # Simgeden sonra taban adayı yok ("x^2^3" geçersiz zaten).
                son_atom = -1
                continue
            if c == "{":
                k = _grup_sonu(tex, i, son)
                k = k if k > 0 else son
                bas_atom = len(atomlar)
                coz(i + 1, k - 1, us)
                # "{r}^3": tek karakterlik grup taban olabilir; "{\frac..}^3" olamaz.
                son_atom = bas_atom if len(atomlar) == bas_atom + 1 else -1
                i = k
                continue
            if c.isalnum():
                ekle(c, i, us, -1)
                son_atom = len(atomlar) - 1
            elif not c.isspace():
                son_atom = -1
            i += 1

    coz(0, len(tex), False)
    return atomlar


def _pdf_atomlari(pdf, a: int, b: int) -> List[Tuple[str, int]]:
    """PDF norm bölgesi [a, b) içindeki alfasayısal karakterler: (ch, ham k).
    Matematik uzantı yazı tipindeki karakterler (CMEX: kök "r"/"s", toplam
    "X", integral "Z", büyük ayraç "h"/"i") harf değildir; atılır."""
    out = []
    for t in range(a, b):
        ch = _ATOM_ESDEGER.get(pdf.norm[t], pdf.norm[t])
        k = pdf.kaynak[t]
        if ch.isalnum() and not UZANTI_FONT_RE.search(pdf.font[k]):
            out.append((ch, k))
    return out


def _geometrik_taban(pdf, k: int, adaylar: Sequence[int]) -> Optional[int]:
    """PDF karakteri k bir üst simgeyse geometrik tabanı (adaylar içinden):
    k'nin solunda bitişik, k'den belirgin büyük ve taban çizgisi k'ninkinden
    bir üst simge kayması kadar aşağıda olan karakter. Yoksa None."""
    hk = pdf.y1[k] - pdf.y0[k]
    en_iyi = None
    for t in adaylar:
        if t == k or pdf.sayfa[t] != pdf.sayfa[k]:
            continue
        ht = pdf.y1[t] - pdf.y0[t]
        if ht <= 0 or hk > KUCUK_PUNTO_ORANI * ht:
            continue
        kayma = (pdf.oy[t] - pdf.oy[k]) / ht
        if not US_KAYMA_EN_AZ <= kayma <= EN_BUYUK_KAYMA:
            continue
        aralik = pdf.x0[k] - pdf.x1[t]
        if not -US_TABAN_ARALIGI * ht <= aralik <= US_TABAN_ARALIGI * ht:
            continue
        if en_iyi is None or abs(aralik) < en_iyi[0]:
            en_iyi = (abs(aralik), t)
    return None if en_iyi is None else en_iyi[1]


@dataclass
class MatematikSupheli:
    tur: str            # "rakam_farki" | "harf_farki" | "us_yeri_farkli"
    sayfa: int          # PDF sayfası (1 tabanlı)
    satir: int          # Markdown satırı (1 tabanlı)
    marker: str         # Marker'ın matematiği (LaTeX)
    pdf: str            # PDF metin katmanındaki karşılığı (ham karakterler)
    ayrinti: str

    def sozluk(self) -> Dict[str, object]:
        return {"tur": self.tur, "sayfa": self.sayfa, "satir": self.satir,
                "marker": self.marker, "pdf": self.pdf, "ayrinti": self.ayrinti}


@dataclass
class DogrulamaRaporu:
    pdf_var: bool = False
    denetlenen: int = 0           # PDF'te bölgesi bulunan matematik
    tutan: int = 0                # PDF'le alfasayısal olarak birebir aynı
    supheliler: List[MatematikSupheli] = field(default_factory=list)
    onarimlar: List[MatematikDegisiklik] = field(default_factory=list)
    atlanan: Dict[str, int] = field(default_factory=dict)

    def atla(self, neden: str) -> None:
        self.atlanan[neden] = self.atlanan.get(neden, 0) + 1

    def sayim(self) -> Dict[str, int]:
        s: Dict[str, int] = {}
        for x in self.supheliler:
            s[x.tur] = s.get(x.tur, 0) + 1
        for d in self.onarimlar:
            s[d.tur] = s.get(d.tur, 0) + 1
        return s


def _pdf_metni(pdf, a: int, b: int) -> str:
    if b <= a:
        return ""
    k0, k1 = pdf.kaynak[a], pdf.kaynak[b - 1]
    return "".join(pdf.ch[k0:k1 + 1]).strip()


def _atom_suz(la: List[_Atom], kosul) -> List[_Atom]:
    """Atomları süz; üst simge taban indekslerini yeni listeye göre eşle."""
    yeni_indeks: Dict[int, int] = {}
    out: List[_Atom] = []
    for i, a in enumerate(la):
        if kosul(a):
            yeni_indeks[i] = len(out)
            out.append(_Atom(a.ch, a.ofset, a.us, a.taban))
    for a in out:
        a.taban = yeni_indeks.get(a.taban, -1)
    return out


def _komsuda_var_mi(pdf, pa: int, pb: int, eksik) -> bool:
    """PDF bölgesinde olmayan karakterlerin hepsi bölgenin hemen çevresinde
    (aynı sayfa, bölgenin kutusu bir satır boyu genişletilmiş) var mı?
    Satır içi kesrin paydası, yığılı sınır gibi parçalar MuPDF'te ayrı satıra
    düşüp bölgenin dışında kalabilir: bu bir okuma hatası değildir."""
    from collections import Counter
    if pb <= pa:
        return False
    ks = sorted({pdf.kaynak[t] for t in range(pa, pb)})
    sayfa = pdf.sayfa[ks[0]]
    x0 = min(pdf.x0[k] for k in ks)
    x1 = max(pdf.x1[k] for k in ks)
    y0 = min(pdf.y0[k] for k in ks)
    y1 = max(pdf.y1[k] for k in ks)
    boy = max(y1 - y0, 1.0)
    pay = KOMSU_PAYI * boy
    kume = set(ks)
    bulunan: Counter = Counter()
    k = ks[0]
    while k > 0 and pdf.sayfa[k - 1] == sayfa:
        k -= 1
    while k < len(pdf.ch) and pdf.sayfa[k] == sayfa:
        if k not in kume and x0 - pay <= pdf.x0[k] and pdf.x1[k] <= x1 + pay \
                and y0 - pay <= pdf.y0[k] and pdf.y1[k] <= y1 + pay:
            for ch in pmo_norm(pdf.ch[k]):
                bulunan[_ATOM_ESDEGER.get(ch, ch)] += 1
        k += 1
    return all(bulunan[c] >= n for c, n in eksik.items())


def pmo_norm(c: str) -> str:
    from latex_pipeline.pdf_metin_onarim import _norm_karakter
    return _norm_karakter(c) or ""


def _sayim_metni(c) -> str:
    return "".join(ch * n for ch, n in sorted(c.items()))


def _bolge_denetle(md: str, bas: int, son: int, pa: int, pb: int, pdf,
                   rapor: DogrulamaRaporu,
                   ikameler: List[Tuple[int, int, str, MatematikDegisiklik]]) -> None:
    """Bir matematik bölgesini PDF karşılığıyla karşılaştır.

    İçerik karşılaştırması ÇOKLU KÜMEyledir: alt+üst simgeli karakterde
    (``r_c^2``) PDF'in okuma sırası LaTeX'inkinden farklıdır (r, 2, c), sıra
    farkı içerik farkı değildir. Sıra hizalaması (difflib) yalnız 1'e 1 rakam
    ikamesinin yerini ve üst simgenin karşılığını bulmak için kullanılır."""
    import difflib
    from collections import Counter
    sinir = 2 if md.startswith("$$", bas) else 1
    tex = md[bas + sinir:son - sinir]
    la = _latex_atomlari(tex)
    pa_ = _pdf_atomlari(pdf, pa, pb)
    guvensiz = any(GUVENSIZ_KODLAMA_FONT_RE.search(pdf.font[pdf.kaynak[t]])
                   for t in range(pa, pb))
    if guvensiz:
        # Kendi kodlamalı simge yazı tipi (SymbolMT: ρ -> "r", ≥ -> "³";
        # Springer AdvP…: "=" -> "¼", "+" -> "þ", "(" -> "ð"; AdvTir_symb:
        # "×" -> "9"): bölgede harf karşılaştırılamaz; rakamlar, o yazı
        # tiplerinden gelenler atılarak karşılaştırılır.
        la = _atom_suz(la, lambda x: x.ch.isdigit())
        pa_ = [x for x in pa_ if x[0].isdigit()
               and not GUVENSIZ_KODLAMA_FONT_RE.search(pdf.font[x[1]])]
        rapor.atla("guvensiz_kodlama_yalniz_rakam")
    if not la or not pa_:
        rapor.atla("bos_bolge")
        return
    rapor.denetlenen += 1
    lc, pc = Counter(x.ch for x in la), Counter(x[0] for x in pa_)
    marker_fazla, pdf_fazla = lc - pc, pc - lc
    ortak = sum((lc & pc).values())
    fark = sum(marker_fazla.values()) + sum(pdf_fazla.values())
    sayfa = pdf.sayfa[pa_[0][1]] + 1
    satir = md.count("\n", 0, bas) + 1
    if fark and (ortak < DOGRULAMA_EN_AZ_ESLESEN or fark > DOGRULAMA_EN_COK_FARK):
        rapor.atla("bolge_tutmadi")
        return
    if marker_fazla and not pdf_fazla and _komsuda_var_mi(pdf, pa, pb, marker_fazla):
        rapor.atla("pdf_komsuda_var")
        rapor.tutan += 1
        return
    sm = difflib.SequenceMatcher(None, [x.ch for x in la], [x[0] for x in pa_],
                                 autojunk=False)
    ops = sm.get_opcodes()
    if fark and sm.ratio() < DOGRULAMA_SIRA_ORANI:
        # Metin katmanının okuma sırası bozuk (MathType denklemleri: harfler
        # satır satır, sırasız): fark güvenilir değil.
        rapor.atla("pdf_sira_bozuk")
        return

    def supheli(tur: str, ayrinti: str) -> None:
        rapor.supheliler.append(MatematikSupheli(
            tur, sayfa, satir, tex.strip()[:400], _pdf_metni(pdf, pa, pb)[:400], ayrinti))

    if not fark:
        rapor.tutan += 1
    else:
        mr = Counter({c: n for c, n in marker_fazla.items() if c.isdigit()})
        pr = Counter({c: n for c, n in pdf_fazla.items() if c.isdigit()})
        mh = Counter({c: n for c, n in marker_fazla.items() if not c.isdigit()})
        ph = Counter({c: n for c, n in pdf_fazla.items() if not c.isdigit()})
        ikame = None
        if not mh and not ph and sum(mr.values()) == 1 and sum(pr.values()) == 1:
            # 1'e 1 rakam ikamesi ("6.678" / PDF "6.673"): sıra hizalamasında
            # tek fark, iki yanında RAKAM_IKAME_BAGLAM eşleşen karakter.
            farklar = [op for op in ops if op[0] != "equal"]
            if len(farklar) == 1 and farklar[0][0] == "replace":
                _, i1, i2, j1, j2 = farklar[0]
                sol = sum(o[2] - o[1] for o in ops if o[0] == "equal" and o[2] <= i1)
                sag = sum(o[2] - o[1] for o in ops if o[0] == "equal" and o[1] >= i2)
                if i2 - i1 == 1 and j2 - j1 == 1 and min(sol, sag) >= RAKAM_IKAME_BAGLAM:
                    atom, k = la[i1], pa_[j1][1]
                    if atom.ofset >= 0 and not GUVENILMEZ_HARF_FONT_RE.search(pdf.font[k]):
                        o = bas + sinir + atom.ofset
                        if md[o] == atom.ch:
                            ikame = (o, o + 1, pa_[j1][0], MatematikDegisiklik(
                                "denklem_rakam", o, o + 1, atom.ch, pa_[j1][0],
                                satir, f"s. {sayfa}: {tex.strip()[:120]}"))
        if ikame is not None:
            ikameler.append(ikame)
        else:
            if mr or pr:
                supheli("rakam_farki",
                        f"Marker'da fazla '{_sayim_metni(mr)}', "
                        f"PDF'te fazla '{_sayim_metni(pr)}'")
            if mh or ph:
                supheli("harf_farki",
                        f"Marker'da fazla '{_sayim_metni(mh)}', "
                        f"PDF'te fazla '{_sayim_metni(ph)}'")

    if guvensiz:
        return   # karakter kimliği güvenilmez: üs tabanı karşılaştırılmaz
    # Yeri değişmiş üs: eşleşen bloklarda LaTeX üst simge rakamı ile tabanı.
    eslesme: Dict[int, int] = {}
    for tur, i1, i2, j1, j2 in ops:
        if tur == "equal":
            for d in range(i2 - i1):
                eslesme[i1 + d] = j1 + d
    adaylar = [k for _, k in pa_]

    def esle(i: int) -> Optional[int]:
        """LaTeX atomu i'nin PDF karşılığı: karakter bölgede iki yanda da
        TEK ise doğrudan (sıra farkına dayanıklı: PDF "a 3 b" / LaTeX
        "a b 3"), değilse sıra hizalamasından."""
        ch = la[i].ch
        if lc[ch] == 1 and pc[ch] == 1:
            return next(j for j, x in enumerate(pa_) if x[0] == ch)
        return eslesme.get(i)

    for i, atom in enumerate(la):
        if not (atom.us and atom.ch.isdigit()) or atom.taban < 0:
            continue
        j_us, j_taban = esle(i), esle(atom.taban)
        if j_us is None or j_taban is None:
            continue
        k_us = pa_[j_us][1]
        k_taban = pa_[j_taban][1]
        k_geo = _geometrik_taban(pdf, k_us, adaylar)
        if k_geo is None:
            rapor.atla("us_tabani_belirsiz")
            continue
        if k_geo != k_taban:
            supheli("us_yeri_farkli",
                    f"üs '{atom.ch}': Marker'da tabanı '{la[atom.taban].ch}', "
                    f"PDF'te '{pdf.ch[k_geo]}'")


def dogrula_raporlu(markdown: str, pdf_path: Optional[str]
                    ) -> Tuple[str, DogrulamaRaporu]:
    """Matematiği PDF metin katmanıyla karşılaştır; kesin rakam ikamelerini
    onar, geri kalan farkları şüpheli olarak raporla. PDF yoksa / açılamıyorsa
    / metinsizse Markdown aynen ve boş rapor döner."""
    from pathlib import Path
    from latex_pipeline import pdf_metin_onarim as pmo
    rapor = DogrulamaRaporu()
    if not markdown or not pdf_path or "$" not in markdown:
        return markdown, rapor
    p = Path(str(pdf_path))
    if p.suffix.lower() != ".pdf" or not p.is_file():
        return markdown, rapor
    pdf = pmo._pdf_akisi_kur(str(p))
    if pdf is None:
        return markdown, rapor
    rapor.pdf_var = True
    ak = pmo._md_akisi_kur(markdown)
    ikameler: List[Tuple[int, int, str, MatematikDegisiklik]] = []
    for bas, son, pa, pb in pmo._matematik_bolgeleri(pdf, ak, markdown):
        _bolge_denetle(markdown, bas, son, pa, pb, pdf, rapor, ikameler)
    if not ikameler:
        return markdown, rapor
    ikameler.sort(key=lambda x: x[0])
    parcalar: List[str] = []
    imlec = 0
    for a, b, yeni, deg in ikameler:
        if a < imlec:
            continue
        parcalar.append(markdown[imlec:a])
        parcalar.append(yeni)
        imlec = b
        rapor.onarimlar.append(deg)
    parcalar.append(markdown[imlec:])
    return "".join(parcalar), rapor


def supheli_yaz(rapor: DogrulamaRaporu, klasor) -> Optional[str]:
    """Şüpheli listesini kitap klasörüne yaz (``matematik_supheli.json``).
    Klasör yoksa yazılmaz. Liste boşsa da yazılır (önceki koşunun bayat
    dosyası kalmasın)."""
    import json
    from pathlib import Path
    if not klasor:
        return None
    k = Path(str(klasor))
    if not k.is_dir():
        return None
    yol = k / SUPHELI_DOSYA_ADI
    veri = {
        "aciklama": ("Marker matematiğinin kaynak PDF metin katmanıyla "
                     "karşılaştırması (A4). Metin değiştirilmedi; her kayıt "
                     "elle bakılması gereken bir farktır."),
        "denetlenen": rapor.denetlenen,
        "tutan": rapor.tutan,
        "onarilan": [{"tur": d.tur, "satir": d.satir, "once": d.once,
                      "sonra": d.sonra, "baglam": d.baglam} for d in rapor.onarimlar],
        "supheliler": [s.sozluk() for s in rapor.supheliler],
        "atlanan": rapor.atlanan,
    }
    yol.write_text(json.dumps(veri, ensure_ascii=False, indent=1), encoding="utf-8")
    return str(yol)


def dogrula_raporlu_guvenli(markdown: str, pdf_path: Optional[str]
                            ) -> Tuple[str, DogrulamaRaporu]:
    """``dogrula_raporlu``; hata durumunda Markdown aynen ve boş rapor."""
    try:
        return dogrula_raporlu(markdown, pdf_path)
    except Exception as exc:  # noqa: BLE001 - doğrulama boru hattını durdurmaz
        logger.warning("A4: matematik doğrulaması atlandı (%s): %s",
                       type(exc).__name__, exc, exc_info=True)
        return markdown, DogrulamaRaporu()


def kitap_klasoru(pdf_path: Optional[str], output_dir: Optional[str]) -> Optional[str]:
    """Şüpheli dosyasının yazılacağı kitap klasörü: çıktı klasörü kaynak
    PDF'in (source_book.pdf) klasörüyse o; değilse None (testlerde ya da
    başka bir çağrıda rastgele bir klasöre dosya bırakılmaz)."""
    from pathlib import Path
    if not pdf_path or not output_dir:
        return None
    try:
        pdf_klasoru = Path(str(pdf_path)).resolve().parent
        cikti = Path(str(output_dir)).resolve()
    except OSError:
        return None
    return str(cikti) if cikti == pdf_klasoru and cikti.is_dir() else None
