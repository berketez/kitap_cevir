"""Derleme başarısı geçerli ve en az bir sayfalık PDF ister.

XeLaTeX'in PDF sürücüsü düşünce (ör. çeviride bozulan görsel adı) geriye
1 KB'den büyük ama geçersiz (0 sayfalık) bir PDF kalabiliyor. Bu PDF başarı
sayılmaz: derleme başarısız olur, hata listesine ve günlüğe neden yazılır,
çıktı klasöründeki önceki sağlam PDF'nin üzerine yazılmaz.

XeLaTeX çağrısı sahte (yalnız günlük ve PDF dosyası yazılır).
"""
from __future__ import annotations

import logging
from pathlib import Path

import fitz
import pytest

from latex_pipeline import compiler as compiler_mod
from latex_pipeline.config import PipelineConfig

SURUCU_SATIRI = ("Error 256 (driver return code) generating output;\n"
                 "file {pdf} may not be valid.\n")
GORSEL_SATIRI = "{tex}:12: Unable to load picture or PDF file 'resim_bozuk.jpeg'.\n"
# 1 KB eşiğini aşan ama sayfası olmayan PDF gövdesi (yarım sürücü çıktısı).
YARIM_PDF = b"%PDF-1.5\n" + b"%" + b"x" * 4000 + b"\n"


def _gecerli_pdf(path: Path, pages: int = 1) -> None:
    with fitz.open() as doc:
        for i in range(pages):
            page = doc.new_page()
            for line in range(40):      # 1 KB eşiğini aşan gerçek sayfa içeriği
                page.insert_text((72, 72 + 16 * line), f"Sayfa {i + 1}, satır {line} metin")
        doc.save(str(path))


def _derleyici(tmp_path, monkeypatch, *, pdf_writer, log_text: str):
    comp = compiler_mod.LatexCompiler(PipelineConfig(output_dir=str(tmp_path / "o")))
    comp.config.auto_fix_errors = False

    def sahte_xelatex(tex_path: Path):
        pdf = tex_path.with_suffix(".pdf")
        pdf_writer(pdf)
        log = tex_path.with_suffix(".log")
        log.write_text(log_text.format(pdf=pdf, tex=tex_path), encoding="utf-8")
        return 0, log

    monkeypatch.setattr(comp, "_run_xelatex", sahte_xelatex)
    return comp


def _tex(tmp_path) -> Path:
    src = tmp_path / "kaynak"
    src.mkdir()
    tex = src / "book_tr.tex"
    tex.write_text("\\documentclass{book}\\begin{document}x\\end{document}\n",
                   encoding="utf-8")
    return tex


def test_surucu_dusunce_yarim_pdf_basari_sayilmaz(tmp_path, monkeypatch, caplog):
    tex = _tex(tmp_path)
    cikti = tmp_path / "derlenmis"
    cikti.mkdir()
    eski = cikti / "book_tr.pdf"
    _gecerli_pdf(eski, pages=3)
    eski_bayt = eski.read_bytes()
    comp = _derleyici(tmp_path, monkeypatch,
                      pdf_writer=lambda p: p.write_bytes(YARIM_PDF),
                      log_text=GORSEL_SATIRI + SURUCU_SATIRI)
    with caplog.at_level(logging.ERROR, logger=compiler_mod.logger.name):
        result = comp.compile(tex, cikti)
    assert result.success is False
    assert result.pdf_path is None
    assert eski.read_bytes() == eski_bayt              # önceki sağlam PDF yerinde
    neden = [e for e in result.errors if "PDF" in e and "geçersiz" in e]
    assert neden, result.errors
    assert "resim_bozuk.jpeg" in neden[0]
    assert any("geçersiz" in r.getMessage() for r in caplog.records)


def test_sayfasiz_pdf_basari_sayilmaz(tmp_path, monkeypatch):
    """Günlükte sürücü satırı olmasa da 0 sayfalık (açılamayan) PDF başarısızdır."""
    tex = _tex(tmp_path)
    comp = _derleyici(tmp_path, monkeypatch,
                      pdf_writer=lambda p: p.write_bytes(YARIM_PDF), log_text="")
    result = comp.compile(tex, tmp_path / "derlenmis")
    assert result.success is False
    assert any("0 sayfa" in e for e in result.errors), result.errors


def test_gecerli_pdf_basari(tmp_path, monkeypatch):
    tex = _tex(tmp_path)
    cikti = tmp_path / "derlenmis"
    comp = _derleyici(tmp_path, monkeypatch, pdf_writer=_gecerli_pdf, log_text="")
    result = comp.compile(tex, cikti)
    assert result.success is True
    assert result.pdf_path == cikti / "book_tr.pdf"
    with fitz.open(str(result.pdf_path)) as doc:
        assert len(doc) == 1


@pytest.mark.parametrize("pages", [None])
def test_pymupdf_yoksa_gunluk_olcutu_yeter(tmp_path, monkeypatch, pages):
    """Sayfa sayısı ölçülemiyorsa (PyMuPDF yok) sürücü satırı yine başarısızlıktır."""
    monkeypatch.setattr(compiler_mod, "pdf_page_count", lambda path: pages, raising=False)
    tex = _tex(tmp_path)
    comp = _derleyici(tmp_path, monkeypatch,
                      pdf_writer=lambda p: p.write_bytes(YARIM_PDF),
                      log_text=SURUCU_SATIRI)
    assert comp.compile(tex, tmp_path / "derlenmis").success is False
