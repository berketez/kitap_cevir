# -*- coding: utf-8 -*-
"""B2 (2026-11-11): ``2_derle.py`` kayıpsızlık kapısını kullanıcıya gösterir.

Çıkış 3 kayıpsızlık kapısından geliyorsa konsol özeti kayıpları konumuyla
yazar ve ``--json`` satırı ``qc_kayip`` / ``qc_artik`` alanlarını taşır.
Rapor metni gerçek ``QCReport.print_summary`` çıktısıdır (sentetik belge).
"""
from __future__ import annotations

import contextlib
import importlib.util
import io
import json
import logging
import os
import sys
import time
from pathlib import Path

import pytest

from latex_pipeline.qc_engine import QCEngine
from tests.fakes.b2_belge import belge, birlestir, bloklar

ROOT = Path(__file__).resolve().parent.parent
_spec = importlib.util.spec_from_file_location("derle_b2", ROOT / "2_derle.py")
derle = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(derle)


def _rapor(tr: str, en: str) -> str:
    logging.disable(logging.CRITICAL)
    try:
        rep = QCEngine().analyze(tr, en, manual_translation=True)
    finally:
        logging.disable(logging.NOTSET)
    buf = io.StringIO()
    with contextlib.redirect_stdout(buf):
        rep.print_summary()
    return buf.getvalue()


@pytest.fixture
def kitap(tmp_path):
    out = tmp_path / "output" / "kitap"
    (out / "source").mkdir(parents=True)
    (out / "source" / "body.tex").write_text("x" * 200, encoding="utf-8")
    (out / "full_book.md").write_text("# kitap\n", encoding="utf-8")
    (out / "compiled").mkdir()
    (out / "compiled" / "kitap_TR.pdf").write_bytes(b"%PDF " + b"x" * 4096)
    tex = tmp_path / "EXPORT_TR.tex"
    tex.write_text("\\chapter{Deneme}\n" + "içerik " * 50, encoding="utf-8")
    return out, tex


def _kos(monkeypatch, out, tex, cikis, qc_metni):
    def _sahte_boru_hatti(*a, **k):
        if qc_metni is not None:
            (out / "qc_report.txt").write_text(qc_metni, encoding="utf-8")
        return cikis
    monkeypatch.setattr(derle, "run_pipeline", _sahte_boru_hatti)
    monkeypatch.setattr(sys, "argv", ["2_derle.py", str(tex), "--output-dir",
                                      str(out), "--json"])
    return derle.main()


def test_kayip_konsolda_konumuyla_ve_jsonda(kitap, monkeypatch, capsys):
    out, tex = kitap
    en, tr = belge(8)
    parts = bloklar(tr)
    del parts[12 * 3 + 8]                       # 4. bölümün şekli düşmüş
    en = birlestir(bloklar(en)[:30] + ["53"] + bloklar(en)[30:])
    code = _kos(monkeypatch, out, tex, 3, _rapor(birlestir(parts), en))
    text = capsys.readouterr().out
    assert code == 3
    assert "Kayıpsızlık kapısı: 2 içerik kaybı" in text
    assert "[şekil] Bölüm: Değirmen Defteri, Kısım 4" in text
    assert "kaynakla eşleşmiyor" not in text      # genel tahmin yazılmaz
    data = json.loads(text.strip().splitlines()[-1])
    assert data["qc_kayip"] == 2 and data["qc_artik"] == 1
    assert data["qc_ok"] is False and data["exit_code"] == 3


def test_kayipsiz_kosuda_artik_sayisi_gorunur(kitap, monkeypatch, capsys):
    out, tex = kitap
    en, tr = belge(3)
    en = birlestir(bloklar(en)[:10] + ["47"] + bloklar(en)[10:])
    code = _kos(monkeypatch, out, tex, 0, _rapor(tr, en))
    text = capsys.readouterr().out
    assert code == 0
    assert "Sayfalama artığı: 1" in text
    data = json.loads(text.strip().splitlines()[-1])
    assert data["qc_kayip"] == 0 and data["qc_artik"] == 1
    assert data["qc_ok"] is True


def test_qc_kosmadiysa_alanlar_null(kitap, monkeypatch, capsys):
    out, tex = kitap
    rep = out / "qc_report.txt"
    rep.write_text(_rapor(*reversed(belge(1))), encoding="utf-8")
    eski = time.time() - 3600
    os.utime(rep, (eski, eski))                  # önceki koşudan kalan rapor
    _kos(monkeypatch, out, tex, 1, None)
    data = json.loads(capsys.readouterr().out.strip().splitlines()[-1])
    assert data["qc_kayip"] is None and data["qc_artik"] is None


def test_erken_cikista_da_alanlar_var(tmp_path, monkeypatch, capsys):
    monkeypatch.setattr(sys, "argv", ["2_derle.py", str(tmp_path / "yok.tex"),
                                      "--json"])
    assert derle.main() == 1
    data = json.loads(capsys.readouterr().out.strip().splitlines()[-1])
    assert "qc_kayip" in data and "qc_artik" in data
