"""B1 (11 Kasım 2026) kalem 4–7 — display sonrası parça, vurgu, matematik
içi düzyazı, noktasız büyük I.

  4  Askıda bağlaç / devam parçası: zincir uzatma, giriş devri, çok
     display'li grubun alt gruplara bölünmesi, tek başına bağlaç tablosu;
     satır içi matematiğe gelen ek.
  5  Vurgu: tutarlı taşıma, kapanıştan sonra boşluk.
  6  Matematik içindeki düzyazı (\\text{…}): kapalı tablo, kayıpsız.
  7  "Ikinci" → "İkinci".

Bütün cümleler SENTETİKTİR. Model yok (sahte model).
"""
from __future__ import annotations

import re

import pytest

from latex_pipeline import yerel_dizgi as yd
from latex_pipeline.translator import glued_turkish_suffix
from tests.fakes.b1_sahte_model import (
    Bozulma, SahteModel, sahte_cevirmenli, sahte_turkce,
)

D1 = "\\[\nr = a - b\n\\]"
D2 = "\\[\nv = c - d\n\\]"
DISP = re.compile(r"<<LATEX_\d+>>")


def _govde(*paragraflar):
    return "\n\n".join(paragraflar) + "\n"


def _paragraflar(metin):
    return [p.strip("\n") for p in re.split(r"\n\s*\n", metin) if p.strip()]


def _display_sayisi(model, metin_parcasi):
    """*metin_parcasi* geçen isteklerdeki en çok yer tutucu sayısı."""
    return max((len(DISP.findall(t)) for t in model.gelen if metin_parcasi in t),
               default=0)


# ---------------------------------------------------------------------------
# Kalem 4a — zincir uzatma ve giriş devri
# ---------------------------------------------------------------------------
class TestBaglamZinciri:
    GIRIS = "The position of the gate relative to the wall is"
    ARA = ("so that the distance between them stays fixed and the next "
           "relation holds,")
    DEVAM = "where all the terms are measured in the same frame."

    def test_tek_cumleli_ara_paragraf_zinciri_uzatir(self):
        model = SahteModel()
        lt = sahte_cevirmenli(model)
        out = lt.translate(_govde(self.GIRIS, D1, self.ARA, D2, self.DEVAM))
        # Devam parçası modele TEK BAŞINA gitmedi: iki display'le aynı istekte.
        assert _display_sayisi(model, "where all the terms") == 2
        assert not any(t.strip() == self.DEVAM for t in model.gelen)
        # Kayıpsız ve yerinde: beş paragraf, display'ler birebir.
        ps = _paragraflar(out)
        assert ps[1] == D1 and ps[3] == D2 and len(ps) == 5
        assert ps[0] == sahte_turkce(self.GIRIS)
        assert ps[2] == sahte_turkce(self.ARA)
        assert ps[4] == sahte_turkce(self.DEVAM)
        assert lt.stats.context_groups == 1

    def test_cok_cumleli_ara_paragrafin_son_cumlesi_sonraki_grubun_girisi(self):
        giris = "The second rule can be written as"
        ara = ("where the symbol stands for the total load on the beam. "
               "For a fixed weight it becomes")
        devam = "where the last factor is the rate of change of the speed."
        model = SahteModel()
        lt = sahte_cevirmenli(model)
        out = lt.translate(_govde(giris, D1, ara, D2, devam))
        # İkinci giriş cümlesi kendi display'i ve devamıyla aynı istekte.
        istek = [t for t in model.gelen if "For a fixed weight" in t]
        assert len(istek) == 1 and len(DISP.findall(istek[0])) == 1
        assert "where the last factor" in istek[0]
        assert "total load" not in istek[0]
        # Birinci grup: giriş + display + ara paragrafın İLK cümlesi.
        ilk = [t for t in model.gelen if "total load" in t]
        assert len(ilk) == 1 and "second rule" in ilk[0]
        # Kayıpsız: paragraf yapısı kaynakla aynı, ara paragraf TEK paragraf.
        ps = _paragraflar(out)
        assert len(ps) == 5 and ps[1] == D1 and ps[3] == D2
        assert ps[2] == sahte_turkce(ara)
        assert ps[4] == sahte_turkce(devam)
        assert lt.stats.context_groups == 2

    def test_buyuk_harfli_devam_zincire_girmez(self):
        ara = "The distance between them stays fixed during the motion."
        model = SahteModel()
        lt = sahte_cevirmenli(model)
        lt.translate(_govde(self.GIRIS, D1, ara, D2, self.DEVAM))
        assert _display_sayisi(model, "where all the terms") <= 1


# ---------------------------------------------------------------------------
# Kalem 4b — çok display'li grup tutmayınca alt gruplar; bağlaç tablosu
# ---------------------------------------------------------------------------
def _iki_display_yutan():
    """İstekte İKİ display yer tutucusu varsa ikincisini yutan model."""
    def uygula(t, tr):
        son = DISP.findall(tr)[-1]
        return tr.replace(son, "", 1)
    return Bozulma(lambda t: len(DISP.findall(t)) >= 2, uygula)


def _display_yutan():
    """İstekte yer tutucu varsa ilkini yutan model (grup hiç tutmaz)."""
    return Bozulma(lambda t: DISP.search(t) is not None,
                   lambda t, tr: DISP.sub("", tr, count=1))


class TestAltGrupVeBaglac:
    GIRIS = "The problem can be written in the form"
    DEVAM = "is the sum of the loads on the first beam of the frame."

    def test_iki_displayli_grup_alt_gruplara_bolunur(self):
        model = SahteModel(bozulmalar=[_iki_display_yutan()])
        lt = sahte_cevirmenli(model)
        out = lt.translate(_govde(self.GIRIS, D1, "where", D2, self.DEVAM))
        ps = _paragraflar(out)
        assert D1 in ps and D2 in ps                      # display kaybı yok
        assert lt.stats.context_groups_split == 1
        # "where" modele tek başına gitmedi; ikinci alt grupta bağlamıyla.
        assert not any(t.strip() == "where" for t in model.gelen)
        assert any(t.startswith("where <<LATEX_") and "sum of the loads" in t
                   for t in model.gelen)
        assert "where" not in out and "sum of the loads" not in out
        assert lt.stats.kept_source_segments == 0

    @pytest.mark.parametrize("dil,baglac", [
        ("en", "where"), ("de", "wobei"), ("fr", "où"), ("es", "donde"),
        ("it", "dove"), ("ru", "где"),
    ])
    def test_tek_basina_baglac_tablodan_cevrilir(self, dil, baglac):
        model = SahteModel(bozulmalar=[_display_yutan()])
        lt = sahte_cevirmenli(model, source_lang=dil)
        out = lt.translate(_govde(D1, baglac, D2))
        ps = _paragraflar(out)
        assert ps == [D1, "burada", D2]
        assert not any(t.strip() == baglac for t in model.gelen)
        assert lt.stats.connective_table_used == 1

    def test_tabloda_olmayan_parca_modele_gider(self):
        assert yd.baglac_karsiligi("where the sum", "en") is None
        assert yd.baglac_karsiligi("which gives", "en") is None
        assert yd.baglac_karsiligi("  Where,", "en") == "  Burada,"
        assert yd.baglac_karsiligi("where", "xx") is None


# ---------------------------------------------------------------------------
# Kalem 4c — satır içi matematiğe gelen ek
# ---------------------------------------------------------------------------
class TestMatematikEki:
    KAYNAK = "The motor only rotates $\\vec{a}$ and keeps the size fixed."

    @pytest.mark.parametrize("ek", ["ü", " ü", "nin", " nin", "yi"])
    def test_ek_kesme_isaretiyle_bitisir(self, ek):
        model = SahteModel(bozulmalar=[Bozulma(
            lambda t: True,
            lambda t, tr: DISP.sub(lambda m: m.group(0) + ek, tr, count=1))])
        lt = sahte_cevirmenli(model)
        out = lt.translate(self.KAYNAK + "\n")
        assert "$\\vec{a}$'" + ek.strip() + " " in out, out
        assert lt.stats.math_suffix_attached == 1

    def test_birim(self):
        im = lambda n: n in (1, 2)                                   # noqa: E731
        src = "runs <<LATEX_1>> and i counts <<LATEX_2>>th"
        f = lambda t: yd.matematik_eki_bitistir(                     # noqa: E731
            t, src, im, glued_turkish_suffix)
        assert f("<<LATEX_1>>’in değeri") == ("<<LATEX_1>>’in değeri", 0)
        assert f("<<LATEX_1>> i için") == ("<<LATEX_1>> i için", 0)   # değişken
        assert f("<<LATEX_2>>th") == ("<<LATEX_2>>th", 0)            # kaynakta bitişik
        assert f("<<LATEX_1>> de artar") == ("<<LATEX_1>> de artar", 0)
        assert f("<<LATEX_1>>ve b") == ("<<LATEX_1>>ve b", 0)        # ek değil
        assert f("<<LATEX_3>>ü") == ("<<LATEX_3>>ü", 0)              # matematik değil
        assert f("<<LATEX_1>>ün ve ’x’") == ("<<LATEX_1>>’ün ve ’x’", 1)


# ---------------------------------------------------------------------------
# Kalem 7 — noktasız büyük I
# ---------------------------------------------------------------------------
class TestBuyukI:
    def test_birim(self):
        f = yd.noktasiz_buyuk_i_onar
        assert f("Ikinci kural geçerlidir.", "The second rule holds.") == (
            "İkinci kural geçerlidir.", 1)
        assert f("Ikincil cismi ve Ilişki", "x")[0] == "İkincil cismi ve İlişki"
        # Kalın ünlüyle süren "ı" sözcükleri ve kısaltmalar değişmez.
        for s in ("Isı artar.", "Irak", "Ilık su", "Işık hızı", "Izgara",
                  "II. Bölüm", "IBM", "In", "I"):
            assert f(s, "x") == (s, 0), s
        # Kaynakta geçen yabancı ad değişmez.
        assert f("Illinois eyaleti", "the state of Illinois") == (
            "Illinois eyaleti", 0)
        # Kaynakta küçük harfle geçen yabancı sözcük de değişmez.
        assert f("Index değeri artar.", "the index grows") == (
            "Index değeri artar.", 0)

    def test_uctan_uca(self):
        kaynak = "The second rule holds for every closed path in the field."
        model = SahteModel(bozulmalar=[Bozulma(
            lambda t: True, lambda t, tr: "Ikinci kural " + tr[0].lower() + tr[1:])])
        lt = sahte_cevirmenli(model)
        out = lt.translate(kaynak + "\n")
        assert out.startswith("İkinci kural ")
        assert lt.stats.capital_i_fixed == 1


# ---------------------------------------------------------------------------
# Kalem 5 — vurgu
# ---------------------------------------------------------------------------
class TestVurgu:
    def test_vurgu_kaynaktaki_gibi_tasinir(self):
        a = "\\textbf{First Rule:} Every body keeps its state of rest in the frame."
        b = "\\textbf{Second Rule:} The rate of change follows the applied load."
        c = "Third Rule: Every action meets an equal reaction in the frame."
        lt = sahte_cevirmenli(SahteModel())
        ps = _paragraflar(lt.translate(_govde(a, b, c)))
        # Kaynakta kalın olan kalın, düz olan düz (zincir vurgu eklemez / silmez).
        assert ps[0].startswith("\\textbf{") and ps[1].startswith("\\textbf{")
        assert "\\textbf" not in ps[2]
        assert ps[0].count("\\textbf{") == 1 and ps[1].count("\\textbf{") == 1

    def test_vurgu_kabugunu_dusuren_model_kurtarilir(self):
        a = "\\textbf{First Rule:} Every body keeps its state of rest in the frame."
        # Model komut kabuğunu ham görürse düşürür (yalnız içeriği bırakır).
        model = SahteModel(bozulmalar=[Bozulma(
            lambda t: "\\textbf{" in t,
            lambda t, tr: re.sub(r"\\textbf\{([^{}]*)\}", r"\1", tr))])
        lt = sahte_cevirmenli(model)
        out = lt.translate(a + "\n").strip()
        assert out.startswith("\\textbf{") and "First Rule" not in out
        assert lt.stats.kept_source_segments == 0

    def test_vurgudan_sonra_bosluk_korunur(self):
        kaynak = "The planet moves away from each of the \\textit{foci} every year."
        # Model kapanan kabuğun ardındaki sözcüğü yapıştırır.
        model = SahteModel(bozulmalar=[Bozulma(
            lambda t: True,
            lambda t, tr: re.sub(r"(<<LATEX_\d+>>) (?=[^\W\d_])", r"\1", tr))])
        lt = sahte_cevirmenli(model)
        out = lt.translate(kaynak + "\n")
        assert not re.search(r"\\textit\{[^{}]*\}[^\W\d_]", out), out


# ---------------------------------------------------------------------------
# Kalem 6 — matematik içindeki düzyazı
# ---------------------------------------------------------------------------
class TestMatematikMetni:
    def test_tablo(self):
        f = lambda m, dil="en": yd.matematik_metnini_cevir(m, dil)   # noqa: E731
        assert f("\\[ p = \\text{const.} \\]") == ("\\[ p = \\text{sabit} \\]", 1, 0)
        assert f("$p = \\mathrm{const}$") == ("$p = \\mathrm{sabit}$", 1, 0)
        out, n, k = f("\\[ f = \\begin{cases} 1 & \\text{if } x>0 \\\\ "
                      "0 & \\text{otherwise} \\end{cases} \\]")
        assert "\\text{eğer }" in out and "\\text{aksi hâlde}" in out and n == 2
        assert f("\\[ a = b \\quad \\text{and} \\quad c = d \\]")[0] == (
            "\\[ a = b \\quad \\text{ve} \\quad c = d \\]")
        assert f("\\[ p = \\text{konst.} \\]", "de")[1] == 1
        assert f("\\[ x \\in A,\\ \\text{где } x > 0 \\]", "ru")[0] == (
            "\\[ x \\in A,\\ \\text{burada } x > 0 \\]")

    @pytest.mark.parametrize("oge", [
        "$v_{\\text{max}} = 3$",                 # alt simge
        "$T^{\\text{in}}$",                      # üst simge
        "$d = 3~\\text{km}$",                    # birim
        "$\\text{Re} = 2300$",                   # boyutsuz sayı adı
        "\\[ E = m c^2 \\]",                     # metin yok
        "$\\mathrm{d}x$",                        # diferansiyel
        "$k_\\mathrm{eff}$",
    ])
    def test_dokunulmayanlar(self, oge):
        assert yd.matematik_metnini_cevir(oge, "en") == (oge, 0, 0)

    def test_tabloda_olmayan_duzyazi_korunur_ve_sayilir(self):
        oge = "\\[ x > 0 \\text{ for all } t \\]"
        assert yd.matematik_metnini_cevir(oge, "en") == (oge, 0, 1)
        # Ardından ifade gelen edat yerinde çevrilmez (söz dizimi): korunur.
        oge = "\\[ x > 0 \\text{ for } t > 0 \\]"
        assert yd.matematik_metnini_cevir(oge, "en") == (oge, 0, 1)

    def test_turkce_harf_matematik_fontuna_yazilmaz(self):
        oge = "\\[ y = 1 \\quad \\mathrm{if} \\quad x > 0 \\]"
        assert yd.matematik_metnini_cevir(oge, "en")[0] == oge

    def test_kip_koru(self, monkeypatch):
        monkeypatch.setenv(yd.MATEMATIK_METNI_ORTAM_DEGISKENI, "koru")
        oge = "\\[ p = \\text{const.} \\]"
        assert yd.matematik_metnini_cevir(oge, "en") == (oge, 0, 0)

    def test_uctan_uca_kayipsiz(self):
        govde = _govde(
            "The pressure along the line obeys the rule below.",
            "\\[\np + \\rho g h = \\text{const.}\n\\]",
            "The speed is $v = \\text{const}$ and "
            "$x > 0 \\text{ for all } t$ in the tube.")
        lt = sahte_cevirmenli(SahteModel())
        out = lt.translate(govde)
        assert "\\[\np + \\rho g h = \\text{sabit}\n\\]" in out
        assert "$v = \\text{sabit}$" in out
        assert "$x > 0 \\text{ for all } t$" in out          # korundu
        assert lt.stats.math_text_translated == 2
        assert lt.stats.math_text_kept == 1
        # Formüllerin geri kalanı birebir; ayraç dengesi bozulmadı.
        assert out.count("{") == out.count("}")

    def test_uctan_uca_kip_koru(self, monkeypatch):
        monkeypatch.setenv(yd.MATEMATIK_METNI_ORTAM_DEGISKENI, "koru")
        govde = _govde("The rule is given below for the line.",
                       "\\[\np = \\text{const.}\n\\]")
        lt = sahte_cevirmenli(SahteModel())
        out = lt.translate(govde)
        assert "\\text{const.}" in out and lt.stats.math_text_translated == 0
