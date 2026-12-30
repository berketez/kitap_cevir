# -*- coding: utf-8 -*-
"""Sayfaların macOS Vision ile ikinci, bağımsız okuması.

Taranmış PDF'de metin Marker'ın OCR'ından gelir. Marker bir satırı, denklem
numarasını, altyazıyı ya da yan yatık bir tabloyu düşürürse metin katmanı
olmadığı için bunu görecek bir kaynak yoktu. macOS'un yerleşik Vision OCR'ı
düzyazıyı çok doğru okur (formülde zayıftır); buradaki okuma iki işte
kullanılır:

1. ``donuk_sayfalar`` / ``dondurulmus_kopya``: yan yatık (90°) sayfalar
   çıkarımdan önce bulunur ve Marker'a yalnız o sayfaları dik çevrilmiş geçici
   bir PDF verilir. Özgün PDF değişmez.
2. ``latex_pipeline.kayip_kurtarma.taranmis_denetle``: okunan satırlar çıkarılan Markdown'da
   aranır; bulunmayanlar geri konur ya da listelenir.
3. ``tablo_oku``: satırları tek satıra sıkışmış tablonun sayfası, tablo
   çizgilerinden bulunan sütunlara bölünüp daha yüksek çözünürlükte yeniden
   okunur (``latex_pipeline.tablo_izgara`` satırları bu okumadan kurar).

Vision, ``ctypes`` ile Objective-C çalışma zamanından çağrılır (ek paket
gerekmez) ve AYRI SÜREÇTE koşar: sistem çerçevesinin çökmesi ya da asılması
çıkarımı düşürmez. Vision yoksa, dil desteklenmiyorsa ya da süre dolarsa sayfa
"okunmadı" sayılır; hiçbir çağıran bunu hata olarak görmez.

Okuma kitap klasöründe ``sayfa_gozu.json`` olarak saklanır ve yalnız kaynak
dosya değişirse yinelenir.
"""
from __future__ import annotations

import contextlib
import json
import logging
import os
import re
import shutil
import subprocess
import sys
import tempfile
import time
from collections import defaultdict
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Dict, Iterator, List, Optional, Sequence, Tuple

logger = logging.getLogger(__name__)

# ---------------------------------------------------------------------------
# Sabitler
# ---------------------------------------------------------------------------

ONBELLEK_ADI = "sayfa_gozu.json"
ONBELLEK_SURUMU = 1
# Aynı dosyadaki tablo okumalarının biçimi (değişirse yalnız onlar yenilenir).
TABLO_SURUMU = 1
# "0" verilirse ikinci okuma hiç yapılmaz (çıkarım eskisi gibi sürer).
KAPAT_DEGISKENI = "KITAPCEVIR_SAYFA_DENETIMI"

# Kaynak dil kodu -> Vision dil kodu.
VISION_DILLERI = {
    "en": "en-US", "de": "de-DE", "ru": "ru-RU",
    "fr": "fr-FR", "es": "es-ES", "it": "it-IT",
}
# Sayfa çizim çözünürlüğü (dpi). 200'de 386 sayfalık taranmış kitap iki
# süreçte 80 sn'de okundu; düzyazıda harf hatası yok denecek kadar az.
CIZIM_DPI = 200
# Süreç sayısı ve ikinci sürecin açılacağı en küçük kitap (sayfa).
SUREC_SAYISI = 2
IKINCI_SUREC_SAYFASI = 24
IKINCI_SUREC_TABLOSU = 4                 # tablo okuması sayfa başına ~3 sn
# Süre sınırı toplam süreye değil İLERLEMEYE bakar: süreç bu kadar saniye hiçbir
# şey yazmazsa asılmış sayılır. Ölçülen ~0,4 sn/sayfa; makine çok yüklüyken tek
# sayfa 15 sn sürebildi, bu yüzden sınır geniştir.
TAKILMA_SN = 180
# Süreç bir sayfada çökerse ya da asılırsa en çok bu kadar kez yeniden
# başlatılır; aynı sayfa ikinci kez takılırsa atlanır.
YENIDEN_BASLATMA = 4
# Hiç sayfa okunmadan bu kadar AYRI sayfada asılan okuma bırakılır: sistem
# çerçevesi o anda çalışmıyordur, kitabın çıkarımı boşuna bekletilmez.
BOS_ASILMA_SINIRI = 2
# Uzun okumada kullanıcıya bu aralıkla (sn) okunan sayfa sayısı bildirilir.
ILERLEME_SN = 20
# Sayfaların en az bu oranı okunduysa okuma saklanır (okunamayan sayfa
# "denetlenmedi" kalır); daha azı saklanmaz, sonraki koşuda yeniden denenir.
SAKLAMA_ORANI = 0.9
# Kitabın dili, art arda okunan örnek sayfalardan anlaşılır: en çok bu kadar
# sayfa denenir, toplanan harf yetince durulur. Dil algılamalı okuma bazı
# formüllü sayfalarda asılı kaldığı için örnek sayfanın sınırı daha kısadır.
DIL_ORNEK_SAYFASI = 6
DIL_YETERLI_HARF = 400
DIL_TAKILMA_SN = 60
DIL_GUVENI = 0.5
# Yan yatık sayfa: harflerin en az bu oranı aynı yan doğrultuda okunmalı ve
# sayfada en az bu kadar harf olmalı. Oran yarıdan büyük: içinde dik duran
# tek tablo ya da eksen adı olan sayfa dönmez.
YON_ORANI = 0.6
YON_EN_AZ_HARF = 40

# -- çizgili tablonun sütun sütun okunması --
# Tablo çizgilerinin arandığı çizim (dpi) ve "koyu" sayılan gri değer.
CIZGI_DPI = 150
KOYU_ESIGI = 140
# Dikey çizgi: en az bu kadar uzun (sayfa boyuna oran), en çok bu kadar kalın
# (punto). Tarama kenarındaki siyah bant kalındır, çizgi sayılmaz.
CIZGI_EN_KISA = 0.05
CIZGI_EN_KALIN = 4.0
# Yatay çizgi tablonun genişliğinin en az bu kadarını kaplar.
YATAY_CIZGI_ORANI = 0.5
# Tablonun dikey çizgisi en uzun dikeyin en az bu kadarıdır (kısası yalnız
# başlık hücresini böler).
DIKEY_CIZGI_ORANI = 0.6
# Dış kenar çizgisi: tablo kenarına bu kadar yakın dikey çizgi sütun açmaz
# (sayfa genişliğine oran).
KENAR_CIZGISI = 0.012
# Denenen küçük eğiklikler (derece): sayfa tarayıcıya hafif yan konmuşsa
# dikey çizgiler ancak düzeltilince kesintisiz görünür.
EGIKLIKLER = (0.0, -0.3, 0.3, -0.6, 0.6, -1.0, 1.0, -1.5, 1.5)
# Tablonun sol ve sağ kenarında çizgi yoksa rakamlar yatay çizginin ucunu
# birkaç punto aşabilir: kenar sütunu bu kadar dışarı açılır (sayfa oranı).
KENAR_SUTUN_PAYI = 0.02
# İki yatay çizgi arası bu kadar yüksekse (sayfa oranı) ayrı okunur: dar
# sütun kesiminde başlık yazısı alttaki sayıların okunmasını bozuyor.
AYRI_BANT = 0.1
# Tablonun ayrı kesimlerle yinelenen okumaları: (çözünürlük, birlikte okunan
# sütun sayısı). Ölçüm (31 satır x 14 sütunluk dört sayfa, 1598 değer): tek
# okuma değerlerin %89-99'unu veriyor ve arada 6 -> 0 gibi yanılıyor.
TABLO_OKUMALARI = ((400, 1), (300, 2), (300, 4))
# Bu okumaların hepsinin aynı vermediği yazı tek başına, kesimi yinelenerek
# okunur: metin tanıma tek duran "1", "0" ya da "»" işaretini hiç görmüyor,
# "1111" olunca görüyor. Kısa yazı yan yana (arası yüksekliğin YAKIN_ARALIK
# katı; daha genişte yine kaçırıyor), eni YAKIN_UZUN yükseklikten uzun yazı alt
# alta dizilir. Denemeler (kopya, kesim payı) sırayla, sonuç çıkana dek yapılır.
# Kopyaların hepsi aynı okunursa UZLASMA oy sayılır.
UZLASMA = 2
YAKIN_DPI = 300
YAKIN_DENEMELER = ((4, 0.2), (4, 0.05), (8, 0.2), (5, 0.1))
YAKIN_ARALIK = 0.35
YAKIN_UZUN = 5.0
# Mürekkep satırları (punto). Yazı LEKE'den yüksektir (en küçük tırnak ~4);
# daha alçak iz ancak CIZGI_ENI kadar geniş ve en çok CIZGI_BOYU kalınsa "—"
# işaretidir (ölçülen 8,6 x 0,5). INCE_IZ'den dar iz dikey çizginin artığıdır
# ("1" rakamı 1,4).
LEKE = 2.5
CIZGI_ENI = 5.0
CIZGI_BOYU = 1.0
INCE_IZ = 1.0
# Sütunu baştan sona kaplayan (bu oran; kenar sütununda yarısı) ve bundan
# alçak iz tablo çizgisidir.
TAM_EN = 0.9
CIZGI_KALINLIGI = 3.5
# "Yukarıdakinin aynısı" işaretinin okunma biçimleri.
_TIRNAK_RE = re.compile(r"^[«»„“”\"‹›<>*•'‘’]+$")
# Kesimin iki yanına konan beyaz pay ve çizgiden içeri pay (punto). Üste ve
# alta pay konmaz: dar sütunda okunan değer sayısını düşürüyor.
TABLO_BEYAZ_PAY = 20.0
TABLO_IC_PAY = 0.4


# ---------------------------------------------------------------------------
# Vision (yalnız alt süreçte çağrılır)
# ---------------------------------------------------------------------------

def _vision_kur():
    """Objective-C köprüsü: ``oku(png, diller, otomatik) -> satırlar``."""
    import ctypes
    from ctypes import (c_bool, c_char_p, c_double, c_float, c_long, c_uint32,
                        c_ulong, c_void_p)

    objc = ctypes.CDLL("/usr/lib/libobjc.A.dylib")
    ctypes.CDLL("/System/Library/Frameworks/Foundation.framework/Foundation")
    ctypes.CDLL("/System/Library/Frameworks/Vision.framework/Vision")
    objc.objc_getClass.restype = c_void_p
    objc.objc_getClass.argtypes = [c_char_p]
    objc.sel_registerName.restype = c_void_p
    objc.sel_registerName.argtypes = [c_char_p]
    objc.objc_autoreleasePoolPush.restype = c_void_p
    objc.objc_autoreleasePoolPop.argtypes = [c_void_p]

    class Dikdortgen(ctypes.Structure):
        _fields_ = [("x", c_double), ("y", c_double), ("w", c_double), ("h", c_double)]

    class Nokta(ctypes.Structure):
        _fields_ = [("x", c_double), ("y", c_double)]

    def ileti(nesne, secici, *args, res=c_void_p, at=()):
        f = ctypes.cast(objc.objc_msgSend,
                        ctypes.CFUNCTYPE(res, c_void_p, c_void_p, *at))
        return f(nesne, objc.sel_registerName(secici.encode()), *args)

    def sinif(ad):
        s = objc.objc_getClass(ad.encode())
        if not s:
            raise RuntimeError("sınıf yok: " + ad)
        return s

    def dizgi(metin):
        return ileti(sinif("NSString"), "stringWithUTF8String:",
                     metin.encode("utf-8"), at=(c_char_p,))

    def py(nesne):
        ham = ileti(nesne, "UTF8String", res=c_char_p) if nesne else None
        return ham.decode("utf-8", "replace") if ham else ""

    def dizi(ogeler):
        a = ileti(sinif("NSMutableArray"), "array")
        for o in ogeler:
            ileti(a, "addObject:", o, res=None, at=(c_void_p,))
        return a

    def oku(png: bytes, diller: Sequence[str], otomatik: bool = False
            ) -> List[Tuple[str, float, Tuple[float, ...], Tuple[float, float]]]:
        havuz = objc.objc_autoreleasePoolPush()
        try:
            veri = ileti(sinif("NSData"), "dataWithBytes:length:", png, len(png),
                         at=(c_char_p, c_ulong))
            isleyici = ileti(
                ileti(sinif("VNImageRequestHandler"), "alloc"),
                "initWithData:orientation:options:", veri, 1,
                ileti(sinif("NSDictionary"), "dictionary"),
                at=(c_void_p, c_uint32, c_void_p))
            istek = ileti(ileti(sinif("VNRecognizeTextRequest"), "alloc"), "init")
            ileti(istek, "setRecognitionLevel:", 0, res=None, at=(c_long,))
            ileti(istek, "setUsesLanguageCorrection:", True, res=None, at=(c_bool,))
            if otomatik and ileti(istek, "respondsToSelector:",
                                  objc.sel_registerName(b"setAutomaticallyDetectsLanguage:"),
                                  res=c_bool, at=(c_void_p,)):
                ileti(istek, "setAutomaticallyDetectsLanguage:", True, res=None,
                      at=(c_bool,))
            hata = c_void_p(0)
            taninan = ileti(istek, "supportedRecognitionLanguagesAndReturnError:",
                            ctypes.byref(hata), at=(c_void_p,))
            adlar = set()
            if taninan:
                for i in range(ileti(taninan, "count", res=c_ulong)):
                    adlar.add(py(ileti(taninan, "objectAtIndex:", i, at=(c_ulong,))))
            kullanilan = [d for d in diller if d in adlar]
            if not kullanilan:
                raise LookupError("dil desteklenmiyor: " + ", ".join(diller))
            ileti(istek, "setRecognitionLanguages:", dizi([dizgi(d) for d in kullanilan]),
                  res=None, at=(c_void_p,))
            hata = c_void_p(0)
            tamam = ileti(isleyici, "performRequests:error:", dizi([istek]),
                          ctypes.byref(hata), res=c_bool, at=(c_void_p, c_void_p))
            if not tamam:
                raise RuntimeError(py(ileti(hata, "localizedDescription")) if hata else "?")
            sonuc = ileti(istek, "results")
            out = []
            for i in range(ileti(sonuc, "count", res=c_ulong) if sonuc else 0):
                g = ileti(sonuc, "objectAtIndex:", i, at=(c_ulong,))
                adaylar = ileti(g, "topCandidates:", 1, at=(c_ulong,))
                if not ileti(adaylar, "count", res=c_ulong):
                    continue
                t = ileti(adaylar, "objectAtIndex:", 0, at=(c_ulong,))
                b = ileti(g, "boundingBox", res=Dikdortgen)
                # Okuma doğrultusu: metnin sol üst köşesinden sağ üst köşesine
                # (Vision'da köken sol alttadır, y yukarı büyür).
                a1 = ileti(g, "topLeft", res=Nokta)
                a2 = ileti(g, "topRight", res=Nokta)
                out.append((py(ileti(t, "string")),
                            float(ileti(t, "confidence", res=c_float)),
                            (b.x, b.y, b.w, b.h), (a2.x - a1.x, a2.y - a1.y)))
            ileti(istek, "release", res=None)
            ileti(isleyici, "release", res=None)
            return out
        finally:
            objc.objc_autoreleasePoolPop(havuz)

    return oku


def _harf_sayisi(metin: str) -> int:
    return sum(1 for c in metin if c.isalnum())


def _aci_sec(oylar: Dict[int, int]) -> int:
    """Harf oylarından sayfayı dik çevirecek açı (saat yönünde; 0 = dik)."""
    toplam = sum(oylar.values())
    if toplam < YON_EN_AZ_HARF:
        return 0
    aci = max(oylar, key=lambda a: oylar[a])
    return aci if aci and oylar[aci] >= YON_ORANI * toplam else 0


def okuma_acisi(satirlar: Sequence[Sequence[Any]]) -> int:
    """Vision satırlarının okuma doğrultusundan sayfanın dönme açısı.

    ``satirlar``: ``(metin, güven, kutu, (dx, dy))``; y yukarı büyür. Yukarı
    okunan yazı (dy > 0) sayfa saat yönünde 90° dönünce dik durur. Satır SAYISI
    değil harf sayısı oylar: yan yatık tabloda dik okunan tek tük sayılar
    çoğunluğu bozmaz."""
    oylar: Dict[int, int] = defaultdict(int)
    for metin, _guven, _kutu, (dx, dy) in satirlar:
        if abs(dy) > abs(dx):
            aci = 90 if dy > 0 else 270
        else:
            aci = 0 if dx >= 0 else 180
        oylar[aci] += _harf_sayisi(metin)
    return _aci_sec(oylar)


def _sayfa_oku(oku, sayfa, diller: Sequence[str], otomatik: bool, dondur: bool
               ) -> Dict[str, Any]:
    """Bir sayfayı oku; yan yatıksa dik çevirip yeniden oku. Kutular dik
    sayfanın sol üst köşesine göre, 0–1 arası [x0, y0, x1, y1]."""
    import fitz

    def cizip_oku(aci: int):
        if aci:
            sayfa.set_rotation((ozgun_aci + aci) % 360)
        try:
            pix = sayfa.get_pixmap(dpi=CIZIM_DPI, colorspace=fitz.csGRAY, alpha=False)
            return oku(pix.tobytes("png"), diller, otomatik), pix.width, pix.height
        finally:
            if aci:
                sayfa.set_rotation(ozgun_aci)

    ozgun_aci = int(sayfa.rotation or 0)
    satirlar, en, boy = cizip_oku(0)
    aci = okuma_acisi(satirlar) if dondur else 0
    if aci:
        donuk, d_en, d_boy = cizip_oku(aci)
        # Dik çevrilince gerçekten düz okunmalı; yoksa açı yanlıştır.
        if okuma_acisi(donuk) == 0 and donuk:
            satirlar, en, boy = donuk, d_en, d_boy
        else:
            aci = 0
    return {"aci": aci, "en": en, "boy": boy, "satir": [
        [m, round(g, 2), [round(x, 4), round(1 - y - h, 4), round(x + w, 4), round(1 - y, 4)]]
        for m, g, (x, y, w, h), _yon in satirlar]}


def _gri(sayfa, dpi: float, egim: float = 0.0):
    """Sayfanın gri görüntüsü (numpy); ``egim``: düzeltilecek eğiklik."""
    import fitz
    import numpy as np

    pix = sayfa.get_pixmap(matrix=fitz.Matrix(dpi / 72, dpi / 72).prerotate(egim),
                           colorspace=fitz.csGRAY, alpha=False)
    return np.frombuffer(pix.samples, dtype=np.uint8).reshape(
        pix.height, pix.stride)[:, :pix.width]


def _uzun_kosular(koyu, en_az: int, en_kalin: int) -> List[Tuple[int, int, int, int]]:
    """Dikey çizgiler: ``(x0, x1, y0, y1)`` piksel (x1 ve y1 dahil değil).

    Her piksel sütununun en uzun kesintisiz koyu koşusu alınır; bir piksellik
    yana kayma ve iki piksellik kopukluk kapatılır (baskı ve tarama hatası)."""
    import numpy as np

    genis = koyu.copy()
    genis[:, 1:] |= koyu[:, :-1]
    genis[:, :-1] |= koyu[:, 1:]
    dolu = genis.copy()
    for k in (1, 2):
        dolu[k:] |= genis[:-k]
    boy, en = dolu.shape
    kosu = np.zeros(en, dtype=np.int64)
    uzun = np.zeros(en, dtype=np.int64)
    bas = np.zeros(en, dtype=np.int64)
    for y in range(boy):
        kosu = np.where(dolu[y], kosu + 1, 0)
        daha = kosu > uzun
        uzun = np.where(daha, kosu, uzun)
        bas = np.where(daha, y - kosu + 1, bas)
    out: List[Tuple[int, int, int, int]] = []
    x = 0
    while x < en:
        if uzun[x] < en_az:
            x += 1
            continue
        son = x
        while son + 1 < en and uzun[son + 1] >= en_az:
            son += 1
        k = x + int(np.argmax(uzun[x:son + 1]))
        # Genişletme çizgiyi iki yandan birer piksel kalınlaştırdı.
        if son - x + 1 - 2 <= en_kalin:
            out.append((x + 1, max(x + 2, son), int(bas[k]), int(bas[k] + uzun[k])))
        x = son + 1
    return out


def _cizgili_tablolar(gri) -> List[Dict[str, Any]]:
    """Sayfadaki çizgili tablolar: ``sutun`` (sütun sınırları), ``cizgi``
    (tablonun yatay çizgileri), ``ust`` / ``alt``. Değerler 0–1 arası.

    Dikey çizgisi olmayan tablo bulunmaz: sütun sınırı kesin bilinmezse değer
    yanlış sütuna düşebilir."""
    koyu = gri < KOYU_ESIGI
    boy, en = koyu.shape
    kalin = max(2, int(round(CIZGI_EN_KALIN * CIZGI_DPI / 72)))
    dikey = _uzun_kosular(koyu, int(CIZGI_EN_KISA * boy), kalin)
    yatay = _uzun_kosular(koyu.T, int(CIZGI_EN_KISA * en), 2 * kalin)
    gruplar: List[List[Tuple[int, int, int, int]]] = []
    for c in sorted(dikey, key=lambda c: c[2] - c[3]):
        for g in gruplar:
            if min(c[3], g[0][3]) - max(c[2], g[0][2]) > 0.5 * (c[3] - c[2]):
                g.append(c)
                break
        else:
            gruplar.append([c])
    out: List[Dict[str, Any]] = []
    for g in gruplar:
        ust, alt = min(c[2] for c in g), max(c[3] for c in g)
        pay = 0.02 * boy
        ici = [c for c in yatay if ust - pay <= (c[0] + c[1]) / 2 <= alt + pay]
        if not ici:
            continue
        sol, sag = min(c[2] for c in ici), max(c[3] for c in ici)
        enler = [c for c in ici if c[3] - c[2] >= YATAY_CIZGI_ORANI * (sag - sol)]
        uzun = max(c[3] - c[2] for c in g)
        ara = sorted((c for c in g if c[3] - c[2] >= DIKEY_CIZGI_ORANI * uzun
                      and sol + KENAR_CIZGISI * en < (c[0] + c[1]) / 2
                      < sag - KENAR_CIZGISI * en), key=lambda c: c[0])
        if not ara or not enler:
            continue
        out.append({
            "sutun": [round(max(0.0, sol / en - KENAR_SUTUN_PAYI), 5)]
            + [round((c[0] + c[1]) / 2 / en, 5) for c in ara]
            + [round(min(1.0, sag / en + KENAR_SUTUN_PAYI), 5)],
            "kalin": [0.0] + [round((c[1] - c[0]) / en, 5) for c in ara] + [0.0],
            "cizgi": [round((c[0] + c[1]) / 2 / boy, 5) for c in sorted(enler)],
            "ust": round(ust / boy, 5), "alt": round(alt / boy, 5)})
    return sorted(out, key=lambda t: t["ust"])


def _murekkep(kesim, olcek: float, tam_en: float = TAM_EN) -> List[List[int]]:
    """Kesimdeki yazı satırları: ``[y0, y1, x0, x1]`` (piksel); ``olcek``:
    punto başına piksel. Leke ve tablo çizgisi atılır, harften ayrı duran
    işaret (й, ё) satırına katılır."""
    import numpy as np

    koyu = kesim < KOYU_ESIGI
    dolu = np.flatnonzero(koyu.any(axis=1))
    if not len(dolu):
        return []
    ham: List[List[int]] = []
    for parca in np.split(dolu, np.flatnonzero(np.diff(dolu) > 1) + 1):
        y0, y1 = int(parca[0]), int(parca[-1]) + 1
        x = np.flatnonzero(koyu[y0:y1].any(axis=0))
        x0, x1 = int(x[0]), int(x[-1]) + 1
        if x1 - x0 >= tam_en * kesim.shape[1] and y1 - y0 <= CIZGI_KALINLIGI * olcek:
            continue
        ham.append([y0, y1, x0, x1])
    boylar = sorted(a[1] - a[0] for a in ham if a[1] - a[0] >= LEKE * olcek)
    boy = boylar[len(boylar) // 2] if boylar else 0
    out: List[List[int]] = []
    for a in ham:
        if out and a[0] - out[-1][1] <= 0.25 * boy and a[1] - out[-1][0] <= 1.35 * boy \
                and min(a[1] - a[0], out[-1][1] - out[-1][0]) < 0.5 * boy:
            b = out[-1]
            out[-1] = [b[0], a[1], min(a[2], b[2]), max(a[3], b[3])]
        else:
            out.append(a)
    return [a for a in out if a[3] - a[2] >= INCE_IZ * olcek and (
        a[1] - a[0] >= LEKE * olcek
        or (a[3] - a[2] >= CIZGI_ENI * olcek and a[1] - a[0] <= CIZGI_BOYU * olcek))]


def _oy_bicimi(metin: str) -> str:
    """Okunan metnin karşılaştırma ve yazım biçimi: sayının içindeki boşluk ve
    yanlış ayırıcı ("15; 0948"), işareti ("- 398") ve ardına takılan aksanlı
    harf çöpü ("10,4912îŚ") temizlenir; sözcükler aynen kalır."""
    t = " ".join(metin.split())
    m = re.match(r"^[·•.'‘’`,]*([-–—−~]?\s*\(?\s*[-–—−]?\s*\d[\d\s.,;:]*(?:[-–—−/÷]\s*\d[\d\s.,;:]*)*"
                 r"\s*[-–—−]?\)?\s*%?)[^0-9A-Za-zА-Яа-яЁё]*(?:[À-ž][^0-9A-Za-zА-Яа-яЁё]*)*$", t)
    if not m:
        return t
    t = re.sub(r"\s+", "", m.group(1))
    t = re.sub(r"[–—−]", "-", t)
    t = re.sub(r"(?<=\d)[;:](?=\d)", ",", t)
    return t.rstrip(".,;:")


def _satira_dagit(metin: str, kutu: Sequence[float], sutun: Sequence[float]
                  ) -> List[Tuple[int, str, float]]:
    """Okunan parçayı sütunlara dağıt: ``(sütun, metin, x)``. Birkaç sütunu
    kaplayan parça sözcüklere bölünür; sözcük sayısı sütun sayısını tutmazsa
    parça kullanılmaz (hangi sütunun değeri olduğu bilinemez)."""
    x0, x1 = kutu[0], kutu[2]
    n = len(sutun) - 1
    kapsanan = [i for i in range(n)
                if min(x1, sutun[i + 1]) - max(x0, sutun[i]) > 0.25 * min(
                    x1 - x0, sutun[i + 1] - sutun[i])]
    if len(kapsanan) <= 1:
        orta = (x0 + x1) / 2
        return [(i, metin, x0) for i in range(n) if sutun[i] <= orta < sutun[i + 1]]
    sozcukler = metin.split()
    if len(sozcukler) != len(kapsanan):
        return []
    return [(i, w, max(x0, sutun[i])) for i, w in zip(kapsanan, sozcukler)]


def _bantlar(tablo: Dict[str, Any]) -> List[Tuple[float, float]]:
    """Tablonun ayrı okunacak bantları: yüksek bant tek başına, aradaki alçak
    bantlar (başlık katları, her satırı çizgili tablo) birlikte."""
    ust, alt = tablo["ust"], tablo["alt"]
    kesim = [ust] + [c for c in tablo["cizgi"] if ust < c < alt] + [alt]
    out: List[Tuple[float, float]] = []
    bas = ust
    for a, b in zip(kesim, kesim[1:]):
        if b - a >= AYRI_BANT:
            if a > bas:
                out.append((bas, a))
            out.append((a, b))
            bas = b
    if alt > bas:
        out.append((bas, alt))
    return out


def _tablo_oku(oku, goruntu, tablo: Dict[str, Any], diller: Sequence[str]) -> None:
    """Tablonun sütunlarındaki yazı satırlarını oku ve ``tablo["satir"]``
    alanına yaz: sütun başına ``[y0, y1, x0, x1, {metin: oy}]`` listesi.

    ``goruntu(dpi)``: sayfanın gri görüntüsü. Satırlar mürekkepten bulunur;
    metin tanıma yalnız içlerini doldurur. Okunamayan satırın oyu boştur."""
    import fitz
    import numpy as np

    sutun, kalin = tablo["sutun"], tablo.pop("kalin")
    n = len(sutun) - 1

    def tani(kesim) -> List[Tuple[str, Tuple[float, ...]]]:
        """Yanlarına beyaz pay konmuş kesimi oku: ``(metin, kutu)``; kutu
        kesimin pikselleriyle."""
        pay = int(kesim.shape[0] if kesim.shape[0] < kesim.shape[1] else beyaz)
        tuval = np.full((kesim.shape[0], kesim.shape[1] + 2 * pay), 255, dtype=np.uint8)
        tuval[:, pay:pay + kesim.shape[1]] = kesim
        th, tw = tuval.shape
        pix = fitz.Pixmap(fitz.csGRAY, tw, th, tuval.tobytes(), False)
        # Ters ya da yan okunmuş parça değer değildir.
        return [(m, (x * tw - pay, (1 - y - h) * th, (x + w) * tw - pay, (1 - y) * th))
                for m, _g, (x, y, w, h), (dx, dy) in oku(pix.tobytes("png"), diller)
                if dx > 0 and abs(dy) <= abs(dx)]

    satirlar: List[List[List[Any]]] = [[] for _ in range(n)]
    okumalar: List[List[List[Tuple[float, float, str]]]] = []
    for sira, (dpi, birlikte) in enumerate(TABLO_OKUMALARI):
        g = goruntu(dpi)
        boy, en = g.shape
        olcek = dpi / 72
        ic, beyaz = TABLO_IC_PAY * olcek, TABLO_BEYAZ_PAY * olcek
        parcalar: List[List[Tuple[float, float, str]]] = [[] for _ in range(n)]
        for ust, alt in _bantlar(tablo):
            y0, y1 = int(ust * boy), int(np.ceil(alt * boy))
            for i in range(0, n, birlikte):
                j = min(i + birlikte, n)
                x0 = int(np.ceil((sutun[i] + kalin[i] / 2) * en + ic))
                x1 = int((sutun[j] - kalin[j] / 2) * en - ic)
                kesim = g[y0:y1, x0:x1]
                if not kesim.size:
                    continue
                if not sira:
                    satirlar[i] += [[(y0 + a) / boy, (y0 + b) / boy, (x0 + c) / en,
                                     (x0 + d) / en, {}] for a, b, c, d in _murekkep(
                                         kesim, olcek, TAM_EN if 0 < i < n - 1 else TAM_EN / 2)]
                for m, k in tani(kesim):
                    kutu = ((x0 + k[0]) / en, (y0 + k[1]) / boy, (x0 + k[2]) / en, (y0 + k[3]) / boy)
                    for s, metin, x in _satira_dagit(m, kutu, sutun):
                        parcalar[s].append(((kutu[1] + kutu[3]) / 2, x, metin))
        okumalar.append(parcalar)
    boylar = sorted(ln[1] - ln[0] for sut in satirlar for ln in sut)
    for s in range(n):
        satirlar[s] = _satir_ayir(satirlar[s], [[p[0] for p in o[s]] for o in okumalar],
                                  boylar[len(boylar) // 2] if boylar else 0.0)
        for parcalar in okumalar:
            for ln in satirlar[s]:
                ici = sorted((x, m) for y, x, m in parcalar[s] if ln[0] <= y <= ln[1])
                metin = _oy_bicimi(" ".join(m for _x, m in ici))
                if metin:
                    ln[4][metin] = ln[4].get(metin, 0) + 1
    g = goruntu(YAKIN_DPI)
    boy, en = g.shape
    olcek = YAKIN_DPI / 72
    beyaz = TABLO_BEYAZ_PAY * olcek
    for s in range(n):
        for ln in satirlar[s]:
            if max(ln[4].values(), default=0) == len(TABLO_OKUMALARI):
                continue
            if (ln[1] - ln[0]) * boy < LEKE * olcek:
                ln[4]["—"] = UZLASMA        # görüntüden: düz çizgi
                continue
            for kopya, pay in YAKIN_DENEMELER:
                pay *= ln[1] - ln[0]
                kesim = g[int(max(0, ln[0] - pay) * boy):int((ln[1] + pay) * boy) + 1,
                          int(max(0.0, ln[2] * en - olcek)):int(ln[3] * en + olcek) + 1]
                kb, ke = kesim.shape
                uzun = ke > YAKIN_UZUN * kb
                ara = np.full((kb, max(1, int(YAKIN_ARALIK * kb))), 255, dtype=np.uint8)
                kenar = np.full((kb // 2, ke), 255, dtype=np.uint8)
                if uzun:
                    dizi = np.concatenate([kenar] + [kesim, kenar] * kopya)
                else:
                    dizi = np.concatenate([kesim, ara] * kopya, axis=1)
                    kenar = np.full((kb // 2, dizi.shape[1]), 255, dtype=np.uint8)
                    dizi = np.concatenate([kenar, dizi, kenar])
                # Alt alta dizilişte önce kopya sırası, sonra soldan sağa.
                boyu = kb + kb // 2
                parca = sorted(tani(dizi), key=lambda p: (
                    int((p[1][1] + p[1][3]) / 2 / boyu) if uzun else 0, p[1][0]))
                metin, oy = _yinelenen(" ".join(m for m, _k in parca), kopya)
                if metin:
                    ln[4][metin] = ln[4].get(metin, 0) + oy
                    break
    tablo["satir"] = [[[round(v, 5) for v in ln[:4]] + [ln[4]] for ln in sut]
                      for sut in satirlar]


def _satir_ayir(satirlar: List[List[Any]], okumalar: Sequence[Sequence[float]],
                boy: float) -> List[List[Any]]:
    """Birbirine değen iki yazı satırı mürekkepte tek parça görünür: olağan
    satır boyunu (``boy``) çok aşan parça, içinde en çok ayrı satır gören
    okumanın satır ortalarından bölünür."""
    out: List[List[Any]] = []
    for ln in satirlar:
        en_iyi: List[float] = []
        for merkezler in okumalar if ln[1] - ln[0] > 1.6 * boy else ():
            y = sorted(m for m in merkezler if ln[0] <= m <= ln[1])
            kume = [m for i, m in enumerate(y) if not i or m - y[i - 1] > 0.6 * boy]
            en_iyi = max(en_iyi, kume, key=len)
        sinir = [ln[0]] + [(a + b) / 2 for a, b in zip(en_iyi, en_iyi[1:])] + [ln[1]]
        out += [[a, b] + ln[2:4] + [{}] for a, b in zip(sinir, sinir[1:])]
    return out


def _yinelenen(okunan: str, kopya: int) -> Tuple[str, int]:
    """Yinelenmiş kesimin okumasından bir kopyanın metni ve oyu: metin kopya
    sayısı kadar yineleniyorsa UZLASMA, kopyaların yarıdan çoğu aynıysa 1."""
    sozcuk = okunan.split()
    duz = "".join(sozcuk)
    if _TIRNAK_RE.match(duz):
        return "»", UZLASMA
    k = len(sozcuk) // kopya
    if k and sozcuk == sozcuk[:k] * kopya:
        return _oy_bicimi(" ".join(sozcuk[:k])), UZLASMA
    n = len(duz) // kopya
    if n and duz == duz[:n] * kopya:
        return _oy_bicimi(duz[:n]), UZLASMA
    if k and len(sozcuk) == k * kopya:
        parca = [" ".join(sozcuk[i:i + k]) for i in range(0, len(sozcuk), k)]
        en_cok = max(set(parca), key=parca.count)
        if parca.count(en_cok) > kopya // 2:
            return _oy_bicimi(en_cok), 1
    return "", 0


def _tablo_sayfasi_oku(oku, sayfa, aci: int, diller: Sequence[str]) -> Dict[str, Any]:
    """Sayfadaki çizgili tabloları sütun sütun oku. Kutular dik (ve eğikliği
    düzeltilmiş) sayfanın sol üst köşesine göre, 0–1 arasıdır."""
    ozgun_aci = int(sayfa.rotation or 0)
    if aci:
        sayfa.set_rotation((ozgun_aci + aci) % 360)
    try:
        egim, tablolar = 0.0, []
        for aday in EGIKLIKLER:
            bulunan = _cizgili_tablolar(_gri(sayfa, CIZGI_DPI, aday))
            if sum(len(t["sutun"]) for t in bulunan) > sum(len(t["sutun"]) for t in tablolar):
                egim, tablolar = aday, bulunan
            if aday == 0.0 and tablolar:
                break
        bellek: Dict[int, Any] = {}

        def goruntu(dpi: int):
            if dpi not in bellek:
                bellek[dpi] = _gri(sayfa, dpi, egim)
            return bellek[dpi]

        for t in tablolar:
            _tablo_oku(oku, goruntu, t, diller)
        return {"satir": [], "egim": egim, "tablolar": tablolar}
    finally:
        if aci:
            sayfa.set_rotation(ozgun_aci)


def _isci(argv: Sequence[str]) -> int:
    """Alt süreç: görev dosyasındaki sayfaları okur, her sayfayı bir JSON
    satırı olarak hemen yazar (yarıda kalırsa okunanlar kaybolmaz)."""
    import fitz

    gorev = json.loads(Path(argv[0]).read_text(encoding="utf-8"))
    oku = _vision_kur()
    doc = fitz.open(gorev["pdf"])
    with open(gorev["cikti"], "a", encoding="utf-8") as f:
        for s in gorev["sayfalar"]:
            f.write(json.dumps({"basla": s}) + "\n")
            f.flush()
            try:
                if gorev.get("tablo_acilari") is not None:
                    kayit = _tablo_sayfasi_oku(
                        oku, doc[s], int(gorev["tablo_acilari"].get(str(s), 0)),
                        gorev["diller"])
                else:
                    kayit = _sayfa_oku(oku, doc[s], gorev["diller"], gorev["otomatik"],
                                       gorev["dondur"])
            except LookupError as exc:
                print(exc, file=sys.stderr)
                return 3
            except Exception as exc:  # noqa: BLE001 - sayfa okunamadı, sonrakine geç
                print("sayfa %d: %s" % (s + 1, exc), file=sys.stderr)
                continue
            kayit["s"] = s
            f.write(json.dumps(kayit, ensure_ascii=False) + "\n")
            f.flush()
    return 0


# ---------------------------------------------------------------------------
# Ana süreç: okumayı yürütme
# ---------------------------------------------------------------------------

def kullanilabilir() -> bool:
    """Bu makinede ikinci okuma denenebilir mi (ucuz ön denetim)?"""
    return (sys.platform == "darwin"
            and os.environ.get(KAPAT_DEGISKENI, "").strip() != "0"
            and Path("/System/Library/Frameworks/Vision.framework").exists())


def _oku_sayfalar(pdf: str, sayfalar: Sequence[int], diller: Sequence[str],
                  otomatik: bool = False, dondur: bool = True,
                  takilma_sn: float = TAKILMA_SN,
                  yeniden: int = YENIDEN_BASLATMA,
                  ilerleme=None,
                  tablo_acilari: Optional[Dict[int, int]] = None
                  ) -> Dict[int, Dict[str, Any]]:
    """Sayfaları (0'dan) alt süreçlerde oku. Okunamayan sayfa sonuçta yoktur.
    ``ilerleme(okunan, toplam)``: gerçek sayaçla, en çok ILERLEME_SN'de bir.
    ``tablo_acilari`` verilirse sayfanın metni değil çizgili tabloları okunur."""
    sayfalar = list(sayfalar)
    if not sayfalar:
        return {}
    n = SUREC_SAYISI if len(sayfalar) >= (
        IKINCI_SUREC_SAYFASI if tablo_acilari is None else IKINCI_SUREC_TABLOSU) else 1
    kok = str(Path(__file__).resolve().parent.parent)
    sonuc: Dict[int, Dict[str, Any]] = {}
    takilan: set = set()
    with tempfile.TemporaryDirectory(prefix="sayfa_gozu_") as gecici:
        def baslat(no: int, liste: List[int]):
            cikti = Path(gecici) / ("cikti_%d.jsonl" % no)
            gorev = Path(gecici) / ("gorev_%d.json" % no)
            gorev.write_text(json.dumps({
                "pdf": str(pdf), "sayfalar": liste, "diller": list(diller),
                "otomatik": otomatik, "dondur": dondur, "cikti": str(cikti),
                "tablo_acilari": tablo_acilari}),
                encoding="utf-8")
            hata = open(Path(gecici) / ("hata_%d.txt" % no), "a", encoding="utf-8")
            try:
                surec = subprocess.Popen(
                    [sys.executable, "-m", "latex_pipeline.sayfa_gozu", str(gorev)],
                    cwd=kok, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                    stderr=hata)
            finally:
                hata.close()
            return surec, cikti

        def topla(cikti: Path) -> Optional[int]:
            """Okunanları al; yarıda kalan (başlamış, bitmemiş) sayfayı döndür."""
            acik = None
            try:
                satirlar = cikti.read_text(encoding="utf-8").splitlines()
            except OSError:
                return None
            for ln in satirlar:
                try:
                    k = json.loads(ln)
                except ValueError:
                    continue
                if "basla" in k:
                    acik = int(k["basla"])
                else:
                    sonuc[int(k.pop("s"))] = k
                    acik = None
            return acik

        def is_ac(no: int, liste: List[int], deneme: int) -> Dict[str, Any]:
            surec, cikti = baslat(no, liste)
            return {"surec": surec, "cikti": cikti, "liste": liste, "deneme": deneme,
                    "boyut": -1, "an": time.monotonic()}

        def takildi(i: Dict[str, Any]) -> bool:
            try:
                boyut = i["cikti"].stat().st_size
            except OSError:
                boyut = 0
            if boyut != i["boyut"]:
                i["boyut"], i["an"] = boyut, time.monotonic()
            return time.monotonic() - i["an"] > takilma_sn

        def okunan_sayisi() -> int:
            n_sayfa = 0
            for yol in Path(gecici).glob("cikti_*.jsonl"):
                with contextlib.suppress(OSError):
                    n_sayfa += yol.read_bytes().count(b'"satir":')
            return n_sayfa

        isler = {no: is_ac(no, sayfalar[no::n], 0) for no in range(n)}
        asilan: set = set()
        son_bildirim = time.monotonic()
        try:
            while isler:
                if ilerleme is not None and time.monotonic() - son_bildirim >= ILERLEME_SN:
                    son_bildirim = time.monotonic()
                    ilerleme(okunan_sayisi(), len(sayfalar))
                for no, i in list(isler.items()):
                    kod = i["surec"].poll()
                    if kod is None:
                        if not takildi(i):
                            continue
                        i["surec"].kill()
                        kod = i["surec"].wait()
                        asildi = True
                    else:
                        asildi = False
                    del isler[no]
                    acik = topla(i["cikti"])
                    if asildi:
                        asilan.add(acik)
                    if (len(asilan) >= BOS_ASILMA_SINIRI and not sonuc
                            and not okunan_sayisi()):
                        logger.info("Sayfa okuması bırakıldı: ilk %d sayfada da yanıt "
                                    "gelmedi.", len(asilan))
                        return {}
                    if kod < 0 and acik in i["liste"] and i["deneme"] < yeniden:
                        # Çökme ya da asılma: sayfayı bir kez daha dene, yine
                        # takılırsa atla; kalanı sürdür.
                        ikinci = acik in takilan
                        takilan.add(acik)
                        logger.info("Sayfa %d okunurken süreç durdu (kod %d); %s.",
                                    acik + 1, kod,
                                    "sayfa atlandı" if ikinci else "yeniden deneniyor")
                        kalan = i["liste"][i["liste"].index(acik) + (1 if ikinci else 0):]
                        if kalan:
                            isler[no] = is_ac(no, kalan, i["deneme"] + 1)
                    elif kod:
                        ayrinti = (Path(gecici) / ("hata_%d.txt" % no)).read_text(
                            encoding="utf-8", errors="replace").strip()[-400:]
                        logger.info("Sayfa okuması bitmedi (kod %d): %s", kod, ayrinti)
                if isler:
                    time.sleep(0.05)
        finally:
            for i in isler.values():
                i["surec"].kill()
                i["surec"].wait()
                topla(i["cikti"])
    return sonuc


@dataclass
class Okuma:
    """Kitabın ikinci okuması. ``sayfalar``: sayfa (0'dan) -> ``{"aci", "en",
    "boy", "satir": [[metin, güven, [x0, y0, x1, y1]], …]}``. ``tablolar``:
    sayfa -> sütun sütun okunmuş çizgili tablolar (yalnız istenen sayfalar,
    bkz. ``tablo_oku``); okunacak PDF ve önbellek dosyası bilinmiyorsa boştur."""
    dil: str = ""
    sayfa_sayisi: int = 0
    sayfalar: Dict[int, Dict[str, Any]] = field(default_factory=dict)
    tablolar: Dict[int, List[Dict[str, Any]]] = field(default_factory=dict)
    pdf: str = ""
    sha1: str = ""
    onbellek: str = ""
    # Yalnız bir bölümü taranmış kitapta görüntüsü okunan sayfalar; öteki
    # sayfaların satırları metin katmanındandır (sayfanın yeri ve yinelenen üst
    # bilgi onlarla bulunur, kendileri denetlenmez). Bütünü taranmışsa ``None``.
    taranan: Optional[List[int]] = None

    def donuk(self) -> Dict[int, int]:
        return {s: int(k["aci"]) for s, k in sorted(self.sayfalar.items()) if k.get("aci")}


def _dil_bul(pdf: str, sayfa_sayisi: int) -> Optional[str]:
    """Kitabın dili, birkaç sayfanın dil algılamalı okumasından."""
    from core.lang_detect import detect_language

    adim = max(1, sayfa_sayisi // (DIL_ORNEK_SAYFASI + 1))
    metin = ""
    bos = 0
    for s in sorted({min(sayfa_sayisi - 1, adim * (i + 1)) for i in range(DIL_ORNEK_SAYFASI)}):
        okunan = _oku_sayfalar(pdf, [s], list(VISION_DILLERI.values()), otomatik=True,
                               dondur=False, takilma_sn=DIL_TAKILMA_SN, yeniden=0)
        bos = 0 if okunan else bos + 1
        if bos >= BOS_ASILMA_SINIRI and not metin:
            return None
        for k in okunan.values():
            metin += "\n".join(ln[0] for ln in k["satir"] if ln[1] >= DIL_GUVENI) + "\n"
        if _harf_sayisi(metin) >= DIL_YETERLI_HARF:
            dil = detect_language(metin)[0]
            if dil in VISION_DILLERI:
                return dil
    return None


def _onbellek_oku(yol: Path, sha1: str) -> Optional[Okuma]:
    try:
        v = json.loads(yol.read_text(encoding="utf-8"))
        if v.get("surum") != ONBELLEK_SURUMU or v.get("source_sha1") != sha1:
            return None
        tablolar = v.get("tablolar", {}) if v.get("tablo_surumu") == TABLO_SURUMU else {}
        return Okuma(v["dil"], int(v["sayfa"]),
                     {int(s): k for s, k in v["sayfalar"].items()},
                     {int(s): list(k) for s, k in tablolar.items()},
                     taranan=None if v.get("taranan") is None
                     else [int(s) for s in v["taranan"]])
    except (OSError, ValueError, KeyError, TypeError, AttributeError):
        return None


def _onbellek_yaz(okuma: Okuma) -> None:
    """Okumayı kitap klasörüne yaz. Sayfaların çoğu okunamadıysa yazılmaz:
    sonraki koşuda yeniden denensin."""
    beklenen = (range(okuma.sayfa_sayisi) if okuma.taranan is None else okuma.taranan)
    if not okuma.onbellek or (sum(s in okuma.sayfalar for s in beklenen)
                              < SAKLAMA_ORANI * len(beklenen)):
        return
    yol = Path(okuma.onbellek)
    try:
        gecici = yol.with_suffix(".tmp")
        gecici.write_text(json.dumps({
            "surum": ONBELLEK_SURUMU, "source_sha1": okuma.sha1, "dil": okuma.dil,
            "sayfa": okuma.sayfa_sayisi, "taranan": okuma.taranan,
            "sayfalar": okuma.sayfalar,
            "tablo_surumu": TABLO_SURUMU, "tablolar": okuma.tablolar}, ensure_ascii=False),
            encoding="utf-8")
        gecici.replace(yol)
    except OSError as exc:
        logger.info("%s yazılamadı: %s", ONBELLEK_ADI, exc)


# Bu süreçte okunamayan kitaplar (kaynak SHA-1'i): aynı koşunun ikinci adımı
# (kayıp denetimi) aynı beklemeyi baştan yaşamasın.
_OKUNAMAYANLAR: set = set()


def _katman_satirlari(pdf: Path, haric: Sequence[int]) -> Dict[int, Dict[str, Any]]:
    """Metin katmanlı sayfaların satırları, ikinci okumanın biçiminde."""
    import fitz

    out: Dict[int, Dict[str, Any]] = {}
    atla = set(haric)
    with fitz.open(str(pdf)) as doc:
        for s, sayfa in enumerate(doc):
            if s in atla:
                continue
            en, boy = sayfa.rect.width or 1.0, sayfa.rect.height or 1.0
            satir = []
            for blok in sayfa.get_text("dict", flags=0).get("blocks", []):
                for ln in blok.get("lines", []):
                    metin = "".join(p.get("text", "") for p in ln.get("spans", [])).strip()
                    if metin:
                        r = fitz.Rect(ln["bbox"]) * sayfa.rotation_matrix
                        satir.append([metin, 1.0, [
                            round(r.x0 / en, 4), round(r.y0 / boy, 4),
                            round(r.x1 / en, 4), round(r.y1 / boy, 4)]])
            out[s] = {"aci": 0, "en": en, "boy": boy, "satir": satir}
    return out


def kitap_oku(pdf_path: str | Path, klasor: str | Path, dil: Optional[str] = None,
              bildir=None, ilerleme=None, taranan: Optional[Sequence[int]] = None
              ) -> Optional[Okuma]:
    """Taranmış kitabın bütün sayfalarını oku (varsa saklanan okumayı ver).

    ``None``: okuma yapılamadı (Vision yok, dil desteklenmiyor, sayfaların
    hiçbiri okunamadı); çağıran denetimi atlar. ``bildir``: okuma gerçekten
    başlıyorsa sayfa sayısıyla çağrılan işlev. ``taranan``: kitabın yalnız bu
    sayfaları taranmıştır; görüntüden onlar okunur, ötekilerin satırları ve
    kitabın dili metin katmanından alınır."""
    from yol_a_ortak import sha1_of_file

    pdf = Path(str(pdf_path))
    onbellek = Path(str(klasor)) / ONBELLEK_ADI
    try:
        sha1 = sha1_of_file(pdf)
        saklanan = _onbellek_oku(onbellek, sha1)
        if saklanan is not None:
            saklanan.pdf, saklanan.sha1, saklanan.onbellek = str(pdf), sha1, str(onbellek)
            return saklanan
        if not kullanilabilir() or sha1 in _OKUNAMAYANLAR:
            return None
        import fitz
        with fitz.open(str(pdf)) as doc:
            sayfa_sayisi = 0 if doc.needs_pass else len(doc)
        if not sayfa_sayisi:
            return None
        okunacak = sorted(set(taranan)) if taranan else list(range(sayfa_sayisi))
        katman = _katman_satirlari(pdf, okunacak) if taranan else {}
        if bildir is not None:
            bildir(len(okunacak))
        if dil not in VISION_DILLERI and katman:
            from core.lang_detect import detect_language
            dil = detect_language("\n".join(
                ln[0] for k in katman.values() for ln in k["satir"]))[0]
        if dil not in VISION_DILLERI:
            dil = _dil_bul(str(pdf), sayfa_sayisi)
        if dil is None:
            _OKUNAMAYANLAR.add(sha1)
            logger.info("Sayfaların ikinci okuması atlandı: kitabın dili anlaşılamadı "
                        "ya da desteklenmiyor.")
            return None
        t0 = time.monotonic()
        sayfalar = _oku_sayfalar(str(pdf), okunacak, [VISION_DILLERI[dil]],
                                 ilerleme=ilerleme)
        if not sayfalar:
            _OKUNAMAYANLAR.add(sha1)
            return None
        logger.info("İkinci okuma: %d/%d sayfa, dil %s, %.0f sn", len(sayfalar),
                    len(okunacak), dil, time.monotonic() - t0)
        okuma = Okuma(dil, sayfa_sayisi, {**katman, **sayfalar}, pdf=str(pdf), sha1=sha1,
                      onbellek=str(onbellek), taranan=okunacak if taranan else None)
    except Exception as exc:  # noqa: BLE001 - denetim çıkarımı durdurmaz
        logger.warning("Sayfaların ikinci okuması atlandı (%s): %s",
                       type(exc).__name__, exc)
        return None
    _onbellek_yaz(okuma)
    return okuma


def tablo_oku(okuma: Okuma, sayfalar: Sequence[int]) -> Dict[int, List[Dict[str, Any]]]:
    """Verilen sayfalardaki (0'dan) çizgili tablolar, sütun sütun okunmuş.

    Tablo: ``{"sutun": [x, …], "cizgi": [y, …], "ust", "alt", "satir": [sütun
    başına [[y0, y1, x0, x1, {metin: oy}], …]]}``; değerler dik sayfada 0–1
    arası. Bir kez okunan sayfa ``okuma``da ve önbellekte saklanır. Okuma
    yapılamıyorsa sayfa sonuçta yoktur. Yalnız bir bölümü taranmış kitapta
    metin katmanlı sayfanın tablosu okunmaz."""
    if okuma.taranan is not None:
        sayfalar = [s for s in sayfalar if s in okuma.taranan]
    eksik = [s for s in sayfalar if s not in okuma.tablolar]
    if eksik and okuma.pdf and okuma.dil in VISION_DILLERI and kullanilabilir():
        logger.info("Tablo okuması: satırları sıkışmış tabloların %d sayfası sütun sütun "
                    "yeniden okunuyor.", len(eksik))
        acilar = okuma.donuk()
        okunan = _oku_sayfalar(okuma.pdf, eksik, [VISION_DILLERI[okuma.dil]],
                               tablo_acilari={s: acilar.get(s, 0) for s in eksik})
        for s, k in okunan.items():
            okuma.tablolar[s] = k.get("tablolar", [])
        if okunan:
            _onbellek_yaz(okuma)
    return {s: okuma.tablolar[s] for s in sayfalar if s in okuma.tablolar}


# ---------------------------------------------------------------------------
# Yan yatık sayfalar
# ---------------------------------------------------------------------------

def _katman_donukleri(pdf: Path) -> Dict[int, int]:
    """Metin katmanlı PDF'de yan yatık sayfalar: PyMuPDF satır doğrultusu
    (``dir``; y aşağı büyür). ``dir`` sayfanın kendi dönüşünü (/Rotate)
    içermez; görünen doğrultu dönüş matrisiyle bulunur, yoksa zaten dik duran
    yatay sayfalar yan yatık sanılırdı."""
    import fitz

    out: Dict[int, int] = {}
    with fitz.open(str(pdf)) as doc:
        if doc.needs_pass:
            return out
        for s, sayfa in enumerate(doc):
            oylar: Dict[int, int] = defaultdict(int)
            m = sayfa.rotation_matrix
            for blok in sayfa.get_text("dict", flags=0).get("blocks", []):
                for ln in blok.get("lines", []):
                    x, y = ln.get("dir", (1.0, 0.0))
                    dx, dy = x * m.a + y * m.c, x * m.b + y * m.d
                    if abs(dy) > abs(dx):
                        aci = 90 if dy < 0 else 270
                    else:
                        aci = 0 if dx >= 0 else 180
                    oylar[aci] += sum(_harf_sayisi(p.get("text", ""))
                                      for p in ln.get("spans", []))
            aci = _aci_sec(oylar)
            if aci:
                out[s] = aci
    return out


def donuk_sayfalar(pdf_path: str | Path, klasor: str | Path, bildir=None,
                   ilerleme=None) -> Dict[int, int]:
    """Yan yatık sayfalar: sayfa (0'dan) -> dik çevirecek açı (saat yönünde).

    Metin katmanı varsa satır doğrultusundan, taranmış PDF'de ve metin katmanlı
    kitabın taranmış sayfalarında ikinci okumadan bulunur. Bulunamıyorsa boş
    sözlük (çıkarım eskisi gibi sürer)."""
    try:
        from latex_pipeline import pdf_metin_onarim as _pmo

        pdf = Path(str(pdf_path))
        if _pmo.metin_katmani_var(str(pdf)):
            donuk = _katman_donukleri(pdf)
            taranan = _pmo.taranmis_sayfalar(str(pdf))
            okuma = kitap_oku(pdf, klasor, bildir=bildir, ilerleme=ilerleme,
                              taranan=taranan) if taranan else None
            if okuma is not None:
                donuk.update(okuma.donuk())
            return donuk
        if not _pmo.taranmis_pdf(str(pdf)):
            return {}
        okuma = kitap_oku(pdf, klasor, bildir=bildir, ilerleme=ilerleme)
        return okuma.donuk() if okuma is not None else {}
    except Exception as exc:  # noqa: BLE001 - denetim çıkarımı durdurmaz
        logger.warning("Yan yatık sayfa denetimi atlandı (%s): %s",
                       type(exc).__name__, exc)
        return {}


@contextlib.contextmanager
def dondurulmus_kopya(pdf_path: str | Path, acilar: Dict[int, int]
                      ) -> Iterator[Optional[Path]]:
    """Yalnız verilen sayfalarına dönüş eklenmiş geçici PDF (blok bitince
    silinir). Dönecek sayfa yoksa ya da kopya yazılamazsa ``None``."""
    if not acilar:
        yield None
        return
    gecici = Path(tempfile.mkdtemp(prefix="dik_sayfa_"))
    kopya: Optional[Path] = None
    try:
        try:
            import fitz
            hedef = gecici / Path(str(pdf_path)).name
            with fitz.open(str(pdf_path)) as doc:
                for s, aci in acilar.items():
                    sayfa = doc[s]
                    sayfa.set_rotation((int(sayfa.rotation or 0) + aci) % 360)
                doc.save(str(hedef))
            kopya = hedef
        except Exception as exc:  # noqa: BLE001 - kopya yoksa özgün PDF okunur
            logger.warning("Yan yatık sayfalar çevrilemedi (%s): %s",
                           type(exc).__name__, exc)
            kopya = None
        yield kopya
    finally:
        shutil.rmtree(gecici, ignore_errors=True)


if __name__ == "__main__":
    sys.exit(_isci(sys.argv[1:]))
