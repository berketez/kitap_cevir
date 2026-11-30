"""C1 (dalga C, 11 Kasım 2026) — çeviri zinciri testlerinin sahte modeli.

Yalnız TEST ALTYAPISI: model yüklenmez, gerçek sunucuya bağlanılmaz. Aynı
kural kümesi iki profilde koşar (ORTAK_KURALLAR Ek 1: çözüm modele bağlı
olamaz):

* ``"hymt"``   — çeviri modeli benzeri: çekirdek ``MagicMock``, çıktı yalnız
  çeviridir.
* ``"sohbet"`` — genel sohbet modeli benzeri: zincirin GERÇEK katmanları
  (``BookTranslator`` + sohbet biçimli motor + sahte Ollama sunucusu); model
  her cevabın başına ön söz koyar (motor biçim sınıfı temizler).

Sözcük çevirisi sentetiktir (``b1_sahte_model.sahte_turkce``): anlam yok,
yer tutucu / sayı / noktalama / komut adları aynen kalır. Kurallar gerçek
koşularda görülen BİÇİMLERİ taklit eder; metinler testlerin kendi sentetik
cümleleridir.
"""
from __future__ import annotations

import re
from typing import Callable, List, Sequence, Tuple
from unittest.mock import MagicMock

from tests.fakes.b1_sahte_model import sahte_turkce

C1_PROFIL_ADLARI = ("hymt", "sohbet")
SOHBET_ON_SOZU = "İşte çeviri:\n"

Kural = Tuple[str, Callable[[str, str], str]]


class KuralliModel:
    """Modele giden her metni kaydeden sahte model.

    *kurallar*: ``[(desen, işlev)]`` — desen modele giden metinde
    bulunursa çıktı ``işlev(metin, sentetik_çeviri)`` olur (ilk uyan kural);
    hiçbiri uymazsa sentetik çeviri döner."""

    def __init__(self, kurallar: Sequence[Kural] = ()):
        self.kurallar = [(re.compile(p, re.S), fn) for p, fn in kurallar]
        self.gelen: List[str] = []

    def yanit(self, metin: str, *a, **k) -> str:
        self.gelen.append(metin)
        tr = sahte_turkce(metin)
        for desen, fn in self.kurallar:
            if desen.search(metin):
                return fn(metin, tr)
        return tr

    def toplu(self, metinler):
        return [self.yanit(t) for t in metinler]

    def istek_sayisi(self, icinde: str) -> int:
        return sum(1 for t in self.gelen if icinde in t)


def hymt_cevirmeni(model: KuralliModel, dil: str = "en"):
    """``MagicMock`` çekirdekli ``LatexTranslator`` (çeviri modeli profili)."""
    from latex_pipeline.config import PipelineConfig
    from latex_pipeline.translator import LatexTranslator

    lt = LatexTranslator(
        pipeline_config=PipelineConfig(translate=True, segment_timeout=60),
        mt_engine="hymt-7b", source_lang=dil, target_lang="tr")
    bt = MagicMock()
    bt.translate_batch_protected = model.toplu
    bt.translate_text = model.yanit
    lt._translator = bt
    return lt


def sohbet_cevirmeni(model: KuralliModel, fake_llm_server, monkeypatch,
                     dil: str = "en"):
    """Gerçek çekirdek + sohbet biçimli motor + sahte Ollama (sohbet modeli
    profili). Model cevabın başına ön söz koyar."""
    import core.mt_engines as cme
    from core.mt_engines.base import EngineSpec
    from core.mt_engines.chat import ChatTemplateEngine
    from latex_pipeline.config import PipelineConfig
    from latex_pipeline.translator import LatexTranslator

    srv = fake_llm_server(
        "ollama", models=["sahte"],
        reply=lambda text: SOHBET_ON_SOZU + model.yanit(text))
    spec = EngineSpec(name="ollama:sahte", format="chat", backend="ollama",
                      model="sahte", base_url=srv.url, source="adhoc")
    monkeypatch.setattr(cme, "create_engine",
                        lambda name, *a, **k: ChatTemplateEngine(spec))
    return LatexTranslator(
        pipeline_config=PipelineConfig(translate=True, segment_timeout=30),
        mt_engine="ollama:sahte", source_lang=dil, target_lang="tr",
        project_name="c1-sohbet",
        translation_overrides=dict(use_memory=False, glossary_mode="off",
                                   run_qa=False, check_consistency=False))


def cevirmen(profil: str, model: KuralliModel, fake_llm_server, monkeypatch,
             dil: str = "en"):
    """*profil* için çevirmen ("hymt" ya da "sohbet")."""
    if profil == "sohbet":
        return sohbet_cevirmeni(model, fake_llm_server, monkeypatch, dil)
    return hymt_cevirmeni(model, dil)
