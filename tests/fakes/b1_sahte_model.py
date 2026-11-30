"""B1 (11 Kasım 2026) — yerel çeviri zinciri testlerinin sahte modeli.

Yalnız TEST ALTYAPISI: model yüklenmez, sunucuya bağlanılmaz. İki davranış
profili (ORTAK_KURALLAR Ek 1: çözüm modele bağlı olamaz):

* ``"hymt"``  — çeviri modeli benzeri: çıktı yalnız çeviridir; bozulmalar
  yer tutucu yutma / çevirme, yankı, ek yapıştırma.
* ``"sohbet"`` — genel sohbet modeli benzeri: aynı bozulmalara ek olarak ön
  söz, not, tırnak / kod çiti, istem yankısı, düşünme sızıntısı.

Sözcük çevirisi sentetiktir: her kaynak sözcük kararlı bir Türkçe sözcüğe
eşlenir (anlam yok); yer tutucu, sayı, noktalama ve LaTeX komut adları aynen
kalır. Bozulma kuralları (:class:`Bozulma`) gerçek koşularda görülen
BİÇİMLERİ taklit eder; metinler testlerin kendi sentetik cümleleridir.
"""
from __future__ import annotations

import re
import zlib
from dataclasses import dataclass, field
from typing import Callable, List, Optional
from unittest.mock import MagicMock

TR_SOZCUKLER = ("çalışma", "değer", "ışık", "yörünge", "şekil", "güneş",
                "ağırlık", "kütle", "hız", "yüzey", "dönüş", "öğrenci",
                "kuvvet", "enerji", "sıcaklık", "basınç", "akış", "düzlem",
                "eğri", "açı")
_KORUNAN = re.compile(r"(<<[A-Z]+_\d+>>|\[\[[A-Za-z]+_\d+\]\]|@@[A-Za-z]+\d+@@"
                      r"|\{\{\d+\}\}|<ph id=\"\d+\"/>|【\d+】|\$[^$\n]*\$)")
_SOZCUK = re.compile(r"[^\W\d_]+(?:_[A-Za-z0-9]+)?")


def sahte_turkce(metin: str) -> str:
    """Sözcük başına kararlı Türkçe sözcük (sentetik "çeviri")."""
    def sozcuk(m: "re.Match[str]") -> str:
        w = m.group(0)
        if m.start() > 0 and m.string[m.start() - 1] == "\\":
            return w                      # LaTeX komut adı
        if len(w) == 1 or "_" in w:
            return w
        tr = TR_SOZCUKLER[zlib.crc32(w.lower().encode("utf-8")) % len(TR_SOZCUKLER)]
        return tr[:1].upper() + tr[1:] if w[:1].isupper() else tr
    return "".join(p if _KORUNAN.fullmatch(p) else _SOZCUK.sub(sozcuk, p)
                   for p in _KORUNAN.split(metin))


@dataclass
class Bozulma:
    """Bir bozulma kuralı: *kosul(metin)* doğruysa çıktı *uygula(metin,
    çeviri)* olur. *kac_kez*: kural en çok bu kadar istekte çalışır (None =
    her zaman; "model hiç çeviremiyor")."""
    kosul: Callable[[str], bool]
    uygula: Callable[[str, str], str]
    kac_kez: Optional[int] = None
    sayac: int = 0


@dataclass
class SahteModel:
    """Modele giden her metni kaydeden, kurallı sahte model."""
    profil: str = "hymt"
    bozulmalar: List[Bozulma] = field(default_factory=list)
    gelen: List[str] = field(default_factory=list)

    def bir(self, metin: str, *a, **k) -> str:
        self.gelen.append(metin)
        temiz = sahte_turkce(metin)
        for b in self.bozulmalar:
            if b.kac_kez is not None and b.sayac >= b.kac_kez:
                continue
            if b.kosul(metin):
                b.sayac += 1
                return b.uygula(metin, temiz)
        return temiz

    def toplu(self, metinler):
        return [self.bir(t) for t in metinler]

    def istek_sayisi(self, icinde: str) -> int:
        return sum(1 for t in self.gelen if icinde in t)


# --- Hazır bozulma biçimleri (iki profilde ortak) ---------------------------

def yanki(icinde: str, kac_kez: Optional[int] = None) -> Bozulma:
    """Kaynağı olduğu gibi döndür (çevirmeme / düşünme payı dolması)."""
    return Bozulma(lambda t: icinde in t, lambda t, tr: t, kac_kez)


def kenar_yut(kac_kez: Optional[int] = None) -> Bozulma:
    """Parçanın başındaki yer tutucuyu yut (bir model denemesinin biçimi)."""
    bas = re.compile(r"\s*<<(?:LATEX|CMD)_\d+>>[\s:.,;-]*")
    return Bozulma(lambda t: bas.match(t) is not None,
                   lambda t, tr: bas.sub("", tr, count=1), kac_kez)


def ad_cevir(yeni_bicim: str, kac_kez: Optional[int] = None) -> Bozulma:
    """Yer tutucunun adını / ayracını değiştir. *yeni_bicim*: "{n}" içeren
    şablon (ör. "<<LATEKS_{n}>>", "«LATEX_{n}»", "[[FÓRMULA_{n}]]")."""
    tok = re.compile(r"<<LATEX_(\d+)>>")
    return Bozulma(lambda t: tok.search(t) is not None,
                   lambda t, tr: tok.sub(
                       lambda m: yeni_bicim.replace("{n}", m.group(1)), tr),
                   kac_kez)


def ic_yut(kac_kez: Optional[int] = None) -> Bozulma:
    """Cümlenin İÇİNDEKİ ilk yer tutucuyu yut."""
    tok = re.compile(r"\s*<<LATEX_\d+>>")
    return Bozulma(lambda t: tok.search(t) is not None,
                   lambda t, tr: tok.sub("", tr, count=1), kac_kez)


# --- Sohbet modeli sapmaları (profil "sohbet") -----------------------------

def on_soz(metin: str = "Here is the translation:") -> Bozulma:
    return Bozulma(lambda t: True, lambda t, tr: metin + " " + tr)


def not_ekle(metin: str = "Not: Terimler bağlama göre seçildi.") -> Bozulma:
    return Bozulma(lambda t: True, lambda t, tr: tr + "\n\n" + metin)


def tirnakla() -> Bozulma:
    return Bozulma(lambda t: True, lambda t, tr: "\"" + tr + "\"")


def kod_citi() -> Bozulma:
    return Bozulma(lambda t: True, lambda t, tr: "```\n" + tr + "\n```")


def dusunme_sizdir() -> Bozulma:
    return Bozulma(lambda t: True,
                   lambda t, tr: "<think>Kullanıcı bir cümle verdi, "
                                 "çevirmeliyim.</think>" + tr)


# --- LatexTranslator kurulumu ------------------------------------------------

def sahte_cevirmenli(model: SahteModel, source_lang: str = "en",
                     mt_engine: str = "hymt-7b"):
    """MagicMock çekirdekli ``LatexTranslator`` (çekirdek = *model*)."""
    from latex_pipeline.config import PipelineConfig
    from latex_pipeline.translator import LatexTranslator

    lt = LatexTranslator(
        pipeline_config=PipelineConfig(translate=True, segment_timeout=60),
        mt_engine=mt_engine, source_lang=source_lang, target_lang="tr",
    )
    bt = MagicMock()
    bt.translate_batch_protected = model.toplu
    bt.translate_text = model.bir
    lt._translator = bt
    return lt
