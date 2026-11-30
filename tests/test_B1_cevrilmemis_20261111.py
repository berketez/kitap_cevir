"""B1 (11 Kasım 2026) kalem 2 — çevrilmemiş parça → 0 (çeviri anında).

Model bir parçayı kaynak dilde bırakırsa boru hattı bunu görür, SINIRLI bir
yeniden deneme sırası işletir (tekrar → sade biçim → kenar soyma → cümle
düzeyi), kurtaramazsa kaynak metni KORUR ve SAYAR (kept_source_list +
UYARI günlüğü). Sessiz kayıp yok; yanlış alarm yok (kısa satır, özel ad,
formül ağırlıklı satır, kaynakla aynı yazılan sözcük).

Bütün cümleler SENTETİKTİR (ORTAK_KURALLAR 9). Model yok: sahte model
(tests/fakes/b1_sahte_model.py).
"""
from __future__ import annotations

import re

import pytest

from latex_pipeline import yerel_kurtarma as yk
from latex_pipeline.retranslator import is_untranslated_line
from tests.fakes.b1_sahte_model import (
    Bozulma, SahteModel, ic_yut, kenar_yut, sahte_cevirmenli, sahte_turkce,
    yanki,
)

B1_CUMLE = {
    "en": "The pump moves the water from the deep well to the small tank.",
    "de": "Die Pumpe fördert das Wasser aus dem tiefen Brunnen in den "
          "kleinen Tank.",
    "fr": "La pompe transporte l'eau du puits profond vers le petit "
          "réservoir.",
    "es": "La bomba lleva el agua del pozo profundo hasta el pequeño "
          "depósito.",
    "it": "La pompa porta l'acqua dal pozzo profondo fino al piccolo "
          "serbatoio.",
    "ru": "Насос подаёт воду из глубокого колодца в маленький бак.",
}
# Her dilde cümlenin ayırt edici sözcüğü (sahte modelin "yankı" koşulu).
B1_IZ = {"en": "pump", "de": "Pumpe", "fr": "pompe", "es": "bomba",
      "it": "pompa", "ru": "Насос"}
ON_CUMLE = "The valve stays closed during the night and the system rests."
ART_CUMLE = "The level of the lake rises slowly after every rainy week."


def _dedektor(dil):
    return lambda s: is_untranslated_line(s, dil, min_words=4, min_length=15)


def _govde(*paragraflar):
    return "\n\n".join(paragraflar) + "\n"


# ---------------------------------------------------------------------------
# Tespit (birim)
# ---------------------------------------------------------------------------
class TestTespit:
    @pytest.mark.parametrize("dil", sorted(B1_CUMLE))
    def test_yanki_alti_dilde_gorulur(self, dil):
        assert yk.kaynak_dilde_kalan(B1_CUMLE[dil], B1_CUMLE[dil], dil,
                                     cumle_dedektoru=_dedektor(dil))

    @pytest.mark.parametrize("dil", sorted(B1_CUMLE))
    def test_ceviri_temiz(self, dil):
        tr = "Pompa suyu derin kuyudan küçük depoya taşır."
        assert yk.kaynak_dilde_kalan(tr, B1_CUMLE[dil], dil,
                                     cumle_dedektoru=_dedektor(dil)) is None

    def test_yari_cevrilmis_paragraf(self):
        kaynak = ON_CUMLE + " " + B1_CUMLE["en"]
        sonuc = "Vana gece boyunca kapalı kalır ve sistem dinlenir. " + B1_CUMLE["en"]
        neden = yk.kaynak_dilde_kalan(sonuc, kaynak, "en",
                                      cumle_dedektoru=_dedektor("en"))
        assert neden and "çevrilmemiş cümle" in neden

    def test_kisa_cevrilmemis_cumle_dedektorsuz_de_gorulur(self):
        # 3 sözcük: satır dedektörünün 4 sözcük kapısının altında; kaynakta
        # aynen geçtiği ve işlev sözcüğü taşıdığı için yine yakalanır.
        kaynak = "The valve closes. " + ON_CUMLE
        sonuc = "The valve closes. Vana gece boyunca kapalı kalır ve sistem dinlenir."
        assert yk.kaynak_dilde_kalan(sonuc, kaynak, "en",
                                     cumle_dedektoru=_dedektor("en"))

    @pytest.mark.parametrize("satir", [
        "Kepler 1609",                         # özel ad + sayı
        "Tycho Brahe Institute",               # özel ad dizisi
        "Newton",                              # tek sözcük
        "NASA",                                # kısaltma
        "x = 3 y + 2 z",                       # formül ağırlıklı
        "a = 12.5, b = 7.25, c = 0.5 for n",   # sayı ağırlıklı
        "<<LATEX_3>> = <<LATEX_4>>",           # yalnız yer tutucu
        "Python 3.12 NumPy SciPy",             # ürün adları
        "radar",                               # iki dilde aynı yazılan sözcük
        "pH 7.4",
    ])
    def test_yanlis_alarm_yok_mesru_yanki(self, satir):
        for dil in B1_CUMLE:
            assert yk.kaynak_dilde_kalan(satir, satir, dil,
                                         cumle_dedektoru=_dedektor(dil)) is None

    def test_yanlis_alarm_orani_sentetik(self):
        """Sentetik ölçüm: 60 Türkçe "çeviri" + 60 meşru yankı satırı.
        Yanlış alarm 0 olmalı (oran rapora yazılır)."""
        turkce = [sahte_turkce(B1_CUMLE["en"].replace("pump", w))
                  for w in ("valve", "tank", "lake", "river", "motor", "gate",
                            "tower", "pipe", "wheel", "dam")]
        mesru = ["Kepler 1609", "Tycho Brahe", "Model T-34", "ISO 9001",
                 "x = y + z", "3.14 2.71 1.41", "Newton Leibniz Euler",
                 "A-320 B-737", "CO2 H2O", "kg m s"]
        yanlis = 0
        for dil in B1_CUMLE:
            for t in turkce:
                if yk.kaynak_dilde_kalan(t, B1_CUMLE[dil], dil,
                                         cumle_dedektoru=_dedektor(dil)):
                    yanlis += 1
            for s in mesru:
                if yk.kaynak_dilde_kalan(s, s, dil,
                                         cumle_dedektoru=_dedektor(dil)):
                    yanlis += 1
        assert yanlis == 0


# ---------------------------------------------------------------------------
# Kurtarma sırası ayarı
# ---------------------------------------------------------------------------
class TestAyar:
    def test_varsayilan(self):
        assert yk.kurtarma_sirasi("") == ("tekrar", "sade", "kenar", "acik", "cumle")  # C1 (dalga C): "acik" eklendi
        assert yk.kurtarma_butcesi("") == yk.KURTARMA_DENEME_BUTCESI

    def test_ortam_degiskeni(self, monkeypatch):
        monkeypatch.setenv(yk.KURTARMA_ORTAM_DEGISKENI, "kenar, yok ,tekrar,kenar")
        assert yk.kurtarma_sirasi() == ("kenar", "tekrar")
        monkeypatch.setenv(yk.KURTARMA_BUTCE_ORTAM_DEGISKENI, "2")
        assert yk.kurtarma_butcesi() == 2
        monkeypatch.setenv(yk.KURTARMA_BUTCE_ORTAM_DEGISKENI, "9999")
        assert yk.kurtarma_butcesi() == yk.KURTARMA_BUTCE_UST_SINIRI
        monkeypatch.setenv(yk.KURTARMA_BUTCE_ORTAM_DEGISKENI, "bozuk")
        assert yk.kurtarma_butcesi() == yk.KURTARMA_DENEME_BUTCESI


# ---------------------------------------------------------------------------
# Uçtan uca (sahte model, çeviri modeli profili)
# ---------------------------------------------------------------------------
class TestYankiKurtarma:
    @pytest.mark.parametrize("dil", sorted(B1_CUMLE))
    def test_bir_kez_yankilanan_paragraf_kurtarilir(self, dil):
        model = SahteModel(bozulmalar=[yanki(B1_IZ[dil], kac_kez=1)])
        lt = sahte_cevirmenli(model, source_lang=dil)
        out = lt.translate(_govde(B1_CUMLE[dil]))
        assert B1_IZ[dil] not in out, out
        assert lt.stats.kept_source_segments == 0
        assert lt.stats.untranslated_detected == 1
        assert lt.stats.recovered_by_retry == 1

    @pytest.mark.parametrize("dil", sorted(B1_CUMLE))
    def test_hic_cevrilmeyen_paragraf_korunur_ve_sayilir(self, dil):
        model = SahteModel(bozulmalar=[yanki(B1_IZ[dil])])
        lt = sahte_cevirmenli(model, source_lang=dil)
        out = lt.translate(_govde(B1_CUMLE[dil]))
        # Kayıpsız: kaynak cümle BİREBİR duruyor.
        assert B1_CUMLE[dil] in out
        assert lt.stats.kept_source_segments == 1
        kayit = lt.stats.kept_source_list[0]
        assert yk.CEVRILMEMIS_NEDENI in kayit["neden"]
        assert kayit["kaynak"].startswith(B1_CUMLE[dil][:20])
        # Sonlu: deneme bütçesi aşılmaz (deneme başına en çok 3 istek: tekli
        # çeviri + iç cümle denetimi + kalıntı tekrarı).
        assert model.istek_sayisi(B1_IZ[dil]) <= 1 + 3 * yk.KURTARMA_DENEME_BUTCESI

    def test_komsu_paragraflar_etkilenmez(self):
        model = SahteModel(bozulmalar=[yanki("pump")])
        lt = sahte_cevirmenli(model)
        out = lt.translate(_govde(ON_CUMLE, B1_CUMLE["en"], ART_CUMLE))
        paragraflar = [p for p in out.split("\n\n") if p.strip()]
        assert len(paragraflar) == 3
        assert paragraflar[0].strip() == sahte_turkce(ON_CUMLE)
        assert paragraflar[1].strip() == B1_CUMLE["en"]
        assert paragraflar[2].strip() == sahte_turkce(ART_CUMLE)
        assert lt.stats.kept_source_segments == 1

    def test_butce_sifir_kurtarma_yok_ama_sayilir(self, monkeypatch):
        monkeypatch.setenv(yk.KURTARMA_BUTCE_ORTAM_DEGISKENI, "0")
        model = SahteModel(bozulmalar=[yanki("pump")])
        lt = sahte_cevirmenli(model)
        out = lt.translate(_govde(B1_CUMLE["en"]))
        assert B1_CUMLE["en"] in out
        assert model.istek_sayisi("pump") == 1
        assert lt.stats.kept_source_segments == 1

    def test_mesru_yanki_kurtarmaya_girmez(self):
        satirlar = ["Tycho Brahe Institute", "Kepler 1609", "ISO 9001"]
        model = SahteModel(bozulmalar=[yanki("")])       # her şeyi yankıla
        lt = sahte_cevirmenli(model)
        out = lt.translate(_govde(*satirlar))
        for s in satirlar:
            assert s in out
        assert lt.stats.kept_source_segments == 0
        assert lt.stats.untranslated_detected == 0
        # Kurtarma isteği yok: her satır modele en çok bir kez gitti.
        for s in satirlar:
            assert model.istek_sayisi(s) <= 1

    def test_liste_maddesi_ve_dipnot_da_sayilir(self):
        govde = ("\\begin{itemize}\n  \\item " + B1_CUMLE["en"] + "\n"
                 "  \\item " + ON_CUMLE + "\n\\end{itemize}\n")
        model = SahteModel(bozulmalar=[yanki("pump")])
        lt = sahte_cevirmenli(model)
        out = lt.translate(govde)
        assert "\\item " + B1_CUMLE["en"] in out
        assert "\\item " + sahte_turkce(ON_CUMLE) in out
        assert lt.stats.kept_source_segments == 1


class TestKenarSoyma:
    def test_birim(self):
        assert yk.kenar_soy("<<LATEX_5>>: The gate opens.") == (
            "<<LATEX_5>>: ", "The gate opens.", "")
        on, cek, art = yk.kenar_soy("The gate opens (<<LATEX_2>>).")
        assert (on, cek, art) == ("", "The gate opens", " (<<LATEX_2>>).")
        assert yk.kenar_soy("The gate <<LATEX_1>> opens.") is None
        assert yk.kenar_soy("<<LATEX_1>> <<LATEX_2>>") is None
        t = "(<<LATEX_1>>) The gate <<LATEX_3>> opens <<LATEX_2>>."
        on, cek, art = yk.kenar_soy(t)
        assert on + cek + art == t and "<<LATEX_3>>" in cek

    def test_altyazi_etiketi_yutulunca_cekirdek_cevrilir(self):
        govde = ("\\begin{figure}[H]\n  \\centering\n"
                 "  \\includegraphics[width=2in]{sekil.png}\n"
                 "  \\caption*{Figure 2.1: The pump station near the lake.}\n"
                 "\\end{figure}\n")
        model = SahteModel(bozulmalar=[kenar_yut()])      # hep yutar
        lt = sahte_cevirmenli(model)
        out = lt.translate(govde)
        # Etiket deterministik çevrilir (bölünemez boşlukla): "Şekil 2.1: ".
        assert re.search(r"\\caption\*\{Şekil\s2\.1: ", out), out
        assert "pump station" not in out
        assert sahte_turkce("The pump station near the lake.") in out
        assert lt.stats.kept_source_segments == 0
        assert lt.stats.recovered_by_peel == 1

    def test_satir_basindaki_formul_yutulunca(self):
        kaynak = "$x_1$: the level of the water in the small tank."
        model = SahteModel(bozulmalar=[kenar_yut()])
        lt = sahte_cevirmenli(model)
        out = lt.translate(_govde(kaynak))
        assert out.strip().startswith("$x_1$: ")
        assert "water" not in out
        assert lt.stats.kept_source_segments == 0


class TestCumleDuzeyi:
    def test_tek_cumlesi_tutmayan_paragraf_kismi_kalir(self, monkeypatch):
        # C1 (dalga C, B-2): "açık içerik" stratejisi bu parçayı kurtarır
        # (ayrı sınanır: test_C1_yer_tutucu_kaybi_20261111). Burada eski
        # sıranın davranışı sınanıyor; sıra ortam değişkeniyle sabitlenir.
        monkeypatch.setenv(yk.KURTARMA_ORTAM_DEGISKENI, "tekrar,sade,kenar,cumle")
        orta = "The pump lifts $\int_0^1 f(x)\,dx$ metres of water in one hour."
        kaynak = ON_CUMLE + " " + orta + " " + ART_CUMLE
        # Model "pump" geçen cümlede içteki yer tutucuyu HEP yutar.
        model = SahteModel(bozulmalar=[ic_yut()])
        model.bozulmalar[0].kosul = lambda t: "pump" in t and "<<LATEX_" in t
        lt = sahte_cevirmenli(model)
        out = lt.translate(_govde(kaynak)).strip()
        # Kayıpsız: tutmayan cümle kaynak dilde ve formülüyle duruyor.
        assert orta in out, out
        # Öteki iki cümle çevrildi.
        assert sahte_turkce(ON_CUMLE) in out and sahte_turkce(ART_CUMLE) in out
        assert lt.stats.kept_source_segments == 1
        assert lt.stats.kept_source_list[0]["kismi"] is True

    def test_cumle_duzeyinde_hepsi_tutarsa_kurtarildi_sayilir(self, monkeypatch):
        # C1 (dalga C, B-2): "açık içerik" stratejisi bu parçayı kurtarır
        # (ayrı sınanır: test_C1_yer_tutucu_kaybi_20261111). Burada eski
        # sıranın davranışı sınanıyor; sıra ortam değişkeniyle sabitlenir.
        monkeypatch.setenv(yk.KURTARMA_ORTAM_DEGISKENI, "tekrar,sade,kenar,cumle")
        orta = "The pump lifts $\int_0^1 f(x)\,dx$ metres of water in one hour."
        kaynak = ON_CUMLE + " " + orta + " " + ART_CUMLE
        # Model yalnız ÜÇ cümle birlikteyken yer tutucuyu yutar.
        model = SahteModel(bozulmalar=[ic_yut()])
        model.bozulmalar[0].kosul = lambda t: "valve" in t and "pump" in t
        lt = sahte_cevirmenli(model)
        out = lt.translate(_govde(kaynak)).strip()
        assert "pump" not in out and "$\int_0^1 f(x)\,dx$" in out
        assert lt.stats.kept_source_segments == 0
        assert lt.stats.recovered_by_sentences == 1


class TestSessizYolYok:
    """Eskiden sessiz geçen yollar: karışık dil denetimi ve kalıntı tekrarı
    tutmayınca parça işaretsiz kaynak dilde kalıyordu."""

    def test_bir_cumlesi_ingilizce_kalan_paragraf_isaretlenir(self):
        kaynak = ON_CUMLE + " " + B1_CUMLE["en"]
        model = SahteModel(bozulmalar=[
            # Paragraf birlikteyken ikinci cümle çevrilmez; tek başına da.
            yanki("pump"),
        ])
        model.bozulmalar[0].uygula = (
            lambda t, tr: tr if "pump" not in t
            else " ".join(s if "pump" in s else sahte_turkce(s)
                          for s in re.split(r"(?<=\.)\s+", t)))
        lt = sahte_cevirmenli(model)
        out = lt.translate(_govde(kaynak)).strip()
        assert B1_CUMLE["en"] in out
        assert sahte_turkce(ON_CUMLE) in out
        assert lt.stats.kept_source_segments == 1
        assert lt.stats.kept_source_list[0]["kismi"] is True


# ---------------------------------------------------------------------------
# Uzunluk bekçisi: kısalan (kesik / ret) ve şişen (uydurma ek) çeviri
# ---------------------------------------------------------------------------
UZUN = ("The pump moves the water from the deep well to the small tank on the "
        "hill, and the valve keeps the level of the lake steady during the "
        "long and dry weeks of the summer season.")


class TestUzunlukBekcisi:
    def test_birim(self):
        tam = sahte_turkce(UZUN)
        assert yk.uzunluk_sorunu(tam, UZUN) is None
        assert yk.uzunluk_sorunu("Üzgünüm, bu metni çeviremem.", UZUN) == yk.KISALMA_NEDENI
        assert yk.uzunluk_sorunu(" ".join(tam.split()[:4]), UZUN) == yk.KISALMA_NEDENI
        assert yk.uzunluk_sorunu(tam + " " + " ".join([tam] * 3), UZUN) == yk.UZAMA_NEDENI
        # Kısa kaynakta oran güvenilmez: bekçi susar.
        assert yk.uzunluk_sorunu("Su.", "The water flows.") is None
        # Yer tutucu ağırlıklı satırda yalnız düzyazı ölçülür.
        assert yk.uzunluk_sorunu("<<LATEX_1>> ve <<LATEX_2>>",
                                 "<<LATEX_1>> and <<LATEX_2>>") is None

    def test_reddeden_model_kaynagi_silmez(self):
        ret = Bozulma(lambda t: "pump" in t,
                      lambda t, tr: "Üzgünüm, bu metni çeviremem.")
        model = SahteModel(profil="sohbet", bozulmalar=[ret])
        lt = sahte_cevirmenli(model)
        out = lt.translate(_govde(ON_CUMLE, UZUN, ART_CUMLE))
        assert UZUN in out                                  # kayıpsız
        assert "çeviremem" not in out
        assert lt.stats.kept_source_segments == 1
        assert lt.stats.kept_source_list[0]["neden"] == yk.KISALMA_NEDENI
        assert lt.stats.shrunk_detected == 1

    def test_kesik_ceviri_bir_kez_olursa_kurtarilir(self):
        kes = Bozulma(lambda t: "pump" in t,
                      lambda t, tr: " ".join(tr.split()[:5]), kac_kez=1)
        model = SahteModel(bozulmalar=[kes])
        lt = sahte_cevirmenli(model)
        out = lt.translate(_govde(UZUN))
        assert out.strip() == sahte_turkce(UZUN)
        assert lt.stats.kept_source_segments == 0
        assert lt.stats.recovered_by_retry == 1

    def test_sisen_ceviri_kabul_edilmez(self):
        sis = Bozulma(lambda t: "pump" in t,
                      lambda t, tr: tr + " " + " ".join(
                          ["Açıklama olarak şunu da eklemek gerekir."] * 14))
        model = SahteModel(profil="sohbet", bozulmalar=[sis])
        lt = sahte_cevirmenli(model)
        out = lt.translate(_govde(UZUN))
        assert "Açıklama olarak" not in out
        assert UZUN in out
        assert lt.stats.kept_source_list[0]["neden"] == yk.UZAMA_NEDENI


# ---------------------------------------------------------------------------
# Koşu istatistiği: özgün dilde kalan parçaların kaydı
# ---------------------------------------------------------------------------
class TestOzgunKalanRaporu:
    def test_rapor_gercek_sayaclardan(self, tmp_path):
        import json

        model = SahteModel(bozulmalar=[yanki("pump")])
        lt = sahte_cevirmenli(model)
        lt.translate(_govde(ON_CUMLE, B1_CUMLE["en"], ART_CUMLE))
        yol = yk.ozgun_kalan_raporu_yaz(tmp_path, lt.stats)
        assert yol.name == yk.OZGUN_KALAN_RAPORU_ADI
        rapor = json.loads(yol.read_text(encoding="utf-8"))
        assert rapor["toplam"] == 1
        assert rapor["nedenler"] == {yk.CEVRILMEMIS_NEDENI: 1}
        assert rapor["parcalar"][0]["kaynak"].startswith(B1_CUMLE["en"][:20])
        assert rapor["tespit"]["cevrilmemis"] == 1

    def test_kalan_yoksa_bos_rapor(self, tmp_path):
        import json

        lt = sahte_cevirmenli(SahteModel())
        lt.translate(_govde(ON_CUMLE))
        rapor = json.loads(yk.ozgun_kalan_raporu_yaz(tmp_path, lt.stats)
                           .read_text(encoding="utf-8"))
        assert rapor["toplam"] == 0 and rapor["parcalar"] == []
