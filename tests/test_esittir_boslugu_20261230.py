# -*- coding: utf-8 -*-
"""Türkçe dizgide "=" önüne boşluk eklenmez: kod, satır içi kod, düzyazı."""
import shutil
import subprocess

import fitz
import pytest

from latex_pipeline.config import PipelineConfig
from latex_pipeline.template_engine import TemplateEngine

GOVDE = r"""
Ayar sayfa=12 olarak verilir; komut \texttt{--tur=hepsi} biçimindedir.

\begin{otherlanguage}{english}The flag is level=3 here.\end{otherlanguage}

Dile dönünce de renk=mavi kalır. Kaynakta boşluklu yazılan a = b değişmez.

\begin{lstlisting}
hiz=1
yon = 2
ad : deger
if not a !=b:
\end{lstlisting}
"""


@pytest.mark.skipif(shutil.which("xelatex") is None, reason="xelatex kurulu değil")
def test_esittir_onune_bosluk_girmez(tmp_path):
    belge = TemplateEngine(PipelineConfig(document_class="book")).wrap_content(GOVDE)
    (tmp_path / "b.tex").write_text(belge, encoding="utf-8")
    subprocess.run(["xelatex", "-interaction=nonstopmode", "-halt-on-error", "b.tex"],
                   cwd=tmp_path, capture_output=True, timeout=170, check=True)
    with fitz.open(str(tmp_path / "b.pdf")) as d:
        metin = "\n".join(p.get_text() for p in d).replace("\u00a0", " ")
    for beklenen in ("sayfa=12", "--tur=hepsi", "level=3", "renk=mavi", "a = b",
                     "hiz=1", "yon = 2", "ad : deger", "a !=b"):
        assert beklenen in metin, beklenen
