"""B3 (11 Kasım 2026, K8 e): kesinti anında yarım yazılmış dosya sonraki
koşuyu bozmaz.

Kırmızı kanıt (düzeltmeden önce): ``full_book.md``, ``body.tex`` ve
``translated_body.tex`` ``Path.write_text`` ile yazılıyordu. Yazım ortasında
kesilen koşu yarım dosya bırakır; ``body.tex`` 100 baytı geçtiği için
``--resume`` onu "kullanılabilir" sayıp kitabın yalnız bir kısmını çevirirdi
(kayıp), yarım ``full_book.md`` aynı kaynak kimliğiyle yeniden kullanılırdı.
Metinler sentetiktir.
"""

from __future__ import annotations

import os

import pytest

import translate_book as tb
from latex_pipeline import kitap_sozlugu as ks


class TestAtomikYaz:
    def test_yer_degistirme_basarisizsa_eski_icerik_kalir(self, tmp_path, monkeypatch):
        hedef = tmp_path / "body.tex"
        hedef.write_text("eski tam gövde\n", encoding="utf-8")

        def kesinti(src, dst):
            raise OSError("koşu kesildi")

        monkeypatch.setattr(tb.os, "replace", kesinti)
        with pytest.raises(OSError):
            tb._atomik_yaz(hedef, "yeni gövde " * 1000)
        assert hedef.read_text(encoding="utf-8") == "eski tam gövde\n"
        assert not (tmp_path / ("body.tex" + tb.ATOMIK_GECICI_EKI)).exists()

    def test_yazim_ortasinda_hata_hedefe_dokunmaz(self, tmp_path, monkeypatch):
        hedef = tmp_path / "translated_body.tex"
        hedef.write_text("önceki çeviri\n", encoding="utf-8")
        gercek_open = open

        class YarimDosya:
            def __init__(self, f):
                self.f = f

            def __enter__(self):
                return self

            def __exit__(self, *a):
                self.f.close()

            def write(self, metin):
                self.f.write(metin[: len(metin) // 2])
                raise OSError("disk doldu")

        def sahte_open(yol, kip="r", **kw):
            f = gercek_open(yol, kip, **kw)
            return YarimDosya(f) if "w" in kip else f

        monkeypatch.setattr("builtins.open", sahte_open)
        with pytest.raises(OSError):
            tb._atomik_yaz(hedef, "yeni çeviri " * 500)
        monkeypatch.undo()
        assert hedef.read_text(encoding="utf-8") == "önceki çeviri\n"
        assert [p.name for p in tmp_path.iterdir()] == ["translated_body.tex"]

    def test_eski_kalinti_gecici_dosya_sorun_olmaz(self, tmp_path):
        hedef = tmp_path / "full_book.md"
        (tmp_path / ("full_book.md" + tb.ATOMIK_GECICI_EKI)).write_text(
            "kill -9 ile kalmış yarım", encoding="utf-8")
        tb._atomik_yaz(hedef, "tam çıkarım")
        assert hedef.read_text(encoding="utf-8") == "tam çıkarım"
        assert sorted(p.name for p in tmp_path.iterdir()) == ["full_book.md"]

    def test_kopya_atomik(self, tmp_path, monkeypatch):
        kaynak = tmp_path / "kitap.epub"
        kaynak.write_bytes(b"PK" + b"x" * 5000)
        hedef = tmp_path / "source_book.epub"
        monkeypatch.setattr(tb.os, "replace", lambda s, d: (_ for _ in ()).throw(OSError("kesildi")))
        with pytest.raises(OSError):
            tb._atomik_kopyala(kaynak, hedef)
        assert not hedef.exists()          # yarım kopya "var" sayılıp hiç tazelenmezdi
        monkeypatch.undo()
        tb._atomik_kopyala(kaynak, hedef)
        assert hedef.read_bytes() == kaynak.read_bytes()


class TestYazimNoktalari:
    """Yarım dosyası sonraki koşuyu bozan yazım noktaları atomik yardımcıyı
    kullanır (kaynak düzeyinde kilit: yeni bir düz write_text bu listeye
    girerse test kırılır)."""

    KRITIK = ("md_path", "body_path", "tr_body_path")

    def test_kritik_dosyalar_duz_yazilmaz(self):
        kaynak = (tb.Path(tb.__file__)).read_text(encoding="utf-8")
        for ad in self.KRITIK:
            assert f"{ad}.write_text(" not in kaynak, ad
        assert "shutil.copy2(input_path, dest_" not in kaynak

    def test_sozluk_ve_ara_kayit_atomik(self, tmp_path, monkeypatch):
        yol = tmp_path / ks.SOZLUK_DOSYA_ADI
        yol.write_text("orbit\työrünge\n", encoding="utf-8")
        monkeypatch.setattr(ks.Path, "replace",
                            lambda self, d: (_ for _ in ()).throw(OSError("kesildi")))
        with pytest.raises(OSError):
            ks.tsv_yaz(yol, [ks.SozlukGirdisi("orbit", "yörünge yolu")])
        assert yol.read_text(encoding="utf-8") == "orbit\työrünge\n"
        with pytest.raises(OSError):
            ks.ara_kayit_yaz(ks.ara_kayit_yolu(tmp_path), "en:x", {"a": "b"})
        assert not ks.ara_kayit_yolu(tmp_path).exists()


class TestKosuDurumu:
    def test_durum_kaydi_atomik_ve_birlesir(self, tmp_path):
        (tmp_path / "checkpoints").mkdir()
        tb._kosu_durumu_yaz(tmp_path, engine="ollama:a", phase=tb.KOSU_FAZ_CEVIRI)
        tb._kosu_durumu_yaz(tmp_path, phase=tb.KOSU_FAZ_KALITE)
        durum = tb.kosu_durumu_oku(tmp_path)
        assert durum["engine"] == "ollama:a" and durum["phase"] == tb.KOSU_FAZ_KALITE
        assert durum["updated"]

    def test_bozuk_durum_kaydi_yok_sayilir(self, tmp_path):
        (tmp_path / "checkpoints").mkdir()
        (tmp_path / "checkpoints" / tb.KOSU_DURUMU_NAME).write_text("{yarım", encoding="utf-8")
        assert tb.kosu_durumu_oku(tmp_path) is None
        assert tb.devam_motor_uyusmazligi(tmp_path, "ollama:a") is None

    def test_motor_uyusmazligi_bitmis_ceviride_kunyeden(self, tmp_path):
        (tmp_path / "source").mkdir()
        (tmp_path / "source" / "translated_body.tex").write_text("ç" * 200, encoding="utf-8")
        tb._atomik_yaz(tmp_path / "source" / tb.MT_NOTICE_INFO_NAME,
                       '{"engine": "ollama:a", "date": "2026-11-11"}')
        assert tb.devam_motor_uyusmazligi(tmp_path, "ollama:b") == "ollama:a"
        assert tb.devam_motor_uyusmazligi(tmp_path, "ollama:a") is None

    def test_sarmalayici_bitince_kapsami_temizler(self, tmp_path):
        from core import memory

        def govde(output_dir, sozluk_hazirla=False):
            memory.devam_kapsami_ata("x", okuma=False)
            raise RuntimeError("çöktü")

        with pytest.raises(RuntimeError):
            tb._devam_kapsami_ile(govde)(str(tmp_path))
        assert memory.etkin_devam_kapsami() is None and memory.bellek_okuma_acik()

    def test_sarmalayici_bitince_durum_bitti(self, tmp_path):
        (tmp_path / "checkpoints").mkdir()
        tb._kosu_durumu_yaz(tmp_path, engine="ollama:a", phase=tb.KOSU_FAZ_KALITE)
        assert tb._devam_kapsami_ile(lambda output_dir, sozluk_hazirla=False: 3)(
            str(tmp_path)) == 3
        assert tb.kosu_durumu_oku(tmp_path)["phase"] == tb.KOSU_FAZ_BITTI
        tb._kosu_durumu_yaz(tmp_path, phase=tb.KOSU_FAZ_CEVIRI)
        tb._devam_kapsami_ile(lambda output_dir, sozluk_hazirla=False: 1)(str(tmp_path))
        assert tb.kosu_durumu_oku(tmp_path)["phase"] == tb.KOSU_FAZ_CEVIRI

    def test_kaynak_incelemesi_govdeyi_gorur(self):
        import inspect
        assert "_run_pipeline_govde" not in inspect.getsource(tb.run_pipeline)
        assert "Phase 5: MT Translation" in inspect.getsource(tb.run_pipeline)
