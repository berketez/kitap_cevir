# -*- coding: utf-8 -*-
"""Sayısı yazıyla yazılmış bölüm / kısım etiketi ("Birinci Bölüm", "Chapter
One") şablonun kendi "Bölüm 1" önekiyle iki kez basılmaz.

Rakamlı ve Roma rakamlı etiketin kuralı aynen geçerlidir
(test_bolum_etiketi_basligi_20261224.py): sayı sayaçla tutuyorsa etiket bir
kez basılır, tutmuyorsa kaynağın etiketi geçerlidir, başlık değişmez."""
from __future__ import annotations

import shutil
import subprocess

import pytest

from latex_pipeline.config import PipelineConfig
from latex_pipeline.sanitizer import LatexSanitizer, _split_label_title
from latex_pipeline.template_engine import TemplateEngine

_TR_SIRA = ("birinci ikinci üçüncü dördüncü beşinci altıncı yedinci sekizinci "
            "dokuzuncu onuncu").split()
_TR_SAYI = "bir iki üç dört beş altı yedi sekiz dokuz on".split()


def _tr_buyuk(s):
    return s.replace("i", "İ").replace("ı", "I").upper()


def _tr_baslik(s):
    return " ".join({"i": "İ", "ı": "I"}.get(w[0], w[0].upper()) + w[1:] for w in s.split())


def _tr(n, sira):
    tek = _TR_SIRA if sira else _TR_SAYI
    if n <= 10:
        return tek[n - 1]
    onluk, kalan = divmod(n, 10)
    if not kalan:
        return {2: "yirminci", 3: "otuzuncu"}[onluk] if sira else {2: "yirmi", 3: "otuz"}[onluk]
    return {1: "on", 2: "yirmi"}[onluk] + " " + tek[kalan - 1]


@pytest.mark.parametrize("n", range(1, 31))
def test_turkce_1_30(n):
    for yaz in (_tr_baslik, _tr_buyuk, str):
        sira, sayi = yaz(_tr(n, True)), yaz(_tr(n, False))
        assert _split_label_title(f"{sira} Bölüm") == (0, n, ""), sira
        assert _split_label_title(f"Bölüm {sayi}") == (0, n, ""), sayi
        assert _split_label_title(f"{sira} BÖLÜM: Giriş") == (1, n, "Giriş")
        assert _split_label_title(f"{sira} Kısım", "part") == (0, n, "")
        bitisik = sira.replace(" ", "")
        assert _split_label_title(f"{bitisik} Bölüm") == (0, n, ""), bitisik


@pytest.mark.parametrize("baslik, beklenen", [
    ("Chapter One", (0, 1, "")), ("CHAPTER TWENTY-ONE", (0, 21, "")),
    ("Chapter Thirty: The End", (1, 30, "The End")), ("Chapter Twenty Two", (0, 22, "")),
    ("Erstes Kapitel", (0, 1, "")), ("Zweites Kapitel. Anfang", (1, 2, "Anfang")),
    ("Kapitel Drei", (0, 3, "")), ("Einundzwanzigstes Kapitel", (0, 21, "")),
    ("DREISSIGSTES KAPITEL", (0, 30, "")),
    ("Глава первая", (0, 1, "")), ("Первая глава", (0, 1, "")),
    ("ГЛАВА ДВАДЦАТЬ ПЯТАЯ", (0, 25, "")), ("Глава четвертая. Начало", (1, 4, "Начало")),
    ("Chapitre premier", (0, 1, "")), ("Deuxième chapitre", (0, 2, "")),
    ("Chapitre vingt et unième", (0, 21, "")), ("CHAPITRE TRENTE", (0, 30, "")),
    ("Capítulo primero", (0, 1, "")), ("Capitulo Vigésimo segundo", (0, 22, "")),
    ("Capítulo veintitrés", (0, 23, "")),
    ("Capitolo primo", (0, 1, "")), ("Capitolo ventottesimo", (0, 28, "")),
    ("\\textbf{Birinci Bölüm}", (0, 1, "")),
    ("İkinci Bölüm – \\emph{Yakıtlar}", (1, 2, "\\emph{Yakıtlar}")),
    ("Üçüncü Bölüm Yakıtlar", (2, 3, "Yakıtlar")),
    ("Bölüm İki Yakıtlar", (2, 2, "Yakıtlar")),
])
def test_bolum_etiketi(baslik, beklenen):
    assert _split_label_title(baslik) == beklenen


@pytest.mark.parametrize("baslik, beklenen", [
    ("Part Two", (0, 2, "")), ("Часть первая", (0, 1, "")), ("Часть вторая: Поле", (1, 2, "Поле")),
    ("Première partie", (0, 1, "")), ("Primera parte", (0, 1, "")), ("Parte prima", (0, 1, "")),
    ("Zweiter Teil", (0, 2, "")), ("Üçüncü Kısım", (0, 3, "")), ("Kısım Üç", (0, 3, "")),
    ("Birinci Bölüm", None), ("Second Book of Moses", None),
])
def test_kisim_etiketi(baslik, beklenen):
    assert _split_label_title(baslik, "part") == beklenen


@pytest.mark.parametrize("baslik", [
    "Birinci Bölümün Özeti", "Birinci Bölüm'ün Özeti", "Birinci Bölümde Kalanlar",
    "Bölüm Bir'in Özeti", "Bölüm Birinci", "Bir Bölüm", "İki Bölüm", "Zwei Kapitel",
    "Un chapitre", "Un capítulo", "First Chapter", "İkinci Dünya Savaşı",
    "Birinci Yasa", "Son Birinci Bölüm", "Birincil Bölüm", "Bölüm Birlikleri",
    "Chapter Onerous", "Kapitel Achtung", "Bölüm Onarımı", "Birinci Kısım",
    "Otuz Birinci Bölüm", "Chapter Hundred",
])
def test_etiket_olmayan_baslik(baslik):
    assert _split_label_title(baslik) is None


def test_baslik_degismez_komut_bir_kez_konur():
    belge = ("\\documentclass{book}\n\\newcommand\\kcbolumetiket[3]{}\n\\begin{document}\n\n"
             "\\part{Birinci Kısım}\n\n\\chapter{Birinci Bölüm}\n\nMetin.\n\n"
             "\\chapter{Birinci Bölümün Özeti}\n\nMetin.\n\n\\end{document}\n")
    bir, _ = LatexSanitizer(manual_translation=True).sanitize(belge)
    assert "\\kcbolumetiket{0}{1}{}\n\\chapter{Birinci Bölüm}" in bir
    assert "\\kcbolumetiket{0}{1}{}\n\\part{Birinci Kısım}" in bir
    assert "\n\n\\chapter{Birinci Bölümün Özeti}" in bir
    assert LatexSanitizer(manual_translation=True).sanitize(bir)[0] == bir


@pytest.mark.skipif(shutil.which("xelatex") is None or shutil.which("pdftotext") is None,
                    reason="xelatex/pdftotext yok")
def test_dizgide_bir_kez_basilir(tmp_path):
    govde = ("\\part{Birinci Kısım}\n\n\\chapter{Birinci Bölüm}\n\nAlfa metni.\n\n"
             "\\chapter{İkinci Bölüm: Yakıtlar}\n\nBeta metni.\n\n"
             "\\chapter{Birinci Bölüm}\n\nSayacı tutmayan etiket.\n\n"
             "\\chapter{İkinci Bölümün Özeti}\n\nGama metni.\n")
    tex = TemplateEngine(PipelineConfig(document_class="book")).wrap_content(govde)
    tex, _ = LatexSanitizer(manual_translation=True).sanitize(tex)
    (tmp_path / "k.tex").write_text(tex, encoding="utf-8")
    subprocess.run(["xelatex", "-interaction=nonstopmode", "-halt-on-error", "k.tex"],
                   cwd=tmp_path, capture_output=True, timeout=300)
    log = (tmp_path / "k.log").read_text(encoding="utf-8", errors="replace")
    assert not [l for l in log.splitlines() if l.startswith("! ")]
    metin = subprocess.run(["pdftotext", str(tmp_path / "k.pdf"), "-"],
                           capture_output=True, text=True, timeout=60).stdout
    sayfalar = [" ".join(s.split()) for s in metin.split("\f")]
    kisim = next(s for s in sayfalar if "Kısım" in s)
    assert kisim.count("Kısım") == 1 and "Birinci Kısım" in kisim
    alfa = next(s for s in sayfalar if "Alfa" in s)
    assert alfa.count("Bölüm") == 1 and "Birinci Bölüm" in alfa
    beta = next(s for s in sayfalar if "Beta" in s)
    assert "Bölüm 2" in beta and "Yakıtlar" in beta and "İkinci" not in beta
    tutmayan = next(s for s in sayfalar if "Sayacı" in s)
    assert "Birinci Bölüm" in tutmayan and "Bölüm 3" not in tutmayan
    gama = next(s for s in sayfalar if "Gama" in s)
    assert "Bölüm 4" in gama and "İkinci Bölümün Özeti" in gama


def test_kunye_ardindan_yazili_ilk_etiket():
    """Uzun künyeli kitap adı bölümü, ardından "Birinci Bölüm": künye
    numarasız olur (rakamlı "Bölüm 1" ile aynı), etiket sayacı tutar."""
    kunye = ("Bu kitap pompa istasyonunun işletmenleri için hazırlanmıştır; ikinci baskıda "
             "çizimler yenilenmiş, ölçüm çizelgeleri genişletilmiş ve sözlük eklenmiştir. "
             "Bütün hakları yayınevine aittir, izinsiz çoğaltılamaz.")
    for etiket in ("Birinci Bölüm", "Bölüm Bir", "Bölüm 1"):
        out, rapor = LatexSanitizer(manual_translation=True).sanitize(
            f"\\chapter{{Pompa Kitabı}}\n\n{kunye}\n\n\\chapter{{{etiket}}}\n\nMetin.\n")
        assert "\\chapter*{Pompa Kitabı}" in out, etiket
        assert any("evidence: label-1" in d for d in rapor.details), etiket
