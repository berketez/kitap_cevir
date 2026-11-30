"""C1 (dalga C, 11 Kasım 2026) ek kalem — iskelet bekçisi yüzde işaretinde
doğru çeviriyi reddediyordu (11 Kasım ölçümü, Almanca kitap, iki modelde de).

Olgu: kaynak "… auf etwa 37 \\% abgeklungen …"; model Türkçe yazımla "%37"
(kaçışsız) ya da "yüzde 37" yazıyor. İskelet bekçisi ``\\%`` komutunun
düştüğünü görüp parçayı geri alıyordu ("komut/ayraç dizisi değişti (\\% \\%
→ -)"): sekiz deneme, cümle özgün dilde kaldı.

Kural (çeviri zinciri; yüzde YAZIMI başka kulvarın işi, burada değişmez):
  * kaçışsız "%" LaTeX'te yorum başlatır: ``\\%`` yapılır (derlenebilirlik);
  * ``\\%`` iskelet dizisine girmez (yeri değişebilir, "yüzde" sözcüğüyle
    yazılabilir);
  * yüzde işareti tümden düşerse (ne ``\\%`` ne "yüzde") parça geri alınır.

Bütün cümleler SENTETİKTİR. Model yok (sahte model, iki profil).
"""
from __future__ import annotations

import re

import pytest

from latex_pipeline.translator import LatexTranslator, latex_skeleton_problem
from tests.fakes.c1_sahte import C1_PROFIL_ADLARI, KuralliModel, cevirmen

C1P_CUMLE = ("Nach einer Stunde ist die Wärme der Platte auf etwa 37 \\% "
             "gefallen, nach drei Stunden auf rund 5 \\%.")
BARE = re.compile(r"(?<!\\)%")


@pytest.fixture(params=C1_PROFIL_ADLARI)
def kur(request, fake_llm_server, monkeypatch):
    def _kur(kurallar=(), dil="de"):
        model = KuralliModel(kurallar)
        return model, cevirmen(request.param, model, fake_llm_server,
                               monkeypatch, dil)
    return _kur


class TestIskelet:
    def test_yuzde_isareti_iskelete_girmez(self):
        assert latex_skeleton_problem("etwa 37 \\% davon", "yaklaşık \\%37'si") is None
        assert latex_skeleton_problem("etwa 37 \\% davon", "yaklaşık yüzde 37'si") is None

    def test_gercek_komut_kaybi_yine_gorulur(self):
        assert latex_skeleton_problem("die \\textbf{Platte} mit 37 \\%",
                                      "\\%37 ile levha") is not None

    def test_yuzde_tumden_duserse_yapisal_sorun(self):
        assert LatexTranslator._structure_problem("yaklaşık 37'si", "etwa 37 \\% davon") == (
            "simge", "yüzde işareti kayıp (kaynakta 1, çeviride 0)")
        assert LatexTranslator._structure_problem("yaklaşık yüzde 37'si",
                                                  "etwa 37 \\% davon") is None
        assert LatexTranslator._structure_problem("yaklaşık \\%37'si",
                                                  "etwa 37 \\% davon") is None


class TestUctanUca:
    def test_kacissiz_yuzde_kacisli_olur_ceviri_kabul_edilir(self, kur):
        # Model Türkçe yazımla, kaçışsız yazar: "%37", "%5".
        model, lt = kur([(r"\d+ \\%", lambda t, tr: re.sub(r"(\d+) \\%", r"%\1", tr))])
        out = lt.translate(C1P_CUMLE + "\n")
        assert "\\%37" in out and "\\%5" in out, out
        assert not BARE.search(out), out               # yorum başlatan % yok
        assert "Stunde" not in out
        assert lt.stats.kept_source_segments == 0
        assert lt.stats.skeleton_reverts == 0
        assert lt.stats.percent_escapes_fixed == 2
        assert len([t for t in model.gelen if "Platte" in t]) == 1    # tek istek

    def test_yuzde_sozcugu_kabul_edilir(self, kur):
        model, lt = kur([(r"\d+ \\%", lambda t, tr: re.sub(r"(\d+) \\%", r"yüzde \1", tr))])
        out = lt.translate(C1P_CUMLE + "\n")
        assert "yüzde 37" in out and "yüzde 5" in out, out
        assert lt.stats.kept_source_segments == 0

    def test_yuzde_tumden_duserse_kaynak_korunur(self, kur):
        # Model yüzde işaretini her biçimde düşürür (kaçışlı işaret, sade
        # biçimin komut yer tutucusu).
        model, lt = kur([(r"Platte", lambda t, tr: re.sub(
            r"\s*(?:\\%|<<CMD_\d+>>)", "", tr))])
        out = lt.translate(C1P_CUMLE + "\n")
        assert out.strip() == C1P_CUMLE, out
        assert lt.stats.kept_source_segments == 1

    def test_kaynaktaki_yorum_isaretine_dokunulmaz(self, kur):
        """Kaynak satırında kaçışsız % (yorum) varsa onarım koşmaz."""
        lt = kur()[1]
        r = lt._post_process_translation("değer \\%37 olur % not",
                                         "der Wert ist 37 \\% % Notiz")
        assert r.endswith("% not") and lt.stats.percent_escapes_fixed == 0
