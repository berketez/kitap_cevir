"""B3 (11 Kasım 2026, K8): çeviri belleğinin devam kaydı ve "baştan çevir" kipi.

Kırmızı kanıt (düzeltmeden önce): sahte motorla kesintisiz koşudan sonra
bellekte 0 kayıt vardı; her segment yer tutucu taşıdığı için ``add`` hepsini
reddediyordu ve kesilen koşu yeniden başlayınca bütün segmentler modele
yeniden gidiyordu.

Metinler sentetiktir.
"""

from __future__ import annotations

import pytest

from core import memory as mem
from core.memory import TranslationMemory


@pytest.fixture(autouse=True)
def _kapsam_temiz():
    mem.devam_kapsami_temizle()
    yield
    mem.devam_kapsami_temizle()


@pytest.fixture
def tm(tmp_path):
    t = TranslationMemory(str(tmp_path / "tm.db"), "kitap@ollama:sahte",
                          source_lang="en")
    yield t
    t.close()


YT_KAYNAK = "The probe reaches <<LATEX_3>> after the burn described in <<LATEX_7>>."
YT_HEDEF = "Sonda, <<LATEX_7>> içinde anlatılan yakıştan sonra <<LATEX_3>> noktasına ulaşır."


class TestDevamKaydi:
    def test_kapsamsiz_eski_davranis(self, tm):
        assert tm.add(YT_KAYNAK, YT_HEDEF) is False
        assert tm.get(YT_KAYNAK) is None
        assert tm.get_or_similar(YT_KAYNAK) == (None, "none")

    def test_ayni_kapsamda_yeniden_kullanilir(self, tm):
        mem.devam_kapsami_ata("govde-a")
        assert tm.add(YT_KAYNAK, YT_HEDEF) is True
        assert tm.get_or_similar(YT_KAYNAK) == (YT_HEDEF, "exact")
        assert tm.devam_kayit_sayisi("govde-a") == 1
        # Genel tabloya yazılmadı (başka kitaba/gövdeye sızmaz).
        assert tm.get_stats()["total_entries"] == 0

    def test_baska_kapsamda_okunmaz(self, tm):
        mem.devam_kapsami_ata("govde-a")
        tm.add(YT_KAYNAK, YT_HEDEF)
        mem.devam_kapsami_ata("govde-b")
        assert tm.get(YT_KAYNAK) is None
        mem.devam_kapsami_temizle()
        assert tm.get(YT_KAYNAK) is None

    def test_yeni_kapsam_bayat_kayitlari_budar(self, tm):
        mem.devam_kapsami_ata("govde-a")
        tm.add(YT_KAYNAK, YT_HEDEF)
        mem.devam_kapsami_ata("govde-b")
        tm.add("Second <<LATEX_1>> line.", "İkinci <<LATEX_1>> satır.")
        assert tm.devam_kayit_sayisi("govde-a") == 0
        assert tm.devam_kayit_sayisi("govde-b") == 1

    def test_baska_havuz_okumaz(self, tmp_path, tm):
        mem.devam_kapsami_ata("govde-a")
        tm.add(YT_KAYNAK, YT_HEDEF)
        diger = TranslationMemory(str(tmp_path / "tm.db"), "kitap@ollama:baska",
                                  source_lang="en")
        try:
            assert diger.get(YT_KAYNAK) is None
        finally:
            diger.close()

    @pytest.mark.parametrize("hedef", [
        "Sonda <<LATEX_3>> noktasına ulaşır.",                      # kayıp
        "Sonda <<LATEX_3>> ve <<LATEX_7>> ile <<LATEX_7>> ulaşır.",  # fazla
        "Sonda <<LATEX_4>> ve <<LATEX_7>> noktasına ulaşır.",       # numara değişti
        "Sonda <<LATEX_3>> ve <<LATEX_7>> MİYOR0001@@ ulaşır.",     # bozuk kalıntı
    ])
    def test_yer_tutucusu_bozuk_ceviri_yazilmaz(self, tm, hedef):
        mem.devam_kapsami_ata("govde-a")
        assert tm.add(YT_KAYNAK, hedef) is False
        assert tm.get(YT_KAYNAK) is None

    def test_yanki_ve_cevrilmemis_yazilmaz(self, tm):
        mem.devam_kapsami_ata("govde-a")
        assert tm.add(YT_KAYNAK, YT_KAYNAK) is False
        assert tm.add(YT_KAYNAK, "The probe reaches <<LATEX_3>> after the burn "
                              "described in <<LATEX_7>> today.") is False

    def test_silme_devam_kaydini_da_dusurur(self, tm):
        mem.devam_kapsami_ata("govde-a")
        tm.add(YT_KAYNAK, YT_HEDEF)
        assert tm.delete(YT_KAYNAK) is True
        assert tm.get(YT_KAYNAK) is None

    def test_ornek_kapsami_surec_kapsamindan_once(self, tm):
        tm.devam_kapsami = "govde-x"
        assert tm.add(YT_KAYNAK, YT_HEDEF) is True
        mem.devam_kapsami_ata("govde-y")
        assert tm.get(YT_KAYNAK)["target_text"] == YT_HEDEF


class TestBastanCevir:
    def test_okuma_kapaliyken_hicbir_kayit_donmez(self, tm):
        mem.devam_kapsami_ata("govde-a")
        tm.add(YT_KAYNAK, YT_HEDEF)
        tm.add("Plain sentence about orbits.", "Yörüngeler üzerine düz cümle.")
        mem.devam_kapsami_ata("govde-a", okuma=False)
        assert tm.get(YT_KAYNAK) is None
        assert tm.get_or_similar("Plain sentence about orbits.") == (None, "none")
        assert tm.find_equivalent("plain  sentence about orbits.") is None

    def test_okuma_kapaliyken_yazim_surer(self, tm):
        mem.devam_kapsami_ata("govde-a", okuma=False)
        assert tm.add("Plain sentence about orbits.", "Yeni çeviri.") is True
        assert tm.add(YT_KAYNAK, YT_HEDEF) is True
        mem.devam_kapsami_ata("govde-a")
        assert tm.get_or_similar("Plain sentence about orbits.")[0] == "Yeni çeviri."
        assert tm.get(YT_KAYNAK)["target_text"] == YT_HEDEF
