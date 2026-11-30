"""Markdown alıntı bloğu (``>``; EPUB'da ``<blockquote>``) alıntı ortamı olur.

Ardışık ``>`` satırları tek ``quote`` ortamına girer; ``>`` işareti metinde
kalmaz. İç içe alıntı, alıntı içindeki liste ve paragraf sınırı korunur;
hiçbir sözcük düşmez. Alıntının hemen ardından boş satırsız gelen satır
(atıf satırı) CommonMark'taki gibi alıntının parçasıdır.
"""
from __future__ import annotations

import re

from latex_pipeline.config import PipelineConfig
from latex_pipeline.converter import MarkdownToLatex

CERCEVE = ("# Deneme\n\nGiriş paragrafı burada duruyor ve yeterince uzun bir metin.\n\n"
           "{parca}\n\nKapanış paragrafı burada duruyor.\n")


def _donustur(md: str, tmp_path) -> str:
    cfg = PipelineConfig(input_pdf=str(tmp_path / "yok.pdf"), output_dir=str(tmp_path),
                         translate=False)
    return MarkdownToLatex(cfg).convert(CERCEVE.format(parca=md))


def _sozcukler(metin: str) -> list:
    return re.findall(r"[^\W\d_]{3,}", metin)


def _ortam(tex: str) -> str:
    bas = tex.index("\\begin{quote}")
    son = tex.rindex("\\end{quote}")
    return tex[bas:son]


def test_ardisik_satirlar_tek_alinti(tmp_path):
    md = ("Yazar şöyle der:\n\n> Bilgi deneyimden doğar ve sabırla büyür.\n"
          "> İkinci satır da alıntının parçasıdır.\n\n> İkinci alıntı paragrafı burada.\n\n"
          "Metin sürer.")
    tex = _donustur(md, tmp_path)
    assert tex.count("\\begin{quote}") == 2 and tex.count("\\end{quote}") == 2
    assert not [s for s in tex.splitlines() if s.lstrip().startswith(">")]
    for sozcuk in _sozcukler(md):
        assert sozcuk in tex, sozcuk
    ilk = tex[tex.index("\\begin{quote}"):tex.index("\\end{quote}")]
    assert "Bilgi deneyimden" in ilk and "İkinci satır" in ilk
    assert "Metin sürer." not in _ortam(tex)


def test_bos_alinti_satiri_paragraf_siniri(tmp_path):
    md = "> Birinci paragraf alıntıda.\n>\n> İkinci paragraf aynı alıntıda."
    tex = _donustur(md, tmp_path)
    assert tex.count("\\begin{quote}") == 1
    ic = _ortam(tex)
    assert re.search(r"Birinci paragraf alıntıda\.\n\s*\n\s*İkinci paragraf", ic), ic


def test_ic_ice_alinti(tmp_path):
    md = "> Dış alıntının cümlesi.\n>\n> > İç alıntının cümlesi.\n>\n> Dış alıntı sürer."
    tex = _donustur(md, tmp_path)
    assert tex.count("\\begin{quote}") == 2 and tex.count("\\end{quote}") == 2
    dis = tex.index("\\begin{quote}")
    ic = tex.index("\\begin{quote}", dis + 1)
    assert tex.index("Dış alıntının cümlesi") < ic < tex.index("İç alıntının cümlesi")
    assert tex.index("İç alıntının cümlesi") < tex.index("\\end{quote}") \
        < tex.index("Dış alıntı sürer") < tex.rindex("\\end{quote}")
    assert ">" not in _ortam(tex).replace("\\begin{quote}", "")


def test_alinti_icinde_liste(tmp_path):
    md = "> Liste şöyle:\n>\n> - birinci madde metni\n> - ikinci madde metni\n>\n> Son söz."
    tex = _donustur(md, tmp_path)
    ic = _ortam(tex)
    assert "\\begin{itemize}" in ic and "\\end{itemize}" in ic
    assert ic.count("\\item") == 2
    for sozcuk in ("birinci", "ikinci", "madde", "Son"):
        assert sozcuk in ic


def test_atif_satiri_alintinin_parcasi(tmp_path):
    md = "> *Uzun bir alıntı cümlesi burada biter.*\n*— Ad Soyad*\n\nSonraki paragraf."
    tex = _donustur(md, tmp_path)
    ic = _ortam(tex)
    assert "Uzun bir alıntı" in ic and "Ad Soyad" in ic
    assert "Sonraki paragraf" in tex and "Sonraki paragraf" not in ic
