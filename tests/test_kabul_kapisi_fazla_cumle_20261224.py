# -*- coding: utf-8 -*-
"""Yeniden çeviride fazla cümle: "tam çeviri + uydurma cümle" adayı yazılmaz.
Kaynak cümle cümle yeniden çevrilir; cümle düzeyinde de fazla gelirse özgün
metin kalır.

Model yok; cümleler sentetik."""
from __future__ import annotations

import pytest

from latex_pipeline import retranslator as rt
from latex_pipeline.autofix import AutoFixer

KAYNAK_CUMLELER = [
    "The keeper of the northern lantern climbs the narrow stairs every evening.",
    "He measures the oil in the tank and writes the value into the logbook.",
    "The harbour office collects the logbooks at the end of each winter.",
]
CEVIRI_CUMLELER = [
    "Kuzey fenerinin bekçisi her akşam dar merdivenleri çıkar.",
    "Depodaki yağı ölçer ve değeri seyir defterine yazar.",
    "Liman idaresi defterleri her kışın sonunda toplar.",
]
KAYNAK, TAM = " ".join(KAYNAK_CUMLELER), " ".join(CEVIRI_CUMLELER)
UYDURMA = "Fenerin ışığı çok uzaktan görülür."
SOZLUK = dict(zip(KAYNAK_CUMLELER, CEVIRI_CUMLELER))


class Model:
    """Paragrafa uydurma cümle ekleyen model; *cumlede* True ise tek
    cümleye de ekler."""

    def __init__(self, cumlede=False):
        self.cumlede, self.gelen = cumlede, []

    def __call__(self, metin, *a, **k):
        self.gelen.append(metin)
        ek = " " + UYDURMA
        if metin.strip() in SOZLUK:
            return SOZLUK[metin.strip()] + (ek if self.cumlede else "")
        return TAM + ek


class TestKapi:
    def test_uydurma_cumle_ekli_aday_reddedilir(self):
        assert rt.yeniden_ceviri_guvenlik_sorunu(KAYNAK, TAM) is None
        assert "eklenmiş" in rt.yeniden_ceviri_guvenlik_sorunu(
            KAYNAK, TAM + " " + UYDURMA)
        assert not AutoFixer._accept_retranslation(
            KAYNAK, TAM + " " + UYDURMA, source_lang="en")

    def test_kisaltma_noktasi_cumle_sayilmaz(self):
        aday = TAM.replace("dar merdivenleri", "dar (yakl. 1,5 m) merdivenleri")
        assert rt.yeniden_ceviri_guvenlik_sorunu(KAYNAK, aday) is None


class TestCumleCumle:
    def test_birlestirilir(self):
        model = Model()
        out = rt.fazla_cumleyi_gider(KAYNAK, model(KAYNAK), model)
        assert out == TAM
        assert model.gelen[1:] == KAYNAK_CUMLELER

    def test_cumle_duzeyinde_de_fazlaysa_aday_doner_ve_reddedilir(self):
        model = Model(cumlede=True)
        aday = model(KAYNAK)
        assert rt.fazla_cumleyi_gider(KAYNAK, aday, model) == aday
        assert rt.yeniden_ceviri_guvenlik_sorunu(KAYNAK, aday) is not None

    def test_olagan_aday_icin_model_cagrilmaz(self):
        model = Model()
        assert rt.fazla_cumleyi_gider(KAYNAK, TAM, model) == TAM
        assert model.gelen == []

    def test_satir_duzeni_korunur(self):
        kaynak = "\n".join(KAYNAK_CUMLELER)
        out = rt.fazla_cumleyi_gider(kaynak, TAM + " " + UYDURMA, Model())
        assert out == "\n".join(CEVIRI_CUMLELER)

    @pytest.mark.parametrize("cumlede, beklenen", [(False, TAM), (True, KAYNAK)])
    def test_retranslator_satiri(self, cumlede, beklenen):
        out = rt._retranslate_line("  " + KAYNAK, Model(cumlede), source_lang="en")
        assert out == "  " + beklenen


class TestCumleBolunmesi:
    """Uzun cümlenin ikiye bölünmesi ekleme değildir; aday doğrudan yazılır."""

    def test_noktali_virgulden_bolunen_ceviri_kabul(self):
        kaynak = ("The keeper climbs the narrow stairs every evening; he measures the "
                  "oil in the tank. The harbour office collects the logbooks.")
        aday = ("Bekçi her akşam dar merdivenleri çıkar. Depodaki yağı ölçer. "
                "Liman idaresi seyir defterlerini toplar.")
        assert not rt.cumle_fazlasi_var(kaynak, aday)
        assert rt.yeniden_ceviri_guvenlik_sorunu(kaynak, aday) is None

    def test_bkz_kisaltmasi_cumle_sayilmaz(self):
        kaynak = ("The setup is simple (see Figure 3) and it contains the pump and the "
                  "valve. The operator reads the gauge.")
        aday = ("Düzenek basittir (bkz. Şekil 3) ve pompa ile vanayı içerir. "
                "Operatör göstergeyi okur.")
        assert rt.yeniden_ceviri_guvenlik_sorunu(kaynak, aday) is None

    TEK = ("The keeper of the northern lantern climbs the narrow stairs every "
           "evening and measures the oil that remains in the tank.")

    def test_tek_cumleye_eklenen_cumle_reddedilir(self):
        ceviri = ("Kuzey fenerinin bekçisi her akşam dar merdivenleri çıkar ve "
                  "depoda kalan yağı ölçer.")
        assert rt.yeniden_ceviri_guvenlik_sorunu(self.TEK, ceviri) is None
        assert "eklenmiş" in rt.yeniden_ceviri_guvenlik_sorunu(
            self.TEK, ceviri + " Fenerin ışığı fırtınalı gecelerde bile çok uzaktan "
            "görülür ve gemilere yol gösterir.")

    def test_tek_cumlenin_bolunmesi_kabul(self):
        aday = ("Kuzey fenerinin bekçisi her akşam dar merdivenleri çıkar. "
                "Depoda kalan yağı da ölçer.")
        assert rt.yeniden_ceviri_guvenlik_sorunu(self.TEK, aday) is None

    def test_pay_orani_en_iyi_dagitimi_verir(self):
        assert rt._cumle_payi_orani([100, 50], [55, 45, 50]) == 1.0
        assert rt._cumle_payi_orani([100, 50], [100, 50, 50]) == 1.5


@pytest.mark.parametrize("satir", [
    "This is called the ``critical regime.'' The flow is steady in the long channel "
    "of the northern harbour.",
    "The keeper describes it at length (see the first chapter of the book for this.) "
    "The pressure stays the same.",
])
def test_bolunemeyen_satirda_model_sonsuz_cagrilmaz(satir):
    """Cümle sayacının gördüğü sınırı cümle bölücü göremezse aynı metin yeniden
    aynı yola girmemeli."""
    cagrilar = []

    def model(metin, *a, **k):
        cagrilar.append(metin)
        assert len(cagrilar) < 20, "sonsuz yeniden çeviri"
        return ("Buna kritik rejim denir. Akış uzun kanalda kararlıdır. "
                "Fenerin ışığı çok uzaktan görülür. Bekçi her akşam merdiveni çıkar. "
                "Liman idaresi defterleri toplar.")

    rt._retranslate_line(satir, model)
    assert len(cagrilar) <= 3
