"""C1 (dalga C, 11 Kasım 2026) kalem 2 — okuma bulgusu B-2: yer tutucu
kaybıyla çevrilmeden kalan formül yoğun paragraf.

Olgunun biçimi: tek cümlelik, beş yer tutuculu paragrafta model HER
denemede aynı yer tutucuyu düşürüyor (parantezin başındaki). Eski sıra
(tekrar, sade biçim, kenar soyma, cümle düzeyi) tutmuyor: sade biçim yalnız
kısa değişkeni açar, kenarda yer tutucu yok, paragraf tek cümle.

Yeni strateji "açık içerik": modelin düşürdüğü yer tutucunun içeriği modele
AÇIK gösterilir (ham satır içi matematik / düz metin); çıktıda aynen duran
içerik yer tutucuya geri çevrilir. Tutmazsa kaynak korunur (kayıpsız).

Bütün cümleler SENTETİKTİR. Model yok (sahte model, iki profil).
"""
from __future__ import annotations

import re

import pytest

from latex_pipeline import yerel_kurtarma as yk
from tests.fakes.c1_sahte import C1_PROFIL_ADLARI, KuralliModel, cevirmen

C1Y_PARAGRAF = (
    "If the track of the cart is a closed loop, the near point  $r_N$  and "
    "the far point  $r_F$  ($\\dot{s} = k/(1+e)$ along the inner lane of the "
    "yard) are given by  $r_N = p/(1+e)$  and  $r_F = p/(1-e)$ , so that the "
    "mean size of the loop is")
C1Y_FORMULLER = ("$r_N$", "$r_F$", "$\\dot{s} = k/(1+e)$", "$r_N = p/(1+e)$",
                 "$r_F = p/(1-e)$")
# Model parantezin başındaki YER TUTUCUYU her istekte düşürür.
C1Y_DUSUR = (r"\(<<LATEX_\d+>>",
             lambda t, tr: re.sub(r"\(<<LATEX_\d+>>\s*", "(", tr))


def _bosluksuz(metin):
    """Boşluk dizileri tekleştirilmiş metin (geri yazım çift boşluğu teke indirir)."""
    return " ".join(metin.split())


@pytest.fixture(params=C1_PROFIL_ADLARI)
def kur(request, fake_llm_server, monkeypatch):
    def _kur(kurallar=(), dil="en"):
        model = KuralliModel(kurallar)
        return model, cevirmen(request.param, model, fake_llm_server,
                               monkeypatch, dil)
    return _kur


# ---------------------------------------------------------------------------
# Birim: açık biçim, plan, geri kapama
# ---------------------------------------------------------------------------
class TestAcikIcerikBirim:
    @pytest.mark.parametrize("oge", [
        "$r_N = p/(1+e)$", "\\(a + b\\)", "Şek.\u00a02.3", "Denk. (1.6)",
        "\\textit{yan kol}", "\\textbf{Not}",
    ])
    def test_acik_gosterilebilen(self, oge):
        assert yk.acik_bicim(oge) == oge.strip()

    @pytest.mark.parametrize("oge", [
        "\\[\nx = y\n\\]", "$$x$$", "\\footnote{uzun bir not}",
        "\\includegraphics{a.png}", "$a$ ve <<LATEX_3>>", "\\textit{",
        "$" + "x + " * 40 + "y$", "",
    ])
    def test_acik_gosterilemeyen(self, oge):
        assert yk.acik_bicim(oge) is None

    def test_plan_yalniz_dusen_yer_tutucuyu_acar(self):
        stash = ["$a$", "$b = c/(1+e)$", "$d$"]
        metin = "the bar <<LATEX_0>> (<<LATEX_1>> on the lane) and <<LATEX_2>>"
        gonderilen, acilan = yk.acik_icerik_plani(metin, ["<<LATEX_1>>"], stash)
        assert gonderilen == "the bar <<LATEX_0>> ($b = c/(1+e)$ on the lane) and <<LATEX_2>>"
        assert acilan == [("<<LATEX_1>>", "$b = c/(1+e)$")]

    def test_plan_tek_anlamli_degilse_yok(self):
        # Açılan içerik metinde zaten geçiyor: geri eşleme belirsiz.
        stash = ["Şek. 2", "$d$"]
        assert yk.acik_icerik_plani("see Şek. 2 and (<<LATEX_0>>)",
                                    ["<<LATEX_0>>"], stash) is None
        # Gösterilemeyen öğe.
        assert yk.acik_icerik_plani("x <<LATEX_0>> y", ["<<LATEX_0>>"],
                                    ["\\[\nx\n\\]"]) is None

    def test_kapama_icerik_aynen_duruyorsa(self):
        acilan = [("<<LATEX_1>>", "$b = c/(1+e)$"), ("<<LATEX_4>>", "Şek.\u00a02.3")]
        cikti = "çubuk ($b = c/(1+e)$ şeridinde) Şek. 2.3'te görülür"
        assert yk.acik_icerigi_kapat(cikti, acilan) == (
            "çubuk (<<LATEX_1>> şeridinde) <<LATEX_4>>'te görülür")

    @pytest.mark.parametrize("cikti", [
        "çubuk şeridinde görülür",                              # içerik düşmüş
        "çubuk ($b = c/(1+e)$) ve yine $b = c/(1+e)$",          # çoğalmış
        "çubuk ($b = c/(1 + e)$ şeridinde)",                    # değişmiş
    ])
    def test_kapama_tutmazsa_none(self, cikti):
        assert yk.acik_icerigi_kapat(cikti, [("<<LATEX_1>>", "$b = c/(1+e)$")]) is None

    def test_varsayilan_sira_ve_butce(self):
        assert yk.kurtarma_sirasi("") == ("tekrar", "sade", "kenar", "acik", "cumle")
        assert "acik" in yk.KURTARMA_STRATEJILERI
        assert yk.kurtarma_sirasi("tekrar,acik") == ("tekrar", "acik")


# ---------------------------------------------------------------------------
# Uçtan uca (iki profil)
# ---------------------------------------------------------------------------
class TestUctanUca:
    def test_dusen_yer_tutucu_acik_icerikle_kurtarilir(self, kur):
        model, lt = kur([C1Y_DUSUR])
        out = lt.translate(C1Y_PARAGRAF + "\n")
        for f in C1Y_FORMULLER:
            assert out.count(f) == 1, (f, out)
        # Paragraf özgün dilde KALMADI.
        assert "closed loop" not in out and "inner lane" not in out, out
        assert lt.stats.kept_source_segments == 0
        assert lt.stats.recovered_by_open == 1
        # Sınırlı istek: ilk deneme + kurtarma bütçesi.
        assert model.istek_sayisi("closed loop") <= 1 + yk.KURTARMA_DENEME_BUTCESI

    def test_acik_icerik_modele_ham_gider(self, kur):
        model, lt = kur([C1Y_DUSUR])
        lt.translate(C1Y_PARAGRAF + "\n")
        acik = [t for t in model.gelen if "inner lane" in t and "<<LATEX_2>>" not in t
                and "<<LATEX_0>>" in t]
        assert acik, model.gelen
        # Düşen yer tutucunun yerinde yer tutucu YOK; öteki dördü yerinde.
        assert all(len(re.findall(r"<<LATEX_\d+>>", t)) == 4 for t in acik), acik

    def test_acik_icerigi_de_bozan_modelde_kaynak_korunur(self, kur):
        # Model açık gösterilen formülü de düşürüyor: strateji tutmaz.
        bozan = (r"inner lane", lambda t, tr: re.sub(
            r"\((?:<<LATEX_\d+>>|\$[^$]*\$|\[\[FORMULA_\d+\]\])\s*", "(", tr))
        model, lt = kur([bozan])
        out = lt.translate(C1Y_PARAGRAF + "\n")
        assert _bosluksuz(out) == _bosluksuz(C1Y_PARAGRAF), out   # kaynak korundu
        assert lt.stats.kept_source_segments == 1
        assert lt.stats.recovered_by_open == 0
        assert model.istek_sayisi("closed loop") <= 1 + yk.KURTARMA_DENEME_BUTCESI

    def test_siradan_cikarilirsa_kosmaz(self, kur, monkeypatch):
        monkeypatch.setenv(yk.KURTARMA_ORTAM_DEGISKENI, "tekrar,sade")
        model, lt = kur([C1Y_DUSUR])
        out = lt.translate(C1Y_PARAGRAF + "\n")
        assert _bosluksuz(out) == _bosluksuz(C1Y_PARAGRAF)
        assert lt.stats.recovered_by_open == 0

    def test_kayip_yoksa_strateji_istek_harcamaz(self, kur):
        """Yer tutucu kaybı kaydı olmayan parçada (yankı) açık içerik
        stratejisi modele istek göndermez."""
        cumle = ("The pump moves the water from the deep well to the small "
                 "tank $t_0 = 4/(1+e)$ on the hill near the old mill.")
        model, lt = kur([(r"deep well", lambda t, tr: t)])    # hep yankı
        lt.translate(cumle + "\n")
        assert lt.stats.recovered_by_open == 0
        # Formül hiçbir istekte ham gitmedi (hep yer tutucu).
        assert not any("t_0" in t for t in model.gelen), model.gelen
        assert model.istek_sayisi("deep well") <= 1 + yk.KURTARMA_DENEME_BUTCESI
