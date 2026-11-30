"""Korunan birim belirteci düşünce cümle kaynak dilde kalmasın.

Çekirdek "600 km" gibi birimleri modele ``[[UNIT_n]]`` yer tutucusuyla
gönderir. Model belirteci düşürünce kayıpsızlık kapısı çeviriyi atar ve
korumalı kaynağı döndürür (doğru). Ama greedy çözmede aynı girdi aynı
çıktıyı verir: üst katmanın her tekrarı aynı belirteci yine düşürür, cümle
kaynak dilde kalırdı.

Şimdi: kayıp belirteçlerin TAMAMI birim ailesindeyse aynı parça birimler
düz metin olarak bir kez daha çevrilir. Sonuç ancak birim metni (sayı,
ondalık ayırıcı, simge) aynen duruyorsa, öteki korunan öğeler sağlamsa ve
çıktı kaynak dilde kalmamışsa kabul edilir; yoksa eski davranış (kaynak
korunur). Formül / atıf / sayfa ayracı kaybında davranış değişmez. Parça
başına en çok bir ek model isteği.

Cümleler SENTETİKTİR. Model yok (sahte çeviri).
"""
from __future__ import annotations

import re

import pytest

from core.translator import BookTranslator
from tests.fakes.b1_sahte_model import sahte_turkce

_BIRIM_DUZ = re.compile(r"(\d+(?:[.,]\d+)?\s*(?:km|kg|deg|m/s))")
_BIRIM_YT = re.compile(r"\s*\[\[UNIT_\d+\]\]")
_FORMUL_YT = re.compile(r"\s*\[\[FORMULA_\d+\]\]")


def model_birim_yutar(metin: str, *, ondalik=None, birim_adi=None) -> str:
    """Sahte model: [[UNIT_n]] düşer; düz birim aynen kalır (ya da verilen
    bozulmayla); öbür sözcükler sentetik Türkçe sözcüğe çevrilir."""
    metin = _BIRIM_YT.sub("", metin)
    parcalar = _BIRIM_DUZ.split(metin)
    out = []
    for i, p in enumerate(parcalar):
        if i % 2 == 1:
            if ondalik:
                p = p.replace(".", ondalik)
            if birim_adi:
                p = re.sub(r"km$", birim_adi, p)
            out.append(p)
        else:
            out.append(sahte_turkce(p))
    return "".join(out)


class _Kayit:
    """Modele giden her metni kaydeden sahte çeviri (yalnız test)."""

    def __init__(self, fn):
        self.fn = fn
        self.gelen = []

    def __call__(self, text, *a, **kw):
        self.gelen.append(text)
        return self.fn(text)

    def toplu(self, texts, *a, **kw):
        return [self(t) for t in texts]


def _cekirdek(fn, source_lang="en"):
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
        use_memory = False
        target_lang = "tr"
    _Cfg.source_lang = source_lang
    bt.config = _Cfg()
    mt = _Kayit(fn)
    # İlk çeviri ve olası kurtarma isteği aynı sahte modele gider.
    bt._translate_with_mt = mt
    bt._translate_single = mt
    bt._translate_batch_hymt = mt.toplu
    bt._is_non_translatable = lambda t: False
    bt._foreign_source_segment = lambda t: None
    return bt, mt


BIRIMLI_CUMLE = ("The probe reaches a stable orbit after a careful choice of the "
          "launch window, for instance a 450 km circular orbit at the end.")
BIRIMLI_ONDALIK = ("The probe reaches a stable orbit after a careful choice of "
                  "the launch window, for instance a 7.5 km wide corridor "
                  "along the planned path.")
BIRIMLI_FORMUL = ("The probe reaches a stable orbit after a careful choice of "
                 "the launch window, for instance a 450 km circular orbit "
                 "with $e = 0.01$ at the end.")
_INGILIZCE = re.compile(r"\b(?:the|careful|choice|launch|window|probe|orbit)\b",
                        re.I)


class TestKurtarmaTutar:
    def test_birim_duz_metinle_cevrilir(self):
        bt, mt = _cekirdek(model_birim_yutar)
        out = bt.translate_text(BIRIMLI_CUMLE)
        assert "450 km" in out
        assert not _INGILIZCE.search(out), out
        assert "[[" not in out
        # İlk istek belirteçli, kurtarma isteği düz birimli.
        assert len(mt.gelen) == 2
        assert "[[UNIT_0]]" in mt.gelen[0]
        assert "450 km" in mt.gelen[1] and "[[UNIT_" not in mt.gelen[1]
        assert bt.stats["protected_tokens_lost"] == 1
        assert bt.stats["protected_units_retried"] == 1
        assert bt.stats["protected_units_recovered"] == 1

    def test_formul_varken_birim_kurtarilir_formul_yerinde(self):
        bt, mt = _cekirdek(model_birim_yutar)
        out = bt.translate_text(BIRIMLI_FORMUL)
        assert "450 km" in out and "$e = 0.01$" in out
        assert not _INGILIZCE.search(out), out
        # Formül kurtarma isteğinde de yer tutucuyla gider.
        assert "[[FORMULA_0]]" in mt.gelen[1]
        assert len(mt.gelen) == 2

    def test_ondalik_kaynaga_sadik_kalinca_kabul(self):
        bt, _ = _cekirdek(model_birim_yutar)
        out = bt.translate_text(BIRIMLI_ONDALIK)
        assert "7.5 km" in out and not _INGILIZCE.search(out)
        assert bt.stats["protected_units_recovered"] == 1

    def test_toplu_yolda_da_tutar(self):
        bt, mt = _cekirdek(model_birim_yutar)
        out = bt.translate_batch_protected([BIRIMLI_CUMLE])
        assert "450 km" in out[0] and not _INGILIZCE.search(out[0])
        assert len(mt.gelen) == 2
        bt2, mt2 = _cekirdek(model_birim_yutar)
        out2 = bt2._translate_batch_segments([BIRIMLI_CUMLE])
        assert "450 km" in out2[0] and not _INGILIZCE.search(out2[0])
        assert len(mt2.gelen) == 2

    def test_almanca_kaynak(self):
        kaynak = ("Die Sonde erreicht eine stabile Bahn nach einer sorgfältigen "
                  "Wahl des Startfensters, zum Beispiel eine 450 km hohe Bahn.")
        bt, mt = _cekirdek(model_birim_yutar, source_lang="de")
        out = bt.translate_text(kaynak)
        assert "450 km" in out and "Sonde" not in out and "Bahn" not in out
        assert len(mt.gelen) == 2


class TestKurtarmaReddedilir:
    """Koşul tutmazsa eski davranış: kaynak korunur, üst katman işaretler."""

    @pytest.mark.parametrize("bozulma", [
        dict(birim_adi="kilometre"),   # birim simgesi dönüştürüldü
        dict(ondalik=","),             # ondalık ayırıcı dönüştürüldü
    ])
    def test_birim_metni_bozulursa_kaynak_korunur(self, bozulma):
        kaynak = BIRIMLI_ONDALIK if bozulma.get("ondalik") else BIRIMLI_CUMLE
        bt, mt = _cekirdek(lambda t: model_birim_yutar(t, **bozulma))
        out = bt.translate_text(kaynak)
        assert out == kaynak
        assert len(mt.gelen) == 2
        assert bt.stats["protected_units_retried"] == 1
        assert bt.stats.get("protected_units_recovered", 0) == 0

    def test_kurtarma_da_kaynak_dilde_kalirsa_kaynak_korunur(self):
        # Düz birimli istekte model yankı yapar (kaynak dilde kalır).
        def fn(t):
            return t if "[[UNIT_" not in t else model_birim_yutar(t)
        bt, mt = _cekirdek(fn)
        out = bt.translate_text(BIRIMLI_CUMLE)
        assert out == BIRIMLI_CUMLE
        assert len(mt.gelen) == 2
        assert bt.stats.get("protected_units_recovered", 0) == 0

    def test_kurtarmada_formul_dusurse_kaynak_korunur(self):
        def fn(t):
            if "[[UNIT_" in t:
                return model_birim_yutar(t)
            return model_birim_yutar(_FORMUL_YT.sub("", t))
        bt, mt = _cekirdek(fn)
        out = bt.translate_text(BIRIMLI_FORMUL)
        assert out == BIRIMLI_FORMUL
        assert len(mt.gelen) == 2

    def test_kurtarmada_uydurma_birim_belirteci_kabul_edilmez(self):
        def fn(t):
            if "[[UNIT_" in t:
                return model_birim_yutar(t)
            return model_birim_yutar(t) + " [[UNIT_0]]"
        bt, _ = _cekirdek(fn)
        out = bt.translate_text(BIRIMLI_CUMLE)
        assert out == BIRIMLI_CUMLE and "[[" not in out

    def test_kurtarma_istegi_hata_verirse_kaynak_korunur(self):
        bt, mt = _cekirdek(model_birim_yutar)

        def patlar(text, *a, **kw):
            mt.gelen.append(text)
            raise RuntimeError("sahte istek hatası")
        bt._translate_single = patlar
        out = bt.translate_text(BIRIMLI_CUMLE)
        assert out == BIRIMLI_CUMLE
        assert len(mt.gelen) == 2

    def test_arka_uc_kullanilamiyorsa_hata_yukari_cikar(self):
        from core.mt_engines.contracts import BackendUnavailable
        bt, _ = _cekirdek(model_birim_yutar)

        def kapali(text, *a, **kw):
            raise BackendUnavailable("sunucu kapalı")
        bt._translate_single = kapali
        with pytest.raises(BackendUnavailable):
            bt.translate_text(BIRIMLI_CUMLE)

    @pytest.mark.parametrize("liste_once_var", [True, False])
    def test_sinira_dayanan_kurtarma_kabul_edilmez(self, liste_once_var):
        # Kesilme kaydı listesi ilk kesilmede kurulur; kurtarma isteği ilk
        # kesilme olsa da görülmeli.
        bt, mt = _cekirdek(model_birim_yutar)
        if liste_once_var:
            bt._truncation_records = []

        def kesik(text, max_length=512, is_heading=False):
            mt.gelen.append(text)
            BookTranslator._note_truncated(bt, text, used=max_length,
                                           limit=max_length)
            return model_birim_yutar(text)
        bt._translate_single = kesik
        out = bt.translate_text(BIRIMLI_CUMLE)
        assert out == BIRIMLI_CUMLE
        assert len(mt.gelen) == 2


class TestKurtarmaDenenmez:
    def test_formul_kaybinda_ek_istek_yok(self):
        bt, mt = _cekirdek(lambda t: sahte_turkce(_FORMUL_YT.sub("", t)))
        out = bt.translate_text(BIRIMLI_FORMUL)
        assert out == BIRIMLI_FORMUL
        assert len(mt.gelen) == 1
        assert "protected_units_retried" not in bt.stats

    def test_formul_ve_birim_birlikte_kaybinda_ek_istek_yok(self):
        bt, mt = _cekirdek(lambda t: model_birim_yutar(_FORMUL_YT.sub("", t)))
        out = bt.translate_text(BIRIMLI_FORMUL)
        assert out == BIRIMLI_FORMUL
        assert len(mt.gelen) == 1
        assert bt.stats["protected_tokens_lost"] == 2

    def test_uydurma_belirtecte_ek_istek_yok(self):
        bt, mt = _cekirdek(lambda t: model_birim_yutar(t) + " [[FORMULA_4]]")
        out = bt.translate_text(BIRIMLI_CUMLE)
        assert out == BIRIMLI_CUMLE
        assert len(mt.gelen) == 1

    def test_birim_korunursa_ek_istek_yok(self):
        bt, mt = _cekirdek(sahte_turkce)
        out = bt.translate_text(BIRIMLI_CUMLE)
        assert "450 km" in out
        assert len(mt.gelen) == 1
        assert "protected_units_retried" not in bt.stats


class TestEkIstekSiniri:
    def test_her_parca_icin_en_cok_bir_ek_istek(self):
        # Kurtarma da tutmazsa (birim yine bozulur) ek istek tekrarlanmaz.
        bt, mt = _cekirdek(lambda t: model_birim_yutar(t, birim_adi="kilometre"))
        bt.translate_text(BIRIMLI_CUMLE)
        assert len(mt.gelen) == 2

    def test_uzun_parca_tek_istekle_kurtarilir(self):
        # Uzun parça (tekil yolda cümlelere bölünerek çevrilen) kurtarmada
        # tek istekle gider: ek istek sayısı uzunluktan bağımsız.
        uzun = " ".join([BIRIMLI_CUMLE] * 6)
        bt, mt = _cekirdek(model_birim_yutar)
        out = bt.translate_text(uzun)
        assert out.count("450 km") == 6
        assert not _INGILIZCE.search(out)
        assert len(mt.gelen) == 2
        assert mt.gelen[1].count("450 km") == 6

    def test_ayni_parca_yeniden_denenince_ek_istek_tekrarlanmaz(self):
        # Üst katman parçayı üç kez gönderir; kurtarma tutmuyor: ek istek
        # koşu boyunca yalnız bir kez yapılır.
        bt, mt = _cekirdek(lambda t: model_birim_yutar(t, birim_adi="kilometre"))
        for _ in range(3):
            assert bt.translate_text(BIRIMLI_CUMLE) == BIRIMLI_CUMLE
        assert len(mt.gelen) == 4      # 3 ilk istek + 1 kurtarma
        assert bt.stats["protected_units_retried"] == 1

    def test_tutan_kurtarma_yeniden_kullanilir(self):
        bt, mt = _cekirdek(model_birim_yutar)
        ilk = bt.translate_text(BIRIMLI_CUMLE)
        ikinci = bt.translate_text(BIRIMLI_CUMLE)
        assert ilk == ikinci and "450 km" in ilk
        assert len(mt.gelen) == 3      # 2 ilk istek + 1 kurtarma


# ---------------------------------------------------------------------------
# Uçtan uca: gerçek LatexTranslator + gerçek çekirdek + sohbet motoru +
# sahte Ollama (model yok).
# ---------------------------------------------------------------------------
@pytest.fixture
def zincir(fake_llm_server, monkeypatch):
    import core.mt_engines as cme
    from core.mt_engines.base import EngineSpec
    from core.mt_engines.chat import ChatTemplateEngine
    from latex_pipeline.config import PipelineConfig
    from latex_pipeline.translator import LatexTranslator

    def kur(yanit):
        gelen = []

        def reply(text):
            gelen.append(text)
            return yanit(text)

        srv = fake_llm_server("ollama", models=["sahte"], reply=reply)
        spec = EngineSpec(name="ollama:sahte", format="chat", backend="ollama",
                          model="sahte", base_url=srv.url, source="adhoc")
        monkeypatch.setattr(cme, "create_engine",
                            lambda name, *a, **k: ChatTemplateEngine(spec))
        lt = LatexTranslator(
            pipeline_config=PipelineConfig(translate=True, segment_timeout=30),
            mt_engine="ollama:sahte", source_lang="en", target_lang="tr",
            project_name="h3-birim",
            translation_overrides=dict(use_memory=False, glossary_mode="off",
                                       run_qa=False, check_consistency=False))
        return lt, gelen
    return kur


class TestUctanUca:
    def test_cumle_turkceye_cevrilir(self, zincir):
        lt, gelen = zincir(model_birim_yutar)
        out = lt.translate(BIRIMLI_FORMUL + "\n").strip()
        assert "450 km" in out and "$e = 0.01$" in out
        assert not _INGILIZCE.search(out), out
        assert sum(1 for g in gelen if "[[UNIT_" not in g) == 1

    def test_ondalik_donusurse_kaynak_korunur_ek_istek_bir(self, zincir):
        lt, gelen = zincir(lambda t: model_birim_yutar(t, ondalik=","))
        out = lt.translate(BIRIMLI_ONDALIK + "\n").strip()
        assert "7,5 km" not in out and "7.5 km" in out
        assert sum(1 for g in gelen if "[[UNIT_" not in g) == 1
