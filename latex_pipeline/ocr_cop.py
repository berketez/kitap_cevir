# -*- coding: utf-8 -*-
"""OCR çöpü ayıklama (BUG_CORPUS P19, 10 Kasım 2026).

Taranmış sayfada OCR okuyamadığı yerde (döndürülmüş tablo, lejant, süslü
başlık) içerik UYDURUR. Üç kesin belirti var; hiçbiri kaynak metin değildir:

1. **Yineleme döngüsü.** Kod çözücü aynı parçayı art arda üretir:
   "of the control of the control of the control …" (2 KB), "San San San
   San …", "J. J. J. J. …". Aynı 1-6 sözcüklük birim art arda en az
   ``DONGU_ESIGI`` kez yineleniyorsa tek örneğe indirilir.
2. **Matematik döngüsü.** Aynı satır içi matematik art arda yinelenir
   (bir tabloda 213 kez ``$I_{\\chi}$``): tek örneğe indirilir.
3. **Yabancı yazı.** Belgenin yazısı Kiril/Latin iken tek tük Çince,
   Japonca, Korece, Tay, Lao, Arap, İbrani, Hint harfi (``軍``, ``月``):
   silinir (PDF'de boş kutu basıyordu). Belgede bu yazılardan
   ``YABANCI_YAZI_AZAMI``'den çok harf varsa belge o dildedir, dokunulmaz.

4. **Çift yazım** (P17). OCR aynı parçayı iki kez yazar: bir bloğun yarım
   kalan son parçası sonraki bloğun başıyla harfi harfine aynıdır ("… можно
   получить из уравнения" + "можно получить из уравнения (3.3). …") ya da
   aynı satırda en az ``CIFT_YAZIM_ENAZ_KARAKTER`` karakterlik yarım bir
   parça art arda iki kez geçer. Parça BİR kez kalır (metin kaybolmaz).
   Tamamlanmış cümlenin yinelenmesine (nakarat, vurgu) dokunulmaz.

İlk üçü onarım değil AYIKLAMADIR: orada kaynakta ne yazdığı bilinmiyor.
Her yer satır numarası ve silinen miktarla rapora yazılır; çevirmen ya da
okur o yeri kaynak sayfayla karşılaştırmalıdır. Kaynak metin silinmez:
gerçek metinde aynı birim art arda sekiz kez yinelenmez (tablo hücreleri
``|`` ile ayrıdır, birim hücre sınırını aşamaz; yalnız rakamdan oluşan
birimler sayılmaz).

İlk üç adım yalnız TARANMIŞ PDF kaynağında çalışır (dönüştürücü
``pdf_metin_onarim.taranmis_pdf`` ile karar verir, ``taranmis``): metin
katmanlı PDF'te yabancı yazılı sözcük ya da yinelenen dizi OCR uydurması
olamaz. Taranmış kaynakta da PDF'in metninde geçen parça (``kaynakta_var``)
gerçek sayılır, silinmez. Dördüncü adım (sayfa sınırında çift yazım) her
PDF kaynağında çalışır: Marker sayfa kırılımında parçayı metin katmanlı
PDF'te de iki kez yazar.

Sözleşme: ``ayikla_raporlu(markdown, kaynakta_var=None, taranmis=True)
-> (markdown, CopRaporu)``.
"""
from __future__ import annotations

import logging
import re
from dataclasses import dataclass, field
from typing import Callable, Dict, List, Optional, Tuple

logger = logging.getLogger(__name__)

# Aynı birim art arda en az bu kadar kez yineleniyorsa döngüdür.
DONGU_ESIGI = 8
# Döngü biriminin en çok sözcük sayısı.
DONGU_BIRIM_AZAMI = 6
# Belgede bundan çok yabancı yazı harfi varsa o yazı belgenin kendi yazısıdır.
YABANCI_YAZI_AZAMI = 40

# Çift yazım: yinelenen parçanın en az uzunluğu ve sözcük sayısı.
CIFT_YAZIM_ENAZ_KARAKTER = 40
CIFT_YAZIM_ENAZ_SOZCUK = 5
# Blok sınırında aranacak en uzun ortak parça.
CIFT_YAZIM_AZAMI_KARAKTER = 400
_CIFT_SATIR_ICI_RE = re.compile(r"((?:[^\s|$]+[ \t]+){5,60}?)\1")
_SOZCUK_RE = re.compile(r"[^\W\d_]{2,}")
# Çift yazım aranmayan satırlar: tablo, alıntı, başlık, liste, görsel.
_YAPI_SATIRI_RE = re.compile(r"^\s*(?:\||>|#|[-*+]\s|\d+[.)]\s|!\[|\$\$)")
_CUMLE_SONU_RE = re.compile(r"[.!?:;…»”\")\]]\s*$")

# Kiril / Latin / Yunan belgede beklenmeyen yazılar.
_YABANCI_RE = re.compile(
    "[֐-׿؀-ۿऀ-ॿ฀-๿຀-໿"
    "぀-ヿ㐀-䶿一-鿿가-힯]+")
# Sözcük döngüsü: birim 1-6 belirteç; belirteç boşluk, "|" ve "$" içermez.
_SOZCUK_DONGU_RE = re.compile(
    r"((?:[^\s|$]+[ \t]+){1,%d}?)\1{%d,}" % (DONGU_BIRIM_AZAMI, DONGU_ESIGI - 1))
# Matematik döngüsü: aynı "$…$" art arda (arada yalnız boşluk/virgül).
_MATEMATIK_DONGU_RE = re.compile(
    r"(\$[^$\n]{1,80}\$)(?:[ \t,;]*\1){%d,}" % (DONGU_ESIGI - 1))
_HARF_RE = re.compile(r"[^\W\d_]")
_KOD_CITI_RE = re.compile(r"^\s*(```|~~~)")


@dataclass
class CopKaydi:
    satir: int          # Markdown satır numarası (1 tabanlı)
    tur: str            # "sozcuk_dongusu" | "matematik_dongusu" | "yabanci_yazi"
                        # | "cift_yazim"
    ornek: str          # döngü birimi ya da silinen karakterler (kısaltılmış)
    tekrar: int         # yineleme sayısı (yabancı yazıda karakter sayısı)
    silinen_karakter: int


@dataclass
class CopRaporu:
    kayitlar: List[CopKaydi] = field(default_factory=list)

    def sayim(self) -> Dict[str, int]:
        s: Dict[str, int] = {}
        for k in self.kayitlar:
            s[k.tur] = s.get(k.tur, 0) + 1
        return s

    @property
    def silinen_karakter(self) -> int:
        return sum(k.silinen_karakter for k in self.kayitlar)


def _satir_ayikla(satir: str, no: int, yabanci_sil: bool, rapor: CopRaporu,
                  kaynakta_var: Optional[Callable[[str], bool]] = None) -> str:
    def matematik(m: "re.Match[str]") -> str:
        birim = m.group(1)
        tekrar = m.group(0).count(birim)
        rapor.kayitlar.append(CopKaydi(
            no, "matematik_dongusu", birim[:60], tekrar, len(m.group(0)) - len(birim)))
        return birim

    def sozcuk(m: "re.Match[str]") -> str:
        birim = m.group(1)
        if not _HARF_RE.search(birim):
            return m.group(0)                # yalnız rakam/noktalama: tablo verisi olabilir
        if kaynakta_var is not None and kaynakta_var(m.group(0)):
            return m.group(0)                # PDF metninde de var: gerçek yineleme
        tekrar = len(m.group(0)) // len(birim)
        rapor.kayitlar.append(CopKaydi(
            no, "sozcuk_dongusu", birim.strip()[:60], tekrar,
            len(m.group(0)) - len(birim)))
        return birim

    if "$" in satir:
        satir = _MATEMATIK_DONGU_RE.sub(matematik, satir)
    if len(satir) >= DONGU_ESIGI * 2:
        satir = _SOZCUK_DONGU_RE.sub(sozcuk, satir)
    if yabanci_sil:
        def yabanci(m: "re.Match[str]") -> str:
            if kaynakta_var is not None and kaynakta_var(m.group(0)):
                return m.group(0)            # PDF metninde de var: gerçek sözcük
            rapor.kayitlar.append(CopKaydi(
                no, "yabanci_yazi", m.group(0)[:20], len(m.group(0)), len(m.group(0))))
            return ""
        satir = _YABANCI_RE.sub(yabanci, satir)
    return satir


def _cift_yazim(satirlar: List[str], rapor: CopRaporu) -> bool:
    """Çift yazılmış parçaları teke indir (yerinde). Döner: değişti mi."""
    degisti = False
    kod = False
    onceki = -1                      # önceki dolu düzyazı satırının indeksi
    for i, satir in enumerate(satirlar):
        if _KOD_CITI_RE.match(satir):
            kod = not kod
            onceki = -1
            continue
        if kod or not satir.strip():
            continue
        if _YAPI_SATIRI_RE.match(satir):
            onceki = -1
            continue
        # a) Satır içi: aynı parça art arda iki kez.
        if len(satir) >= 2 * CIFT_YAZIM_ENAZ_KARAKTER:
            def tek(m: "re.Match[str]") -> str:
                birim = m.group(1)
                if (len(birim) < CIFT_YAZIM_ENAZ_KARAKTER
                        or len(_SOZCUK_RE.findall(birim)) < CIFT_YAZIM_ENAZ_SOZCUK):
                    return m.group(0)
                if _CUMLE_SONU_RE.search(birim):
                    # Tamamlanmış cümlenin yinelenmesi yazarın tercihi
                    # olabilir (nakarat, vurgu): dokunulmaz. Yalnız cümle
                    # ortasında yinelenen yarım parça OCR hatasıdır.
                    return m.group(0)
                rapor.kayitlar.append(CopKaydi(
                    i + 1, "cift_yazim", birim.strip()[:60], 2, len(birim)))
                return birim
            yeni = _CIFT_SATIR_ICI_RE.sub(tek, satir)
            if yeni != satir:
                satirlar[i] = satir = yeni
                degisti = True
        # b) Blok sınırı: önceki satırın yarım kalan sonu == bu satırın başı.
        if onceki >= 0:
            a = satirlar[onceki].rstrip()
            b = satir.lstrip()
            if (len(a) >= CIFT_YAZIM_ENAZ_KARAKTER and len(b) >= CIFT_YAZIM_ENAZ_KARAKTER
                    and not _CUMLE_SONU_RE.search(a)):
                ust = min(len(a), len(b), CIFT_YAZIM_AZAMI_KARAKTER)
                for k in range(ust, CIFT_YAZIM_ENAZ_KARAKTER - 1, -1):
                    if a[-k:] != b[:k]:
                        continue
                    # Parça sözcük sınırında başlamalı ve yeterince sözcük içermeli.
                    if k < len(a) and not a[-k - 1].isspace():
                        continue
                    if len(_SOZCUK_RE.findall(a[-k:])) < CIFT_YAZIM_ENAZ_SOZCUK:
                        break
                    rapor.kayitlar.append(CopKaydi(
                        onceki + 1, "cift_yazim", a[-k:][:60], 2, k))
                    satirlar[onceki] = a[:-k].rstrip()
                    degisti = True
                    break
        onceki = i
    return degisti


def ayikla_raporlu(markdown: str, kaynakta_var: Optional[Callable[[str], bool]] = None,
                   taranmis: bool = True) -> Tuple[str, CopRaporu]:
    """OCR çöpünü ayıkla (bkz. modül belgesi).

    *kaynakta_var*: verilirse silinecek sözcük döngüsü ve yabancı yazı
    parçası önce ona sorulur; PDF'in metninde geçen parça gerçektir,
    silinmez (matematik döngüsü LaTeX olduğu için PDF metniyle
    karşılaştırılamaz).
    *taranmis*: False ise (metin katmanlı PDF) OCR'a özgü ilk üç adım
    (yineleme döngüsü, matematik döngüsü, yabancı yazı) çalışmaz; yalnız
    sayfa sınırındaki çift yazım (4) teke indirilir.
    """
    rapor = CopRaporu()
    if not markdown:
        return markdown, rapor
    yabanci_toplam = sum(len(m.group(0)) for m in _YABANCI_RE.finditer(markdown))
    yabanci_sil = 0 < yabanci_toplam <= YABANCI_YAZI_AZAMI
    satirlar = markdown.split("\n")
    kod = False
    degisti = False
    for i, satir in enumerate(satirlar):
        if not taranmis:
            break
        if _KOD_CITI_RE.match(satir):
            kod = not kod
            continue
        if kod or not satir:
            continue
        yeni = _satir_ayikla(satir, i + 1, yabanci_sil, rapor, kaynakta_var)
        if yeni != satir:
            satirlar[i] = yeni
            degisti = True
    if _cift_yazim(satirlar, rapor):
        degisti = True
    if not degisti:
        return markdown, rapor
    logger.warning(
        "OCR çöpü ayıklandı: %s; %d karakter silindi (OCR'ın uydurduğu "
        "yineleme, yabancı yazı ya da iki kez yazılmış parça). Bu yerlerde "
        "kaynak sayfaya bakılmalı.", rapor.sayim(), rapor.silinen_karakter)
    return "\n".join(satirlar), rapor


def ayikla_raporlu_guvenli(markdown: str,
                           kaynakta_var: Optional[Callable[[str], bool]] = None,
                           taranmis: bool = True) -> Tuple[str, CopRaporu]:
    """``ayikla_raporlu``; hata durumunda Markdown aynen ve boş rapor döner."""
    try:
        return ayikla_raporlu(markdown, kaynakta_var, taranmis)
    except Exception as exc:  # noqa: BLE001 - ayıklama boru hattını durdurmaz
        logger.warning("OCR çöpü ayıklama atlandı (%s): %s",
                       type(exc).__name__, exc, exc_info=True)
        return markdown, CopRaporu()
