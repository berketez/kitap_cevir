# -*- coding: utf-8 -*-
"""Türkçe cümlede başka dilden (ne Türkçe ne kaynak dil) tekil sözcük.

Genel bir sohbet modeli Almanca "wobei"yi Türkçeye çevirirken araya
Felemenkçe "waarbij" bırakabilir. Sözcük kaynakta geçmediği için "kaynak
dilde kalmış öbek" denetimi onu görmez. Ucuz ve kesin işaret: Türk
alfabesinde q, w, x harfleri yoktur. Bulgu düşük önemdedir (rapor-only) ve
yalnız yerel model yolunda yazılır. Bütün cümleler sentetiktir.
"""
from __future__ import annotations

import logging

import pytest

from core import lang_detect as ld
from latex_pipeline.qc_engine import QCEngine

ILETI = "Türkçe olmayan sözcük"


@pytest.fixture(autouse=True)
def _sessiz_gunluk():
    logging.disable(logging.CRITICAL)
    yield
    logging.disable(logging.NOTSET)


DE = (
    "\\section{Der Wasserstand}\n\n"
    "Der Müller misst den Wasserstand jeden Morgen und schreibt den Wert "
    "auf eine Tafel. Am Abend vergleicht er ihn mit dem Wert des Vortages.\n\n"
    "wobei $h$ die Tiefe des Kanals und $b$ die Breite des unteren Tores "
    "ist. Für ein rundes Tor gilt eine andere Beziehung.\n\n"
    "Die Schleuse wird nach jedem Hochwasser gereinigt, und der Schlamm "
    "wird auf die Felder am linken Ufer gebracht.\n"
)
TR_TEMIZ = (
    "\\section{Su Seviyesi}\n\n"
    "Değirmenci su seviyesini her sabah ölçer ve değeri bir tahtaya yazar. "
    "Akşam onu bir önceki günün değeriyle karşılaştırır.\n\n"
    "burada $h$ kanalın derinliği, $b$ ise alt kapağın genişliğidir. "
    "Yuvarlak bir kapak için başka bir bağıntı geçerlidir.\n\n"
    "Savak her taşkından sonra temizlenir ve çamur sol kıyıdaki tarlalara "
    "taşınır.\n"
)


def _bulgular(tr: str, kaynak: str = DE, manual: bool = False):
    rep = QCEngine().analyze(tr, kaynak, manual_translation=manual)
    return rep, [i for i in rep.issues if ILETI in i.message]


class TestSozcuk:
    @pytest.mark.parametrize("sozcuk", ["waarbij", "software", "quando",
                                        "exemple"])
    def test_turk_alfabesinde_olmayan_harf(self, sozcuk):
        assert ld.is_non_turkish_word(sozcuk)

    @pytest.mark.parametrize("sozcuk", [
        "burada", "şöyle", "değirmen",       # Türkçe
        "newton", "kilonewton", "watt", "megawatt", "weber",   # birim adı
        "web", "max",                         # kısa
        "Wikipedia", "Maxwell", "TEX",        # özel ad / kısaltma
        "wıdget",                             # Türkçeye özgü harf: ekli biçim
    ])
    def test_sayilmayanlar(self, sozcuk):
        assert not ld.is_non_turkish_word(sozcuk)


class TestBulgu:
    def test_temiz_ceviri_bulgu_yok(self):
        rep, hits = _bulgular(TR_TEMIZ)
        assert hits == [] and rep.score == 100.0

    def test_ucuncu_dil_sozcugu_dusuk_onemde(self):
        tr = TR_TEMIZ.replace("burada $h$", "waarbij $h$", 1)
        rep, hits = _bulgular(tr)
        assert len(hits) == 1
        assert hits[0].severity == "low" and "'waarbij'" in hits[0].message
        assert hits[0].check_name == "mixed_language_line"
        assert not hits[0].auto_fixable
        assert hits[0].line_num == 5
        assert not rep.loss_gate_failed and rep.score >= 98.0

    def test_kaynakta_gecen_sozcuk_bu_bulguyu_almaz(self):
        """Kaynakta (büyük/küçük harf fark etmeksizin) geçen sözcük üçüncü
        dil değildir: kaynak dilde kalmış öbek denetiminin işi."""
        kaynak = DE.replace("Die Schleuse", "Die Software der Schleuse", 1)
        tr = TR_TEMIZ.replace("Savak her", "Savağın software bölümü her", 1)
        _rep, hits = _bulgular(tr, kaynak)
        assert hits == []

    def test_birim_adi_bulgu_degil(self):
        tr = TR_TEMIZ.replace("taşınır.", "taşınır; kuvvet bin newton "
                              "dolayındadır.", 1)
        _rep, hits = _bulgular(tr)
        assert hits == []

    def test_tex_yolunda_yazilmaz(self):
        """TeX yolunda çevirmen terimde otoritedir."""
        tr = TR_TEMIZ.replace("burada $h$", "waarbij $h$", 1)
        _rep, hits = _bulgular(tr, manual=True)
        assert hits == []

    def test_italik_ve_parantez_ici_taranmaz(self):
        """Eser adı/terim italiği ve parantez içi özgün terim bilinçlidir."""
        tr = TR_TEMIZ.replace(
            "bir tahtaya yazar.",
            "bir tahtaya (workflow) yazar; buna \\textit{waterbook} denir.", 1)
        _rep, hits = _bulgular(tr)
        assert hits == []
