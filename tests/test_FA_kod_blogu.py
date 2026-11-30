"""Çevrilmeyen kod blokları (verbatim / lstlisting / minted) bayt bayt korunur.

Olgu: kod modele hiç gitmiyordu (koruma doğru), ama yer tutucular geri
yazıldıktan SONRA bütün gövdeye uygulanan boşluk daraltma kod bloğundaki
satır içi boşluk dizilerini tek boşluğa indiriyordu: hizalı sütunlar ve dize
sabitleri ("s = 'a  b'") bozuluyordu.

Kural: boşluk daraltma yalnız kod bloklarının DIŞINDA uygulanır; düzyazıdaki
çift boşluk eskisi gibi tek boşluk olur.

Bütün metinler SENTETİKTİR. Model yok (sahte model, iki profil).
"""
from __future__ import annotations

import re

import pytest

from tests.fakes.c1_sahte import C1_PROFIL_ADLARI, KuralliModel, cevirmen

VERBATIM = ("\\begin{verbatim}\n"
            "name      value     unit\n"
            "mass      12.5      kg\n"
            "\\end{verbatim}")
LISTING = ("\\begin{lstlisting}\n"
           "alpha   = 1     # first\n"
           "s = 'a  b'\n"
           "\\end{lstlisting}")
KOD_GOVDESI = ("The table below lists the measured values of the sample.\n\n"
               + VERBATIM + "\n\n"
               "The program below sets the two constants of the model.\n\n"
               + LISTING + "\n\n"
               "Both blocks are printed exactly as written.\n")


@pytest.fixture(params=C1_PROFIL_ADLARI)
def kur(request, fake_llm_server, monkeypatch):
    def _kur(kurallar=(), dil="en"):
        model = KuralliModel(kurallar)
        return model, cevirmen(request.param, model, fake_llm_server,
                               monkeypatch, dil)
    return _kur


class TestKodBlogu:
    def test_kod_bloklari_birebir(self, kur):
        model, lt = kur()
        out = lt.translate(KOD_GOVDESI)
        assert VERBATIM in out, out
        assert LISTING in out, out
        assert not any("mass" in t or "alpha" in t for t in model.gelen)

    def test_duzyazida_cift_bosluk_daraltilir(self, kur):
        # Model düzyazıya çift boşluk koyar: kod dışında eskisi gibi daralır.
        model, lt = kur([(r"measured values",
                          lambda t, tr: tr.replace(" ", "  ", 2))])
        out = lt.translate(KOD_GOVDESI)
        ilk = out.split("\n\n")[0]
        assert not re.search(r"\S  +\S", ilk), ilk
        assert VERBATIM in out and LISTING in out, out
