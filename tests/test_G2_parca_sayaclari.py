"""Çeviri zincirinin parça sayaçları: her parça bir kez sayılır.

Anlam: toplam = gerçek parça sayısı; çevrilen = çevirisi kabul edilen
(sonucu kaynaktan farklı); başarısız = kaynak dilde bırakılan düzyazı;
atlanan = çevrilecek sözü olmayan (sayı, simge, kısa ad) ya da kaynak dil
dışı parça. Eskiden kurtarma denemeleri toplama ve "çevrilen"e ayrıca
ekleniyor, yeniden kurma geçişi aynı parçayı bir de "atlanan" sayıyordu:
10 paragrafın 10'u başarısızken "20 toplam, 10 çevrilen, 10 atlanan, 10
başarısız". Model yok: sahte model. Girdiler sentetiktir.
"""

from __future__ import annotations

from tests.fakes.b1_sahte_model import (
    Bozulma, SahteModel, sahte_cevirmenli, yanki,
)

P1 = "The valve stays closed during the night and the system rests."
P2 = "The level of the lake rises slowly after every rainy week."
P3 = "The pump moves the water from the deep well to the small tank."


def _govde(*paragraflar):
    return "\n\n".join(paragraflar) + "\n"


def _sayac(lt):
    s = lt.stats
    return (s.segments_total, s.segments_translated, s.segments_failed,
            s.segments_skipped)


def test_hicbiri_cevrilmeyen_parcalar_bir_kez_sayilir():
    model = SahteModel(bozulmalar=[yanki("")])        # her şeyi yankıla
    lt = sahte_cevirmenli(model)
    lt.translate(_govde(P1, P2, P3))
    assert _sayac(lt) == (3, 0, 3, 0)


def test_bos_yanit_veren_model_bir_kez_sayilir():
    model = SahteModel(bozulmalar=[Bozulma(lambda t: True, lambda t, tr: "")])
    lt = sahte_cevirmenli(model)
    lt.translate(_govde(P1, P2, P3))
    assert _sayac(lt) == (3, 0, 3, 0)


def test_karisik_koşu():
    model = SahteModel(bozulmalar=[yanki("pump")])
    lt = sahte_cevirmenli(model)
    lt.translate(_govde(P1, P2, P3))
    assert _sayac(lt) == (3, 2, 1, 0)


def test_kurtarilan_parca_cevrilen_sayilir():
    model = SahteModel(bozulmalar=[yanki("pump", kac_kez=1)])
    lt = sahte_cevirmenli(model)
    lt.translate(_govde(P3))
    assert _sayac(lt) == (1, 1, 0, 0)


def test_uzun_paragraf_tek_parca_sayilir():
    uzun = " ".join([P1, P2, P3] * 12)
    assert len(uzun) > 1500
    model = SahteModel()
    lt = sahte_cevirmenli(model)
    lt.translate(_govde(uzun))
    assert _sayac(lt) == (1, 1, 0, 0)


def test_rusca_yanki_basarisiz_sayilir():
    ru = "Насос подаёт воду из глубокого колодца в маленький бак."
    model = SahteModel(bozulmalar=[yanki("Насос")])
    lt = sahte_cevirmenli(model, source_lang="ru")
    lt.translate(_govde(ru))
    assert _sayac(lt) == (1, 0, 1, 0)


def test_display_ile_bolunmus_grup_tutarli_sayilir():
    govde = ("The ratio of the two flows is found directly from the data,\n\n"
             "\\[\nR = \\frac{p}{q}\n\\]\n\n"
             "provided that both gauges were read at the same time.\n")
    model = SahteModel()
    lt = sahte_cevirmenli(model)
    lt.translate(govde)
    toplam, cevrilen, basarisiz, atlanan = _sayac(lt)
    assert basarisiz == 0
    assert toplam == cevrilen + atlanan and cevrilen >= 1


def test_kisa_madde_modele_gitmez_ve_cevrildi_sayilmaz():
    govde = ("\\begin{itemize}\n\\item No\n\\item or\n\\end{itemize}\n\n"
             + P1 + "\n")
    model = SahteModel()
    lt = sahte_cevirmenli(model)
    out = lt.translate(govde)
    assert "\\item No" in out and "\\item or" in out
    assert model.istek_sayisi("No") == 0
    assert _sayac(lt) == (1, 1, 0, 0)
