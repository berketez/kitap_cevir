"""C1 (dalga C, 11 Kasım 2026) kalem 4 — okuma bulgusu B-7: Latince
kısaltmalar (i.e., e.g., cf., etc., et al., viz.).

  * Kaynakta italik kabuk açılır: kısaltma modele düz metin olarak gider
    (yer tutucu olmaz; model onu düşüremez / ad gibi çekimleyemez).
  * Çıktıda duran kısaltma kapalı tablodan Türkçeye çevrilir.
  * Model karşılığını yanına yazdıysa yineleme kalmaz.

Bütün cümleler SENTETİKTİR. Model yok (sahte model, iki profil).
"""
from __future__ import annotations

import re

import pytest

from latex_pipeline import yerel_kisaltma as yk
from tests.fakes.c1_sahte import C1_PROFIL_ADLARI, KuralliModel, cevirmen

C1K_KISALTMA = re.compile(r"(?<![^\W\d_])(?:i\.\s?e\.|e\.\s?g\.|cf\.|etc\.|viz\.|et\s+al\.)",
                          re.I)


@pytest.fixture(params=C1_PROFIL_ADLARI)
def kur(request, fake_llm_server, monkeypatch):
    def _kur(kurallar=(), dil="en"):
        model = KuralliModel(kurallar)
        return model, cevirmen(request.param, model, fake_llm_server,
                               monkeypatch, dil)
    return _kur


# ---------------------------------------------------------------------------
# Birim: kabuk açma
# ---------------------------------------------------------------------------
class TestKabukAcma:
    @pytest.mark.parametrize("kaynak, beklenen", [
        ("the slope (\\textit{i.e.} the rate) grows", "the slope (i.e. the rate) grows"),
        ("the tools (\\textit{e.g.}, a ruler) help", "the tools (e.g., a ruler) help"),
        ("the tools (\\emph{e.g.,} a ruler) help", "the tools (e.g., a ruler) help"),
        ("see {\\it cf.} the note", "see cf. the note"),
        ("rods, wires, \\textit{etc.}", "rods, wires, etc."),
        ("two cases, \\textit{viz.} a and b", "two cases, viz. a and b"),
        ("\\textit{I.e.} the load", "I.e. the load"),
        ("the slope (\\textit{i.e}. the rate)", "the slope (i.e. the rate)"),
        ("the slope (\\textit{i. e.} the rate)", "the slope (i. e. the rate)"),
    ])
    def test_kabuk_acilir(self, kaynak, beklenen):
        assert yk.vurgu_kabugunu_ac(kaynak) == (beklenen, 1)

    @pytest.mark.parametrize("kaynak", [
        "the \\textit{ie} index",                 # kısaltma değil
        "the \\textit{etcetera} word",
        "Brown \\textit{et al.} showed",          # atıf birimi: atıf kuralına kalır
        "the \\textbf{i.e.} mark",                # kalın: vurgu, yabancı sözcük italiği değil
        "plain i.e. text",                        # zaten düz
    ])
    def test_dokunulmayanlar(self, kaynak):
        assert yk.vurgu_kabugunu_ac(kaynak) == (kaynak, 0)


# ---------------------------------------------------------------------------
# Birim: çıktıda tablo ve yineleme
# ---------------------------------------------------------------------------
class TestTablo:
    @pytest.mark.parametrize("anahtar, tr", sorted(yk.LATINCE_KISALTMALAR.items()))
    def test_her_kisaltma(self, anahtar, tr):
        out, sayim = yk.kisaltmalari_cevir("kapı " + anahtar + " duvar", "gate " + anahtar + " wall")
        assert out == "kapı " + tr + " duvar"
        assert sayim["cevrilen"] == 1

    @pytest.mark.parametrize("cikti, beklenen", [
        ("eğim (i.e. hız oranı) artar", "eğim (yani hız oranı) artar"),
        ("eğim (i.e., hız oranı) artar", "eğim (yani hız oranı) artar"),
        ("araçlar (e.g., cetvel) işe yarar", "araçlar (örneğin, cetvel) işe yarar"),
        ("çubuk, tel, etc.", "çubuk, tel, vb."),
        ("I.e. yük sabittir.", "Yani yük sabittir."),
        ("eğim (\\textit{i.e.} hız oranı) artar", "eğim (yani hız oranı) artar"),
        ("araçlar (\\textit{e.g.,} cetvel) işe yarar", "araçlar (örneğin, cetvel) işe yarar"),
    ])
    def test_karsilik_yazilir(self, cikti, beklenen):
        kaynak = "slope (i.e., rate) (e.g., ruler) etc. I.e. load"
        assert yk.kisaltmalari_cevir(cikti, kaynak)[0] == beklenen

    @pytest.mark.parametrize("cikti, beklenen", [
        ("kuvvet yasası (i.e.), yani büyüklüğü bilinir", "kuvvet yasası yani büyüklüğü bilinir"),
        ("çizgi üzerinde, yani i.e. olarak tanımlanır", "çizgi üzerinde, yani olarak tanımlanır"),
        ("eğim yani (i.e.) hız oranı artar", "eğim yani hız oranı artar"),
        ("olan \\textit{i.e.} uzaklığı yani yarıçapı", "olan uzaklığı yani yarıçapı"),
        ("araçlar, örneğin e.g. cetvel", "araçlar, örneğin cetvel"),
        ("araçlar (örn. e.g. cetvel)", "araçlar (örn. cetvel)"),
    ])
    def test_yineleme_kalmaz(self, cikti, beklenen):
        out, sayim = yk.kisaltmalari_cevir(cikti, "x i.e. y e.g. z")
        assert out == beklenen
        assert sayim == {"cevrilen": 0, "yineleme": 1, "birakilan": 0}

    def test_uzak_karsilik_yineleme_sayilmaz(self):
        """Karşılık başka bir yan cümledeyse kısaltma çevrilir."""
        cikti = "eğim i.e. hız oranı artar; yani sonuç değişir"
        assert yk.kisaltmalari_cevir(cikti, "a i.e. b")[0] == (
            "eğim yani hız oranı artar; yani sonuç değişir")

    def test_kaynakta_olmayan_kisaltmaya_dokunulmaz(self):
        cikti = "liste etc. ile biter"
        assert yk.kisaltmalari_cevir(cikti, "the list ends here") == (
            cikti, {"cevrilen": 0, "yineleme": 0, "birakilan": 0})

    def test_ek_bitismis_kisaltma_sayilir_dokunulmaz(self):
        cikti = "bu düzlem <<LATEX_3>> ve i.e.'e diktir"
        out, sayim = yk.kisaltmalari_cevir(cikti, "normal to <<LATEX_3>>, i.e. flat")
        assert out == cikti and sayim["birakilan"] == 1

    def test_yer_tutucu_ve_komut_korunur(self):
        cikti = "değer <<LATEX_4>> (i.e. \\textbf{tepe}) olur"
        assert yk.kisaltmalari_cevir(cikti, "x (i.e. y)")[0] == (
            "değer <<LATEX_4>> (yani \\textbf{tepe}) olur")


# ---------------------------------------------------------------------------
# Uçtan uca (iki profil)
# ---------------------------------------------------------------------------
class TestUctanUca:
    C1K_P1 = ("The gate carries the load $q_0$ and the wall $w_1$ (\\textit{i.e.} "
              "the two parts of the frame near the river) stays at rest.")
    C1K_P2 = ("Simple tools (\\textit{e.g.}, a ruler and a level) are enough for "
              "this kind of work on the site.")

    def test_kisaltma_modele_duz_metin_gider(self, kur):
        model, lt = kur()
        lt.translate(self.C1K_P1 + "\n")
        istek = [t for t in model.gelen if "two parts of the frame" in t]
        assert istek and all("(i.e. the two parts" in t for t in istek), model.gelen
        # Kısaltma yer tutucu DEĞİL: yalnız iki matematik yer tutucusu.
        assert all(len(re.findall(r"<<LATEX_\d+>>", t)) == 2 for t in istek)
        assert lt.stats.latin_abbrev_unwrapped == 1

    def test_modelin_biraktigi_kisaltma_tablodan_cevrilir(self, kur):
        # Sentetik model tek harfli sözcükleri çevirmez: "i.e." aynen döner.
        model, lt = kur()
        out = lt.translate(self.C1K_P1 + "\n\n" + self.C1K_P2 + "\n")
        assert not C1K_KISALTMA.search(out), out
        assert "(yani " in out and "(örneğin, " in out, out
        assert "\\textit{" not in out
        assert "$q_0$" in out and "$w_1$" in out
        assert lt.stats.latin_abbrev_translated == 2
        assert lt.stats.kept_source_segments == 0

    def test_model_karsiligi_yazdiysa_yineleme_kalmaz(self, kur):
        model, lt = kur([(r"\(i\.e\. ", lambda t, tr: tr.replace("(i.e. ", "(i.e.), yani "))])
        out = lt.translate(self.C1K_P1 + "\n")
        assert "i.e." not in out and out.count("yani") == 1, out
        assert lt.stats.latin_abbrev_deduped == 1

    def test_dipnot_altyazi_ve_tablo_hucresi(self, kur):
        govde = (
            "The frame stays at rest during the whole test of the gate."
            "\\footnote{Small parts (\\textit{e.g.} bolts and nuts of the frame) are ignored here.}\n\n"
            "\\begin{table}[H]\n\\centering\n\\begin{tabular}{l l}\n\\toprule\n"
            "Part of the frame & Load on the part \\\\\n\\midrule\n"
            "Gate of the yard (\\textit{i.e.} main door) & 12 \\\\\n"
            "\\bottomrule\n\\end{tabular}\n\\end{table}\n")
        model, lt = kur()
        out = lt.translate(govde)
        assert not C1K_KISALTMA.search(out), out
        assert "\\textit{" not in out, out

    def test_atif_birimi_degismez(self, kur):
        """"Soyad et al." atıf birimi eskisi gibi korunur (atıf kuralı)."""
        model, lt = kur()
        out = lt.translate("The frame model of Brownley \\textit{et al.} (2019) "
                           "is used for the gate in this chapter of the book.\n")
        assert "Brownley \\textit{et al.} (2019)" in out, out


# ---------------------------------------------------------------------------
# Özgün dilde kalan parçada kabuk geri yazılır (kaynak birebir)
# ---------------------------------------------------------------------------
class TestOzgunKalandaKabuk:
    C1K_KAYNAK = ("The gate carries the load and the wall (\\textit{i.e.} the "
                  "two parts of the frame near the river) stays at rest.\n\n"
                  "Simple tools (\\textit{e.g.}, a ruler and a level) are "
                  "enough for this kind of work.\n")

    def test_birim_ozgun_kalan_cumlede_kabuk_geri_gelir(self):
        # Birinci paragraf özgün dilde kaldı (kabuğu açık), ikincisi çevrildi.
        cikti = ("The gate carries the load and the wall (i.e. the two parts "
                 "of the frame near the river) stays at rest.\n\n"
                 "Basit araçlar (örneğin, cetvel ve terazi) yeterlidir.\n")
        out, n = yk.ozgun_kalanda_kabugu_geri_yaz(cikti, self.C1K_KAYNAK)
        assert n == 1
        assert out.split("\n\n")[0] == self.C1K_KAYNAK.split("\n\n")[0]
        assert "örneğin, cetvel" in out

    def test_birim_cevrilen_metne_dokunulmaz(self):
        cikti = "Kapı yükü taşır ve duvar (i.e. iki parça) durur.\n"
        assert yk.ozgun_kalanda_kabugu_geri_yaz(cikti, self.C1K_KAYNAK) == (cikti, 0)

    def test_uctan_uca_ozgun_kalan_paragraf_kaynakla_birebir(self, kur):
        ilk = self.C1K_KAYNAK.split("\n\n")[0]
        # Model ilk paragrafı hep kaynak dilde döndürür (yankı).
        model, lt = kur([(r"The gate carries", lambda t, tr: t)])
        out = lt.translate(self.C1K_KAYNAK)
        assert ilk in out, out                       # \textit{i.e.} dahil birebir
        assert lt.stats.kept_source_segments == 1
        assert "(örneğin, " in out                   # ikinci paragraf çevrildi
