# -*- coding: utf-8 -*-
"""Ortam seçeneği düzyazı sayılmaz: dil tespiti ve kitap sözlüğünün örnek
cümlesi ``\\begin{kckutu}[zemin=…]`` satırından etkilenmez."""
import pytest

from core.lang_detect import clean_latex_for_detection
from latex_pipeline import kitap_sozlugu as ks


@pytest.mark.parametrize("satir", [
    "\\begin{kckutu}[zemin=D6DFF7,cizgi=608DC7]",
    "\\begin{enumerate}[start=3]",
    "\\begin{figure}[H]",
    "\\begin{figure*}[!htbp]",
])
def test_secenek_silinir_satir_sayisi_kalir(satir):
    metin = satir + "\nThe valve opens slowly.\n"
    temiz = clean_latex_for_detection(metin)
    assert temiz.split() == ["The", "valve", "opens", "slowly."]
    assert temiz.count("\n") == metin.count("\n")


def test_metin_tasiyan_koseli_ayrac_kalir():
    temiz = clean_latex_for_detection(
        "\\begin{theorem}[Rule of the pump]\nThe valve opens.\n\\end{theorem}\n"
        "\\begin{kckutu}\n[1] The first note stays.\n\\end{kckutu}")
    assert "Rule of the pump" in temiz and "[1] The first note stays." in temiz


def test_sozlugun_ornek_cumlesi_kutu_renginden_etkilenmez():
    cumleler = " ".join(f"We {f} the copper valve." for f in
                        ("test", "stop", "clean", "paint", "lift", "turn"))
    def adaylar(acilis):
        return [(a.terim, a.siklik, a.ilk_cumle) for a in ks.aday_terimler(
            f"{acilis}\n{cumleler}\n\\end{{kckutu}}\n", "en")]
    duz = adaylar("\\begin{kckutu}")
    assert duz and duz == adaylar("\\begin{kckutu}[zemin=yok,cizgi=000000]")
