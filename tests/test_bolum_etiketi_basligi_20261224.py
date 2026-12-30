"""Adı bölüm etiketi olan başlık ("Bölüm 1", "Bölüm 1: Giriş") şablonun kendi
"Bölüm 1" önekiyle iki kez basılmaz; başlık ve İçindekiler girdisi durur.
Ayrıca basılı içindekiler sayfasından sızan üst bilgi satırı ön maddede silinir."""
from __future__ import annotations

import re
import shutil
import subprocess
from pathlib import Path

import pytest

from latex_pipeline.sanitizer import (
    LatexSanitizer, _is_contents_running_head, _split_label_title)
from latex_pipeline.template_engine import TemplateEngine

SABLON = (Path(__file__).resolve().parent.parent
          / "latex_pipeline" / "templates" / "turkish_book.tex")
KOMUT = "\\kcbolumetiket"


def _tam(govde: str, komutlu: bool = True) -> str:
    on = "\\newcommand\\kcbolumetiket[3]{}\n" if komutlu else ""
    return ("\\documentclass{book}\n" + on + "\\begin{document}\n\n"
            + govde + "\n\n\\end{document}\n")


def _temizle(metin: str, manuel: bool = True):
    return LatexSanitizer(manual_translation=manuel).sanitize(metin)


@pytest.mark.parametrize("baslik, beklenen", [
    ("Bölüm 1", (0, 1, "")),
    ("BÖLÜM IV", (0, 4, "")),
    ("1. Bölüm", (0, 1, "")),
    ("\\textbf{Bölüm 3}", (0, 3, "")),
    ("Chapter 2", (0, 2, "")),
    ("Kapitel 2", (0, 2, "")),
    ("3. Kapitel: Anfang", (1, 3, "Anfang")),
    ("Глава 5. Начало", (1, 5, "Начало")),
    ("Chapitre 6 – Début", (1, 6, "Début")),
    ("Capítulo 7: Inicio", (1, 7, "Inicio")),
    ("Capitolo 8", (0, 8, "")),
    ("Bölüm 1: Giriş", (1, 1, "Giriş")),
    ("Bölüm 1 Giriş", (2, 1, "Giriş")),
    ("Bölüm 1: \\emph{Giriş}", (1, 1, "\\emph{Giriş}")),
])
def test_etiketli_baslik_cozulur(baslik, beklenen):
    assert _split_label_title(baslik) == beklenen


@pytest.mark.parametrize("baslik", [
    "Giriş", "Kısım 1", "Part I", "Bölüm", "Bölümler 3", "Bölüm 1.2 Ölçüm",
    "Bölüm 12’nin Özeti", "Son Bölüm 3", "2. Dünya Savaşı", "1984",
])
def test_etiket_olmayan_baslik(baslik):
    assert _split_label_title(baslik) is None


@pytest.mark.parametrize("baslik, beklenen", [
    ("Kısım I", (0, 1, "")), ("2. Kısım", (0, 2, "")),
    ("Part II Methods", (2, 2, "Methods")), ("Teil 3: Anfang", (1, 3, "Anfang")),
    ("Часть 1. Начало", (1, 1, "Начало")), ("Partie IV", (0, 4, "")),
    ("Parte 2", (0, 2, "")), ("Bölüm 1", None), ("Temeller", None),
])
def test_kisim_basligi_kisim_etiketiyle_eslenir(baslik, beklenen):
    assert _split_label_title(baslik, "part") == beklenen


def test_baslik_degismez_komut_bir_kez_konur():
    govde = "\\chapter{Bölüm 1}\n\nMetin.\n\n\\chapter{Bölüm 2: Son}\n\nMetin."
    bir, rapor = _temizle(_tam(govde))
    assert KOMUT + "{0}{1}{}\n\\chapter{Bölüm 1}" in bir
    assert KOMUT + "{1}{2}{Son}\n\\chapter{Bölüm 2: Son}" in bir
    assert any("yinelemesi önlendi (2x)" in d for d in rapor.details)
    assert _temizle(bir)[0] == bir


def test_govde_evresinde_ve_baska_sablonda_komut_yok():
    govde = "\\chapter{Bölüm 1}\n\nMetin."
    assert KOMUT not in _temizle(govde)[0]
    assert KOMUT not in _temizle(_tam(govde, komutlu=False))[0]


def test_yildizli_ve_olagan_baslik_isaretlenmez():
    govde = ("\\chapter*{Bölüm 1}\n\nMetin.\n\n\\chapter{Olağan Ad}\n\nMetin."
             "\n\n\\chapter{Kısım I}\n\nMetin.\n\n\\part{Bölüm 1}\n\nMetin.")
    cikti, _ = _temizle(_tam(govde))
    assert KOMUT + "{" not in cikti.split("\\begin{document}")[1]


def test_yorum_satirindaki_baslik_acilmaz():
    govde = "\\chapter{Giriş}\n\n% \\chapter{Bölüm 1}\n\nMetin."
    cikti, _ = _temizle(_tam(govde))
    assert "% \\chapter{Bölüm 1}" in cikti


# --- Basılı içindekiler sayfasının üst bilgisi ------------------------------

@pytest.mark.parametrize("satir", [
    "ii \\textit{CONTENTS}", "\\textit{CONTENTS} iii", "\\textbf{iv Contents}",
    "vi Table of Contents", "Inhalt 7", "VIII Inhaltsverzeichnis",
    "Содержание 5", "6 Оглавление", "ix Table des matières", "Sommaire | x",
    "Índice 9", "ii Contenido", "Indice iv", "v Sommario",
    "İÇİNDEKİLER v", "xii ◾ \\emph{İçindekiler}",
])
def test_ust_bilgi_satiri_taninir_ve_silinir(satir):
    assert _is_contents_running_head(satir)
    govde = f"Yazarın notu burada.\n\n{satir}\n\n\\chapter{{Giriş}}\n\nMetin."
    for manuel in (True, False):
        cikti, rapor = _temizle(_tam(govde), manuel)
        assert satir not in cikti
        assert "Yazarın notu burada." in cikti
        assert rapor.headers_cleaned == 1
        assert any("üst bilgisi silindi (1x)" in d for d in rapor.details)
    # Gövde evresi (kalite denetimi kaynakla karşılaştırır): satır durur.
    assert satir in _temizle(govde)[0]


@pytest.mark.parametrize("satir", [
    "İçindekiler", "Contents", "Contents of the box 3", "Özet ii",
    "İçindekiler sayfası 5 bölümdür", "ii",
])
def test_benzeyen_satir_kalir(satir):
    cikti, _ = _temizle(_tam(f"{satir}\n\n\\chapter{{Giriş}}\n\nMetin."))
    assert satir in cikti


def test_ana_maddede_paragraf_icinde_ve_sinirsiz_belgede_silinmez():
    s = "ii \\textit{CONTENTS}"
    assert s in _temizle(_tam(f"\\chapter{{Giriş}}\n\nMetin.\n\n{s}\n\nSon."))[0]
    assert s in _temizle(_tam(f"Önceki satır\n{s}\n\n\\chapter{{Giriş}}\n\nM."))[0]
    assert s in _temizle(_tam(f"Metin.\n\n{s}\n\nBaşlıksız belge."))[0]


def test_icindekiler_listesinin_kendi_girdisi_kalir():
    govde = ("Önsöz vii\n\nİçindekiler ix\n\nGiriş 1\n\n"
             "\\chapter{Giriş}\n\nMetin.")
    assert "İçindekiler ix" in _temizle(_tam(govde))[0]


def test_icindekiler_basligi_silinmez_ve_on_maddeyi_bitirmez():
    govde = ("\\chapter{Contents}\n\nii CONTENTS\n\n\\chapter{Giriş}\n\nMetin.")
    cikti, _ = _temizle(_tam(govde))
    assert re.search(r"\\chapter\*?\{Contents\}", cikti)
    assert "ii CONTENTS" not in cikti


# --- Gerçek derleme ---------------------------------------------------------

_XELATEX = shutil.which("xelatex") or (
    "/Library/TeX/texbin/xelatex"
    if Path("/Library/TeX/texbin/xelatex").exists() else None)


@pytest.mark.skipif(_XELATEX is None, reason="xelatex yok")
def test_pdf_te_etiket_bir_kez_basilir(tmp_path):
    fitz = pytest.importorskip("fitz")
    from latex_pipeline.config import PipelineConfig
    govde = ("\\tableofcontents\n\\mainmatter\n"
             "\\chapter{Bölüm 1}\nBirinci.\n\\newpage Devam.\n"
             "\\chapter{Bölüm 2: Giriş}\nİkinci.\n"
             "\\chapter{Olağan Ad}\nÜçüncü.\n"
             "\\chapter{Bölüm 1}\nYeniden başlayan numara.\n"
             "\\chapter{Bölüm 2 Soruları}\nBaşka bölümü anlatan ad.\n"
             "\\part{Kısım I Temeller}\n"
             "\\part{Kısım II: Uygulama}\n"
             "\\part{Olağan Kısım}\n"
             "\\appendix\n\\chapter{Bölüm 1}\nCevaplar.\n")
    tex, _ = _temizle(TemplateEngine(PipelineConfig()).wrap_content(govde))
    (tmp_path / "k.tex").write_text(tex, encoding="utf-8")
    for _i in range(2):
        subprocess.run([_XELATEX, "-interaction=nonstopmode", "k.tex"],
                       cwd=tmp_path, capture_output=True, timeout=120)
    gunluk = (tmp_path / "k.log").read_text(encoding="utf-8", errors="replace")
    assert not re.search(r"^!", gunluk, re.M)
    with fitz.open(tmp_path / "k.pdf") as belge:
        sayfalar = [" ".join(s.get_text().split()) for s in belge]
    ana = [s for s in sayfalar if not s.startswith("İçindekiler")]
    assert ana[0].startswith("Bölüm 1 Birinci.")
    assert "BÖLÜM 1 " in ana[1] and "BÖLÜM 1. BÖLÜM 1" not in ana[1]
    assert ana[2].startswith("Bölüm 2 Giriş İkinci.")
    assert ana[3].startswith("Bölüm 3 Olağan Ad Üçüncü.")
    assert ana[4].startswith("Bölüm 1 Yeniden")
    assert ana[5].startswith("Bölüm 5 Bölüm 2 Soruları")
    assert ana[6].startswith("Kısım I Temeller")
    assert ana[7].startswith("Kısım II Uygulama")
    assert ana[8].startswith("Kısım III Olağan Kısım")
    assert ana[9].startswith("Ek A Bölüm 1 Cevaplar.")
    icindekiler = (tmp_path / "k.toc").read_text(encoding="utf-8")
    assert "{chapter}{Bölüm 1}{1}" in icindekiler
    assert "{chapter}{Bölüm 2: Giriş}" in icindekiler
    assert "\\numberline {3}Olağan Ad" in icindekiler
    assert "{part}{Kısım I Temeller}" in icindekiler
    assert "III\\hspace {1em}Olağan Kısım" in icindekiler
