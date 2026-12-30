# -*- coding: utf-8 -*-
"""Başlıkta Türkçe büyük İ: "özgül impuls" → "Özgül İmpuls" (model ASCII
kuralıyla "Impuls" yazınca). Özgün dilde kalan ad ("Isaac") bozulmaz.

Model yok; cümleler sentetik."""
from __future__ import annotations

import pytest

from latex_pipeline import yerel_dizgi as yd
from latex_pipeline.translator import LatexTranslator, glued_turkish_suffix
from tests.fakes.c1_sahte import KuralliModel, hymt_cevirmeni


def _onar(govde, kaynak=""):
    return yd.baslik_buyuk_i_onar(govde, kaynak, glued_turkish_suffix)


class TestGovdeKaniti:
    def test_kucuk_harfli_yazim_kanittir(self):
        out, n = _onar("\\section{Özgül Impuls}\n\nMotorun özgül impulsu ölçülür.\n")
        assert out.startswith("\\section{Özgül İmpuls}") and n == 1

    def test_kisa_baslik_ve_icindekiler_hucresi(self):
        out, n = _onar("1.2 & Özgül Impuls & 7 \\\\\n\n\\section[Özgül Impuls]"
                       "{Özgül Impuls}\n\nÖzgül impuls sabittir.\n")
        assert out.count("Özgül İmpuls") == 3 and "Impuls" not in out
        assert n == 2

    def test_ters_yon(self):
        out, n = _onar("\\section{İsı Akısı}\n\nDuvardan geçen ısı ölçülür.\n")
        assert "\\section{Isı Akısı}" in out and n == 1

    @pytest.mark.parametrize("govde, kaynak", [
        # Özel ad küçük harfle geçmez.
        ("\\section{Isaac Usta}\n\nIsaac fenerin bekçisidir.\n", ""),
        # Doğru yazım.
        ("\\section{Isı Akısı}\n\nDuvardan geçen ısı ölçülür.\n", ""),
        ("\\section{İtki}\n\nMotorun itkisi ölçülür.\n", ""),
        # Gövdede iki yazım da var: kanıt çelişik.
        ("\\section{Ilgaz Yolu}\n\nBir ilgaz, bir ılgaz vardır.\n", ""),
        # Kaynakta küçük harfle geçen yabancı sözcük.
        ("\\section{Input Katmanı}\n\nBuradaki input değeridir.\n",
         "The input layer reads the input value."),
        # Komut adı kanıt değildir.
        ("\\section{Int Alanı}\n\nDeğer $\\int x$ ile bulunur.\n", ""),
    ])
    def test_dokunulmayan(self, govde, kaynak):
        assert _onar(govde, kaynak) == (govde, 0)


class TestCevirmen:
    def test_uctan_uca(self):
        model = KuralliModel([
            (r"^Удельная тяга$", lambda t, tr: "Özgül Impuls"),
            (r"^Второй бак$", lambda t, tr: "Ikinci depo"),
            (r"Тяга двигателя", lambda t, tr:
                "Motorun özgül impulsu her deneyde yeniden ölçülür.")])
        lt = hymt_cevirmeni(model, "ru")
        out = lt.translate(
            "\\section{Удельная тяга}\n\nТяга двигателя измеряется снова в "
            "каждом опыте.\n\n\\section{Второй бак}\n\nТяга двигателя "
            "измеряется снова в каждом опыте на стенде.\n")
        assert "\\section{Özgül İmpuls}" in out, out
        assert "\\section{İkinci Depo}" in out, out

    @pytest.mark.parametrize("giris, beklenen", [
        ("ısı iletimi ve ivme", "Isı İletimi ve İvme"),
        ("özgül impuls", "Özgül İmpuls"),
    ])
    def test_baslik_harfi_buyutme(self, giris, beklenen):
        assert LatexTranslator._turkish_title_case(giris) == beklenen
