# -*- coding: utf-8 -*-
"""Kalite raporu (quality_report.txt) neyi ölçtüğünü söyler; taranmış kitabın
OCR kayıtlarını özetler; makro tanımındaki parametreyi görsel saymaz."""
import json

import pytest

from latex_pipeline.inspector import (
    PAGE_AUDIT_MAX_LISTED, SCORE_SCOPE_NOTE, QualityInspector,
    page_audit_losses, page_audit_summary)


def _kitap(tmp_path, tex="\\section{Giriş}\nMetin.\n"):
    src = tmp_path / "kitap" / "source"
    src.mkdir(parents=True)
    (src / "book_tr.tex").write_text(tex, encoding="utf-8")
    (tmp_path / "gorsel").mkdir()
    return src / "book_tr.tex", tmp_path / "gorsel"


def _rapor(capsys, tex, gorsel):
    rep = QualityInspector(images_dir=gorsel).inspect(tex)
    capsys.readouterr()
    rep.print_summary()
    rep.print_details()
    return rep, capsys.readouterr().out


def test_rapor_kapsamini_yazar(tmp_path, capsys):
    tex, gorsel = _kitap(tmp_path)
    _rep, out = _rapor(capsys, tex, gorsel)
    assert SCORE_SCOPE_NOTE in out
    assert "OCR" in SCORE_SCOPE_NOTE and "qc_report.txt" in SCORE_SCOPE_NOTE


def test_dosya_yoksa_ocr_bolumu_yazilmaz(tmp_path, capsys):
    tex, gorsel = _kitap(tmp_path)
    rep, out = _rapor(capsys, tex, gorsel)
    assert rep.ocr_repairs == "" and rep.page_audit == {}
    assert "Taranmış kitap" not in out and "SAYFA DENETİMİ" not in out


def test_ocr_ozetleri_rapora_girer_puani_degistirmez(tmp_path, capsys):
    tex, gorsel = _kitap(tmp_path)
    once = QualityInspector(images_dir=gorsel).inspect(tex).score
    kitap = tex.parent.parent
    (kitap / "ocr_onarim.json").write_text(json.dumps(
        {"ozet": {"indis_onarilan": 41, "bozuk_matematik": 7}}),
        encoding="utf-8")
    (kitap / "sayfa_denetimi.json").write_text(json.dumps({
        "surum": 1, "yontem": "macOS Vision", "sayfa": 90, "denetlenen": 88,
        "ozet": {"kayip": 2, "kayip_sayfa": 1, "kurtarilan": 3,
                 "dondurulen_sayfa": 0},
        "kayip": [{"sayfa": 26, "tur": "denklem_no", "metin": "(9.87)"},
                  {"sayfa": 26, "tur": "duzyazi", "metin": "kelime " * 40}],
        "kurtarilan": [], "dondurulen": []}), encoding="utf-8")
    rep, out = _rapor(capsys, tex, gorsel)
    assert rep.score == once
    assert "41 Kiril formül indisi onarıldı" in out
    assert "denetlenen sayfa: 88/90 (macOS Vision)" in out
    assert "bulunamayan yer: 2 (1 sayfada)" in out
    assert "geri kazanılan yer: 3" in out
    assert "döndürülerek" not in out          # sıfır olan satır yazılmaz
    assert "s. 26, denklem numarası: (9.87)" in out


def test_bozuk_ya_da_eksik_dosya_uydurulmaz(tmp_path, capsys):
    tex, gorsel = _kitap(tmp_path)
    kitap = tex.parent.parent
    (kitap / "sayfa_denetimi.json").write_text("{bozuk", encoding="utf-8")
    (kitap / "ocr_onarim.json").write_text("[]", encoding="utf-8")
    _rep, out = _rapor(capsys, tex, gorsel)
    assert "Taranmış kitap" not in out
    assert page_audit_summary({"ozet": {}}) == []
    assert page_audit_losses({"ozet": {}}) == []


def test_uzun_kayip_listesi_sayilarak_kisalir(tmp_path, capsys):
    tex, gorsel = _kitap(tmp_path)
    n = PAGE_AUDIT_MAX_LISTED + 5
    (tex.parent.parent / "sayfa_denetimi.json").write_text(json.dumps({
        "ozet": {"kayip": n},
        "kayip": [{"sayfa": k, "tur": "tablo", "metin": "x"}
                  for k in range(n)]}), encoding="utf-8")
    _rep, out = _rapor(capsys, tex, gorsel)
    assert "+5 yer daha" in out


@pytest.mark.parametrize("tanim", [
    "\\newcommand{\\Gorsel}[2][]{\\includegraphics[width=0.8\\linewidth,#1]{#2}}",
    "\\def\\Gorsel#1{\\includegraphics{#1}}",
    "\\newcommand{\\Gorsel}[1]{\\includegraphics{ekler/#1.png}}",
])
def test_makro_parametresi_gorsel_sayilmaz(tmp_path, tanim):
    tex, gorsel = _kitap(tmp_path, tanim + "\n\\includegraphics{yok.png}\n")
    rep = QualityInspector(images_dir=gorsel).inspect(tex)
    assert [i.filename for i in rep.images] == ["yok.png"]
    assert rep.images_missing == 1            # gerçek eksik hâlâ sayılır


def test_ayni_satirda_makro_ve_gercek_gorsel(tmp_path):
    tex, gorsel = _kitap(
        tmp_path, "\\def\\G#1{\\includegraphics{#1}} \\includegraphics{a.png}\n")
    (gorsel / "a.png").write_bytes(b"x")
    rep = QualityInspector(images_dir=gorsel).inspect(tex)
    assert (len(rep.images), rep.images_missing) == (1, 0)
