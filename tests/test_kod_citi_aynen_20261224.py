"""Kod çitinin içi Markdown/HTML ön işlemesinden aynen geçer.

HTML'i anlatan kitapta çitin içindeki etiketler kod metnidir; ön işleme
adımları (etiket silme, satır sonu tiresi, üst simge, yinelenen "#" satırı,
boş satır daraltma) çite uygulanmaz. Marker'ın çite sızdırdığı eşi olmayan
baştaki/sondaki ``<pre>``, ``</pre>``, ``</code>`` artığı atılır.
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


def _cit_ici(tex: str) -> str:
    bas = tex.index("\\begin{lstlisting}")
    bas = tex.index("\n", bas) + 1
    return tex[bas:tex.index("\n\\end{lstlisting}")]


@pytest.mark.parametrize("dil", ["html", ""])
def test_html_citi_aynen(dil, tmp_path):
    kod = ('<div class="kutu">\n  <p>Merhaba <b>dünya</b></p>\n  <br>\n'
           '  <span>x<sup>2</sup></span>\n  <a href="sayfa.html">git</a>\n</div>')
    tex = _donustur(f"```{dil}\n{kod}\n```", tmp_path)
    assert _cit_ici(tex) == kod
    assert "\x03" not in tex and "\x02" not in tex


def test_cit_ici_oteki_adimlardan_etkilenmez(tmp_path):
    kod = ("# ayar\n# ayar\ntoplam = a-\nb\nfark = a-  b\n\n\n\nson = 1\n"
           "<https://ornek.test/adres>")
    tex = _donustur(f"```python\n{kod}\n```", tmp_path)
    assert _cit_ici(tex) == kod


@pytest.mark.parametrize("ham,beklenen", [
    ("return x</pre>", "return x"),
    ("return x\n</pre>", "return x"),
    ("return x</code></pre>", "return x"),
    ("<pre>return x", "return x"),
    ("<pre>\nreturn x\n</pre>", "<pre>\nreturn x\n</pre>"),
    ("<p>a</p>\n<pre>b</pre>", "<p>a</p>\n<pre>b</pre>"),
    ("<pre><code>b</code></pre></pre>", "<pre><code>b</code></pre>"),
])
def test_essiz_sarmalayici_artigi(ham, beklenen, tmp_path):
    tex = _donustur(f"```\n{ham}\n```", tmp_path)
    assert _cit_ici(tex) == beklenen


def test_ortadaki_essiz_etiket_korunur(tmp_path):
    kod = "print('</pre>')\nx = 1"
    tex = _donustur(f"```\n{kod}\n```", tmp_path)
    assert _cit_ici(tex) == kod


def test_kapanmamis_cit_ve_komsu_metin(tmp_path):
    """Çit dışındaki dönüşüm sürer; iki çit birbirine karışmaz."""
    md = ("```html\n<p>bir</p>\n```\n\nKare x<sup>2</sup> ve <b>kalın</b> `<i>` yazı.\n\n"
          "```html\n<p>iki</p>\n```")
    tex = _donustur(md, tmp_path)
    assert "<p>bir</p>" in tex and "<p>iki</p>" in tex
    assert "x^{2}" in tex and "\\textbf{kalın}" in tex and "\\texttt{<i>}" in tex


def test_duzyazi_citinde_satir_sonu_tiresi_birlesir(tmp_path):
    """Marker'ın çite koyduğu DÜZYAZI kutusu kod değildir: satır sonu
    heceleme tiresi eskisi gibi birleşir."""
    md = ("```\nThe reviewers read the whole report before the meeting and they agreed "
          "that the approxi-\nmation was good enough for the first version of the plan. "
          "Nobody asked for more time.\n```")
    tex = _donustur(md, tmp_path)
    assert "approximation" in tex
