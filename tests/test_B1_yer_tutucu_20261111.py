"""B1 (11 Kasım 2026) kalem 3 — yer tutucu dayanıklılığı (6 dil, her model).

Model yer tutucuyu çevirdiğinde / büktüğünde GENEL geri yükleme:
  * LaTeX katmanı: ``<<LATEX_n>>`` / ``<<CMD_n>>`` (yerel_kurtarma.
    yer_tutuculari_onar) — adı çevrilmiş, ayracı değişmiş, araya boşluk / ek
    girmiş, rakamı alt simge olmuş, peş peşe yinelenmiş biçimler.
  * Çekirdek: ``[[FORMULA_n]]`` / ``[[UNIT_n]]`` / ``[[REF_n]]`` /
    ``[[PGREF_n]]`` (core.placeholder.canonicalize_bracket_tokens) — altı
    kaynak dilin ve Türkçenin adları.
Yer tutucu gövdeye sızmaz; geri yüklenemeyen yer tutucunun içeriği kaybolmaz
(parça yeniden denenir ya da kaynak korunur ve sayılır).

Bütün cümleler SENTETİKTİR. Model yok (sahte model).
"""
from __future__ import annotations

import re

import pytest

from core.placeholder import (
    bracket_family, bracket_token_problems, canonicalize_bracket_tokens,
)
from core.translator import BookTranslator
from latex_pipeline import yerel_kurtarma as yk
from tests.fakes.b1_sahte_model import (
    SahteModel, ad_cevir, ic_yut, sahte_cevirmenli, sahte_turkce,
)

KAYNAK = "The value <<LATEX_3>> stays small while <<CMD_1>> holds for <<LATEX_12>>."
TEMIZ = "Değer <<LATEX_3>> küçük kalır, <<CMD_1>> ise <<LATEX_12>> için geçerlidir."


# ---------------------------------------------------------------------------
# LaTeX katmanı: birim
# ---------------------------------------------------------------------------
class TestLatexOnarimBirim:
    @pytest.mark.parametrize("bozuk", [
        "<<LATEKS_3>>",          # Türkçe ad
        "<<LATÉX_3>>",           # aksanlı
        "<<ЛАТЕКС_3>>",          # Kiril yazı çevirisi
        "<<LАТЕХ_3>>",           # Kiril ikiz harfler
        "<<Latex_3>>",           # harf büyüklüğü
        "<< LATEX_3 >>",         # iç boşluk
        "<<LATEX 3>>",           # alt çizgi düşmüş
        "<<LATEX-3>>",
        "<<LATEX₃>>",            # alt simge rakam
        "<<LATEX_３>>",          # tam genişlik rakam
        "«LATEX_3»",             # tırnak ayraç
        "<LATEX_3>",             # tek açılı ayraç
        "[[LATEX_3]]",           # köşeli ayraç
        "{{LATEX_3}}",
        "LATEX_3",               # ayraç düşmüş
        "LATEX\\_3",             # kaçışlı alt çizgi
        "<<XYZ_3>>",             # bilinmeyen ad, ayraçlı, numara tek adaya uyuyor
    ])
    def test_bozuk_bicim_kanonik_yazilir(self, bozuk):
        tr = TEMIZ.replace("<<LATEX_3>>", bozuk)
        out, n = yk.yer_tutuculari_onar(tr, KAYNAK)
        assert out == TEMIZ and n == 1

    def test_ayraca_giren_ek_disari_alinir(self):
        tr = TEMIZ.replace("<<LATEX_12>> için", "<<LATEX_12’nin>> değeri için")
        out, n = yk.yer_tutuculari_onar(tr, KAYNAK)
        assert "<<LATEX_12>>’nin değeri için" in out and n == 1

    def test_komut_ailesi(self):
        for bozuk in ("<<KOMUT_1>>", "<<CMD 1>>", "«CMD_1»", "<<КОМАНДА_1>>"):
            out, n = yk.yer_tutuculari_onar(TEMIZ.replace("<<CMD_1>>", bozuk), KAYNAK)
            assert out == TEMIZ and n == 1, bozuk

    def test_pes_pese_yinelenen_teke_iner(self):
        tr = TEMIZ.replace("<<LATEX_3>>", "<<LATEX_3>> <<LATEX_3>>")
        out, n = yk.yer_tutuculari_onar(tr, KAYNAK)
        assert out == TEMIZ and n == 1

    def test_kaynakta_bitisik_yineleme_korunur(self):
        kaynak = "Both <<LATEX_3>> <<LATEX_3>> appear."
        tr = "İkisi de <<LATEX_3>> <<LATEX_3>> görünür."
        assert yk.yer_tutuculari_onar(tr, kaynak) == (tr, 0)

    @pytest.mark.parametrize("tr", [
        TEMIZ,                                           # zaten sağlam
        TEMIZ.replace("<<LATEX_3>>", "Latex 3"),         # düzyazı ("Latex 3")
        TEMIZ.replace("<<LATEX_3>>", "<<LATEKS_7>>"),    # numara uymuyor
        TEMIZ.replace("<<LATEX_3>>", "[[FÓRMULA_3]]"),   # ÇEKİRDEK ailesi: eşlenmez
        TEMIZ.replace("<<LATEX_3>>", "[[BİRİM_3]]"),
        TEMIZ.replace("<<LATEX_3>>", "Tablo 3"),
    ])
    def test_tahmin_yok(self, tr):
        assert yk.yer_tutuculari_onar(tr, KAYNAK) == (tr, 0)

    def test_belirsiz_aday_eslenmez(self):
        kaynak = "Use <<LATEX_3>> and <<CMD_3>> here."
        tr = "Burada <<XYZ_3>> ve <<QQ_3>> kullanılır."
        assert yk.yer_tutuculari_onar(tr, kaynak) == (tr, 0)


# ---------------------------------------------------------------------------
# LaTeX katmanı: uçtan uca (sahte model, 6 dil biçimi)
# ---------------------------------------------------------------------------
CUMLE = "The angle $\\theta_{\\max}$ grows slowly near the edge of the plate."


class TestLatexOnarimUctanUca:
    @pytest.mark.parametrize("bicim", [
        "<<LATEKS_{n}>>", "<<ЛАТЕКС_{n}>>", "«LATEX_{n}»", "<< LATEX_{n} >>",
        "<<LATEX {n}>>", "<LATEX_{n}>", "LATEX_{n}", "<<LATEX_{n}>> <<LATEX_{n}>>",
    ])
    def test_model_adi_cevirince_formul_yerinde_kalir(self, bicim):
        model = SahteModel(bozulmalar=[ad_cevir(bicim)])   # HER istekte bozar
        lt = sahte_cevirmenli(model)
        out = lt.translate(CUMLE + "\n").strip()
        assert "$\\theta_{\\max}$" in out
        assert "angle" not in out, out              # çevrildi (kaynak kalmadı)
        assert not re.search(r"LATE|ЛАТЕ|<<|«", out), out
        assert lt.stats.placeholders_repaired >= 1
        assert lt.stats.kept_source_segments == 0
        # Onarım yeniden deneme gerektirmedi: tek istek.
        assert len(model.gelen) == 1

    def test_onarilamayan_kalinti_govdeye_sizmaz_kaynak_korunur(self, monkeypatch):
        # C1 (dalga C, B-2): "açık içerik" stratejisi bu parçayı kurtarır
        # (ayrı sınanır: test_C1_yer_tutucu_kaybi_20261111). Burada eski
        # sıranın davranışı sınanıyor; sıra ortam değişkeniyle sabitlenir.
        monkeypatch.setenv(yk.KURTARMA_ORTAM_DEGISKENI, "tekrar,sade,kenar,cumle")
        # Numara uymuyor: onarılamaz. Parça özgün dilde, işaretli; kalıntı yok.
        model = SahteModel(bozulmalar=[ad_cevir("[[FÓRMULA_9]]")])
        lt = sahte_cevirmenli(model)
        out = lt.translate(CUMLE + "\n").strip()
        assert out == CUMLE
        assert "FÓRMULA" not in out
        assert lt.stats.kept_source_segments == 1

    def test_yutulan_yer_tutucu_icerigi_kaybolmaz(self, monkeypatch):
        # C1 (dalga C, B-2): "açık içerik" stratejisi bu parçayı kurtarır
        # (ayrı sınanır: test_C1_yer_tutucu_kaybi_20261111). Burada eski
        # sıranın davranışı sınanıyor; sıra ortam değişkeniyle sabitlenir.
        monkeypatch.setenv(yk.KURTARMA_ORTAM_DEGISKENI, "tekrar,sade,kenar,cumle")
        model = SahteModel(bozulmalar=[ic_yut()])          # hep yutar
        lt = sahte_cevirmenli(model)
        out = lt.translate(CUMLE + "\n").strip()
        assert "$\\theta_{\\max}$" in out                  # formül duruyor
        assert out == CUMLE                                # kaynak korunur
        assert lt.stats.kept_source_segments == 1
        assert lt.stats.placeholders_lost >= 1

    def test_bir_kez_yutulursa_yeniden_denemede_kurtarilir(self):
        model = SahteModel(bozulmalar=[ic_yut(kac_kez=1)])
        lt = sahte_cevirmenli(model)
        out = lt.translate(CUMLE + "\n").strip()
        assert "$\\theta_{\\max}$" in out and "angle" not in out
        assert lt.stats.kept_source_segments == 0
        assert lt.stats.recovered_by_retry == 1


# ---------------------------------------------------------------------------
# Çekirdek: [[FORMULA_n]] ailesi
# ---------------------------------------------------------------------------
def _ciplak_bt() -> BookTranslator:
    bt = BookTranslator.__new__(BookTranslator)
    bt.stats = {}
    return bt


class TestCekirdekAileleri:
    @pytest.mark.parametrize("ad,aile", [
        ("FORMULA", "FORMULA"), ("FÓRMULA", "FORMULA"), ("FORMULE", "FORMULA"),
        ("FORMEL", "FORMULA"), ("ФОРМУЛА", "FORMULA"), ("FORMÜL", "FORMULA"),
        ("Formül", "FORMULA"), ("UNIT", "UNIT"), ("BİRİM", "UNIT"),
        ("birim", "UNIT"), ("EINHEIT", "UNIT"), ("UNITÉ", "UNIT"),
        ("UNIDAD", "UNIT"), ("UNITÀ", "UNIT"), ("ЕДИНИЦА", "UNIT"),
        ("REF", "REF"), ("REFERANS", "REF"), ("PGREF", "PGREF"),
        ("Tablo", None), ("Not", None), ("LATEX", None),
    ])
    def test_aile_tanima(self, ad, aile):
        assert bracket_family(ad) == aile

    @pytest.mark.parametrize("bozuk", [
        "[[FÓRMULA_0]]", "[[FORMULE_0]]", "[[FORMEL_0]]", "[[ФОРМУЛА_0]]",
        "[[FORMÜLA_0]]", "[[Formule 0]]", "[[ FORMEL 0 ]]", "[[FORMULA₀]]",
        "【FORMULA_0】", "[FÓRMULA_0]", "[[formule-0]]",
    ])
    def test_formul_alti_dilde_geri_yuklenir(self, bozuk):
        bt = _ciplak_bt()
        metin = "değer " + bozuk + " olur"
        metin = bt._canonicalize_protected(metin, [], [], ["$a+b$"], [])
        assert bt._restore_formulas(metin, ["$a+b$"]) == "değer $a+b$ olur"
        assert bt.stats["placeholders_repaired"] == 1

    @pytest.mark.parametrize("bozuk", [
        "[[UNIDAD_0]]", "[[UNITÉ_0]]", "[[EINHEIT_0]]", "[[ЕДИНИЦА_0]]",
        "[[UNITÀ_0]]", "[[BİRİM_0]]",
    ])
    def test_birim_alti_dilde_geri_yuklenir(self, bozuk):
        bt = _ciplak_bt()
        metin = bt._canonicalize_protected("uzunluk " + bozuk, [], ["20 km"], [], [])
        assert bt._restore_units(metin, ["20 km"]) == "uzunluk 20 km"

    def test_duzyazidaki_koseli_metin_eslenmez(self):
        counts = {"FORMULA": 2, "UNIT": 0, "REF": 0, "PGREF": 0}
        metin = "bkz. [Tablo 1] ve [[FORMULA_0]]"
        assert canonicalize_bracket_tokens(metin, counts) == (metin, 0)

    def test_kayip_ve_sizan_denetimi(self):
        counts = {"FORMULA": 2, "UNIT": 1}
        kayip, sizan = bracket_token_problems(
            "a [[FORMULA_0]] b [[FORMULA_7]]", counts)
        assert kayip == ["[[FORMULA_1]]", "[[UNIT_0]]"]
        assert sizan == ["[[FORMULA_7]]"]
        assert bracket_token_problems(
            "a [[FORMULA_0]] [[FORMULA_1]] [[UNIT_0]]", counts) == ([], [])


class _SahteMT:
    """``_translate_with_mt`` yerine geçen sahte çeviri (yalnız test)."""

    def __init__(self, fn):
        self.fn = fn
        self.gelen = []

    def __call__(self, text, **kw):
        self.gelen.append(text)
        return self.fn(text)


def _cekirdek(fn):
    bt = BookTranslator.__new__(BookTranslator)
    bt.stats = {"segments_translated": 0, "segments_from_memory": 0,
                "terms_enforced": 0}
    bt.memory = None
    bt.ner_protector = None
    bt.glossary = None
    bt.naturalizer = None
    bt.kitap_sozlugu = None

    class _Cfg:
        glossary_mode = "off"
        memory_threshold = 1.0
    bt.config = _Cfg()
    mt = _SahteMT(fn)
    bt._translate_with_mt = mt
    bt._is_non_translatable = lambda t: False
    bt._foreign_source_segment = lambda t: None
    return bt, mt


class TestCekirdekUctanUca:
    KAYNAK = "The rod is 20 km long and weighs $m_0$ at rest."

    def test_cevrilen_ad_geri_yuklenir(self):
        bt, mt = _cekirdek(lambda t: sahte_turkce(t)
                           .replace("[[UNIT_0]]", "[[UNIDAD_0]]")
                           .replace("[[FORMULA_0]]", "[[ФОРМУЛА_0]]"))
        out = bt.translate_text(self.KAYNAK)
        assert "20 km" in out and "$m_0$" in out
        assert "[[" not in out
        assert "[[UNIT_0]]" in mt.gelen[0] and "[[FORMULA_0]]" in mt.gelen[0]

    def test_yutulan_belirtec_kaynak_korunur_ve_sayilir(self):
        bt, _ = _cekirdek(lambda t: sahte_turkce(t).replace("[[FORMULA_0]]", ""))
        out = bt.translate_text(self.KAYNAK)
        # Formül geri yazılamaz: çeviri atılır, KAYNAK döner (kayıpsız).
        assert out == self.KAYNAK
        assert bt.stats["protected_tokens_lost"] == 1

    def test_uydurma_belirtec_govdeye_sizmaz(self):
        bt, _ = _cekirdek(lambda t: sahte_turkce(t) + " [[FORMULA_5]]")
        out = bt.translate_text(self.KAYNAK)
        assert out == self.KAYNAK
        assert "[[" not in out
        assert bt.stats["protected_tokens_leaked"] == 1
