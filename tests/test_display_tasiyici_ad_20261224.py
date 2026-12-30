# -*- coding: utf-8 -*-
"""Ayrı satır denkleminden sonraki çıplak ek taşıyıcı ada geçer
("'ü elde ederiz" → "ifadesini elde ederiz"); yalnız bildirme eki düşer.

Model yok; cümleler sentetik."""
from __future__ import annotations

import pytest

from latex_pipeline import yerel_display as yd
from latex_pipeline.translator import glued_turkish_suffix

D = "\\[\nr = a - b\n\\]"


def _onar(metin):
    return yd.display_sonrasi_onar(metin, glued_turkish_suffix)


class TestTasiyiciAd:
    @pytest.mark.parametrize("ekler, ad", [
        ("ı i u ü yı yi yu yü nı ni nu nü", "ifadesini"),
        ("a e ya ye na ne", "ifadesine"),
        ("da de ta te nda nde", "ifadesinde"),
        ("dan den tan ten ndan nden", "ifadesinden"),
        ("ın in un ün nın nin nun nün", "ifadesinin"),
        ("la le yla yle", "ifadesiyle"),
        ("daki deki taki teki ndaki ndeki", "ifadesindeki"),
        ("dır dir dur dür tır tir tur tür", ""),
    ])
    def test_unlu_uyumu_ve_kaynastirma(self, ekler, ad):
        for ek in ekler.split():
            for kesme in "'’":
                assert yd.tasiyici_ad(kesme + ek) == ad, ek

    @pytest.mark.parametrize("ek", ["ydı", "dedir", "ninki", "si", "ler",
                                    "lere", "ymış", "mdir"])
    def test_emin_olunmayan(self, ek):
        assert yd.tasiyici_ad("'" + ek) is None


class TestOnar:
    @pytest.mark.parametrize("devam, beklenen", [
        ("'ü elde ederiz.", D + "\nifadesini elde ederiz."),
        ("’e eşittir.", D + "\nifadesine eşittir."),
        ("'de $k$ sabittir.", D + "\nifadesinde $k$ sabittir."),
        ("'i, sonra da toplamı buluruz.", D + "\nifadesini, sonra da toplamı buluruz."),
        ("'dır.", "\\[\nr = a - b.\n\\]"),
        ("'dir; burada $k$ sabittir.", "\\[\nr = a - b;\n\\]\nburada $k$ sabittir."),
        ("'dır", D),
    ])
    def test_kurulum(self, devam, beklenen):
        out, _ = _onar(D + "\n" + devam + "\n")
        assert out == beklenen + "\n"
        assert _onar(out)[0] == out                # ikinci geçiş değiştirmez

    @pytest.mark.parametrize("son, kalan", [
        (".", ""), (",", ""), ("{:}", ""), (". \\tag{2.1}", " \\tag{2.1}"),
        (" \\right.", " \\right."), ("\\,", "\\,"),
    ])
    def test_denklemin_noktalamasi_cumleyi_bolmez(self, son, kalan):
        out, _ = _onar("\\[\nx = y" + son + "\n\\]\n'yi verir.\n")
        assert out == "\\[\nx = y" + kalan + "\n\\]\nifadesini verir.\n"

    def test_bildirmeden_sonra_suren_cumlede_nokta_duser(self):
        out, _ = _onar("\\[\nx = y.\n\\]\n'dir ve burada $y$ sabittir.\n")
        assert out == "\\[\nx = y\n\\]\nve burada $y$ sabittir.\n"
        out, _ = _onar("\\[\nx = y.\n\\]\n'dir\n\nYeni paragraf.\n")
        assert out == "\\[\nx = y.\n\\]\n\nYeni paragraf.\n"

    def test_emin_olunmayan_ek_eski_bicimde(self):
        out, sayim = _onar(D + "\n'ydı. Sonra değişti.\n")
        assert out == "\\[\nr = a - b\\text{'ydı.}\n\\]\nSonra değişti.\n"
        assert sayim["ek"] == 1 and sayim["tasiyici"] == 0

    def test_baska_hedef_dilde_ek_yerinde(self):
        metin = D + "\n'ü elde ederiz.\n"
        assert yd.display_sonrasi_onar(metin, glued_turkish_suffix,
                                       ek_tasinsin=False)[0] == metin


def test_kalite_denetimi_yanlis_alarm_vermez():
    """Taşıyıcı ad ve düşen bildirme eki kayıp ya da eklenen içerik değildir."""
    from latex_pipeline.qc_engine import QCEngine

    kaynak = ("The keepers of the northern lantern measure the oil in the tank "
              "every winter. We recall that\n\n" + D + "\n\nholds for every tank "
              "in the harbour, and the volume of the oil is\n\n\\[\nV = A h\n\\]\n\n"
              "The logbook keeps the values of both quantities for each month.\n")
    ham = ("Kuzey fenerinin bekçileri her kış depodaki yağı ölçer. Limandaki "
           "her depo için geçerli olan\n\n" + D + "\n'yi anımsarız; yağın hacmi "
           "ise\n\n\\[\nV = A h\n\\]\n'dir.\n\nSeyir defteri her ay için iki "
           "niceliğin değerlerini saklar.\n")
    out, sayim = _onar(ham)
    assert sayim["tasiyici"] == 1 and sayim["bildirme"] == 1
    rapor = QCEngine().analyze(out, kaynak, manual_translation=False)
    assert not rapor.losses, [i.message for i in rapor.losses]
