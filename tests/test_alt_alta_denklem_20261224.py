"""Satır ayırıcısı düşmüş alt alta denklemler ``aligned`` ile hizalanır."""
from __future__ import annotations

import re

import pytest

from latex_pipeline.config import PipelineConfig
from latex_pipeline.converter import MarkdownToLatex, _align_display_lines


def _yalin(t: str) -> str:
    """Hizalama işaretleri atılmış, boşluksuz içerik."""
    t = re.sub(r"\\(?:begin|end)\{aligned\}|\\quad \{\}|&\\quad|\\\\|&", "", t)
    return re.sub(r"\s+", "", t)


@pytest.mark.parametrize("ham,beklenen", [
    ("a'' - 2b' = f_x(a=1) \nb'' + 2a' = f_y \nc'' = f_z",
     "a'' - 2b' &= f_x(a=1) \\\\\nb'' + 2a' &= f_y \\\\\nc'' &= f_z"),
    ("y = \\left(a + b\\right)^2\n= a^2 + 2ab\n+ b^2",
     "y &= \\left(a + b\\right)^2 \\\\\n&= a^2 + 2ab \\\\\n&\\quad {}+ b^2"),
    ("\\sum_{i=1}^n x_i \\approx 3,\n\\begin{bmatrix} 1 & 2 \\\\ 3 & 4 \\end{bmatrix} = A",
     "\\sum_{i=1}^n x_i &\\approx 3, \\\\\n"
     "\\begin{bmatrix} 1 & 2 \\\\ 3 & 4 \\end{bmatrix} &= A"),
    # bağıntısı satır sonunda kalan uzun denklem satır başından hizalanır
    ("x + y + z =\n\\frac{a}{b} + c", "&x + y + z = \\\\\n&\\quad \\frac{a}{b} + c"),
])
def test_hizalanir(ham, beklenen):
    sonuc = _align_display_lines(ham)
    assert sonuc == "\\begin{aligned}\n" + beklenen + "\n\\end{aligned}"


@pytest.mark.parametrize("ham", [
    "a = b",
    "a = b \\\\\nc = d",                                   # ayırıcı var
    "\\begin{aligned}\na &= b \\\\\nc &= d\n\\end{aligned}",
    "\\begin{cases}\nx = 1\ny = 2\n\\end{cases}",        # ortam satırları aşıyor
    "f = \\left( a\n+ b \\right)",                        # ayraç satırı aşıyor
    "f = \\frac{a}{\nb = c}",                             # dengesiz satır
    "2,7 3,8\n4,5 6,1",                                   # bağıntı yok
    "a = b\nгде сила",                                    # denklem olmayan satır
    "a = b\nc = d \\tag{1}",
])
def test_dokunulmaz(ham):
    assert _align_display_lines(ham) == ham


@pytest.mark.parametrize("numara", ["", "\n\n(2.1)\n"])
def test_donusturucu(numara, tmp_path):
    ham = "a'' = f_x + g \nb'' = f_y + h"
    cfg = PipelineConfig(input_pdf=str(tmp_path / "yok.pdf"), output_dir=str(tmp_path),
                         translate=False)
    tex = MarkdownToLatex(cfg).convert(
        "# Deneme\n\nBu giriş paragrafıdır.\n\n$$" + ham + "$$" + numara + "\n\nSon paragraf.\n")
    blok = re.search(r"\\begin\{aligned\}.*?\\end\{aligned\}", tex, re.S).group(0)
    assert _yalin(blok) == _yalin(ham)
    if numara:
        assert re.search(r"\\end\{aligned\}\s*\\tag\{2\.1\}\s*\\end\{equation\*\}", tex)
