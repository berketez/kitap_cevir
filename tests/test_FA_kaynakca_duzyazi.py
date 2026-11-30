"""Adı kaynakça başlığıyla aynı olan düzyazı bölümü çevrilmeli.

Olgu: ``\\chapter{Literatur}`` (edebiyat), ``\\chapter{Литература}``,
programlama kitabında ``\\section{2.3 References}`` (başvuru türleri). Karar
yalnız başlık ADINA bakıyordu: bölümün bütün paragrafları kaynakça sanılıp
modele gitmeden kaynak dilde kalıyor, başlık "Kaynakça" basılıyordu; sayaç ve
işaret yoktu.

Kural: kaynakça koruması yalnız girdi yapısındaki paragraflara uygulanır
(``\\bibitem``, numaralı girdi, yazar + yayın yılı / kısa künye). Bölgenin
içerik paragraflarının çoğu girdi değilse bölüm düzyazıdır: paragrafları ve
başlığı olağan yoldan çevrilir. Gerçek kaynakça eskisi gibi korunur.

Bütün metinler SENTETİKTİR (kişi adları uydurmadır). Model yok (sahte model,
iki profil).
"""
from __future__ import annotations

import re

import pytest

from latex_pipeline.translator import (
    _stash_bibliography_sections,
    bibliography_regions,
)
from tests.fakes.c1_sahte import C1_PROFIL_ADLARI, KuralliModel, cevirmen

DUZYAZI_DE = (
    "\\chapter{Politik}\n\n"
    "Die Stadt baute im Herbst eine neue Brücke über den Fluss.\n\n"
    "\\chapter{Literatur}\n\n"
    "Die Erzähler jener Jahre suchten eine schlichte Sprache für das Leben "
    "am Hafen. Viele Bücher schildern die Arbeit der Fischer.\n\n"
    "Die Kritiker stritten lange über den Wert dieser neuen Bücher.\n\n"
    "\\chapter{Musik}\n\n"
    "Das Orchester spielte jeden Sonntag im großen Saal.\n"
)
DUZYAZI_RU = (
    "\\chapter{Литература}\n\n"
    "Писатели той поры искали простой язык для жизни портового города. "
    "Многие книги рассказывают о труде рыбаков.\n\n"
    "\\chapter{Музыка}\n\n"
    "Оркестр играл каждое воскресенье в большом зале.\n"
)
DUZYAZI_EN = (
    "\\section{2.3 References}\n\n"
    "A reference is a second name for an object that already exists in the "
    "program. Once bound it cannot be bound to another object.\n\n"
    "\\section{2.4 Constants}\n\n"
    "A constant keeps its first value during the whole run.\n"
)
GERCEK_KAYNAKCA = (
    "\\chapter{Ergebnisse}\n\n"
    "Die Messung bestätigt das Modell.\n\n"
    "\\chapter{Literatur}\n\n"
    "\\begin{itemize}\n"
    "  \\item [1] A. Feldmann: \\textit{Wärme und Stoff}. Kassel: Verlag Nord, 2011.\n"
    "  \\item [2] B. Roth, C. Lenz: \\textit{Leitung in Platten}. Berlin: Hain, 2016.\n"
    "\\end{itemize}\n"
)
YAZAR_YIL = (
    "\\section*{References}\n\n"
    "Feldmann A (2011) Heat and matter. North Press, Kassel\n\n"
    "Roth B, Lenz C (2016) Conduction in plates. Hain, Berlin\n"
)


@pytest.fixture(params=C1_PROFIL_ADLARI)
def kur(request, fake_llm_server, monkeypatch):
    def _kur(kurallar=(), dil="en"):
        model = KuralliModel(kurallar)
        return model, cevirmen(request.param, model, fake_llm_server,
                               monkeypatch, dil)
    return _kur


def _stash(text):
    stash = []

    def push(fragment):
        stash.append(fragment)
        return f"<<LATEX_{len(stash) - 1}>>"

    prose, bib = set(), set()
    out, n = _stash_bibliography_sections(text, push, prose_titles=prose,
                                          bib_titles=bib)
    return out, stash, n, prose, bib


class TestSiniflama:
    @pytest.mark.parametrize("govde,baslik", [
        (DUZYAZI_DE, "Literatur"), (DUZYAZI_RU, "Литература"),
        (DUZYAZI_EN, "2.3 References"),
    ])
    def test_duzyazi_bolumu_korunmaz(self, govde, baslik):
        assert bibliography_regions(govde)          # adı kaynakça adı
        out, stash, n, prose, bib = _stash(govde)
        assert out == govde and stash == [] and n == 0
        assert prose == {baslik} and bib == set()

    @pytest.mark.parametrize("govde", [GERCEK_KAYNAKCA, YAZAR_YIL])
    def test_gercek_kaynakca_korunur(self, govde):
        out, stash, n, prose, bib = _stash(govde)
        assert n == 1 and prose == set()
        assert "Feldmann" not in out and "Roth" not in out
        assert any("Feldmann" in s for s in stash)

    def test_numarali_kaynakca_tek_yer_tutucu(self):
        # Bütün içerik girdiyse öbek eskisi gibi TEK yer tutucu olur.
        out, stash, n, _p, _b = _stash(GERCEK_KAYNAKCA)
        assert len(stash) == 1 and stash[0].startswith("\\begin{itemize}")

    def test_karisik_bolgede_duzyazi_paragrafi_cevrilir(self):
        govde = (
            "\\chapter{Bibliography}\n\n"
            "This list gives the works that shaped the argument of the book "
            "and some further reading. The order is alphabetical.\n\n"
            "Feldmann A (2011) Heat and matter. North Press, Kassel\n\n"
            "Roth B, Lenz C (2016) Conduction in plates. Hain, Berlin\n"
        )
        out, stash, n, prose, _b = _stash(govde)
        assert n == 1 and prose == set()
        assert "This list gives the works" in out       # düzyazı gövdede
        assert len(stash) == 2                           # iki girdi korunur


class TestUctanUca:
    @pytest.mark.parametrize("govde,dil,kaynak_sozcuk", [
        (DUZYAZI_DE, "de", "Erzähler"), (DUZYAZI_RU, "ru", "Писатели"),
        (DUZYAZI_EN, "en", "reference is a second name"),
    ])
    def test_duzyazi_bolumu_cevrilir(self, kur, govde, dil, kaynak_sozcuk):
        model, lt = kur(dil=dil)
        out = lt.translate(govde)
        assert any(kaynak_sozcuk in t for t in model.gelen), model.gelen
        assert kaynak_sozcuk not in out, out
        assert "Kaynakça" not in out, out

    def test_gercek_kaynakca_modele_gitmez(self, kur):
        model, lt = kur(dil="de")
        out = lt.translate(GERCEK_KAYNAKCA)
        assert not any("Feldmann" in t for t in model.gelen)
        assert "A. Feldmann: \\textit{Wärme und Stoff}" in out
        assert re.search(r"\\chapter\{Kaynakça\}", out), out
