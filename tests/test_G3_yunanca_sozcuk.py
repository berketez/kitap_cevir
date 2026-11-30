"""Yunanca sözcüğün içindeki κ ve δ matematiğe alınmaz.

Dönüştürücü Marker'ın düz yazdığı κ ve δ simgelerini matematik harfine
çevirir; yalnız TEK BAŞINA duran simge (komşusu Yunan harfi değilken)
çevrilir. "κόσμος", "δόξα", "Ελληνικά", "εἶδος" gibi sözcükler aynen kalır.
"""
from __future__ import annotations

import pytest

from latex_pipeline.config import PipelineConfig
from latex_pipeline.converter import MarkdownToLatex

CERCEVE = ("# Deneme\n\nGiriş paragrafı burada duruyor ve yeterince uzun bir metin.\n\n"
           "{parca}\n\nKapanış paragrafı burada duruyor.\n")


def _donustur(md: str, tmp_path) -> str:
    cfg = PipelineConfig(input_pdf=str(tmp_path / "yok.pdf"), output_dir=str(tmp_path),
                         translate=False)
    return MarkdownToLatex(cfg).convert(CERCEVE.format(parca=md))


@pytest.mark.parametrize("sozcuk", ["κόσμος", "δόξα", "Ελληνικά", "εἶδος", "ἰδέα κδ"])
def test_yunanca_sozcuk_aynen(sozcuk, tmp_path):
    tex = _donustur(f"Yunanca {sozcuk} sözcüğü metinde geçer.", tmp_path)
    assert sozcuk in tex
    assert "\\kappa" not in tex and "\\delta" not in tex


def test_tek_basina_simge_matematige_alinir(tmp_path):
    tex = _donustur("Tek başına κ ve δ simgeleri ile pκ çarpımı kullanılır.", tmp_path)
    assert tex.count("$\\kappa$") == 2
    assert "$\\delta$" in tex
    assert "κ" not in tex and "δ" not in tex
