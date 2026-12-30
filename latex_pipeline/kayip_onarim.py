# -*- coding: utf-8 -*-
"""Kayıp onarımı: kayıpsızlık denetiminin bulduğu kaybı yeniden çeviriyle giderme.

Yalnız "Yerel model ile çevir" yolunda çalışır. Kalite denetimi bir paragrafta
kayıp bulduğunda (modelin atladığı parantez içi açıklama, satır içi formül,
cümle, dipnot …) o paragrafın KAYNAĞI modele yeniden çevirtilir; yeni çeviri
ancak aynı kayıp denetimini geçerse eskisinin yerine yazılır. Kod eksik parçayı
kendisi yazıp eklemez (uydurma olurdu); onarılamayan kayıp olduğu gibi kalır
ve raporda görünür.

Sözleşme (translate_book.py çeviri sonrası kalite döngüsünden çağırır)::

    rapor = onar(translated_body, source_body, translator=..., analiz=...,
                 source_lang="en")
    rapor.govde      # onarılmış gövde (değişmediyse girdinin aynısı)
    rapor.degisti    # en az bir paragraf değiştiyse True

``analiz(govde)`` kalite denetimini o gövde için koşup raporunu döndürür
(çağıran, kendi QC kurulumu ve önbelleğiyle verir).

Akış:

1. ``analiz`` raporundaki kayıp bulguları (``loss_kind`` dolu) kayıp
   denetiminin KENDİ hizalamasıyla yerini taşır (``source_span``,
   ``target_span``: kaynak ve çeviri gövdesinde paragraf aralığı). Konum
   tahmini yapılmaz; yeri bilinmeyen bulgu atlanır.
2. Her aralığın kaynağı satır satır (liste maddesinin ``\\item`` öneki ve
   girinti korunarak) çevirmenin ``_safe_translate`` yoluyla çevrilir: yer
   tutucu korumalı, bekçili ve kurtarma zincirli tekli yol; çeviri belleği
   okunmaz (bozuk kayıt aynı çıktıyı geri vermesin). Denemeler girdiyi
   farklı böler (bütün satır, cümle cümle, iki cümlelik öbekler): varsayılan
   çözümleme açgözlü olduğundan aynı girdinin tekrarı aynı çıktıyı verir.
   Denemeler turlara dağıtılır: önce bütün uygun hedeflere birinci bölme,
   sonra onarılamayanlara ikincisi, sonra üçüncüsü; tur içinde kaynağı kısa
   (ucuz) hedef önce gelir. Böylece tek pahalı paragraf süre bütçesini
   tüketip öteki hedefleri denenmeden bırakmaz.
3. Aday ancak (a) paragraf çifti için kayıp denetimini geçerse (eski kayıp
   gitmiş ve yeni kayıp ya da ekleme doğmamış), (b) kaynak dilde kalmamışsa,
   (c) LaTeX yapısı kaynakla tutarlıysa (yeniden çeviri kabul kapısı, ortam
   ve ayraç denetimi) yazılır; aksi hâlde eski çeviri kalır.
4. Tur sonunda gövde bir kez yeniden analiz edilir; kayıp sayısı artmışsa
   bütün değişiklik geri alınır.

Bütçe (``config.defaults``): paragraf başına ``KAYIP_ONARIM_DENEME`` deneme,
tur başına ``KAYIP_ONARIM_EN_COK_PARAGRAF`` paragraf ve süre bütçesi:
``KAYIP_ONARIM_SURE_SN`` taban + uygun hedef (atlama nedeni olmayan) başına
``KAYIP_ONARIM_SURE_HEDEF_BASI_SN``, en çok ``KAYIP_ONARIM_SURE_TAVAN_SN``
saniye. Süre her model çağrısından önce denetlenir; dolunca yarım kalan aday
yazılmaz. Model kullanılamıyorsa (çağrı hata verir ya da çevirmen arka ucun
düştüğünü bildirir) tur kesilir; istisna yukarı sızmaz. İptal (süreç
sinyali, ``KeyboardInterrupt``) yakalanmaz.
"""
from __future__ import annotations

import contextlib
import logging
import re
import time
from collections import Counter
from dataclasses import dataclass, field
from typing import Any, Callable, Dict, List, Optional, Tuple

from config.defaults import (KAYIP_ONARIM_DENEME, KAYIP_ONARIM_EN_COK_PARAGRAF,
                             KAYIP_ONARIM_SURE_HEDEF_BASI_SN,
                             KAYIP_ONARIM_SURE_SN, KAYIP_ONARIM_SURE_TAVAN_SN)
from latex_pipeline.patterns import (DISPLAY_CLOSE_PATTERN,
                                     DISPLAY_OPEN_PATTERN)

logger = logging.getLogger(__name__)


@dataclass
class KayipOnarimRaporu:
    """Onarım turunun sonucu; sayılar yalnız gerçekten yapılan işten gelir."""

    govde: str
    degisti: bool = False
    denenen: int = 0          # yeniden çevirtilen paragraf
    onarilan: int = 0         # yeni çevirisi kayıp denetimini geçen paragraf
    kalan: int = 0            # kaybı süren paragraf (denenip onarılamayan
                              # ya da denenmeyen; ``atlanan`` dahil)
    ayrinti: List[str] = field(default_factory=list)
    # Denenmeden kalan kayıplı paragraf (yeri bilinmiyor, yapısal içerik,
    # bütçe bitti ya da model kullanılamıyor); ayrıntısı ``ayrinti``'de.
    atlanan: int = 0
    # Turu erken kesen neden ("" = tur tamamlandı).
    durdu: str = ""
    # Tur öncesi ve sonrası tam analizdeki kayıp bulgusu sayısı (sonrası,
    # değişiklik yoksa öncekiyle aynıdır).
    kayip_once: int = 0
    kayip_sonra: int = 0
    sure_sn: float = 0.0
    # Paragraf başına sonuç (ölçüm ve rapor için): çeviri/kaynak aralığı,
    # kayıp türleri, durum ("onarıldı", "kaldı", "atlandı"), deneme sayısı,
    # son sorun.
    paragraflar: List[Dict[str, Any]] = field(default_factory=list)


# Paragraf çevirisiyle onarılmayan kayıp türleri: yapısal nesneler (şekil,
# tablo, başlık, altyazı) kendi çeviri yollarıyla kurulur; onların kaybı
# raporda kalır. Tablonun içinden düşen satır ya da hücre de "tablo"
# kaybıdır: tabloyu paragraf gibi yeniden çevirtmek satır/sütun iskeletini
# bozabilir. Kod bloğu çevrilmez; düşen kod satırı modelden geri istenemez
# (model kodu yeniden yazarsa uydurma olur).
_ONARILMAYAN_TURLER = frozenset({"şekil", "tablo", "başlık", "altyazı",
                                 "kod bloğu"})
# Aralıkta dokunulmadan korunan satırlar: liste ortamının açılış/kapanışı ve
# yorum satırı (modele gitmez, adayda aynen yer alır).
_KORUNAN_SATIR_RE = re.compile(
    r"^\s*(?:%|\\(?:begin|end)\{(?:itemize|enumerate|description)\})")
# Aralık bunlardan birini taşıyorsa yeniden çevrilmez: display matematik,
# öteki ortamlar, başlık, şekil/altyazı, kod. Bu yapıların satırları
# paragraf çevirisinde yeniden kurulamaz; bozulma riski onarımın getirisinden
# büyüktür (kayıp raporda kalır). Satır sonunun aralık seçeneği
# ("\\[2pt]") display açılışı değildir: ayraçlar ortak desenle aranır.
_YAPISAL_RE = re.compile(
    DISPLAY_OPEN_PATTERN + "|" + DISPLAY_CLOSE_PATTERN + r"|(?m:^\s*\$\$)"
    r"|\\begin\{(?!(?:itemize|enumerate|description)\})"
    r"|\\end\{(?!(?:itemize|enumerate|description)\})"
    r"|\\(?:part|chapter|section|subsection|subsubsection|paragraph)\*?\s*[\[{]"
    r"|\\(?:includegraphics|caption|verb|lstinline)\b")
# Türkçe söz dizimi metni bir display formülün öbür yanına taşır ("…
# olduğu göz önüne alınırsa \[ … \] elde edilir"): display'e komşu
# paragrafın çevirisi kaynağın komşu paragrafından içerik taşıyabilir.
# Onu yalnız kendi kaynağının çevirisiyle değiştirmek taşınan içeriği
# silerdi; bu paragraflar yeniden çevrilmez.
_DISPLAY_ORTAMI_RE: Optional["re.Pattern[str]"] = None
# Çevirideki satır içi formülün tek komut olanı ("\alpha") sanitizer'ın
# metin kipindeki Yunan harfinden ürettiğidir; kaynakta matematik olarak
# geçmemesi taşınmış içerik kanıtı sayılmaz.
_TEK_KOMUT_RE = re.compile(r"^\\[A-Za-z]+$")
# Satır öneki: girinti ve liste maddesi işareti (modele gönderilmez).
_SATIR_ONEKI_RE = re.compile(r"^\s*(?:\\item(?:\[[^\]\n]*\])?\s*)?")
# Kaynakta olmayan komut denetimi: matematik dışındaki komut adları.
_KOMUT_RE = re.compile(r"\\([A-Za-z]+)\*?")
# Denemelerin girdi bölme biçimleri (sırayla; bkz. modül notu).
STRATEJILER: Tuple[str, ...] = ("paragraf", "cumle", "ikili")


class _ModelKullanilamiyor(Exception):
    """Çağrı arka uç hatası verdi ya da çevirmen modelin düştüğünü bildirdi."""


class _SureDoldu(Exception):
    """Süre bütçesi bir model çağrısından önce doldu (aday yarım kalır)."""


def _sure_butcesi(uygun_hedef: int) -> float:
    """Turun süre bütçesi (sn): taban + uygun hedef başına pay, en çok tavan."""
    return min(KAYIP_ONARIM_SURE_SN + KAYIP_ONARIM_SURE_HEDEF_BASI_SN * uygun_hedef,
               KAYIP_ONARIM_SURE_TAVAN_SN)


def _bellek_atlanarak(translator: Any):
    """Çevirmen destekliyorsa çeviri belleğini OKUMAYAN bağlam."""
    fabrika = getattr(translator, "_memory_bypassed", None)
    if callable(fabrika):
        try:
            return fabrika()
        except Exception:  # sahte ya da eski çevirmen: belleksiz yol
            return contextlib.nullcontext()
    return contextlib.nullcontext()


def _model_sorunu(translator: Any) -> Optional[str]:
    saglik = getattr(translator, "backend_health", None)
    if not callable(saglik):
        return None
    try:
        sorun = saglik()
    except Exception as exc:
        return f"model durumu okunamadı ({type(exc).__name__})"
    return sorun or None


def _cevir(translator: Any, metin: str) -> str:
    """Tek parça çeviri (çevirmenin yer tutucu korumalı, bekçili yolu)."""
    try:
        with _bellek_atlanarak(translator):
            sonuc = translator._safe_translate(metin)
    except Exception as exc:
        raise _ModelKullanilamiyor(
            f"çeviri çağrısı hata verdi ({type(exc).__name__}: {exc})") from exc
    sorun = _model_sorunu(translator)
    if sorun:
        raise _ModelKullanilamiyor(sorun)
    return sonuc if isinstance(sonuc, str) else ""


def parantez_sondasi(translator: Any) -> Optional[Callable[[str], str]]:
    """Kalite denetiminin model sondası (``qc_engine.parantez_sondasi_kur``):
    kısa parantez açıklamasının içini çevirmenin tekli yolundan (çeviri
    belleği okunmadan) çevirir. Çevirmene zayıf başvuru tutar: sonda modeli
    bellekte tutmaz, çevirmen bırakılınca boş metin döner. Çağrı hatası ya da
    model sorunu da boş metindir (kanıt yok; denetim eski davranışa düşer).
    Çevirmen tekli yolu taşımıyorsa None."""
    import weakref

    if translator is None or not hasattr(translator, "_safe_translate"):
        return None
    try:
        ref = weakref.ref(translator)
    except TypeError:
        return None

    def _sonda(metin: str) -> str:
        cevirmen = ref()
        if cevirmen is None:
            return ""
        try:
            return _cevir(cevirmen, metin)
        except _ModelKullanilamiyor:
            return ""

    return _sonda


def _cumleler(govde: str, source_lang: str) -> List[str]:
    """Satır gövdesinin cümleleri (süslü ayraç ve matematik içinde
    bölünmez; çeviri zinciriyle ortak bölücü)."""
    from latex_pipeline.retranslator import _line_sentence_spans

    parcalar = [govde[s:e].strip() for s, e in _line_sentence_spans(govde, source_lang)]
    return [p for p in parcalar if p]


def _bol(govde: str, strateji: str, source_lang: str) -> List[str]:
    if strateji == "paragraf":
        return [govde.strip()]
    cumleler = _cumleler(govde, source_lang)
    if strateji == "cumle":
        return cumleler
    return [" ".join(cumleler[k:k + 2]) for k in range(0, len(cumleler), 2)]


def _satir_parcalari(kaynak_satirlari: List[str], strateji: str,
                     source_lang: str) -> List[Tuple[str, Optional[List[str]]]]:
    """Her kaynak satırı için ``(önek ya da korunan satır, parçalar)``;
    parçalar None ise satır aynen kalır."""
    out: List[Tuple[str, Optional[List[str]]]] = []
    for satir in kaynak_satirlari:
        if not satir.strip() or _KORUNAN_SATIR_RE.match(satir):
            out.append((satir, None))
            continue
        onek = _SATIR_ONEKI_RE.match(satir).group(0)
        govde = satir[len(onek):]
        if not govde.strip():
            out.append((satir, None))
            continue
        out.append((onek, _bol(govde, strateji, source_lang)))
    return out


def _aday_uret(translator: Any,
               plan: List[Tuple[str, Optional[List[str]]]],
               son_an: Optional[float] = None) -> str:
    """Planın parçalarını çevirip adayı kur. ``son_an`` (``time.monotonic``
    değeri) verilmişse her çağrıdan önce denetlenir: geçilmişse yeni çağrı
    başlatılmaz, ``_SureDoldu`` yükselir (yarım aday kullanılmaz)."""
    satirlar: List[str] = []
    for onek, parcalar in plan:
        if parcalar is None:
            satirlar.append(onek)
            continue
        ceviriler: List[str] = []
        for p in parcalar:
            if son_an is not None and time.monotonic() >= son_an:
                raise _SureDoldu()
            ceviriler.append((_cevir(translator, p) or "").strip())
        satirlar.append(onek + " ".join(c for c in ceviriler if c))
    return "\n".join(satirlar)


def _duz(metin: str) -> str:
    return " ".join((metin or "").split())


def _matematik_disi_komutlar(metin: str) -> Counter:
    from latex_pipeline.retranslator import _matematigi_maskele

    return Counter(_KOMUT_RE.findall(_matematigi_maskele(metin)))


def _yapi_sorunu(kaynak: str, aday: str) -> Optional[str]:
    """Ortam, ayraç ve komut tutarlılığı (``yeniden_ceviri_guvenlik_sorunu``
    bunlara bakmaz)."""
    from core.lang_detect import braces_balanced

    def _ortamlar(metin: str) -> Counter:
        return Counter(re.findall(r"\\(begin|end)\{([^}]*)\}", metin))

    if _ortamlar(kaynak) != _ortamlar(aday):
        return "ortam satırları kaynakla aynı değil"
    if braces_balanced(kaynak) and not braces_balanced(aday):
        return "süslü ayraçlar dengesiz"
    fazla = _matematik_disi_komutlar(aday) - _matematik_disi_komutlar(kaynak)
    if fazla:
        return "kaynakta olmayan komut %s" % sorted(fazla)[:3]
    return None


def _kaynak_dilde_kalan(aday: str, source_lang: str) -> Optional[str]:
    """Adayda kaynak dilde kalan cümle (ilk 60 karakteri) ya da None."""
    from latex_pipeline.retranslator import (_line_sentence_spans,
                                             is_untranslated_line)

    for satir in aday.split("\n"):
        if not satir.strip() or _KORUNAN_SATIR_RE.match(satir):
            continue
        govde = satir[len(_SATIR_ONEKI_RE.match(satir).group(0)):]
        if is_untranslated_line(govde, source_lang):
            return _duz(govde)[:60]
        for s, e in _line_sentence_spans(govde, source_lang):
            cumle = govde[s:e]
            if is_untranslated_line(cumle, source_lang):
                return _duz(cumle)[:60]
    return None


def _kabul_sorunu(kaynak: str, aday: str, eski: str, denetci: Any,
                  oran: float, source_lang: str) -> Optional[str]:
    """Aday yazılabilir mi? Sorun iletisi ya da None (kabul)."""
    from latex_pipeline.retranslator import yeniden_ceviri_guvenlik_sorunu

    if not aday.strip():
        return "boş çıktı"
    if _duz(aday) == _duz(eski):
        return "eski çeviriyle aynı"
    if _duz(aday) == _duz(kaynak):
        return "kaynak aynen döndü"
    kalan = _kaynak_dilde_kalan(aday, source_lang)
    if kalan:
        return f"kaynak dilde kaldı: {kalan}"
    sorun = _yapi_sorunu(kaynak, aday)
    if sorun:
        return sorun
    sorun = yeniden_ceviri_guvenlik_sorunu(kaynak, aday)
    if sorun:
        return sorun
    kayiplar = denetci.paragraf_kayiplari(kaynak, aday, belge_orani=oran)
    if kayiplar:
        return f"kayıp sürüyor [{kayiplar[0].loss_kind}] {kayiplar[0].message[:120]}"
    return None


def _hedefler(rapor: Any) -> List[Tuple[Tuple[int, int], Tuple[int, int], List[str]]]:
    """Kayıp bulgularından onarım hedefleri: ``(kaynak aralığı, çeviri
    aralığı, kayıp türleri)``, çeviri sırasıyla; aynı paragrafın bulguları
    tek hedefte."""
    hedef: Dict[Tuple[Tuple[int, int], Tuple[int, int]], List[str]] = {}
    for issue in getattr(rapor, "issues", []):
        tur = getattr(issue, "loss_kind", "")
        if not tur:
            continue
        anahtar = (tuple(getattr(issue, "source_span", (0, 0))),
                   tuple(getattr(issue, "target_span", (0, 0))))
        hedef.setdefault(anahtar, []).append(tur)
    return sorted(((k[0], k[1], v) for k, v in hedef.items()),
                  key=lambda h: (h[1][0], h[0][0]))


def _aralik(satirlar: List[str], aralik: Tuple[int, int]) -> str:
    return "\n".join(satirlar[aralik[0] - 1:aralik[1]])


def _display_satiri(satir: str) -> bool:
    global _DISPLAY_ORTAMI_RE
    if _DISPLAY_ORTAMI_RE is None:
        from latex_pipeline.qc_engine import _LOSS_DISPLAY_ENVS
        _DISPLAY_ORTAMI_RE = re.compile(
            DISPLAY_OPEN_PATTERN + "|" + DISPLAY_CLOSE_PATTERN
            + r"|^\s*\$\$|\\(?:begin|end)\{(?:"
            + "|".join(_LOSS_DISPLAY_ENVS) + r")\*?\}")
    return bool(_DISPLAY_ORTAMI_RE.search(satir))


def _display_komsusu(satirlar: List[str], aralik: Tuple[int, int]) -> bool:
    """Aralığın hemen önündeki ya da ardındaki (boş satırlar atlanarak)
    satır display matematiğe mi ait?"""
    once = aralik[0] - 2
    while once >= 0 and not satirlar[once].strip():
        once -= 1
    sonra = aralik[1]
    while sonra < len(satirlar) and not satirlar[sonra].strip():
        sonra += 1
    return any(0 <= k < len(satirlar) and _display_satiri(satirlar[k])
               for k in (once, sonra))


def _tasinmis_icerik(kaynak: str, eski: str) -> bool:
    """Eski çeviri, kendi kaynağında olmayan formül ya da sayı taşıyor mu
    (komşu paragraftan taşınmış içerik)?"""
    from latex_pipeline.qc_engine import (_LOSS_INLINE_MIN_CHARS,
                                          _loss_inline_tokens,
                                          _loss_math_stream,
                                          _loss_number_tokens)

    akis = _loss_math_stream(kaynak)
    for tok in _loss_inline_tokens(eski):
        if (len(tok) >= _LOSS_INLINE_MIN_CHARS and not _TEK_KOMUT_RE.match(tok)
                and tok not in akis):
            return True
    return bool(_loss_number_tokens(eski) - _loss_number_tokens(kaynak))


def _atlama_nedeni(kaynak_aralik: Tuple[int, int], ceviri_aralik: Tuple[int, int],
                   turler: List[str], kaynak: List[str], ceviri: List[str]) -> Optional[str]:
    if kaynak_aralik[0] <= 0 or ceviri_aralik[0] <= 0:
        return "hizalamada karşılığı yok"
    if (kaynak_aralik[1] > len(kaynak) or ceviri_aralik[1] > len(ceviri)
            or kaynak_aralik[0] > kaynak_aralik[1]
            or ceviri_aralik[0] > ceviri_aralik[1]):
        return "aralık gövdenin dışında"
    yapisal = [t for t in turler if t in _ONARILMAYAN_TURLER]
    if yapisal:
        return f"yapısal öğe kaybı ({', '.join(sorted(set(yapisal)))})"
    kaynak_metni = _aralik(kaynak, kaynak_aralik)
    eski = _aralik(ceviri, ceviri_aralik)
    if _YAPISAL_RE.search(kaynak_metni) or _YAPISAL_RE.search(eski):
        return "display matematik, ortam ya da başlık içeren paragraf"
    if (_display_komsusu(kaynak, kaynak_aralik)
            or _display_komsusu(ceviri, ceviri_aralik)):
        return ("display formüle komşu paragraf (metin formülün öbür yanına "
                "taşınmış olabilir)")
    if _tasinmis_icerik(kaynak_metni, eski):
        return "çeviride kaynağın komşu paragrafından taşınmış formül ya da sayı var"
    return None


def onar(translated_body: str, source_body: str, *, translator: Any,
         analiz: Callable[[str], Any], source_lang: str = "en") -> KayipOnarimRaporu:
    """Kayıp bulunan paragrafları yeniden çevirt; denetimi geçeni kabul et."""
    rapor = KayipOnarimRaporu(govde=translated_body)
    if (not translated_body or not source_body or translator is None
            or not hasattr(translator, "_safe_translate")):
        return rapor
    once = analiz(translated_body)
    kayip_bulgulari = [i for i in getattr(once, "issues", []) if i.loss_kind]
    rapor.kayip_once = rapor.kayip_sonra = len(kayip_bulgulari)
    if not kayip_bulgulari:
        return rapor

    from latex_pipeline.qc_engine import QCEngine, belge_orani

    baslangic = time.monotonic()
    kaynak_satirlari = source_body.split("\n")
    ceviri_satirlari = translated_body.split("\n")
    oran = belge_orani(source_body, translated_body)
    denetci = QCEngine()
    yeni: Dict[Tuple[int, int], str] = {}

    def _kaydet(kaynak_aralik, ceviri_aralik, turler, durum, deneme=0,
                sorun="", strateji="") -> None:
        rapor.paragraflar.append(dict(
            ceviri=ceviri_aralik, kaynak=kaynak_aralik, turler=turler,
            durum=durum, deneme=deneme, sorun=sorun, strateji=strateji))
        yer = (f"çeviri L{ceviri_aralik[0]}-{ceviri_aralik[1]} "
               f"(kaynak L{kaynak_aralik[0]}-{kaynak_aralik[1]}) "
               f"[{', '.join(sorted(set(turler)))}]")
        if durum == "onarıldı":
            rapor.ayrinti.append(f"{yer}: onarıldı ({deneme}. deneme, {strateji})")
        elif durum == "kaldı":
            rapor.ayrinti.append(f"{yer}: kayıp sürüyor ({deneme} deneme; son "
                                 f"sorun: {sorun})")
        else:
            rapor.ayrinti.append(f"{yer}: denenmedi ({sorun})")

    # Hedef başına durum (belge sırasıyla). Paragraf bütçesi belge sırasına
    # uygulanır; bütçe içindeki hedefin atlama nedeni baştan belirlenir
    # (süre bütçesi uygun hedef sayısıyla ölçeklenir).
    kayitlar: List[Dict[str, Any]] = []
    for sira, (kaynak_aralik, ceviri_aralik, turler) in enumerate(_hedefler(once)):
        hedef: Dict[str, Any] = dict(
            sira=sira, kaynak_aralik=kaynak_aralik, ceviri_aralik=ceviri_aralik,
            turler=turler, atlama="", strateji_sira=0, planlar=[], deneme=0,
            son_sorun="", kabul=None)
        if sira >= KAYIP_ONARIM_EN_COK_PARAGRAF:
            hedef["atlama"] = (f"paragraf bütçesi doldu "
                               f"({KAYIP_ONARIM_EN_COK_PARAGRAF})")
        else:
            hedef["atlama"] = _atlama_nedeni(
                kaynak_aralik, ceviri_aralik, turler, kaynak_satirlari,
                ceviri_satirlari) or ""
        if not hedef["atlama"]:
            hedef["kaynak"] = _aralik(kaynak_satirlari, kaynak_aralik)
            hedef["eski"] = _aralik(ceviri_satirlari, ceviri_aralik)
        kayitlar.append(hedef)
    uygunlar = [h for h in kayitlar if not h["atlama"]]
    butce = _sure_butcesi(len(uygunlar))
    son_an = baslangic + butce

    def _siradaki_plan(hedef: Dict[str, Any]):
        """Hedefin henüz denenmemiş sıradaki bölmesi ``(strateji, plan)``
        ya da None. Önceki bir bölmeyle aynı plan atlanır (açgözlü
        çözümlemede aynı çıktı)."""
        while hedef["strateji_sira"] < len(STRATEJILER):
            strateji = STRATEJILER[hedef["strateji_sira"]]
            hedef["strateji_sira"] += 1
            plan = _satir_parcalari(hedef["kaynak"].split("\n"), strateji,
                                    source_lang)
            anahtar = [(onek, None if p is None else tuple(_duz(x) for x in p))
                       for onek, p in plan]
            if anahtar in hedef["planlar"]:
                continue
            hedef["planlar"].append(anahtar)
            return strateji, plan
        return None

    # Deneme turları: her turda onarılmamış her uygun hedef sıradaki bölmesini
    # alır (en çok bir); tur içinde kaynağı kısa hedef önce, eşitlikte belge
    # sırası.
    tur_sirasi = sorted(uygunlar, key=lambda h: (len(h["kaynak"]), h["sira"]))
    for _ in range(len(STRATEJILER)):
        for hedef in tur_sirasi:
            if hedef["kabul"] is not None or hedef["deneme"] >= KAYIP_ONARIM_DENEME:
                continue
            secim = _siradaki_plan(hedef)
            if secim is None:
                continue
            strateji, plan = secim
            try:
                aday = _aday_uret(translator, plan, son_an)
            except _SureDoldu:
                rapor.durdu = f"süre bütçesi doldu ({butce:.0f} sn)"
                break
            except _ModelKullanilamiyor as exc:
                rapor.durdu = f"model kullanılamıyor: {exc}"
                hedef["son_sorun"] = rapor.durdu
                break
            if hedef["deneme"] == 0:
                rapor.denenen += 1
            hedef["deneme"] += 1
            hedef["son_sorun"] = _kabul_sorunu(
                hedef["kaynak"], aday, hedef["eski"], denetci, oran,
                source_lang) or ""
            if not hedef["son_sorun"]:
                hedef["kabul"] = (aday, strateji)
        if rapor.durdu:
            break
    if not rapor.durdu and len(kayitlar) > KAYIP_ONARIM_EN_COK_PARAGRAF:
        rapor.durdu = kayitlar[KAYIP_ONARIM_EN_COK_PARAGRAF]["atlama"]

    # Sonuç belge sırasıyla yazılır (okur için).
    for hedef in kayitlar:
        konum = (hedef["kaynak_aralik"], hedef["ceviri_aralik"], hedef["turler"])
        if hedef["atlama"]:
            rapor.atlanan += 1
            _kaydet(*konum, "atlandı", sorun=hedef["atlama"])
        elif hedef["kabul"] is not None:
            yeni[hedef["ceviri_aralik"]] = hedef["kabul"][0]
            rapor.onarilan += 1
            _kaydet(*konum, "onarıldı", deneme=hedef["deneme"],
                    strateji=hedef["kabul"][1])
        elif hedef["deneme"]:
            rapor.kalan += 1
            _kaydet(*konum, "kaldı", deneme=hedef["deneme"],
                    sorun=hedef["son_sorun"])
        else:
            rapor.atlanan += 1
            _kaydet(*konum, "atlandı", sorun=(hedef["son_sorun"] or rapor.durdu
                                              or "denenecek farklı bölme yok"))

    rapor.kalan += rapor.atlanan
    if yeni:
        satirlar = list(ceviri_satirlari)
        for (bas, son), metin in sorted(yeni.items(), reverse=True):
            satirlar[bas - 1:son] = metin.split("\n")
        govde = "\n".join(satirlar)
        sonra = analiz(govde)
        kayip_sonra = len([i for i in getattr(sonra, "issues", []) if i.loss_kind])
        if kayip_sonra > rapor.kayip_once:
            rapor.ayrinti.append(
                f"tam analizde kayıp arttı ({rapor.kayip_once} -> "
                f"{kayip_sonra}); onarımlar geri alındı")
            rapor.kalan += rapor.onarilan
            rapor.onarilan = 0
        else:
            rapor.govde = govde
            rapor.degisti = True
            rapor.kayip_sonra = kayip_sonra
    rapor.sure_sn = round(time.monotonic() - baslangic, 1)
    return rapor


def gunluge_yaz(rapor: KayipOnarimRaporu, log: logging.Logger = logger) -> None:
    """Onarım özetini günlüğe yaz (iş yapılmadıysa satır basılmaz)."""
    if not rapor.denenen and not rapor.atlanan:
        return
    log.info("  Kayıp onarımı: %d paragraf yeniden çevrildi, %d onarıldı, %d kaldı",
             rapor.denenen, rapor.onarilan, rapor.kalan)
    if rapor.atlanan:
        log.info("  Kayıp onarımı: %d kayıplı paragraf denenmedi.", rapor.atlanan)
    if rapor.durdu:
        log.warning("  Kayıp onarımı erken bitti: %s", rapor.durdu)
    if rapor.degisti:
        log.info("  Kayıp onarımı: kayıp bulgusu %d -> %d (%.1f sn)",
                 rapor.kayip_once, rapor.kayip_sonra, rapor.sure_sn)
    for satir in rapor.ayrinti:
        log.info("    %s", satir)
