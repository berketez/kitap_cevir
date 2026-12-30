# -*- coding: utf-8 -*-
"""Kitap sözlüğü, genel başlık sözlüğünden ve genel yanlış karşılık
listesinden önce gelir (başlık, tablo hücresi, gövde). Sentetik örnekler;
model yüklenmez."""

from types import SimpleNamespace

import pytest

from latex_pipeline.config import PipelineConfig
from latex_pipeline.kitap_sozlugu import KitapSozlugu, SozlukGirdisi
from latex_pipeline.translator import LatexTranslator


def _cevirmen(kaynak_dil="en", **sozluk):
    c = LatexTranslator(PipelineConfig(), source_lang=kaynak_dil)
    if sozluk:
        c.kitap_sozlugu_ata(KitapSozlugu(
            [SozlukGirdisi(k, h) for k, h in sozluk.items()], kaynak_dil))
    return c


def test_sozluk_yoksa_baslik_sozlugu_degismez():
    c = _cevirmen()
    assert c._baslik_sozlugu() is LatexTranslator._HEADING_GLOSSARY
    assert c._translate_heading_text("Eccentricity") == "Eksantriklik"


def test_celisen_baslik_modele_gider(monkeypatch):
    c = _cevirmen(eccentricity="dış merkezlilik")
    sorulan = []
    monkeypatch.setattr(c, "_mt_call_with_timeout", lambda t, is_heading=False:
                        (sorulan.append(t), "Dış merkezlilik")[1])
    assert c._translate_heading_text("Eccentricity") == "Dış Merkezlilik"
    assert sorulan == ["Eccentricity"]
    # çelişmeyen giriş hâlâ sözlükten gelir
    assert c._translate_heading_text("Introduction") == "Giriş"
    assert sorulan == ["Eccentricity"]


def test_celisen_tablo_hucresi_modele_gider(monkeypatch):
    c = _cevirmen(eccentricity="dış merkezlilik")
    monkeypatch.setattr(c, "_safe_translate", lambda t: "dış merkezlilik")
    assert c._translate_cell(" Eccentricity ") == " dış merkezlilik "
    assert c._translate_cell("3.2 Introduction") == "3.2 Giriş"


def test_alt_terimi_celisen_cok_sozcuklu_giris_kullanilmaz():
    c = _cevirmen(thrust="itme kuvveti")
    assert "Thrust Coefficient" not in c._baslik_sozlugu()
    assert "Boundary Conditions" in c._baslik_sozlugu()


@pytest.mark.parametrize("secilen,beklenen", [
    ("nozul", "Gaz nozul kesitinden geçer."),
    ("lüle", "Gaz lüle kesitinden geçer."),
])
def test_kitabin_karsiligi_yanlis_sayilmaz(secilen, beklenen):
    c = _cevirmen("ru", сопло=secilen)
    c._glossary_engine = SimpleNamespace(get_all_terms=lambda: [
        SimpleNamespace(wrong_alternatives=["nozul"], effective_tr="lüle")])
    assert c._apply_glossary("Gaz nozul kesitinden geçer.") == beklenen


def test_sozluk_sonradan_baglaninca_onbellek_yenilenir():
    c = _cevirmen("ru")
    c._glossary_engine = SimpleNamespace(get_all_terms=lambda: [
        SimpleNamespace(wrong_alternatives=["nozul"], effective_tr="lüle")])
    assert c._apply_glossary("nozul") == "lüle"
    c.kitap_sozlugu_ata(KitapSozlugu([SozlukGirdisi("сопло", "nozul")], "ru"))
    assert c._apply_glossary("nozul") == "nozul"
