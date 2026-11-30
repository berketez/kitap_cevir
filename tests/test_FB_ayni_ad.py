"""Komut satırında aynı adlı BAŞKA bir kitap: eski kitabın kaynak kopyası
yeni kitabın çıktısına karışmaz.

Kırmızı kanıt (düzeltmeden önce): ``source_book.pdf`` yalnız "yoksa"
yazılıyordu. Aynı klasör adıyla başka bir kitap çevrilince eski kitabın
kopyası yerinde kaldı; yeni kitabın Türkçe PDF'ine eski kitabın kapağı
basıldı, PDF onarımları eski kitabın PDF'iyle koştu. Uyarı yoktu.

Artık: klasör başka bir kaynağa ait ve içinde çeviri varsa koşu hiçbir
dosyaya dokunmadan durur (çıkış 1, "--name ile başka ad" yönlendirmesi);
çeviri yoksa kaynak kopyası yeni kitapla yenilenir. Aynı kitapta (--resume,
--import-tex) kopyaya dokunulmaz. Toplu kipte de aynı. Metinler sentetiktir.
"""

from __future__ import annotations

import hashlib
import subprocess
from types import SimpleNamespace

import pytest

import translate_book as tb
from tests.fakes.b3_sahte_kosu import PROJECT_ROOT, SahteKosu, epub_yaz


def _sha1(p) -> str:
    return hashlib.sha1(p.read_bytes()).hexdigest()


def _ceviri_yaz(out) -> None:
    (out / "source").mkdir(parents=True, exist_ok=True)
    (out / "source" / "translated_body.tex").write_text(
        "Eski kitabın Türkçe çevirisi. " * 20, encoding="utf-8")


class TestKarar:
    def test_baska_kitabin_cevirisi_varsa_cakisma(self, tmp_path):
        eski = epub_yaz(tmp_path / "a" / "kitap.epub", "Old garden book.")
        yeni = epub_yaz(tmp_path / "b" / "kitap.epub", "New harbor book.")
        out = tmp_path / "out"
        out.mkdir()
        tb._atomik_kopyala(eski, out / "source_book.epub")
        _ceviri_yaz(out)
        assert tb.baska_kitabin_cevirisi(out, yeni) is True
        assert tb.baska_kitabin_cevirisi(out, eski) is False

    def test_ceviri_yoksa_cakisma_yok(self, tmp_path):
        eski = epub_yaz(tmp_path / "a" / "kitap.epub", "Old garden book.")
        yeni = epub_yaz(tmp_path / "b" / "kitap.epub", "New harbor book.")
        out = tmp_path / "out"
        out.mkdir()
        tb._atomik_kopyala(eski, out / "source_book.epub")
        assert tb.baska_kitabin_cevirisi(out, yeni) is False

    def test_kimlik_kaydi_kopyadan_once_gelir(self, tmp_path):
        # Elle çeviri yolunun kimlik kaydı (kitap.json) başka kitabı söylüyor.
        yeni = epub_yaz(tmp_path / "b" / "kitap.epub", "New harbor book.")
        out = tmp_path / "out"
        out.mkdir()
        (out / "kitap.json").write_text('{"source_sha1": "0123abcd"}', encoding="utf-8")
        (out / "EXPORT_TR.tex").write_text("Elle çeviri.\n", encoding="utf-8")
        assert tb.baska_kitabin_cevirisi(out, yeni) is True

    def test_ileti_ad_yonlendirmesi(self, tmp_path):
        ileti = tb.baska_kitap_iletisi(tmp_path, "Gok Kitabi", "/k/kitap.pdf")
        assert "--name 'Gok Kitabi 2'" in ileti and "dokunulmadı" in ileti
        assert "--output-dir" in tb.baska_kitap_iletisi(
            tmp_path, "Gok Kitabi", "/k/kitap.pdf", output_dir_verildi=True)

    def test_bos_ya_da_bozuk_kayit_cokertmez(self, tmp_path):
        yeni = epub_yaz(tmp_path / "b" / "kitap.epub", "New harbor book.")
        out = tmp_path / "out"
        out.mkdir()
        (out / "kitap.json").write_text("{bozuk", encoding="utf-8")
        _ceviri_yaz(out)
        assert tb.baska_kitabin_cevirisi(out, yeni) is False


@pytest.fixture
def kosu(tmp_path):
    with SahteKosu(tmp_path, paragraf=4, gecikme=0.0) as k:
        yield k


def _baska_kitap(k: SahteKosu):
    """Klasörde kitap A'nın kopyası; koşu aynı dosya adlı kitap B ile."""
    eski = epub_yaz(k.kok / "eski" / "kitap.epub", "Old garden book about roses.")
    tb._atomik_kopyala(eski, k.cikti / "source_book.epub")
    return eski


@pytest.mark.sahte_sunucu
class TestKomutSatiri:
    def test_baska_kitabin_cevirisi_varsa_durur_dokunmaz(self, kosu):
        eski = _baska_kitap(kosu)
        _ceviri_yaz(kosu.cikti)
        once = kosu.ceviri_yolu.read_bytes()
        rc = kosu.calistir("--skip-qc")
        assert rc == 1, kosu.log()[-2000:]
        # Klasör --output-dir ile verildi: yönlendirme o bayrağa.
        assert "BAŞKA bir kitabın" in kosu.log() and "--output-dir" in kosu.log()
        assert _sha1(kosu.cikti / "source_book.epub") == _sha1(eski)
        assert kosu.ceviri_yolu.read_bytes() == once
        assert kosu.yanit.sayi() == 0

    def test_ceviri_yoksa_kaynak_kopyasi_yenilenir(self, kosu):
        _baska_kitap(kosu)
        assert kosu.calistir("--skip-qc") == 0, kosu.log()[-2000:]
        assert _sha1(kosu.cikti / "source_book.epub") == _sha1(kosu.kitap)

    def test_ayni_kitapta_resume_kopyaya_dokunmaz(self, kosu):
        assert kosu.calistir("--skip-qc") == 0, kosu.log()[-2000:]
        kopya = kosu.cikti / "source_book.epub"
        once = kopya.stat().st_mtime_ns
        assert kosu.calistir("--skip-qc", "--resume") == 0, kosu.log()[-2000:]
        assert kopya.stat().st_mtime_ns == once


@pytest.mark.sahte_sunucu
def test_toplu_kipte_baska_kitabin_klasoru_basarisiz_sayilir(tmp_path):
    with SahteKosu(tmp_path, paragraf=4, gecikme=0.0) as k:
        eski = _baska_kitap(k)
        _ceviri_yaz(k.cikti)
        once = k.ceviri_yolu.read_bytes()
        # Tek kitaplık toplu kip (--batch dosyasız: girdi kitabı); tek
        # kitapta --output-dir geçerlidir.
        p = subprocess.run(k.komut("--batch"), cwd=PROJECT_ROOT, env=k.ortam(),
                           capture_output=True, text=True, timeout=300)
        assert p.returncode == 1, p.stdout[-2000:]
        assert "BAŞKA bir kitabın" in p.stdout and "name_conflict" in p.stdout
        assert _sha1(k.cikti / "source_book.epub") == _sha1(eski)
        assert k.ceviri_yolu.read_bytes() == once


def test_toplu_kip_islevi_cakismada_kopyaya_dokunmaz(tmp_path, monkeypatch):
    eski = epub_yaz(tmp_path / "a" / "kitap.epub", "Old garden book.")
    yeni = epub_yaz(tmp_path / "b" / "kitap.epub", "New harbor book.")
    out = tmp_path / "out"
    out.mkdir()
    tb._atomik_kopyala(eski, out / "source_book.epub")
    _ceviri_yaz(out)
    cagrildi = []
    monkeypatch.setattr(tb, "run_pipeline", lambda *a, **k: cagrildi.append(1) or 0)
    monkeypatch.setattr(tb, "_batch_output_dir", lambda *_a, **_k: str(out))
    monkeypatch.setattr(tb, "_yol_a_lock_applies", lambda *a, **k: False)
    monkeypatch.setattr(tb, "_pregate_applies", lambda *a, **k: False)
    args = SimpleNamespace(name="kitap", output_dir=None, skip_extract=True, yeniden=False,
                           resume=False, skip_translate=False, skip_compile=True,
                           skip_qc=True, book_type=None, import_tex=None, force_mt=False,
                           mt_engine=tb.mt_registry.DEFAULT_ENGINE, dil_kontrolu_yok=True,
                           kaynak_dil="en", bastan=False, sozluk_hazirla=False)
    (out / tb.EXTRACTION_NAME).write_text("# Old\n\n" + "Old text. " * 30, encoding="utf-8")
    sonuc = tb.run_batch([str(yeni)], args)
    assert cagrildi == []
    assert [e for _f, e, _t in sonuc["failed"]] == ["name_conflict"]
    assert _sha1(out / "source_book.epub") == _sha1(eski)
