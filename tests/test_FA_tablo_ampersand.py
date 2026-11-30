"""Tablo hücresindeki kaçışlı ve işareti (``\\&``) sütun ayracı değildir.

Olgu: satır hücrelere düz ``split('&')`` ile bölünüyordu; "Research \\&
Development" hücresi modele "Research \\" ve "Development" diye iki yarım
parça olarak gidiyor, model sondaki ters bölüyü düşürünce kaçışsız '&'
sayısı artıyor ve hücre sonraki sütuna kayıyordu.

Kural: yalnız kaçışsız '&' ayraçtır; hücre bütün çevrilir, sütun sayısı
korunur.

Bütün metinler SENTETİKTİR. Model yok (sahte model, iki profil).
"""
from __future__ import annotations

import re

import pytest

from tests.fakes.c1_sahte import C1_PROFIL_ADLARI, KuralliModel, cevirmen

TABLO = (
    "The table gives the size of each unit.\n\n"
    "\\begin{tabular}{ll}\n"
    "\\toprule\n"
    "Unit & Size \\\\\n"
    "\\midrule\n"
    "Research \\& Development & large \\\\\n"
    "Harbor \\& Dock Office & small \\\\\n"
    "\\bottomrule\n"
    "\\end{tabular}\n"
)
AYRAC = re.compile(r"(?<!\\)&")


@pytest.fixture(params=C1_PROFIL_ADLARI)
def kur(request, fake_llm_server, monkeypatch):
    def _kur(kurallar=(), dil="en"):
        model = KuralliModel(kurallar)
        return model, cevirmen(request.param, model, fake_llm_server,
                               monkeypatch, dil)
    return _kur


def _satirlar(out):
    govde = out[out.index("\\begin{tabular}"):out.index("\\end{tabular}")]
    return [s for s in govde.split("\\\\") if "\\&" in s or "&" in s]


class TestTabloAyraci:
    def test_yarim_hucre_modele_gitmez(self, kur):
        model, lt = kur()
        lt.translate(TABLO)
        assert not any(t.rstrip().endswith("\\") for t in model.gelen), model.gelen
        assert any("Research" in t and "Development" in t for t in model.gelen), \
            model.gelen

    def test_ters_bolu_duserse_sutun_sayisi_korunur(self, kur):
        # Model kaçış ters bölüsünü düşürür ("\&" -> "&"): hücre bütün
        # gittiği için kaçışsız '&' yalnız kendi metninde kalabilir; bekçi
        # ya da hücre denetimi kaynağı korur, sütun sayısı değişmez.
        model, lt = kur([(r"\\&", lambda t, tr: tr.replace("\\&", "&"))])
        out = lt.translate(TABLO)
        for satir in _satirlar(out):
            assert len(AYRAC.findall(satir)) == 1, (satir, out)

    def test_kacisli_ve_isareti_korunur(self, kur):
        model, lt = kur()
        out = lt.translate(TABLO)
        satirlar = _satirlar(out)
        assert sum(s.count("\\&") for s in satirlar) == 2, out
        for satir in satirlar:
            assert len(AYRAC.findall(satir)) == 1, (satir, out)
