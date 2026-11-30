"""C1 (dalga C, 11 Kasım 2026) kalem 3 — okuma bulgusu B-17 (çeviri tarafı):
tablo hücreleri çevrilmeden kalıyor ve kimse görmüyor.

  * Kiril (Latin dışı) hücre "birim" sayılıp modele hiç gitmiyordu.
  * ``\\textbf{…}`` kabuklu başlık hücresi "salt komut" sayılıp atlanıyordu.
  * "ρ in kg/m³" başlığında bağlaç kaynak dilde kalıyordu.
  * Modelin olduğu gibi döndürdüğü hücreyi gören yoktu: hücre düzeyinde
    tespit + sınırlı yeniden deneme; kurtarılamayan hücre kaynak olarak
    korunur ve sayılır.

Bütün hücreler SENTETİKTİR. Model yok (sahte model, iki profil).
"""
from __future__ import annotations

import re

import pytest

from latex_pipeline import yerel_tablo as yt
from tests.fakes.b1_sahte_model import sahte_turkce
from tests.fakes.c1_sahte import C1_PROFIL_ADLARI, KuralliModel, cevirmen

KIRIL = re.compile(r"[\u0400-\u04FF]{3,}")


def _tablo(*satirlar, sutun="l l l"):
    govde = " \\\\\n".join(satirlar[:1]) + " \\\\\n\\midrule\n" + "".join(
        s + " \\\\\n" for s in satirlar[1:])
    return ("Giriş paragrafı burada durur ve tabloyu tanıtır.\n\n"
            "\\begin{table}[H]\n\\centering\n\\begin{tabular}{" + sutun + "}\n"
            "\\toprule\n" + govde + "\\bottomrule\n\\end{tabular}\n\\end{table}\n")


def _hucreler(out):
    govde = out[out.index("\\toprule") + len("\\toprule"):out.index("\\bottomrule")]
    govde = govde.replace("\\midrule", "")
    return [c.strip() for satir in govde.split("\\\\") for c in satir.split("&")
            if c.strip()]


@pytest.fixture(params=C1_PROFIL_ADLARI)
def kur(request, fake_llm_server, monkeypatch):
    def _kur(kurallar=(), dil="en"):
        model = KuralliModel(kurallar)
        return model, cevirmen(request.param, model, fake_llm_server,
                               monkeypatch, dil)
    return _kur


# ---------------------------------------------------------------------------
# Birim
# ---------------------------------------------------------------------------
class TestBirimGorunumlu:
    @pytest.mark.parametrize("hucre", [
        "km3 −2 s", "kg/m³", "км/с", "кг", "ρ", "$I_{\\text{у}}$", "3,3", "N·m",
        "Hz", "W/(m K)", "km\\textsuperscript{3} $s^{-2}$", "<<LATEX_4>>", "αβγ",
    ])
    def test_birim_ya_da_simge(self, hucre):
        assert yt.birim_gorunumlu(hucre)

    @pytest.mark.parametrize("hucre", [
        "Sun", "Moon", "rad", "Вода и песок", "Камень", "Плотность, кг/м³",
        "Gewicht", "Poids", "mineral yünü",
    ])
    def test_sozcuk_tasiyan(self, hucre):
        assert not yt.birim_gorunumlu(hucre)


class TestKabuk:
    def test_vurgu_kabugu_ayrilir(self):
        assert yt.kabuk_ayir(" \\textbf{outline} ") == (" \\textbf{", "outline", "} ")
        assert yt.kabuk_ayir("\\textit{Камень}") == ("\\textit{", "Камень", "}")

    @pytest.mark.parametrize("hucre", [
        "\\textbf{kg}", "\\textbf{3,5}", "\\textbf{a} and \\textbf{b}",
        "\\multicolumn{2}{c}{Load}", "plain text",
    ])
    def test_kabuk_degil(self, hucre):
        assert yt.kabuk_ayir(hucre) is None


class TestBirimBaglaci:
    @pytest.mark.parametrize("hucre, dil, beklenen", [
        ("ρ in kg/$m^{3}$", "de", "ρ (kg/$m^{3}$)"),
        (" λ in W/(m K) ", "de", " λ (W/(m K)) "),
        ("x in mm", "en", "x (mm)"),
        ("$T_0$ in K", "en", "$T_0$ (K)"),
        ("v en m/s", "fr", "v (m/s)"),
        ("T в К", "ru", None),                       # Kiril birim tabloda yok
        ("p in MPa", "it", "p (MPa)"),
        ("<<LATEX_3>> in kJ/kg", "en", "<<LATEX_3>> (kJ/kg)"),
    ])
    def test_kalip(self, hucre, dil, beklenen):
        assert yt.birim_baglacini_cevir(hucre, dil) == beklenen

    @pytest.mark.parametrize("hucre", [
        "3 in 1",            # nicelik simge değil
        "12 in",             # inç
        "Dichte ρ in kg/m³", # sözcük var: modele gider
        "A in B",            # birim değil
        "ρ, kg/m³",
    ])
    def test_kalip_degil(self, hucre):
        assert yt.birim_baglacini_cevir(hucre, "de") is None
        assert yt.birim_baglacini_cevir(hucre, "en") is None


class TestHucreDurumu:
    @pytest.mark.parametrize("kaynak, cikti, dil", [
        ("3,3", "3,3", "ru"), ("км/с", "км/с", "ru"), ("kg/m³", "kg/m³", "de"),
        ("Beton", "Beton", "de"), ("Newton", "Newton", "en"),
        ("Kupfer", "Bakır", "de"), ("Вода и песок", "Su ve kum", "ru"),
        ("Load on the part", "Parça üzerindeki yük", "en"),
        ("Gate Yard Hall", "Gate Yard Hall", "en"),      # işlev sözcüksüz özel ad dizisi
    ])
    def test_tamam(self, kaynak, cikti, dil):
        assert yt.hucre_durumu(kaynak, cikti, dil) == yt.HUCRE_TAMAM

    @pytest.mark.parametrize("kaynak, cikti, dil", [
        ("Вода и песок", "Вода и песок", "ru"),          # yankı (Kiril)
        ("Камень", "Камень", "ru"),                      # tek sözcük de olsa Kiril
        ("Вода и песок", "Su ve песок", "ru"),           # kısmi
        ("Load on the part", "Load on the part", "en"),  # işlev sözcüklü yankı
        ("Last und Kraft", "Last und Kraft", "de"),
    ])
    def test_kaynak_dilde(self, kaynak, cikti, dil):
        assert yt.hucre_durumu(kaynak, cikti, dil) == yt.HUCRE_KAYNAK_DILDE

    def test_supheli_yanki_kucuk_harfli_cins_ad(self):
        assert yt.hucre_durumu("outline", "outline", "en") == yt.HUCRE_SUPHELI_YANKI
        # Almancada cins ad da büyük harfli: ayırt edilemez, zorlanmaz.
        assert yt.hucre_durumu("Werkstoff", "Werkstoff", "de") == yt.HUCRE_TAMAM


# ---------------------------------------------------------------------------
# Uçtan uca (iki profil)
# ---------------------------------------------------------------------------
class TestUctanUca:
    C1T_RU = ("Материал & $I_{\\text{у}}$ в покое, км/с & Доля смеси",
              "Вода и песок & 3,3 & 2,6",
              "Камень + глина & 4,4 & 6,0")

    def test_kiril_hucreler_modele_gider_ve_cevrilir(self, kur):
        model, lt = kur(dil="ru")
        out = lt.translate(_tablo(*self.C1T_RU))
        assert any("Вода и песок" in t for t in model.gelen), model.gelen
        assert not KIRIL.search("".join(_hucreler(out))), out
        # Sayılar ve matematik yerinde.
        assert "3,3" in out and "6,0" in out and "$I_{\\text{у}}$" in out
        assert lt.stats.table_cells_translated >= 5
        assert lt.stats.kept_source_segments == 0

    def test_hep_yankilanan_hucre_korunur_ve_sayilir(self, kur):
        model, lt = kur([(r"Камень", lambda t, tr: t)], dil="ru")
        out = lt.translate(_tablo(*self.C1T_RU))
        hucreler = _hucreler(out)
        assert "Камень + глина" in hucreler                       # kaynak korundu
        assert not any(KIRIL.search(h) for h in hucreler if "Камень" not in h)
        kalan = [k for k in lt.stats.kept_source_list
                 if k["neden"] == yt.TABLO_HUCRESI_NEDENI]
        assert len(kalan) == 1 and "Камень" in kalan[0]["kaynak"]
        assert lt.stats.table_cells_kept_source == 1
        assert model.istek_sayisi("Камень") <= 1 + yt.TABLO_HUCRE_DENEME_BUTCESI

    def test_bir_kez_yankilanan_hucre_yeniden_denemede_cevrilir(self, kur):
        sayac = {"n": 0}

        def bir_kez(t, tr):
            sayac["n"] += 1
            return t if sayac["n"] == 1 else tr

        model, lt = kur([(r"Камень", bir_kez)], dil="ru")
        out = lt.translate(_tablo(*self.C1T_RU))
        assert not KIRIL.search("".join(_hucreler(out))), out
        assert lt.stats.table_cells_recovered == 1
        assert lt.stats.kept_source_segments == 0

    def test_vurgu_kabuklu_baslik_cevrilir(self, kur):
        model, lt = kur()
        out = lt.translate(_tablo(
            "v & $E$ & \\textbf{outline of the path}",
            "< 1 & 0 & closed loop of the track"))
        assert "\\textbf{" + sahte_turkce("outline of the path") + "}" in out, out
        assert "outline" not in out

    def test_birim_baglaci_modelsiz_cevrilir(self, kur):
        model, lt = kur(dil="de")
        out = lt.translate(_tablo(
            "Stoff der Wand & ρ in kg/$m^{3}$ & λ in W/(m K)",
            "Lehm und Sand & 2300 & 1,40"))
        assert "ρ (kg/$m^{3}$)" in out and "λ (W/(m K))" in out, out
        assert not any("ρ" in t or "λ" in t for t in model.gelen), model.gelen
        assert lt.stats.table_unit_connectives == 2

    def test_sayi_simge_birim_ve_ozel_ad_alarm_vermez(self, kur):
        model, lt = kur([(r"^Newton$", lambda t, tr: t)])
        out = lt.translate(_tablo(
            "Name of the unit & kg/m³ & $v_0$",
            "Newton & 12,5 & km s",
            sutun="l l l"))
        assert "Newton" in _hucreler(out)
        assert lt.stats.table_cells_kept_source == 0
        assert lt.stats.kept_source_segments == 0
        # Sayı, birim ve simge hücreleri modele gitmedi.
        assert not any(t.strip() in ("12,5", "km s", "kg/m³", "$v_0$")
                       for t in model.gelen)
        # Özel ad yankısı zorlanmadı: tek istek.
        assert model.istek_sayisi("Newton") == 1

    def test_kucuk_harfli_yanki_bir_kez_yeniden_denenir(self, kur):
        sayac = {"n": 0}

        def bir_kez(t, tr):
            sayac["n"] += 1
            return t if sayac["n"] == 1 else tr

        model, lt = kur([(r"^outline$", bir_kez)])
        out = lt.translate(_tablo("Part of the frame & outline & v",
                                  "Gate of the yard & 2 & 3"))
        assert sahte_turkce("outline") in _hucreler(out), out
        assert sayac["n"] == 2
        assert lt.stats.table_cells_recovered == 1
