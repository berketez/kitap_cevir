"""Kaldığı yerden devam (--resume): yarım işin yerine bitmiş ESKİ çeviri
kullanılmaz.

Kırmızı kanıt (düzeltmeden önce):
- çeviri fazında kesilen koşudan sonra ``--resume`` klasörde duran önceki
  koşunun ``translated_body.tex``'ini "bitmiş çeviri" sayıp çeviriyi
  tamamen atlıyordu; yeni gövdedeki paragraflar çıktıya hiç girmiyordu;
- gövde değiştikten sonra (yeniden çıkarım) ``--resume`` eski gövdenin
  çevirisini kullanıyordu (künyede gövde kimliği yoktu);
- yarım iş B modeliyle, bitmiş çeviri A modeliyle yapılmışken devam engeli
  A'yı esas alıyordu: B ile devam kapalı, A ile açık.

Elle çeviri (``MANUAL_TRANSLATION.marker``) bu denetimden muaftır:
çevirmenin metni modele gitmez, üzerine yazılmaz. Metinler sentetiktir.
"""

from __future__ import annotations

import json
import logging
import re

import pytest

import translate_book as tb
from tests.fakes.b3_sahte_kosu import SahteKosu

# Bitmiş çeviri dosyası "kullanılabilir" saydırılacak kadar uzun olsun.
_CEVIRI = "Türkçe çeviri gövdesi. " * 20
_GOVDE = "The satellite follows a narrow path. Section 1 records this event.\n" * 3


def _klasor(tmp_path, *, govde=_GOVDE, kunye_govde=None, motor="ollama:a",
            faz=None, kosu_motoru=None):
    out = tmp_path / "kitap"
    (out / "source").mkdir(parents=True)
    (out / "source" / "body.tex").write_text(govde, encoding="utf-8")
    (out / "source" / "translated_body.tex").write_text(_CEVIRI, encoding="utf-8")
    tb._write_mt_notice_info(out / "source", motor, "en", logging.getLogger("test"),
                             govde_sha1=kunye_govde)
    if faz is not None:
        tb._kosu_durumu_yaz(out, engine=kosu_motoru or motor, phase=faz,
                            body_sha1=tb.govde_kimligi(govde))
    return out


class TestBitmisCeviriKarari:
    def test_ceviri_fazinda_kesilen_kosuda_eski_ceviri_atlanir(self, tmp_path):
        out = _klasor(tmp_path, kunye_govde=tb.govde_kimligi(_GOVDE),
                      faz=tb.KOSU_FAZ_CEVIRI)
        assert tb._resume_skips_translation(out, True, False) is False
        kullanilir, neden = tb._devam_bitmis_ceviri(out)
        assert not kullanilir and neden

    def test_govde_degisince_eski_ceviri_atlanir(self, tmp_path):
        out = _klasor(tmp_path, kunye_govde=tb.govde_kimligi("eski gövde"),
                      faz=tb.KOSU_FAZ_BITTI)
        assert tb._resume_skips_translation(out, True, False) is False

    def test_ayni_govdenin_bitmis_cevirisi_kullanilir(self, tmp_path):
        out = _klasor(tmp_path, kunye_govde=tb.govde_kimligi(_GOVDE),
                      faz=tb.KOSU_FAZ_KALITE)
        assert tb._resume_skips_translation(out, True, False) is True
        assert tb._devam_bitmis_ceviri(out) == (True, "")

    def test_eski_klasor_kayitsiz_eski_davranis(self, tmp_path):
        # Koşu kaydı ve künyede gövde kimliği yok (önceki sürümün klasörü):
        # karar verilemez, bitmiş çeviri eskisi gibi kullanılır; çökme yok.
        out = _klasor(tmp_path)
        assert tb._resume_skips_translation(out, True, False) is True

    def test_bozuk_kayitlar_cokertmez(self, tmp_path):
        out = _klasor(tmp_path, kunye_govde=tb.govde_kimligi(_GOVDE))
        (out / "checkpoints").mkdir()
        (out / "checkpoints" / tb.KOSU_DURUMU_NAME).write_text("{yarım", encoding="utf-8")
        (out / "source" / tb.MT_NOTICE_INFO_NAME).write_text("[1, 2", encoding="utf-8")
        assert tb._resume_skips_translation(out, True, False) is True

    def test_ceviri_yoksa_atlanacak_bir_sey_yok(self, tmp_path):
        out = tmp_path / "bos"
        (out / "source").mkdir(parents=True)
        assert tb._devam_bitmis_ceviri(out) == (False, "")

    def test_kunye_govde_kimligini_tasir(self, tmp_path):
        tb._write_mt_notice_info(tmp_path, "ollama:a", "en", logging.getLogger("test"),
                                 govde_sha1="abc123")
        info = json.loads((tmp_path / tb.MT_NOTICE_INFO_NAME).read_text(encoding="utf-8"))
        assert info[tb.MT_NOTICE_GOVDE_KEY] == "abc123"
        assert info["engine"] == "ollama:a"


class TestDevamMotoru:
    def test_yarim_is_baska_modelle_ise_yarim_isin_modeli_esas(self, tmp_path):
        # Kitap A ile bitmiş; B ile başlatılıp iptal edilmiş.
        out = _klasor(tmp_path, kunye_govde=tb.govde_kimligi(_GOVDE),
                      motor="ollama:a", faz=tb.KOSU_FAZ_CEVIRI,
                      kosu_motoru="ollama:b")
        assert tb.devam_motor_uyusmazligi(out, "ollama:b") is None
        assert tb.devam_motor_uyusmazligi(out, "ollama:a") == "ollama:b"

    def test_bitmis_ceviri_kullanilacaksa_kunyedeki_model_esas(self, tmp_path):
        out = _klasor(tmp_path, kunye_govde=tb.govde_kimligi(_GOVDE),
                      motor="ollama:a", faz=tb.KOSU_FAZ_KALITE,
                      kosu_motoru="ollama:b")
        assert tb.devam_motor_uyusmazligi(out, "ollama:b") == "ollama:a"
        assert tb.devam_motor_uyusmazligi(out, "ollama:a") is None


# ---------------------------------------------------------------------------
# Uçtan uca (gerçek süreç + sahte Ollama)
# ---------------------------------------------------------------------------
DEVAM_PARAGRAF = 6
# Yeni gövdeye eklenen sentetik paragrafın izi: sahte çeviri "records" ->
# "kaydeder" yapar, sayı aynen kalır (başlık sözcüğü terim düzeltmesiyle
# değişebilir; ona bakılmaz).
_YENI_PARAGRAF = "The distant asteroid leaves the cold zone. Section 77 records this event."
_YENI_KAYNAK_IZI = "Section 77"
_YENI_CEVIRI_IZI = re.compile(r"77\s+kaydeder")


@pytest.fixture
def kosu(tmp_path):
    with SahteKosu(tmp_path, paragraf=DEVAM_PARAGRAF, gecikme=0.0) as k:
        yield k


def _govdeyi_genislet(k: SahteKosu) -> str:
    """Yeniden çıkarımın bıraktığı durum: body.tex'te yeni bir paragraf."""
    body_path = k.cikti / "source" / "body.tex"
    yeni = body_path.read_text(encoding="utf-8").rstrip("\n") + "\n\n" + _YENI_PARAGRAF + "\n"
    body_path.write_text(yeni, encoding="utf-8")
    return yeni


@pytest.mark.sahte_sunucu
class TestDevamUctanUca:
    def test_ceviri_fazinda_kesilen_kosu_yeni_govdeyi_cevirir(self, kosu):
        assert kosu.calistir("--skip-qc") == 0, kosu.log()[-3000:]
        yeni = _govdeyi_genislet(kosu)
        # Çeviri fazında kesilen koşunun bıraktığı kayıt (Phase 5 başı).
        tb._kosu_durumu_yaz(kosu.cikti, engine=kosu.motor, phase=tb.KOSU_FAZ_CEVIRI,
                            body_sha1=tb.govde_kimligi(yeni))
        kosu.yanit.sifirla()
        assert kosu.calistir("--skip-qc", "--resume") == 0, kosu.log()[-3000:]
        ceviri = kosu.ceviri_yolu.read_text(encoding="utf-8")
        assert _YENI_CEVIRI_IZI.search(ceviri) and _YENI_KAYNAK_IZI not in ceviri
        assert ceviri.count("kaydeder") == DEVAM_PARAGRAF + 1     # kayıpsız
        assert tb.kosu_durumu_oku(kosu.cikti)["phase"] == tb.KOSU_FAZ_BITTI

    def test_govde_degisince_bitmis_eski_ceviri_kullanilmaz(self, kosu):
        assert kosu.calistir("--skip-qc") == 0, kosu.log()[-3000:]
        _govdeyi_genislet(kosu)
        kosu.yanit.sifirla()
        assert kosu.calistir("--skip-qc", "--resume") == 0, kosu.log()[-3000:]
        ceviri = kosu.ceviri_yolu.read_text(encoding="utf-8")
        assert _YENI_CEVIRI_IZI.search(ceviri)
        assert ceviri.count("kaydeder") == DEVAM_PARAGRAF + 1

    def test_ayni_govdede_bitmis_ceviri_yeniden_cevrilmez(self, kosu):
        assert kosu.calistir("--skip-qc") == 0, kosu.log()[-3000:]
        once = kosu.ceviri_yolu.read_text(encoding="utf-8")
        kosu.yanit.sifirla()
        assert kosu.calistir("--skip-qc", "--resume") == 0, kosu.log()[-3000:]
        assert kosu.yanit.sayi("segment") == 0
        assert "RESUME: translated_body.tex found" in kosu.pipeline_log()
        assert kosu.ceviri_yolu.read_text(encoding="utf-8") == once

    def test_elle_ceviri_devam_denetiminden_muaf(self, kosu):
        assert kosu.calistir("--skip-qc") == 0, kosu.log()[-3000:]
        elle = "Çevirmenin elle yazdığı Türkçe metin, modele gitmez. " * 6 + "\n"
        kosu.ceviri_yolu.write_text(elle, encoding="utf-8")
        (kosu.cikti / "source" / tb.MANUAL_MARKER_NAME).write_text("import\n", encoding="utf-8")
        yeni = _govdeyi_genislet(kosu)
        tb._kosu_durumu_yaz(kosu.cikti, engine=kosu.motor, phase=tb.KOSU_FAZ_CEVIRI,
                            body_sha1=tb.govde_kimligi(yeni))
        kosu.yanit.sifirla()
        kosu.calistir("--skip-qc", "--resume")
        assert kosu.yanit.sayi("segment") == 0
        assert "RESUME: translated_body.tex found" in kosu.pipeline_log()
        assert "Çevirmenin elle yazdığı" in kosu.ceviri_yolu.read_text(encoding="utf-8")

    def test_baska_modelin_bitmis_cevirisi_yarim_isin_yerine_gecmez(self, kosu):
        # Kitap A ile bitti (FINAL checkpoint A'nın); B ile başlatılan çeviri
        # kesildi. B ile devam: A'nın çevirisi B'nin çıktısı diye dönmemeli,
        # parçalar B'ye gider.
        assert kosu.calistir("--skip-qc") == 0, kosu.log()[-3000:]
        kosu.sunucu.set_models([kosu.model, "ikinci"])
        motor_b = "ollama:ikinci"
        govde = (kosu.cikti / "source" / "body.tex").read_text(encoding="utf-8")
        tb._kosu_durumu_yaz(kosu.cikti, engine=motor_b, phase=tb.KOSU_FAZ_CEVIRI,
                            body_sha1=tb.govde_kimligi(govde))
        assert tb.devam_motor_uyusmazligi(kosu.cikti, motor_b) is None
        kosu.yanit.sifirla()
        assert kosu.calistir("--skip-qc", "--resume", "--mt-engine", motor_b) == 0, \
            kosu.log()[-3000:]
        assert kosu.yanit.farkli("segment") == DEVAM_PARAGRAF
        kunye = json.loads((kosu.cikti / "source" / tb.MT_NOTICE_INFO_NAME)
                           .read_text(encoding="utf-8"))
        assert kunye["engine"] == motor_b
