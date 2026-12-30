"""Sayfa altı dipnot tanımı, OCR'ın biçimini bozduğu gövde işaretine bağlanır.

Sentetik cümleler. Üç bozulma: noktalamadan sonraki kaçışlı yıldız, sözcüğe
yapışmış yıldız ve önündeki simgenin üssü sanılmış yıldız.
"""
from __future__ import annotations

import pytest

from latex_pipeline.config import PipelineConfig
from latex_pipeline.converter import MarkdownToLatex

BAS = "# Глава 1\n\nЭто первый абзац книги, он достаточно длинный для проверки.\n\n"


def _donustur(md: str, tmp_path) -> str:
    cfg = PipelineConfig(input_pdf=str(tmp_path / "yok.pdf"), output_dir=str(tmp_path),
                         translate=False)
    return MarkdownToLatex(cfg).convert(BAS + md)


@pytest.mark.parametrize("govde,beklenen", [
    ("Разделим обе части на расход $\\dot{m}$ ,\\* получим давление.",
     ",\\footnote{Далее под расходом понимаем массовый расход.} получим"),
    ("Каждому числу m=1, 2, 3, ...\\*в плоскости соответствует точка.",
     "...\\footnote{Далее под расходом понимаем массовый расход.} в плоскости"),
    ("Величину расхода измеряют,\\* затем записывают.",
     "измеряют,\\footnote{Далее под расходом понимаем массовый расход.} затем"),
])
def test_noktalamadan_sonraki_yildiz(govde, beklenen, tmp_path):
    tex = _donustur(govde + "\n\n<sup>*</sup> Далее под расходом понимаем массовый расход.\n",
                    tmp_path)
    assert beklenen in tex
    assert tex.count("Далее под расходом") == 1
    assert "\\textsuperscript{*}" not in tex


TANIM = "\n\n<sup>*</sup> Удельным импульсом раньше называли удельную тягу насоса.\n"


def test_simgenin_ussu_sanilan_yildiz(tmp_path):
    tex = _donustur("Vдельным импульсом $I_{v}^{*}$ (м/с) насоса называют отношение." + TANIM,
                    tmp_path)
    assert "I_{v}^{*}" not in tex and "$I_{v}$" in tex.replace("\\(", "$").replace("\\)", "$")
    assert tex.count("Удельным импульсом раньше") == 1 and "\\footnote" in tex


@pytest.mark.parametrize("govde", [
    # yıldızlı büyüklük belgede başka yerde de geçiyor: üs gerçek
    "Удельным импульсом $I_{v}^{*}$ насоса называют отношение.\n\n"
    "Здесь величина $I_{v}^{*}$ постоянна, а $I_{v}^{*}$ мала.",
    # tanım işaretli terimi açıklamıyor
    "Критическая скорость $a^{*}$ потока постоянна в канале.",
])
def test_gercek_yildizli_buyukluk_korunur(govde, tmp_path):
    tex = _donustur(govde + TANIM, tmp_path)
    assert "^{*}" in tex and "\\footnote" not in tex
    assert tex.count("Удельным импульсом раньше") == 1


def test_tanimsiz_yildiza_dokunulmaz(tmp_path):
    tex = _donustur("Удельным импульсом $I_{v}^{*}$ называют отношение ,\\* получим давление.",
                    tmp_path)
    assert "I_{v}^{*}" in tex and "\\footnote" not in tex
