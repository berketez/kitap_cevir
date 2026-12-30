# -*- coding: utf-8 -*-
"""Tek başına duran iki harfli sözcük ("No", "Ja", "Да", "Sí") hücrede ve
maddede çevrilir; tek harf, birim ve simge ("x", "Re", "pH", "kg") ne modele
gider ne değişir. Sayaçlar yalnız çevrilen parçayı sayar.

Model yok; cümleler sentetik."""
from __future__ import annotations

import pytest

from latex_pipeline import yerel_dizgi as yd
from latex_pipeline import yerel_tablo as yt
from tests.fakes.c1_sahte import C1_PROFIL_ADLARI, KuralliModel, cevirmen


@pytest.fixture(params=C1_PROFIL_ADLARI)
def kur(request, fake_llm_server, monkeypatch):
    def _kur(kurallar=(), dil="en"):
        model = KuralliModel(kurallar)
        return model, cevirmen(request.param, model, fake_llm_server,
                               monkeypatch, dil)
    return _kur


class TestTablo:
    @pytest.mark.parametrize("dil, sozcuk, tr", [
        ("en", "No", "Hayır"), ("en", " no ", " hayır "), ("en", "or", "veya"),
        ("en", "If", "Eğer"), ("de", "Ja", "Evet"), ("ru", "Да", "Evet"),
        ("ru", "ДА", "Evet"), ("es", "Sí", "Evet"), ("es", "no", "hayır"),
        ("it", "Sì", "Evet"), ("fr", "ou", "veya"),
    ])
    def test_sozcuk(self, dil, sozcuk, tr):
        assert yd.kisa_sozcuk_karsiligi(sozcuk, dil) == tr

    @pytest.mark.parametrize("dil, metin", [
        ("en", "x"), ("en", "Re"), ("en", "pH"), ("en", "kg"), ("en", "NO"),
        ("en", "He"), ("en", "In"), ("en", "42"), ("en", ""), ("en", "No."),
        ("it", "Si"), ("de", "No"), ("es", "y"), ("ru", "кг"), ("fr", "m"),
    ])
    def test_simge_ve_birim(self, dil, metin):
        assert yd.kisa_sozcuk_karsiligi(metin, dil) is None

    def test_no_basligi_yanit_degildir(self):
        numarali = [["No", "Name"], ["1", "Lamp"], ["2", "Rope"]]
        assert not yt.no_yanit_mi(numarali, 0, 0)
        assert yt.no_yanit_mi([["Yes", "No"], ["3", "4"]], 0, 1)
        assert yt.no_yanit_mi([["Item", "Ready"], ["Lamp", "No"]], 1, 1)


class TestCevirmen:
    GOVDE = (
        "The answers of the two groups are listed below.\n\n"
        "\\begin{tabular}{lll}\nQuestion & Answer & Sign \\\\\n\\midrule\n"
        "First & Yes & Re \\\\\nSecond & No & kg \\\\\nNo & x & pH \\\\\n"
        "\\end{tabular}\n\n\\begin{itemize}\n\\item No\n\\item or\n"
        "\\item Re\n\\item x\n\\end{itemize}\n")

    def test_hucre_ve_madde(self, kur):
        model, lt = kur([(r"^Yes$", lambda t, tr: "Evet")])
        out = lt.translate(self.GOVDE)
        assert "& Hayır & kg" in out and "Hayır & x & pH" in out, out
        assert "\\item Hayır\n\\item veya\n\\item Re\n\\item x\n" in out, out
        gelen = {t.strip() for t in model.gelen}
        assert gelen.isdisjoint({"No", "or", "Re", "kg", "pH", "x"})
        s = lt.stats
        assert s.segments_total == (s.segments_translated + s.segments_failed
                                    + s.segments_skipped)

    def test_numara_basligi_kalir(self, kur):
        _model, lt = kur()
        out = lt.translate(
            "The tools of the harbour are listed below.\n\n"
            "\\begin{tabular}{ll}\n\\toprule\nNo & Name \\\\\n\\midrule\n"
            "1 & Lamp \\\\\n2 & Rope \\\\\n\\end{tabular}\n")
        assert "\\toprule\nNo &" in out, out

    def test_oteki_diller(self, kur):
        for dil, kaynak in (("de", "Ja"), ("ru", "Да"), ("es", "Sí")):
            _model, lt = kur(dil=dil)
            out = lt.translate("\\begin{itemize}\n\\item " + kaynak
                               + "\n\\end{itemize}\n")
            assert "\\item Evet" in out, (dil, out)
            assert lt.stats.segments_translated == 1

    def test_sirali_yol(self, kur):
        _model, lt = kur()
        assert lt._translate_paragraph_block("  \\item No\nor") == (
            "  \\item Hayır\nveya")
