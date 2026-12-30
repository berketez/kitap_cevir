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

5. **Yaklaşık çift yazım** (yalnız taranmış kaynak). Aynı yarım parça iki
   ayrı okunuşla yazılır ("… выше $2000-2200~\\mathrm{K}$ насыщенные
   молекулы" + "При температуре выше 2000—2200 К насыщенные молекулы окислов
   …"), ya da araya sayfa başındaki şekil girer. Ölçü: önceki paragraf
   cümle ortasında kesilmiş, sonu sonraki paragrafın başına en az
   ``YAKLASIK_BENZERLIK`` oranında benziyor ve ikisindeki bütün sayılar
   aynı. Yalnız kesik olan nüsha silinir; benzerliği daha az olan ya da
   aynı numarayla iki kez yazılmış denklem **şüpheli** olarak raporlanır.

Taranmış Kiril kitapta bunların ardından ``kiril_indis.tarama_onar`` çalışır
(matematiğe düşmüş sözcük, birim, bölüm numarası …); onarımlar
``CopRaporu.onarimlar``, karar verilemeyen yerler ``CopRaporu.supheliler``
listesine girer.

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
from difflib import SequenceMatcher
from typing import Any, Callable, Dict, List, Optional, Tuple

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

# Yaklaşık çift yazım: iki nüshanın en az benzerliği (yalın metinde) ve bu
# benzerlikte silinebilecek en kısa parça (yalın karakter / sözcük).
YAKLASIK_BENZERLIK = 0.9
YAKLASIK_ENAZ_KARAKTER = 30
YAKLASIK_ENAZ_SOZCUK = 4
# Yalın metni birebir aynı olan kesik parça daha kısa olabilir.
AYNI_ENAZ_KARAKTER = 20
# Bu benzerliğin üstündeki kesik parçalar silinmez, şüpheli yazılır.
SUPHELI_BENZERLIK = 0.8
# Karşılaştırılacak en uzun parça (belirteç) ve iki nüshanın belirteç farkı.
YAKLASIK_AZAMI_BELIRTEC = 70
YAKLASIK_BELIRTEC_FARKI = 3
# İki nüshanın arasına girebilecek görsel/altyazı paragrafı sayısı.
YAKLASIK_ARA_AZAMI = 3
_ALTYAZI_RE = re.compile(
    r"^\s*(?:\*\*|<b>)?\s*(?:Рис|РИС|Fig|FIG|Figure|Abb|Şekil|Табл|Table|Tab)\b")
_NUMARALI_RE = re.compile(r"^\s*(?:[-*+]\s+)?(\d+[.)]|[^\W\d_]\))\s")
_YALIN_KOMUT_RE = re.compile(
    r"\\(?:text|textrm|textbf|textit|mathrm|mathbf|mathbb|mathit|mathsf|rm|bf|it"
    r"|left|right|quad|qquad)(?![A-Za-z])|\\[,;:!]|<[^<>]{1,10}>")
_YALIN_AT_RE = re.compile(r"[^\w=+/<>]|_")
_ES_GORUNUM_KIRIL = str.maketrans("ABCEHKMOPTXaceopxy", "АВСЕНКМОРТХасеорху")
_DENKLEM_NO_RE = re.compile(r"(?:\\tag\{|\()(\d+(?:\.\d+)+[^\W\d_]?)[})]")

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
                        # | "cift_yazim" | "yaklasik_cift_yazim"
    ornek: str          # döngü birimi ya da silinen karakterler (kısaltılmış)
    tekrar: int         # yineleme sayısı (yabancı yazıda karakter sayısı)
    silinen_karakter: int


@dataclass
class CopRaporu:
    kayitlar: List[CopKaydi] = field(default_factory=list)
    # kiril_indis.TaramaKaydi biçiminde (satir, tur, once, sonra) kayıtlar.
    onarimlar: List[Any] = field(default_factory=list)
    supheliler: List[Any] = field(default_factory=list)

    def sayim(self) -> Dict[str, int]:
        s: Dict[str, int] = {}
        for k in self.kayitlar:
            s[k.tur] = s.get(k.tur, 0) + 1
        return s

    @property
    def silinen_karakter(self) -> int:
        return sum(k.silinen_karakter for k in self.kayitlar)


def _tur_sayimi(kayitlar: List[Any]) -> Dict[str, int]:
    s: Dict[str, int] = {}
    for k in kayitlar:
        s[k.tur] = s.get(k.tur, 0) + 1
    return s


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
                    if (not _SOZCUK_RE.search(a[:-k])
                            and re.match(r"[\W\d_]*[^\W\d_]", a[-k:]).group(0)[-1].isupper()):
                        # Önünde metin yok ve büyük harfle başlıyor: "3.2 Tepki
                        # motorunun verimi" gibi işaretsiz başlık olabilir;
                        # paragraf başlığın sözleriyle başlıyor. Silinirse
                        # bölüm adı kaybolurdu: yalnız raporlanır.
                        from latex_pipeline.kiril_indis import TaramaKaydi
                        rapor.supheliler.append(TaramaKaydi(
                            onceki + 1, "yaklasik_yineleme", a[-k:][:200], ""))
                        break
                    rapor.kayitlar.append(CopKaydi(
                        onceki + 1, "cift_yazim", a[-k:][:60], 2, k))
                    satirlar[onceki] = a[:-k].rstrip()
                    degisti = True
                    break
        onceki = i
    return degisti


def _yalin(s: str) -> str:
    """Karşılaştırma için yalın metin: işaretleme, boşluk ve noktalama yok;
    Latin harfler görünüşü aynı Kiril harfe iner (iki okunuş yalnız
    alfabede ayrışabilir)."""
    s = _YALIN_KOMUT_RE.sub(" ", s)
    return _YALIN_AT_RE.sub("", s).translate(_ES_GORUNUM_KIRIL)


def _sayilar(s: str) -> List[str]:
    return re.findall(r"\d+", s)


def _parca_esle(x: str, bel: List["re.Match[str]"], metin: str, k: int
                ) -> Tuple[float, int]:
    """``x`` ile ``metin``'in ilk yaklaşık ``k`` belirteci arasındaki en iyi
    (benzerlik, belirteç sayısı)."""
    yx = _yalin(x)
    en = (0.0, 0)
    for m in range(max(1, k - YAKLASIK_BELIRTEC_FARKI),
                   min(len(bel), k + YAKLASIK_BELIRTEC_FARKI) + 1):
        yy = _yalin(metin[bel[0].start():bel[m - 1].end()])
        if abs(len(yx) - len(yy)) > len(yx) * (1 - SUPHELI_BENZERLIK) + 2:
            continue
        oran = SequenceMatcher(None, yx, yy, autojunk=False).ratio()
        if oran > en[0]:
            en = (oran, m)
    return en


def _ortadan_baslayan(a: str, bel_a: List["re.Match[str]"], b: str,
                      bel_b: List["re.Match[str]"]) -> int:
    """``b`` bir sözcüğün ortasından başlayıp ``a``'nın sonunu yineliyorsa
    ("Преобразованные функции от …" + "ванные функции от …") yinelenen
    parçanın ``b``'deki sonu; değilse 0."""
    ilk = re.match(r"[^\W\d_]+", b)
    if not ilk or not ilk.group(0)[0].islower():
        return 0
    parca = ilk.group(0)
    for t in range(max(0, len(bel_a) - YAKLASIK_AZAMI_BELIRTEC), len(bel_a)):
        w = bel_a[t].group(0)
        if not (w.isalpha() and w.endswith(parca)) or len(w) - len(parca) < 2:
            continue
        x = a[bel_a[t].start() + len(w) - len(parca):]
        oran, m = _parca_esle(x, bel_b, b, len(bel_a) - t)
        if (oran >= YAKLASIK_BENZERLIK and len(_yalin(x)) >= YAKLASIK_ENAZ_KARAKTER
                and _sayilar(x) == _sayilar(b[:bel_b[m - 1].end()])):
            return bel_b[m - 1].end()
        return 0
    return 0


def _yaklasik_cift(markdown: str, rapor: CopRaporu,
                   kaynakta_var: Optional[Callable[[str], bool]] = None) -> str:
    """Yaklaşık çift yazılmış yarım parçaları teke indir (modül belgesi, 5)."""
    from latex_pipeline.kiril_indis import TaramaKaydi
    # Birimler: paragraf; liste maddesi kendi başına birimdir.
    birimler: List[Tuple[int, int]] = []
    konum = 0
    acik = False
    kod = False
    for satir in markdown.split("\n"):
        bas, konum = konum, konum + len(satir) + 1
        if _KOD_CITI_RE.match(satir):
            kod = not kod
            acik = False
            birimler.append((bas, bas))          # kod bloğu komşuluğu keser
            continue
        if kod or not satir.strip():
            acik = False
            continue
        if acik and not _YAPI_SATIRI_RE.match(satir):
            birimler[-1] = (birimler[-1][0], bas + len(satir))
        elif acik and satir.startswith("$$"):
            birimler[-1] = (birimler[-1][0], bas + len(satir))
        else:
            birimler.append((bas, bas + len(satir)))
        acik = True
    silinecek: List[Tuple[int, int]] = []

    def supheli(konum_: int, tur: str, x: str) -> None:
        rapor.supheliler.append(TaramaKaydi(
            markdown.count("\n", 0, konum_) + 1, tur, x[:200], ""))

    def atla(m: str) -> bool:
        return m.startswith("![") or bool(_ALTYAZI_RE.match(m))

    for i, (a0, a1) in enumerate(birimler):
        a = markdown[a0:a1].rstrip()
        if not a or a.lstrip()[0] in "|>#" or atla(a.lstrip()):
            continue
        # Sonraki metin birimi (aradaki görsel ve altyazı atlanır).
        j = i + 1
        while j < len(birimler) and j - i <= YAKLASIK_ARA_AZAMI and atla(
                markdown[birimler[j][0]:birimler[j][1]].lstrip()):
            j += 1
        if j >= len(birimler):
            continue
        b0, b1 = birimler[j]
        b = markdown[b0:b1]
        if not b.strip() or b.lstrip()[0] in "|>#" or atla(b.lstrip()):
            continue
        # Aynı numarayla art arda iki kez yazılmış denklem: hangisinin doğru
        # okunduğu bilinemez, yalnız raporlanır.
        no_a, no_b = _DENKLEM_NO_RE.search(a), _DENKLEM_NO_RE.search(b)
        if (no_a and no_b and no_a.group(1) == no_b.group(1) and "$" in a[:2]
                and a.rstrip().endswith((")", "$$")) and "$" in b[:3]):
            supheli(b0, "yinelenen_denklem", b)
            continue
        if a.lstrip().startswith("$$"):
            continue
        num_a, num_b = _NUMARALI_RE.match(a), _NUMARALI_RE.match(b)
        im = re.match(r"\s*[-*+]\s+", b)
        b_ofs = im.end() if im else 0
        bel_b = list(re.finditer(r"\S+", b[b_ofs:]))[
            :YAKLASIK_AZAMI_BELIRTEC + YAKLASIK_BELIRTEC_FARKI]
        bel_a = list(re.finditer(r"\S+", a))
        if not bel_b:
            continue
        metin_b = b[b_ofs:]
        # a) Sonraki paragraf sözcük ortasında başlıyor ve öncekinin sonunu
        #    yineliyor.
        son = _ortadan_baslayan(a, bel_a, metin_b, bel_b)
        if son and b[:b_ofs + son].count("$") % 2 == 0:
            son += b_ofs
            silinecek.append((b0, b0 + son))
            rapor.kayitlar.append(CopKaydi(
                markdown.count("\n", 0, b0) + 1, "yaklasik_cift_yazim",
                b[:son].strip()[:60], 2, son))
            continue
        # b) Önceki paragraf cümle ortasında kesik; sonu sonrakinin başı.
        if _CUMLE_SONU_RE.search(a):
            continue
        ilk = _yalin(bel_b[0].group(0)) or _yalin(metin_b[:bel_b[min(1, len(bel_b) - 1)].end()])
        if not ilk:
            continue
        for t in range(max(0, len(bel_a) - YAKLASIK_AZAMI_BELIRTEC), len(bel_a)):
            if _yalin(bel_a[t].group(0)) != ilk:
                continue
            x = a[bel_a[t].start():].rstrip("-")
            yx = _yalin(x)
            if len(yx) < AYNI_ENAZ_KARAKTER:
                break
            oran, m = _parca_esle(x, bel_b, metin_b, len(bel_a) - t)
            if oran < SUPHELI_BENZERLIK:
                continue
            y = metin_b[:bel_b[m - 1].end()]
            sozcuk = len(_SOZCUK_RE.findall(re.sub(r"\$[^$]*\$|\\[A-Za-z]+", " ", x)))
            denklemli = "=" in x and "$" in x and sozcuk >= 2
            tumu = t == 0 or (t == 1 and im is not None) or (
                t <= 2 and num_a is not None and bel_a[t].start() >= num_a.end() - 1
                and bel_a[t].start() <= num_a.end())
            # Bütün paragraf yineleniyorsa yalnız aynı numaralı maddede
            # kesindir: alt alta iki madde aynı sözcüklerle başlayabilir.
            tumu_uygun = not tumu or (num_a is not None and num_b is not None
                                      and num_a.group(1) == num_b.group(1))
            ayni_sayi = _sayilar(x) == _sayilar(y)
            # Kesik nüsha silinince geriye kalan baş tamamlanmış olmalı ya da
            # sonraki paragraf cümlenin ortasından sürmeli (madde değil, büyük
            # harfle başlamıyor). Yoksa iki ayrı madde ya da başlık aynı söz
            # öbeğini paylaşıyordur ("- высокая температура …" + "-
            # температура …"): silinirse geriye tek sözcük kalırdı.
            kalan_bas = re.sub(r"[\s$*]+$", "", a[:bel_a[t].start()])
            bas_uygun = (tumu or not kalan_bas or bool(_CUMLE_SONU_RE.search(kalan_bas))
                         or (im is None and num_b is None
                             and not re.match(r"[\W\d_]*[A-ZА-ЯЁ]", metin_b)
                             ) or (im is None and metin_b[:1] == "$"))
            kesin = ayni_sayi and tumu_uygun and bas_uygun and x.count("$") % 2 == 0 and (
                (yx == _yalin(y) and (sozcuk >= YAKLASIK_ENAZ_SOZCUK or denklemli))
                or (oran >= YAKLASIK_BENZERLIK and len(yx) >= YAKLASIK_ENAZ_KARAKTER
                    and sozcuk >= YAKLASIK_ENAZ_SOZCUK))
            if kesin and kaynakta_var is not None and kaynakta_var(x + " " + y):
                break                            # PDF metninde de iki kez var
            if not kesin:
                if sozcuk >= YAKLASIK_ENAZ_SOZCUK and not tumu:
                    supheli(a0 + bel_a[t].start(), "yaklasik_yineleme", x)
                break
            bas = a0 if tumu else a0 + bel_a[t].start()
            silinecek.append((bas, a1))
            rapor.kayitlar.append(CopKaydi(
                markdown.count("\n", 0, bas) + 1, "yaklasik_cift_yazim",
                x.strip()[:60], 2, a1 - bas))
            break
    if not silinecek:
        return markdown
    parca_: List[str] = []
    imlec = 0
    for bas, son in sorted(silinecek):
        if bas < imlec:
            continue
        parca_.append(markdown[imlec:bas].rstrip(" \t") if bas > imlec else "")
        imlec = son
    parca_.append(markdown[imlec:])
    return "".join(parca_)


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
    if degisti:
        markdown = "\n".join(satirlar)
    if taranmis:
        # Geç içe aktarma: kiril_indis bu modülden bağımsızdır, döngü yok;
        # metin katmanlı PDF'te hiç yüklenmez.
        from latex_pipeline import kiril_indis
        markdown = _yaklasik_cift(markdown, rapor, kaynakta_var)
        markdown, onarim, supheli = kiril_indis.tarama_onar_guvenli(markdown)
        rapor.onarimlar.extend(onarim)
        rapor.supheliler.extend(supheli)
        if onarim or rapor.supheliler:
            logger.info("Taranmış kitap onarımı: %s; şüpheli: %s",
                        _tur_sayimi(rapor.onarimlar), _tur_sayimi(rapor.supheliler))
    if not rapor.kayitlar:
        return markdown, rapor
    logger.warning(
        "OCR çöpü ayıklandı: %s; %d karakter silindi (OCR'ın uydurduğu "
        "yineleme, yabancı yazı ya da iki kez yazılmış parça). Bu yerlerde "
        "kaynak sayfaya bakılmalı.", rapor.sayim(), rapor.silinen_karakter)
    return markdown, rapor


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
