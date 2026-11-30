"""Satır içi koddaki HTML etiketi metni korunur.

Dönüştürücünün HTML ön işlemesi (``<br>`` silme, ``<sup>``/``<sub>``
dönüşümü, satır içi biçim etiketleri) kod parçalarına (`` `…` ``) ve kod
çitlerine uygulanmaz: HTML'i anlatan kitapta `` `<p>` `` gibi kod parçası
``\\texttt{<p>}`` olur. Kod sınırı kaymaz, iç koruma belirteci metne sızmaz.
Kod DIŞINDAKİ etiket dönüşümleri aynen sürer.
"""
from __future__ import annotations

import pytest

from latex_pipeline.config import PipelineConfig
from latex_pipeline.converter import MarkdownToLatex

ETIKETLER = ["p", "div", "span", "a", "b", "i", "em", "strong", "br", "li", "sub", "sup",
             "u", "h1"]
CERCEVE = ("# Deneme\n\nGiriş paragrafı burada duruyor ve yeterince uzun bir metin.\n\n"
           "{parca}\n\nKapanış paragrafı burada duruyor.\n")


def _donustur(md: str, tmp_path) -> str:
    cfg = PipelineConfig(input_pdf=str(tmp_path / "yok.pdf"), output_dir=str(tmp_path),
                         translate=False)
    return MarkdownToLatex(cfg).convert(CERCEVE.format(parca=md))


def _sizinti_yok(tex: str) -> None:
    assert "PROT" not in tex
    assert "\x00" not in tex and "\x02" not in tex and "\x03" not in tex
    assert "`" not in tex


@pytest.mark.parametrize("etiket", ETIKETLER)
def test_kod_parcasindaki_etiket_aynen(etiket, tmp_path):
    md = (f"Sayfada `<{etiket}>` etiketi kullanılır ve kapanışı `</{etiket}>` olur; "
          f"sonraki cümle burada biter.")
    tex = _donustur(md, tmp_path)
    assert f"\\texttt{{<{etiket}>}}" in tex
    assert f"\\texttt{{</{etiket}>}}" in tex
    assert "etiketi kullanılır ve kapanışı" in tex
    assert "sonraki cümle burada biter" in tex
    _sizinti_yok(tex)


def test_kod_disindaki_html_donusumu_surer(tmp_path):
    md = ("Kare x<sup>2</sup> olur, <b>kalın</b> ve <i>eğik</i> yazı vardır;<br>"
          "kodda ise `<b>` yazılır.")
    tex = _donustur(md, tmp_path)
    assert "x^{2}" in tex
    assert "\\textbf{kalın}" in tex
    assert "\\textit{eğik}" in tex or "\\emph{eğik}" in tex
    assert "\\texttt{<b>}" in tex
    assert "<br>" not in tex and "<sup>" not in tex
    _sizinti_yok(tex)


def test_kod_citi_belirtece_alinmaz(tmp_path):
    """Kod çitinin işleyişi değişmez (yalnız satır içi kod korunur): Marker'ın
    çitin sonuna sızdırdığı "</pre>" sarmalayıcısı silinmeye devam eder ve
    çitin yanındaki satır içi kod yine korunur."""
    md = "```\ndef f(x):\n    return x</pre>\n```\n\nSonra `<p>` gelir."
    tex = _donustur(md, tmp_path)
    assert "return x" in tex and "</pre>" not in tex
    assert "\\texttt{<p>}" in tex
    _sizinti_yok(tex)
