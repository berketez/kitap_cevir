# -*- coding: utf-8 -*-
"""Kalite denetimi: "yanlış çeviri" bulgusu kaynağa bakar.

Sabit "yanlış karşılık" tablosundaki Türkçe ifade yalnız belirli bir kaynak
terimin yanlış karşılığıdır: "simge" yalnız "token" için yanlıştır, "symbol"ün
doğru karşılığıdır. Kaynak gövde verildiğinde bulgu ancak o kaynak terim
kaynakta geçiyorsa yazılır. Girdiler sentetiktir.
"""
from __future__ import annotations

from pathlib import Path

import pytest

from latex_pipeline.qc_engine import QCEngine

_SOZLUK = str(Path(__file__).resolve().parent.parent / "glossary")

EN_DOGRU = "\n\n".join([
    "\\section{Notation}",
    "Here every symbol stands for a measurable quantity, and each symbol is "
    "introduced before it is used for the first time.",
    "The multiplication sign $\\times$ marks the cross product in this text, "
    "and the multiplication sign is never left out.",
    "The action function $W(q)$ generates the canonical transformation of "
    "the old coordinates.",
    "The upper frequency limit of the amplifier is ten kilohertz. In a "
    "computer network the packets travel through several routers.",
])
TR_DOGRU = "\n\n".join([
    "\\section{Gösterim}",
    "Burada her simge ölçülebilir bir niceliği gösterir ve her simge ilk "
    "kez kullanılmadan önce tanıtılır.",
    "Bu metinde çarpım işareti $\\times$ vektörel çarpımı belirtir ve çarpım "
    "işareti hiçbir zaman atlanmaz.",
    "Eylem fonksiyonu $W(q)$ eski koordinatların kanonik dönüşümünü üretir.",
    "Yükselticinin üst frekans sınırı on kilohertzdir. Bir bilgisayar ağında "
    "paketler birkaç yönlendiriciden geçer.",
])
# Aynı Türkçe, bu kez GERÇEKTEN yanlış: kaynak öteki terimi kullanıyor.
EN_YANLIS = (EN_DOGRU.replace("symbol", "token")
             .replace("multiplication sign", "inner product")
             .replace("action function", "activation function")
             .replace("upper frequency limit", "supersonic limit")
             .replace("computer network", "neural network"))


def _yanlis_ceviri(tr: str, en: str, elle: bool):
    qc = QCEngine(glossary_dir=_SOZLUK, book_type="science",
                  tutarlilik_denetimi=not elle)
    rep = qc.analyze(tr, en, manual_translation=elle)
    return [i for i in rep.issues if i.check_name == "wrong_translation"]


@pytest.mark.parametrize("elle", [False, True], ids=["yerel", "elle"])
def test_kaynak_terimi_kullanmiyorsa_dogru_ceviri_bulgu_degil(elle):
    assert _yanlis_ceviri(TR_DOGRU, EN_DOGRU, elle) == []


@pytest.mark.parametrize("elle", [False, True], ids=["yerel", "elle"])
def test_kaynak_terimi_kullaniyorsa_yanlis_karsilik_bulgu(elle):
    bulgular = _yanlis_ceviri(TR_DOGRU, EN_YANLIS, elle)
    iletiler = " | ".join(i.message for i in bulgular)
    for beklenen in ("'simge'", "'çarpım işareti'", "'eylem fonksiyonu'",
                     "'üst frekans'", "bilgisayar ağı"):
        assert beklenen in iletiler, (beklenen, iletiler)
    assert all(i.severity == "critical" for i in bulgular)


def test_cogul_ve_turemis_kaynak_terim_de_sayilir():
    en = EN_DOGRU.replace("every symbol", "all tokens")
    iletiler = " | ".join(i.message for i in _yanlis_ceviri(TR_DOGRU, en, False))
    assert "'simge'" in iletiler and "'çarpım işareti'" not in iletiler


def test_kaynak_verilmezse_eski_davranis():
    # Kaynaksız denetimde kaynak koşulu sınanamaz; bulgu eskisi gibi yazılır.
    bulgular = _yanlis_ceviri(TR_DOGRU, "", False)
    assert any("'simge'" in i.message for i in bulgular)


def test_uydurma_recine_kaynakta_recine_varsa_bulgu_degil():
    tr = ("Bahçıvan sakız ağacı reçine toplamak için gövdeye ince bir çentik "
          "atar ve kabı dalın altına asar.")
    en_var = ("The gardener cuts a thin notch into the trunk to collect the "
              "resin of the mastic tree and hangs the pot under the branch.")
    en_yok = ("The gardener cuts a thin notch into the trunk to mark the "
              "oldest tree of the orchard and hangs the pot under the branch.")
    assert _yanlis_ceviri(tr, en_var, False) == []
    assert len(_yanlis_ceviri(tr, en_yok, False)) == 1
