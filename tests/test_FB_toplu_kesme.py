"""Toplu kipte Ctrl+C: çıkış 130 (modül belgesi), işlenmeyen kitaplar
özette "atlandı".

Kırmızı kanıt (düzeltmeden önce): ilk kitap çevrilirken Ctrl+C çıkış 1
veriyordu (kesmeyi algılayan otomasyon 1'i "hata" sanır); kalan kitaplar
özette hiç anılmıyordu. Metinler sentetiktir.
"""

from __future__ import annotations

from types import SimpleNamespace

import translate_book as tb
from tests.fakes.b3_sahte_kosu import epub_yaz


def _args():
    return SimpleNamespace(name=None, output_dir=None, skip_extract=False, yeniden=False,
                           resume=False, skip_translate=False, skip_compile=True,
                           skip_qc=True, book_type=None, import_tex=None, force_mt=False,
                           mt_engine=tb.mt_registry.DEFAULT_ENGINE, dil_kontrolu_yok=True,
                           kaynak_dil="en", bastan=False, sozluk_hazirla=False)


def test_ctrl_c_130_ve_kalanlar_atlandi(tmp_path, monkeypatch, capsys):
    kitaplar = [str(epub_yaz(tmp_path / f"{ad}.epub", f"Book {ad}."))
                for ad in ("a", "b", "c")]

    def kes(*_a, **_k):
        raise KeyboardInterrupt

    monkeypatch.setattr(tb, "run_pipeline", kes)
    monkeypatch.setattr(tb, "extraction_reuse_decision", lambda *a, **k: (True, "sahte"))
    monkeypatch.setattr(tb, "_yol_a_lock_applies", lambda *a, **k: False)
    monkeypatch.setattr(tb, "_pregate_applies", lambda *a, **k: False)
    monkeypatch.setattr(tb, "_print_extraction_reused", lambda *a, **k: None)
    monkeypatch.setattr(tb, "cikti_koku", lambda _root: tmp_path / "output")
    sonuc = tb.run_batch(kitaplar, _args())
    assert tb._batch_exit_code(sonuc) == tb.EXIT_USER_INTERRUPT == 130
    assert [f for f, _e, _t in sonuc["failed"]] == [kitaplar[0]]
    assert sonuc["skipped"] == kitaplar[1:]
    ozet = capsys.readouterr().out
    assert "ATLANDI:   b.epub" in ozet and "ATLANDI:   c.epub" in ozet


def test_cikis_kodu_onceligi():
    kesik = (("/k/a.pdf", tb.BATCH_INTERRUPTED, 0.0),)
    model = (("/k/b.pdf", f"exit={tb.EXIT_MODEL_UNAVAILABLE}", 0.0),)
    hata = (("/k/c.pdf", "exit=1", 0.0),)
    assert tb._batch_exit_code({"failed": [*hata, *model, *kesik]}) == 130
    assert tb._batch_exit_code({"failed": [*hata, *model]}) == tb.EXIT_MODEL_UNAVAILABLE
    assert tb._batch_exit_code({"failed": [*hata]}) == 1
    assert tb._batch_exit_code({"failed": [], "skipped": ["/k/d.pdf"]}) == 1
