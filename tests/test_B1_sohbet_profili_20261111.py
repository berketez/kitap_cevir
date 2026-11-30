"""B1 (11 Kasım 2026) Ek 1 — tak-çıkar: genel sohbet modeli profili.

Çözüm modele bağlı olamaz (ORTAK_KURALLAR Ek 1). Bu dosya zinciri GERÇEK
katmanlarıyla koşar: ``LatexTranslator`` + çekirdek ``BookTranslator`` +
sohbet biçimli motor (``ChatTemplateEngine``) + sahte Ollama sunucusu. Sahte
model genel sohbet modellerinin tipik sapmalarını üretir: ön söz, sona not,
tırnak / kod çiti, düşünme sızıntısı, kaynağı olduğu gibi döndürme, ret,
yer tutucuyu çevirme / yutma.

Beklenen (modelden bağımsız sözleşme):
  * motor biçim sınıfının temizleyebildiği sapma gövdeye geçmez;
  * çevrilmeyen / reddedilen parça KAYBOLMAZ: kaynak korunur ve sayılır;
  * formül her durumda yerinde ve birebir.

Çeviri modeli (HY-MT benzeri) profili öteki B1 test dosyalarındadır
(tests/fakes/b1_sahte_model.py). Bütün cümleler SENTETİKTİR; model yok.
"""
from __future__ import annotations

import pytest

from latex_pipeline import yerel_kurtarma as yk
from latex_pipeline.config import PipelineConfig
from latex_pipeline.translator import LatexTranslator
from tests.fakes.b1_sahte_model import sahte_turkce

B1S_P1 = ("The pump moves the water from the deep well to the small tank on the "
      "hill near the old mill.")
B1S_P2 = ("The level $h_{\\max} = 12$ of the lake rises slowly after every rainy "
      "week of the season.")
B1S_P3 = "The valve stays closed during the night and the system rests."
B1S_GOVDE = "\n\n".join([B1S_P1, B1S_P2, B1S_P3]) + "\n"
B1S_FORMUL = "$h_{\\max} = 12$"


@pytest.fixture
def sohbet_zinciri(fake_llm_server, monkeypatch):
    """Sahte Ollama + sohbet biçimli motor. Döner ``kur(yanıt) -> (lt, gelen)``."""
    import core.mt_engines as cme
    from core.mt_engines.base import EngineSpec
    from core.mt_engines.chat import ChatTemplateEngine

    def kur(yanit, dil="en"):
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
            mt_engine="ollama:sahte", source_lang=dil, target_lang="tr",
            project_name="b1-sohbet",
            translation_overrides=dict(use_memory=False, glossary_mode="off",
                                       run_qa=False, check_consistency=False))
        return lt, gelen
    return kur


def _temiz(out: str) -> None:
    """Gövdede sohbet modeli artığı yok."""
    for iz in ("Here is", "translation", "İşte çeviri", "```", "<think>",
               "</think>", "Not:", "Note:"):
        assert iz not in out, (iz, out)


# Motor biçim sınıfının (chat.py: clean_output) temizlemesi beklenen sapmalar.
TEMIZLENEN = {
    "on_soz_en": lambda t: "Here is the translation:\n\n" + sahte_turkce(t),
    "on_soz_tr": lambda t: "İşte çeviri:\n" + sahte_turkce(t),
    "tirnak": lambda t: "\"" + sahte_turkce(t) + "\"",
    "kod_citi": lambda t: "```\n" + sahte_turkce(t) + "\n```",
    "dusunme": lambda t: ("<think>The user wants a translation into Turkish."
                          "</think>\n" + sahte_turkce(t)),
    "sona_not": lambda t: (sahte_turkce(t)
                           + "\n\nNot: Teknik terimler aynen korunmuştur."),
    "sona_not_en": lambda t: (sahte_turkce(t)
                              + "\n\nNote: The technical terms were kept."),
    "istem_yankisi": lambda t: ("Translate the following text into Turkish:"
                                "\n\n" + sahte_turkce(t)),
}


class TestTemizlenenSapmalar:
    @pytest.mark.parametrize("ad", sorted(TEMIZLENEN))
    def test_sapma_govdeye_gecmez_icerik_tam(self, sohbet_zinciri, ad):
        lt, _ = sohbet_zinciri(TEMIZLENEN[ad])
        out = lt.translate(B1S_GOVDE)
        _temiz(out)
        paragraflar = [p for p in out.split("\n\n") if p.strip()]
        assert len(paragraflar) == 3
        assert out.count(B1S_FORMUL) == 1
        assert "pump" not in out and "valve" not in out
        assert lt.stats.kept_source_segments == 0


class TestCevrilmeyenParca:
    def test_kaynagi_aynen_donduren_model(self, sohbet_zinciri):
        lt, gelen = sohbet_zinciri(
            lambda t: t if "pump" in t else sahte_turkce(t))
        out = lt.translate(B1S_GOVDE)
        assert B1S_P1 in out                                   # kayıpsız
        assert out.count(B1S_FORMUL) == 1 and "valve" not in out
        assert lt.stats.kept_source_segments == 1
        assert lt.stats.kept_source_list[0]["neden"] == yk.CEVRILMEMIS_NEDENI
        # Sonlu yeniden deneme.
        assert sum("pump" in g for g in gelen) <= 1 + 3 * yk.KURTARMA_DENEME_BUTCESI

    def test_ingilizce_reddeden_model(self, sohbet_zinciri):
        ret = "I'm sorry, but I cannot help with the translation of this text."
        lt, _ = sohbet_zinciri(lambda t: ret if "pump" in t else sahte_turkce(t))
        out = lt.translate(B1S_GOVDE)
        assert "sorry" not in out
        assert B1S_P1 in out
        assert lt.stats.kept_source_segments == 1

    def test_turkce_reddeden_model(self, sohbet_zinciri):
        # Türkçe ret dil dedektörüne takılmaz; uzunluk bekçisi görür.
        uzun = B1S_P1 + " " + B1S_P1.replace("pump", "second pump")
        lt, _ = sohbet_zinciri(
            lambda t: "Üzgünüm, bunu çeviremem." if "pump" in t else sahte_turkce(t))
        out = lt.translate(uzun + "\n\n" + B1S_P3 + "\n")
        assert "çeviremem" not in out
        assert uzun in out
        assert lt.stats.kept_source_list[0]["neden"] == yk.KISALMA_NEDENI

    def test_bir_kez_yankilayan_model_kurtarilir(self, sohbet_zinciri):
        durum = {"n": 0}

        def yanit(t):
            if "pump" in t and durum["n"] == 0:
                durum["n"] += 1
                return t
            return sahte_turkce(t)

        lt, _ = sohbet_zinciri(yanit)
        out = lt.translate(B1S_GOVDE)
        assert "pump" not in out
        assert lt.stats.kept_source_segments == 0


class TestYerTutucu:
    @pytest.mark.parametrize("bicim", [
        "<<LATEKS_{n}>>", "«LATEX_{n}»", "<< LATEX_{n} >>", "`<<LATEX_{n}>>`",
    ])
    def test_cevrilen_yer_tutucu_geri_yuklenir(self, sohbet_zinciri, bicim):
        import re

        def yanit(t):
            return re.sub(r"<<LATEX_(\d+)>>",
                          lambda m: bicim.replace("{n}", m.group(1)),
                          sahte_turkce(t))

        lt, _ = sohbet_zinciri(yanit)
        out = lt.translate(B1S_GOVDE)
        assert out.count(B1S_FORMUL) == 1
        assert "LATE" not in out and "<<" not in out and "«" not in out
        assert "level" not in out
        assert lt.stats.kept_source_segments == 0

    def test_yutulan_yer_tutucu_formulu_kaybettirmez(self, sohbet_zinciri, monkeypatch):
        # C1 (dalga C, B-2): "açık içerik" stratejisi bu parçayı kurtarır
        # (ayrı sınanır: test_C1_yer_tutucu_kaybi_20261111). Burada eski
        # sıranın davranışı sınanıyor; sıra ortam değişkeniyle sabitlenir.
        monkeypatch.setenv(yk.KURTARMA_ORTAM_DEGISKENI, "tekrar,sade,kenar,cumle")
        import re
        lt, _ = sohbet_zinciri(
            lambda t: re.sub(r"\s*<<LATEX_\d+>>", "", sahte_turkce(t)))
        out = lt.translate(B1S_GOVDE)
        assert out.count(B1S_FORMUL) == 1
        assert B1S_P2 in out                                   # kaynak korundu
        assert lt.stats.kept_source_segments == 1
