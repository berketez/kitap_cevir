"""Phase 5 kalite kapısı: model parçaların çoğunda başarısızsa gövde çeviri
sayılmaz.

Kırmızı kanıt (düzeltmeden önce): model her parçada başarısız olduğunda
çevirmenin sayaçları "20 toplam, 10 çevrildi, 10 atlandı, 10 başarısız"
diyordu (toplu geçiş tutmayan parçayı da "çevrildi" sayıyor, kurtarma yolu
toplama bir daha ekliyor). Oran %50'yi geçmediği ve "çevrildi" sıfır olmadığı
için kapı hiç reddedemiyordu: kaynak dildeki gövde translated_body.tex olarak
yazıldı, künye "modelle çevrildi" dedi, koşu "bitti" sayıldı.

Kapı artık çevirmenin gerçek işaret kaydına (``kept_source_list``: özgün
dilde bırakılan parçalar) da bakar. Karar iki sayaç anlamında da doğru olmalı:
- eski sayım (yukarıdaki çift sayım);
- düzeltilmiş sayım (toplam = gerçek parça, çevrildi = gerçekten çevrilen,
  başarısız = özgün dilde kalan).

Metinler sentetiktir.
"""

from __future__ import annotations

from dataclasses import dataclass, field

import pytest

import translate_book as tb
from tests.fakes.b3_sahte_kosu import SahteKosu


@dataclass
class _Stats:
    segments_total: int = 0
    segments_translated: int = 0
    segments_skipped: int = 0
    segments_failed: int = 0
    kept_source_list: list = field(default_factory=list)


def _kalan(adet: int, kismi: bool = False) -> list:
    return [{"neden": "yankı", "kismi": kismi, "kaynak": f"Sentence {i}."}
            for i in range(adet)]


class TestEskiSayim:
    """Toplu geçiş tutmayan parçayı da "çevrildi" sayar, kurtarma toplama ekler."""

    def test_hicbir_parca_cevrilmedi_reddedilir(self):
        ok, neden = tb._translation_body_usable(_Stats(
            segments_total=20, segments_translated=10, segments_skipped=10,
            segments_failed=10, kept_source_list=_kalan(10)))
        assert ok is False and neden

    def test_tek_basarisiz_parca_kabul(self):
        ok, _ = tb._translation_body_usable(_Stats(
            segments_total=13, segments_translated=12, segments_failed=1,
            kept_source_list=_kalan(1)))
        assert ok is True

    def test_azinlik_basarisiz_kabul(self):
        ok, _ = tb._translation_body_usable(_Stats(
            segments_total=13, segments_translated=10, segments_skipped=3,
            segments_failed=3, kept_source_list=_kalan(3)))
        assert ok is True


class TestDuzeltilmisSayim:
    """Toplam = gerçek parça, çevrildi = gerçekten çevrilen, başarısız = kalan."""

    def test_hepsi_basarisiz_reddedilir(self):
        ok, _ = tb._translation_body_usable(_Stats(
            segments_total=10, segments_translated=0, segments_failed=10,
            kept_source_list=_kalan(10)))
        assert ok is False

    def test_cogunluk_basarisiz_reddedilir(self):
        ok, _ = tb._translation_body_usable(_Stats(
            segments_total=10, segments_translated=4, segments_failed=6,
            kept_source_list=_kalan(6)))
        assert ok is False

    def test_azinlik_basarisiz_kabul(self):
        ok, _ = tb._translation_body_usable(_Stats(
            segments_total=10, segments_translated=6, segments_failed=4,
            kept_source_list=_kalan(4)))
        assert ok is True

    def test_kurtarilan_cevrildiye_sayilmasa_da_azinlik_kabul(self):
        # 3 toplu geçişte, 4 kurtarmada çevrildi, 3 kaldı; "çevrildi" yalnız
        # toplu geçişi sayarsa kalan = çevrildi olur ama oran %30.
        ok, _ = tb._translation_body_usable(_Stats(
            segments_total=10, segments_translated=3, segments_failed=3,
            kept_source_list=_kalan(3)))
        assert ok is True


class TestKayitAyrintisi:
    def test_kismi_kayitlar_parca_kaybi_sayilmaz(self):
        # Uzun parçanın yalnız bir cümlesi kaldı: parça çevrilmiş sayılır.
        ok, _ = tb._translation_body_usable(_Stats(
            segments_total=20, segments_translated=10, segments_failed=10,
            kept_source_list=_kalan(10, kismi=True)))
        assert ok is True

    def test_toplamda_olmayan_hucre_kayitlari_cogunluk_degilse_kabul(self):
        ok, _ = tb._translation_body_usable(_Stats(
            segments_total=100, segments_translated=100,
            kept_source_list=_kalan(60)))
        assert ok is True

    def test_kayit_alani_yoksa_eski_karar(self):
        class Eski:
            segments_total = 100
            segments_translated = 98
            segments_failed = 2
        assert tb._translation_body_usable(Eski()) == (True, "")


# ---------------------------------------------------------------------------
# Uçtan uca: model her isteğe boş yanıt verir (gerçek süreç + sahte Ollama)
# ---------------------------------------------------------------------------
KAPI_PARAGRAF = 8


@pytest.mark.sahte_sunucu
def test_model_hep_basarisizsa_govde_ceviri_sayilmaz(tmp_path):
    with SahteKosu(tmp_path, paragraf=KAPI_PARAGRAF, gecikme=0.0) as k:
        k.sunucu.reply = lambda text, body: ""
        rc = k.calistir("--skip-qc")
        assert rc == 1, k.log()[-3000:]
        assert not k.ceviri_yolu.exists()
        assert (k.cikti / "source" / "translated_body.FAILED.tex").exists()
        assert not (k.cikti / "source" / tb.MT_NOTICE_INFO_NAME).exists()
        assert tb.kosu_durumu_oku(k.cikti)["phase"] == tb.KOSU_FAZ_CEVIRI
        assert "KALİTE KAPISI REDDETTİ" in k.pipeline_log()
        # Kaldığı yerden devam da bu gövdeyi çeviri saymaz (çevirmenin
        # kendi bitmiş-çeviri kaydından dönse bile).
        rc2 = k.calistir("--skip-qc", "--resume")
        assert rc2 == 1, k.log()[-3000:]
        assert not k.ceviri_yolu.exists()
