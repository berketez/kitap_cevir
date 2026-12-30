# -*- coding: utf-8 -*-
"""Kod çitindeki düzyazı alıntının kalın/italik vurgusu.

6 Ekim 2026. Marker kaynaktaki eş aralıklı DÜZYAZI alıntıları (ajan akıl
yürütmesi, CoT) kod çiti (```) olarak yazar ve kutudaki vurguyu düşürür:
eş aralıklı alıntı kutusunda kalın dizilmiş kesitler (yazı tipinin kalın
biçimi, ör. "...Mono-Bold") ve tümüyle italik dizilmiş kutular (italik
biçimi) düz metne iner. Dönüştürücü çiti ``lstlisting`` yapıyordu; şablonda
lstlisting fancyvrb Verbatim'idir, içinde ``\\textbf`` çalışmaz. Sanitizer
(G3a-2) düzyazı kutusunu ancak derlemede alıntıya çeviriyordu; vurgu bilgisi
orada yoktu.
``vurgu_onarim`` eş aralıklı yazı tiplerini ve kod bloklarını bilerek atlar.

Bu modül:

- kod çitinin HAM içeriğini kaynak PDF'in karakter akışıyla
  (``pdf_metin_onarim``) hizalar; içerik PDF'te benzersiz (ya da her
  geçtiği yerde aynı vurguyla) bulunmalıdır;
- PDF yazı tipi adından (``vurgu_onarim``'ın kalın/italik ölçütleriyle;
  eş aralıklı yazı tipleri DAHİL) kalın/italik koşuları çıkarır;
- düzyazı çiti için (dil seçeneksiz + ``sanitizer.listing_is_prose``)
  doğrudan sanitizer'ın alıntı biçimini (``listing_to_quote``) üretir,
  koşular ``\\textbf{}`` / ``\\textit{}`` olur; kutu önceki paragrafın yarım
  cümlesini sürdürüyorsa (``listing_continues_paragraph``)
  paragrafa eklenecek metni üretir.

Böylece EXPORT.tex'te alıntı temiz LaTeX'tir: çevirmen (yapay zekâ ya da
yerel model) metni çevirir, vurgu komutunu korur; derlemede sanitizer'ın
dönüştüreceği lstlisting kalmaz.

Kayıpsızlık: metin eklenmez, silinmez, sırası değişmez; yalnız vurgu komutu
eklenir. Her çıktının vurgu komutları çıkarılmış hâli, sanitizer'ın aynı
içerikten ürettiği metinle (``listing_to_quote`` / paragrafa bağlama metni)
BİREBİR karşılaştırılır; tutmazsa vurgusuz biçim döner. Belirsiz her
durumda (içerik PDF'te yok, farklı vurguyla birden çok yerde, eşleşme oranı
düşük) vurgu eklenmez.

Gerçek kod Verbatim kalır ve EXPORT.tex'te HARFİ HARFİNE durur: çevirmen kod
bloğunda vurgu işareti görmez. Kaynakta kalın/italik dizilmiş parçalar
yalnız derlenecek belgede, temizleyiciden sonra uygulanır
(:func:`derleme_vurgusu`); konumlar o anda kaynak gövde ile kaynak PDF'ten
hesaplanır, ara dosya tutulmaz (bayatlayacak bir şey yoktur, eski kitaplar da
vurguyu alır). Bir satırın vurgusu, metni kaynaktakiyle aynıysa basılır.

Sözleşme: ``duzyazi_kod_blogu(kod, pdf_yolu, onceki, rapor)`` ->
``None`` (düzyazı değil: dönüştürücü lstlisting basar) ya da
``(latex, paragrafa_bagla)``.
"""
from __future__ import annotations

import difflib
import logging
import os
import re
from collections import Counter
from dataclasses import dataclass, field
from typing import Dict, List, Optional, Sequence, Tuple

from latex_pipeline import pdf_metin_onarim as pmo
from latex_pipeline import vurgu_onarim as vo
from latex_pipeline.sanitizer import (
    _CODE_ACTIVE_OPTION_RE,
    _CODE_ANY_RE,
    _CODE_OPTIONS_RE,
    _escape_quote_text,
    listing_continues_paragraph,
    listing_is_prose,
    listing_to_quote,
)

logger = logging.getLogger(__name__)

# Koşu en az bu kadar harf taşır (vurgu onarımıyla aynı ölçüt): tek başına
# kalın üç nokta ya da tırnak vurgu sayılmaz.
KOSU_EN_AZ_HARF = vo.KOSU_EN_AZ_HARF
# İçeriğin normalleştirilmiş hâli en az bu uzunlukta olmalı (bağlam
# eşlemesinin en kısa bağlamı): daha kısası PDF'te benzersiz bulunamaz.
EN_KISA_ICERIK = pmo.EN_KISA_BAGLAM
# Tam eşleşme yoksa (kutu sayfa sonunda bölünmüş — akışta araya dipnot,
# sayfa numarası, üst bilgi girer — ya da Marker bir karakteri farklı
# okumuş) içerik, PDF'te benzersiz geçen çapa parçalarıyla bulunan pencerede
# karakter karakter hizalanır. Çapa uzunluğu: bağlam eşlemesinin en geniş
# penceresi (pdf_metin_onarim.BAGLAM_PENCERELERI, 24 + 24) düzeyinde.
CAPA_UZUNLUGU = 24
# Hizalamada içerik karakterlerinin en az bu oranı PDF'te karşılık bulmalı.
ESLESME_ORANI = 0.9
# Bundan kısa ortak bloklar hizalamada sayılmaz (pencerenin araya giren
# kısmındaki tek tük harf rastlantısı vurgu taşımasın).
HIZALAMA_EN_KISA_BLOK = 3
# Pencere: çapaların kapsadığı aralık + iki yanda bu kadar karakter pay.
PENCERE_PAYI = 64
# Pencere en çok içeriğin bu katı (+ paylar) olabilir: sayfa sonundaki
# dipnotlar araya girebilir, ama sınırsız pencere yanlış yere hizalar.
PENCERE_EN_COK_KAT = 4
# Aynı içerik PDF'te bundan çok yerde geçiyorsa belirsiz sayılır.
EN_COK_TEKRAR = 4
# Yaklaşık hizalama bundan uzun içerikte denenmez (karakter karakter
# hizalama içerik x pencere ölçeğinde büyür; ölçüm: 6000 normalleştirilmiş
# karakter + dört katı pencere ~0,8 sn). Düzyazı kod çitleri kısa
# alıntılardır; uzun içerikte yalnız tam eşleşme aranır.
YAKLASIK_EN_UZUN = 6000
# Koşunun uçlarındaki tırnak işaretleri koşunun dışında kalır ('“\textbf{X}'):
# elle onarılmış altın referansların biçimi; dönüştürücünün eş aralıklı
# parça kuralıyla aynı küme (converter._MONO_EDGE_QUOTES).
UC_TIRNAKLARI = "\"'“”‘’«»„"

ITALIK, KALIN = 1, 2
_ACILIS = {ITALIK: "\\textit{", KALIN: "\\textbf{", ITALIK | KALIN: "\\textbf{\\textit{"}
_KAPANIS = {ITALIK: "}", KALIN: "}", ITALIK | KALIN: "}}"}
_TUR = {ITALIK: "italik", KALIN: "kalin", ITALIK | KALIN: "kalin_italik"}


@dataclass
class KodVurguRaporu:
    """Dönüştürücü başına sayaç (tanı ve korpus denetimi için)."""
    sayac: Dict[str, int] = field(default_factory=dict)
    ornekler: List[str] = field(default_factory=list)

    def say(self, ad: str, ornek: str = "") -> None:
        self.sayac[ad] = self.sayac.get(ad, 0) + 1
        if ornek and len(self.ornekler) < 40:
            self.ornekler.append(f"{ad}: {ornek[:70]}")


# ---------------------------------------------------------------------------
# PDF yazı tipi -> vurgu
# ---------------------------------------------------------------------------

def pdf_stili(font: str) -> int:
    """Yazı tipi adından vurgu: 0 düz, 1 italik, 2 kalın, 3 ikisi; -1
    matematik/simge ya da adsız yazı tipi.

    ``vurgu_onarim.font_stili`` ile aynı ad ölçütü (aynı düzenli ifadeler);
    tek fark eş aralıklı yazı tiplerinin DAHİL olması: kod kutusunun yazı
    tipi zaten eş aralıklıdır (ör. Courier-Bold, ...Mono-Bold).
    """
    f = (font or "").rsplit("+", 1)[-1]
    f = re.sub(r"-Identity-[HV]$", "", f)
    f = re.sub(r"\d+$", "", f)
    if not f or vo._MATEMATIK_FONT_RE.search(f):
        return -1
    f = re.sub(r"(?:MT|PS|Std|LT)$", "", f)
    stil = 0
    if vo._ITALIK_FONT_RE.search(f):
        stil |= ITALIK
    if vo._KALIN_FONT_RE.search(f):
        stil |= KALIN
    return stil


# ---------------------------------------------------------------------------
# Hizalama
# ---------------------------------------------------------------------------

def _kod_normu(kod: str) -> Tuple[str, List[int]]:
    """İçeriğin karşılaştırma biçimi (pdf_metin_onarim ile aynı
    normalleştirme) ve her norm karakterinin içerikteki ofseti."""
    norm: List[str] = []
    ofset: List[int] = []
    for o, c in enumerate(kod):
        for ch in pmo._norm_karakter(c):
            norm.append(ch)
            ofset.append(o)
    return "".join(norm), ofset


def _stil_dizisi(pdf: "pmo._PdfAkis", konumlar: Sequence[Optional[int]],
                 onbellek: Dict[str, int]) -> List[int]:
    out: List[int] = []
    for p in konumlar:
        if p is None:
            out.append(-1)
            continue
        font = pdf.font[pdf.kaynak[p]]
        st = onbellek.get(font)
        if st is None:
            st = onbellek[font] = pdf_stili(font)
        out.append(st)
    return out


def _tam_eslesme(cn: str, pdf: "pmo._PdfAkis", onbellek: Dict[str, int]
                 ) -> Tuple[Optional[List[Optional[int]]], str]:
    """İçerik PDF akışında aynen geçiyorsa her norm karakterinin PDF norm
    konumu (birden çok yerde aynı stille geçiyorsa ilk yer)."""
    yerler: List[int] = []
    j = pdf.norm.find(cn)
    while j >= 0 and len(yerler) <= EN_COK_TEKRAR:
        yerler.append(j)
        j = pdf.norm.find(cn, j + 1)
    if not yerler:
        return None, "tam_yok"
    if len(yerler) > EN_COK_TEKRAR:
        return None, "belirsiz"
    n = len(cn)
    stiller = [_stil_dizisi(pdf, range(y, y + n), onbellek) for y in yerler]
    if any(s != stiller[0] for s in stiller[1:]):
        return None, "belirsiz"   # aynı metin farklı vurguyla birden çok yerde
    return list(range(yerler[0], yerler[0] + n)), "tam"


def _yaklasik_eslesme(cn: str, pdf: "pmo._PdfAkis"
                      ) -> Tuple[Optional[List[Optional[int]]], str]:
    """Benzersiz çapalarla pencere bul, pencerede karakter karakter hizala."""
    n = len(cn)
    if n > YAKLASIK_EN_UZUN:
        return None, "uzun"
    k = min(CAPA_UZUNLUGU, n)
    capalar: List[Tuple[int, int]] = []   # (içerik ofseti, PDF norm konumu)
    for bas in sorted({0, n // 4, n // 2, (3 * n) // 4, n - k}):
        if bas < 0 or bas + k > n:
            continue
        parca = cn[bas:bas + k]
        p = pdf.norm.find(parca)
        if p < 0 or pdf.norm.find(parca, p + 1) >= 0:
            continue
        capalar.append((bas, p))
    if not capalar:
        return None, "bulunamadi"
    # Çapalar içerik sırasıyla PDF'te de ilerlemeli (yoksa farklı yerler).
    if any(b[1] <= a[1] for a, b in zip(capalar, capalar[1:])):
        return None, "belirsiz"
    w0 = max(0, capalar[0][1] - capalar[0][0] - PENCERE_PAYI)
    w1 = min(len(pdf.norm), capalar[-1][1] + (n - capalar[-1][0]) + PENCERE_PAYI)
    if w1 - w0 > PENCERE_EN_COK_KAT * n + 2 * PENCERE_PAYI:
        return None, "pencere_genis"
    sm = difflib.SequenceMatcher(None, cn, pdf.norm[w0:w1], autojunk=False)
    konum: List[Optional[int]] = [None] * n
    toplam = 0
    for a, b, boy in sm.get_matching_blocks():
        if boy < HIZALAMA_EN_KISA_BLOK:
            continue
        for t in range(boy):
            konum[a + t] = w0 + b + t
        toplam += boy
    if toplam < ESLESME_ORANI * n:
        return None, "eslesme_dusuk"
    return konum, "yaklasik"


def vurgu_kosulari(kod: str, pdf: Optional["pmo._PdfAkis"]
                   ) -> Tuple[List[Tuple[int, int, int]], str]:
    """İçerikteki vurgu koşuları [(baş, son, stil)] (içerik ofseti, son
    hariç) ve eşleşme durumu (tam / yaklasik / pdf_yok / kisa / uzun /
    bulunamadi / belirsiz / pencere_genis / eslesme_dusuk)."""
    if pdf is None:
        return [], "pdf_yok"
    cn, ofset = _kod_normu(kod)
    if len(cn) < EN_KISA_ICERIK:
        return [], "kisa"
    onbellek: Dict[str, int] = {}
    konumlar, durum = _tam_eslesme(cn, pdf, onbellek)
    if konumlar is None and durum == "tam_yok":
        konumlar, durum = _yaklasik_eslesme(cn, pdf)
    if konumlar is None:
        return [], durum
    stiller = _stil_dizisi(pdf, konumlar, onbellek)
    # Karakter stili: içerik karakterinin bütün norm karakterleri aynı
    # stilde olmalı ("…" -> "..."); karşılıksız norm karakteri koşuyu keser.
    kar_stil: Dict[int, int] = {}
    for i, st in enumerate(stiller):
        o = ofset[i]
        once = kar_stil.get(o)
        kar_stil[o] = st if once is None or once == st else -1
    # Koşu: aynı pozitif stildeki ardışık (normu olan) karakterler; normu
    # olmayanlar (boşluk, satır sonu, '[', ']', '_', '*') iki yanı aynı
    # koşudaysa içeride kalır.
    kosular: List[Tuple[int, int, int]] = []
    sirali = sorted(kar_stil.items())
    i = 0
    while i < len(sirali):
        o, st = sirali[i]
        if st <= 0:
            i += 1
            continue
        k = i
        while k + 1 < len(sirali) and sirali[k + 1][1] == st:
            k += 1
        bas, son = o, sirali[k][0] + 1
        while bas < son and (kod[bas] in UC_TIRNAKLARI or kod[bas].isspace()):
            bas += 1
        while son > bas and (kod[son - 1] in UC_TIRNAKLARI or kod[son - 1].isspace()):
            son -= 1
        if sum(1 for c in kod[bas:son] if c.isalpha()) >= KOSU_EN_AZ_HARF:
            kosular.append((bas, son, st))
        i = k + 1
    return kosular, durum


# ---------------------------------------------------------------------------
# LaTeX üretimi (sanitizer'ın biçimiyle birebir)
# ---------------------------------------------------------------------------

def _paragraflar(kod: str) -> List[List[Tuple[str, int]]]:
    """``listing_to_quote`` ile aynı bölme (satırlar kırpılır, tek boşlukla
    birleşir, boş satır paragraf ayırır); her karakterin içerik ofseti.
    Birleştirme boşluğu önceki satırın satır sonu ofsetini taşır (o satır
    sonu bir koşunun içindeyse boşluk da içindedir)."""
    paras: List[List[Tuple[str, int]]] = []
    cur: List[Tuple[str, int]] = []
    pos = 0
    for ln in kod.split("\n"):
        kirpik = ln.strip()
        if kirpik:
            bas = pos + len(ln) - len(ln.lstrip())
            if cur:
                cur.append((" ", pos - 1))
            cur.extend((c, bas + k) for k, c in enumerate(kirpik))
        elif cur:
            paras.append(cur)
            cur = []
        pos += len(ln) + 1
    if cur:
        paras.append(cur)
    return paras


def _yaz(parca: Sequence[Tuple[str, int]], stil: Sequence[int]) -> Tuple[str, str]:
    """(vurgulu, vurgusuz) kaçışlı metin."""
    out: List[str] = []
    duz: List[str] = []
    aktif = 0
    for c, o in parca:
        st = stil[o]
        if st != aktif:
            if aktif:
                out.append(_KAPANIS[aktif])
            if st:
                out.append(_ACILIS[st])
            aktif = st
        e = _escape_quote_text(c)
        out.append(e)
        duz.append(e)
    if aktif:
        out.append(_KAPANIS[aktif])
    return "".join(out), "".join(duz)


def _stil_tablosu(kod: str, kosular: Sequence[Tuple[int, int, int]]) -> List[int]:
    stil = [0] * len(kod)
    for bas, son, st in kosular:
        for o in range(bas, son):
            stil[o] = st
    return stil


def alinti_latex(kod: str, kosular: Sequence[Tuple[int, int, int]]) -> Tuple[str, str]:
    """Alıntı ortamı: (vurgulu, vurgusuz). Vurgusuz hâl
    ``listing_to_quote(kod)`` ile aynı olmalıdır."""
    stil = _stil_tablosu(kod, kosular)
    yazili = [_yaz(p, stil) for p in _paragraflar(kod)]
    bas, son = "\\begin{quote}\n\\raggedright\\ttfamily ", "\n\\end{quote}"
    return (bas + "\n\n".join(v for v, _ in yazili) + son,
            bas + "\n\n".join(d for _, d in yazili) + son)


def baglama_metni(kod: str, kosular: Sequence[Tuple[int, int, int]]) -> Tuple[str, str]:
    """Yarım cümleyi sürdüren kutunun önceki paragrafa eklenecek tek parça
    metni: (vurgulu, vurgusuz)."""
    # Paragraflar arası boşluk (çitin sonundaki ofset) vurgusuz. Bağlanan
    # kutuda iç boş satır yoktur (listing_continues_paragraph); yine de
    # sanitizer gibi bütün dolu satırlar tek boşlukla birleşir.
    stil = _stil_tablosu(kod, kosular) + [0]
    tek: List[Tuple[str, int]] = []
    for p in _paragraflar(kod):
        if tek:
            tek.append((" ", len(kod)))
        tek.extend(p)
    return _yaz(tek, stil)


def _sanitizer_baglama_metni(kod: str) -> str:
    """sanitizer._prose_listings_to_quote'un paragrafa eklediği metin."""
    return _escape_quote_text(
        " ".join(ln.strip() for ln in kod.split("\n") if ln.strip()))


# ---------------------------------------------------------------------------
# Dönüştürücü giriş noktası
# ---------------------------------------------------------------------------

def _pdf_akisi(pdf_yolu: str) -> Optional["pmo._PdfAkis"]:
    """PDF akışı (pdf_metin_onarim'ın önbelleğinden: dönüştürücü aynı PDF'in
    akışını simge ve vurgu onarımında az önce kurmuştur)."""
    return pmo._pdf_akisi_kur(pdf_yolu)


def duzyazi_kod_blogu(kod: str, pdf_yolu: Optional[str], onceki: str = "",
                      rapor: Optional[KodVurguRaporu] = None,
                      ) -> Optional[Tuple[str, bool]]:
    """Dil seçeneksiz kod çiti içeriği için LaTeX.

    Düzyazı değilse (``listing_is_prose``) None: dönüştürücü lstlisting
    basar. Düzyazıysa ``(latex, paragrafa_bagla)``: ``paragrafa_bagla``
    False ise ``latex`` alıntı ortamıdır; True ise önceki paragrafın sonuna
    bir boşlukla eklenecek metindir (*onceki*: çitten önceki gövde metni,
    çitle ayıran satır sonu dahil; ``listing_continues_paragraph``).
    """
    if rapor is None:
        rapor = KodVurguRaporu()
    if not listing_is_prose(kod):
        return None
    kosular: List[Tuple[int, int, int]] = []
    if pdf_yolu and str(pdf_yolu).lower().endswith(".pdf"):
        kosular, durum = vurgu_kosulari(kod, _pdf_akisi(str(pdf_yolu)))
    else:
        durum = "pdf_yok"
    # Eşleşme durumu da sayılır (tam / yaklasik / pdf_yok / bulunamadi ...).
    rapor.say(durum, "" if durum in ("tam", "yaklasik") else kod.strip().split("\n", 1)[0])
    bagla = listing_continues_paragraph(onceki, kod)
    if bagla:
        latex, duz = baglama_metni(kod, kosular)
        beklenen = _sanitizer_baglama_metni(kod)
    else:
        latex, duz = alinti_latex(kod, kosular)
        beklenen = listing_to_quote(kod)
    if duz != beklenen:   # kayıpsızlık denetimi: biçim sanitizer'la aynı değil
        rapor.say("denetim_tutmadi", kod.strip().split("\n", 1)[0])
        logger.warning("Kod çiti vurgusu: kayıpsızlık denetimi tutmadı; vurgusuz biçim")
        latex = beklenen
        kosular = []
    rapor.say("paragrafa_baglandi" if bagla else "duzyazi_alinti")
    for bas, son, st in kosular:
        rapor.say(_TUR[st], kod[bas:son].replace("\n", " "))
    return latex, bagla


# ---------------------------------------------------------------------------
# Gerçek kod: derlenecek belgede kalın/italik
# ---------------------------------------------------------------------------

# Şablonun kod vurgusu anahtarı (turkish_book.tex, Verbatim seçeneği): bloğun
# içinde "<kaçış>0" düz, "<kaçış>1" italik, "<kaçış>2" kalın, "<kaçış>3" kalın
# italik yapar (rakam = stil değeri). Argümanlı komut (\textbf{…})
# kullanılmaz: fvextra uzun satırı kırarken argümanın içini kırmıyor.
SABLON_ANAHTARI = "kckodvurgu"
# fancyvrb'nin commandchars'ı üç karakter ister (kaçış, grup aç, grup kapa).
# Kodda geçmeyen özel kullanım alanı karakterleri seçilir: kodun ters bölü ve
# süslü ayraçları kaçışlanmadan, olduğu gibi kalır.
OZEL_ALAN = (0xE000, 0xF8FF)

Kosu = Tuple[int, int, int]             # (baş, son, stil); son hariç
_SOZCUK_RE = re.compile(r"\w+")


def _norm_disi_stiller(kod: str, ofset: Sequence[int],
                       konumlar: Sequence[Optional[int]],
                       pdf: "pmo._PdfAkis", onbellek: Dict[str, int],
                       stil: List[int]) -> None:
    """Karşılaştırmada yok sayılan karakterlerin ("_", "*", "#", "[" …)
    stili: iki hizalı komşusunun arasındaki PDF karakterleri aynıysa oradan.
    ``__init__`` kalınsa alt çizgileri de kalındır."""
    def ham(k: int) -> Optional[int]:
        if not 0 <= k < len(konumlar) or konumlar[k] is None:
            return None
        return pdf.kaynak[konumlar[k]]

    def dolu(aralik) -> List[int]:
        return [r for r in aralik if pdf.ch[r].strip()]

    for k in range(-1, len(ofset)):
        bas = ofset[k] + 1 if k >= 0 else 0
        son = ofset[k + 1] if k + 1 < len(ofset) else len(kod)
        ara = [o for o in range(bas, son) if not kod[o].isspace()]
        if not ara:
            continue
        sol, sag = ham(k), ham(k + 1)
        # Aradaki PDF karakterleri; tutmazsa (araya satır sonu imi, sayfa
        # numarası girmiş ya da komşunun biri hizasız) yalnız bir yandan.
        uzak = 4 * len(ara) + 8
        adaylar = []
        if sol is not None and sag is not None:
            adaylar.append(dolu(range(sol + 1, sag)))
        if sag is not None:
            adaylar.append(dolu(range(max(0, sag - uzak), sag))[-len(ara):])
        if sol is not None:
            adaylar.append(dolu(range(sol + 1, min(len(pdf.ch), sol + uzak)))[:len(ara)])
        beklenen = [pmo._ESDEGER.get(kod[o], kod[o]) for o in ara]
        yer = next((a for a in adaylar if [
            pmo._ESDEGER.get(pdf.ch[r], pdf.ch[r]) for r in a] == beklenen), None)
        if yer is None:
            continue
        for o, r in zip(ara, yer):
            font = pdf.font[r]
            if font not in onbellek:
                onbellek[font] = pdf_stili(font)
            stil[o] = onbellek[font]


def _kod_stilleri(kod: str, pdf: "pmo._PdfAkis", onbellek: Dict[str, int]
                  ) -> Tuple[List[int], str]:
    """Kodun her karakterinin stili (bilinmeyen ve düz: 0) ve eşleşme durumu.

    Düzyazıdaki en az harf ölçütü burada yoktur: "if", "in", "+" de kaynakta
    kalınsa kalındır; yoksa anahtar sözcüklerin uzunu kalın, kısası düz
    basılırdı."""
    cn, ofset = _kod_normu(kod)
    if len(cn) < EN_KISA_ICERIK:
        return [0] * len(kod), "kisa"
    konumlar, durum = _tam_eslesme(cn, pdf, onbellek)
    if konumlar is None and durum == "tam_yok":
        satirlar = kod.split("\n")
        if len(cn) > YAKLASIK_EN_UZUN and len(satirlar) > 1:
            # Hizalama süresi uzunlukla büyür: uzun dökümün yarıları ayrı
            # ayrı aranır.
            orta = len(satirlar) // 2
            ust, d1 = _kod_stilleri("\n".join(satirlar[:orta]), pdf, onbellek)
            alt, d2 = _kod_stilleri("\n".join(satirlar[orta:]), pdf, onbellek)
            return ust + [0] + alt, d1 if d1 == d2 else "parcali"
        konumlar, durum = _yaklasik_eslesme(cn, pdf)
    if konumlar is None:
        return [0] * len(kod), durum
    stil: List[int] = [-1] * len(kod)
    for o, st in zip(ofset, _stil_dizisi(pdf, konumlar, onbellek)):
        stil[o] = st
    _norm_disi_stiller(kod, ofset, konumlar, pdf, onbellek, stil)
    # Bir bölümü hizalanamayan sözcük (birleşik harf, Marker'ın düşürdüğü
    # karakter) yarım vurgulanmaz: bilinen harfleri tek stildeyse bütünü o
    # stildedir, değilse düzdür.
    for m in _SOZCUK_RE.finditer(kod):
        parca = stil[m.start():m.end()]
        if -1 in parca:
            bilinen = {st for st in parca if st >= 0}
            tek = bilinen.pop() if len(bilinen) == 1 else 0
            stil[m.start():m.end()] = [tek] * len(parca)
    return [max(st, 0) for st in stil], durum


def _satir_kosulari(satir: str, stil: Sequence[int]) -> List[Kosu]:
    """Satırdaki aynı stilli koşular; aradaki boşluk koşuyu bölmez."""
    out: List[Kosu] = []
    for o, c in enumerate(satir):
        if c.isspace() or stil[o] <= 0:
            continue
        if out and out[-1][2] == stil[o] and not satir[out[-1][1]:o].strip():
            out[-1] = (out[-1][0], o + 1, stil[o])
        else:
            out.append((o, o + 1, stil[o]))
    return out


@dataclass
class _KodBlogu:
    bas: int                 # \begin'in belgedeki yeri
    son: int                 # \end{lstlisting}'in ardı
    secenek: Optional[str]   # köşeli ayraç içi (yoksa None)
    satirlar: List[str]


def _kod_bloklari(tex: str) -> List[_KodBlogu]:
    """Belgedeki lstlisting blokları. Komut çalıştırabilen seçeneği olan ya da
    kodu \\begin satırında başlayan blok alınmaz."""
    ac, kapa = "\\begin{lstlisting}", "\\end{lstlisting}"
    out: List[_KodBlogu] = []
    for m in _CODE_ANY_RE.finditer(tex):
        blok = m.group(0)
        if m.group("ortam") != "lstlisting" or _CODE_ACTIVE_OPTION_RE.match(blok):
            continue
        sec = _CODE_OPTIONS_RE.match(blok)
        ic = blok[sec.end() if sec else len(ac):-len(kapa)]
        ilk, _, kod = ic.partition("\n")
        if ilk.strip() or not kod.strip():
            continue
        out.append(_KodBlogu(m.start(), m.end(), sec.group("secenek") if sec else None,
                             kod.split("\n")))
    return out


def _satirlari_esle(kaynak: Sequence[str], hedef: Sequence[str],
                    kosular: Sequence[List[Kosu]]) -> List[List[Kosu]]:
    """Kaynak satırlarının vurgusunu hedef satırlara taşı.

    Metni aynı satır vurgusunu olduğu gibi alır (yinelenen satırı sırası
    ayırır). Yeri belli ama metni değişmiş satırda (sonundaki açıklama
    çevrilmiş) yalnız değişikliğin solunda bütünüyle kalan koşular alınır."""
    a, b = [s.rstrip() for s in kaynak], [s.rstrip() for s in hedef]
    out: List[List[Kosu]] = [[] for _ in hedef]
    for tur, i1, i2, j1, j2 in difflib.SequenceMatcher(
            None, a, b, autojunk=False).get_opcodes():
        if tur == "equal":
            for i, j in zip(range(i1, i2), range(j1, j2)):
                out[j] = list(kosular[i])
        elif tur == "replace" and i2 - i1 == j2 - j1:
            for i, j in zip(range(i1, i2), range(j1, j2)):
                ortak = len(os.path.commonprefix([a[i], b[j]]))
                out[j] = [k for k in kosular[i] if k[1] <= ortak and not (
                    k[1] < len(b[j]) and _SOZCUK_RE.fullmatch(b[j][k[1] - 1:k[1] + 1]))]
    return out


def _satiri_yaz(satir: str, kosular: Sequence[Kosu], kacis: str) -> str:
    out: List[str] = []
    konum = 0
    for bas, son, st in kosular:
        out += [satir[konum:bas], kacis, str(st), satir[bas:son], kacis, "0"]
        konum = son
    return "".join(out) + satir[konum:]


def _blogu_yaz(blok: _KodBlogu, kosular: Sequence[List[Kosu]]) -> Optional[str]:
    kod = "\n".join(blok.satirlar)
    ozel = [c for c in map(chr, range(OZEL_ALAN[0], OZEL_ALAN[0] + len(set(kod)) + 3))
            if c not in kod][:3]
    if len(ozel) < 3 or ord(ozel[-1]) > OZEL_ALAN[1]:
        return None
    secenek = ",".join(([blok.secenek] if (blok.secenek or "").strip() else [])
                       + [SABLON_ANAHTARI, "commandchars=" + "".join(ozel)])
    satirlar = [_satiri_yaz(s, k, ozel[0]) for s, k in zip(blok.satirlar, kosular)]
    return ("\\begin{lstlisting}[" + secenek + "]\n" + "\n".join(satirlar)
            + "\\end{lstlisting}")


def derleme_vurgusu(belge: str, kaynak_govde: Optional[str], pdf_yolu: Optional[str],
                    rapor: Optional[KodVurguRaporu] = None) -> str:
    """Derlenecek tam belgedeki kod bloklarına kaynaktaki kalın/italiği işle.

    *belge*: temizleyiciden geçmiş, şablona sarılmış belge; bu adımdan sonra
    başka temizlik koşmaz (üretilen blok komut çalıştırabilen seçenek taşır).
    *kaynak_govde*: dönüştürücünün yazdığı ``source/body.tex``. Kaynak PDF
    yoksa (EPUB), metin katmanı yoksa (taranmış) ya da şablon anahtarı
    tanımıyorsa belge AYNEN döner.

    Blok, ortak satırı en çok olan kaynak bloğuyla eşlenir; eşitlikte blok
    sayıları aynıysa sıra karar verir, değilse adayların vurgusu aynı
    olmalıdır (yoksa vurgu basılmaz)."""
    rapor = rapor if rapor is not None else KodVurguRaporu()
    onsoz, ayrac, govde = belge.partition("\\begin{document}")
    if not ayrac or "{" + SABLON_ANAHTARI + "}" not in onsoz or not kaynak_govde \
            or not pdf_yolu or not str(pdf_yolu).lower().endswith(".pdf") \
            or not os.path.isfile(str(pdf_yolu)):
        return belge
    hedefler, kaynaklar = _kod_bloklari(govde), _kod_bloklari(kaynak_govde)
    if not hedefler or not kaynaklar:
        return belge
    pdf = _pdf_akisi(str(pdf_yolu))
    if pdf is None:
        return belge
    onbellek: Dict[str, int] = {}
    hazir: Dict[int, List[List[Kosu]]] = {}

    def kaynak_kosulari(n: int) -> List[List[Kosu]]:
        if n not in hazir:
            satirlar = kaynaklar[n].satirlar
            stil, durum = _kod_stilleri("\n".join(satirlar), pdf, onbellek)
            rapor.say("kod_" + durum)
            hazir[n], konum = [], 0
            for satir in satirlar:
                hazir[n].append(_satir_kosulari(satir, stil[konum:konum + len(satir)]))
                konum += len(satir) + 1
        return hazir[n]

    def sayim(blok: _KodBlogu) -> "Counter[str]":
        return Counter(s.strip() for s in blok.satirlar if s.strip())

    kaynak_sayimi = [sayim(k) for k in kaynaklar]
    yeni: Dict[int, str] = {}
    for n, h in enumerate(hedefler):
        hs = sayim(h)
        puan = [sum((hs & k).values()) for k in kaynak_sayimi]
        en_cok = max(puan)
        if not en_cok:
            continue
        adaylar = [k for k, v in enumerate(puan) if v == en_cok]
        if len(hedefler) == len(kaynaklar) and n in adaylar:
            adaylar = [n]
        sonuclar = [_satirlari_esle(kaynaklar[k].satirlar, h.satirlar, kaynak_kosulari(k))
                    for k in adaylar]
        if any(s != sonuclar[0] for s in sonuclar[1:]):
            rapor.say("kod_blogu_belirsiz", h.satirlar[0])
            continue
        if any(sonuclar[0]):
            metin = _blogu_yaz(h, sonuclar[0])
            if metin is not None:
                yeni[n] = metin
                rapor.say("kod_blogu_vurgulu", h.satirlar[0])
    if not yeni:
        return belge
    parcalar: List[str] = []
    konum = 0
    for n, metin in yeni.items():
        parcalar += [govde[konum:hedefler[n].bas], metin]
        konum = hedefler[n].son
    logger.info("Kod kutusunda kaynaktaki kalın/italik: %d blok", len(yeni))
    return onsoz + ayrac + "".join(parcalar) + govde[konum:]
