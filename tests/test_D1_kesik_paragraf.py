# -*- coding: utf-8 -*-
"""Yarıda kesilen paragraf: uzunluk kanıtı + cümle sayısı.

Model (ya da çevirmen) paragrafın yalnız ilk cümlelerini çevirip durursa
çeviri kaynağın %55-70'i kadar kalabilir. Bu aralık tek başına uzunlukla
"derli toplu çeviri"den ayrılamaz; cümle sayısı da belirgin düşmüşse
(kaynaktaki cümlelerin en çok %60'ı) paragraf yarıda kesilmiştir. Belgeler
sentetiktir (``tests/fakes/b2_belge.py`` + bu dosyadaki cümleler).
"""
from __future__ import annotations

import logging
from typing import List, Tuple

import pytest

from latex_pipeline.qc_engine import LOSS_PARAGRAPH, QCEngine, QCReport
from tests.fakes.b2_belge import belge, birlestir, bloklar

YOLLAR = pytest.mark.parametrize("manual", [True, False],
                                 ids=["tex_yolu", "yerel_model"])


@pytest.fixture(autouse=True)
def _sessiz_gunluk():
    logging.disable(logging.CRITICAL)
    yield
    logging.disable(logging.NOTSET)


# Altı cümlelik paragraf (kaynak, çeviri); cümleler bire bir karşılıklıdır.
CUMLELER: List[Tuple[str, str]] = [
    ("The ferryman keeps the oldest boat on the upper reach of the river, "
     "where the current is slow and the banks are low.",
     "Salcı en eski kayığı ırmağın yukarı kesiminde, akıntının yavaş, "
     "kıyıların alçak olduğu yerde tutar."),
    ("Every spring he caulks the seams with tar that he buys from the "
     "charcoal burners of the northern forest.",
     "Her ilkbahar, kuzey ormanının kömürcülerinden aldığı katranla "
     "kayığın derzlerini doldurur."),
    ("The crossing takes a quarter of an hour when the water is calm, and "
     "nearly twice as long after the rains.",
     "Su durgunken karşıya geçiş çeyrek saat, yağmurlardan sonra ise bunun "
     "neredeyse iki katı sürer."),
    ("Travellers pay with coins, with eggs, or with a promise to carry a "
     "letter to the next town.",
     "Yolcular parayla, yumurtayla ya da bir sonraki kasabaya mektup "
     "götürme sözüyle öder."),
    ("The ferryman accepts all three, although he complains that promises "
     "are the hardest to collect.",
     "Salcı üçünü de kabul eder; yine de sözlerin en zor tahsil edilen şey "
     "olduğundan yakınır."),
    ("His daughter keeps the accounts in a ledger that nobody else in the "
     "village is able to read.",
     "Kızı, hesapları köyde başka kimsenin okuyamadığı bir defterde "
     "tutar."),
]
EN_PAR = " ".join(c[0] for c in CUMLELER)
TR_PAR = " ".join(c[1] for c in CUMLELER)
_YER = 12 * 2 + 12    # üçüncü bölümün sonu (düzyazı paragrafın ardı)


def _analiz(tr_par: str, manual: bool, ek_tr: str = "",
            ek_en: str = "") -> QCReport:
    en, tr = belge(6)
    e, t = bloklar(en), bloklar(tr)
    e[_YER:_YER] = [EN_PAR] + ([ek_en] if ek_en else [])
    t[_YER:_YER] = [tr_par] + ([ek_tr] if ek_tr else [])
    return QCEngine().analyze(birlestir(t), birlestir(e),
                              manual_translation=manual)


def _paragraf_kayiplari(rep: QCReport):
    return [i for i in rep.losses if i.loss_kind == LOSS_PARAGRAPH]


class TestKesikParagraf:
    @YOLLAR
    def test_tam_ceviri_temiz(self, manual):
        rep = _analiz(TR_PAR, manual)
        assert rep.losses == [], [i.message for i in rep.losses]

    @YOLLAR
    def test_ilk_cumlelerden_sonra_kesilmis(self, manual):
        """Altı cümlenin dördüncü cümlesinin ortasında durulmuş: oran
        0,55-0,70 aralığında, cümle sayısı altıdan üçe düşmüş."""
        kesik = " ".join(c[1] for c in CUMLELER[:3]) + " Yolcular parayla,"
        oran = len(kesik) / len(TR_PAR)
        assert 0.55 < oran < 0.70, oran
        rep = _analiz(kesik, manual)
        par = _paragraf_kayiplari(rep)
        assert len(par) == 1, [i.message for i in rep.losses]
        assert "ferryman keeps the oldest boat" in par[0].source_excerpt
        assert rep.loss_gate_failed

    @YOLLAR
    def test_derli_toplu_ceviri_kayip_degil(self, manual):
        """Aynı oranda kısa ama cümle sayısı korunmuş çeviri (her cümle
        kısaltılmış): uzunluk tek başına kanıt değildir."""
        kisa = ("Salcı en eski kayığı ırmağın yukarı kesiminde tutar. Her "
                "ilkbahar derzlerini katranla doldurur. Geçiş durgun suda "
                "çeyrek saat, yağmurdan sonra iki katı sürer. Yolcular "
                "parayla, yumurtayla ya da mektup götürme sözüyle öder. "
                "Salcı üçünü de kabul eder ama sözlerden yakınır. Hesapları "
                "kızı kimsenin okuyamadığı bir defterde tutar.")
        oran = len(kisa) / len(TR_PAR)
        assert 0.55 < oran < 0.75, oran
        rep = _analiz(kisa, manual)
        assert _paragraf_kayiplari(rep) == []

    @YOLLAR
    def test_kalan_cumleler_sonraki_paragrafta(self, manual):
        """Paragraf ikiye bölünmüş (son üç cümle ayrı paragrafta): içerik
        yerinde, kayıp değil."""
        ilk = " ".join(c[1] for c in CUMLELER[:3])
        son = " ".join(c[1] for c in CUMLELER[3:])
        rep = _analiz(ilk, manual, ek_tr=son)
        assert _paragraf_kayiplari(rep) == []

    def test_iki_cumlelik_paragrafta_cumle_kaniti_aranmaz(self):
        """Cümle sayısı kanıtı en az üç cümlelik kaynak paragrafta
        kullanılır; iki cümlelik paragrafta bir cümlenin birleştirilmesi
        olağandır."""
        from latex_pipeline.qc_engine import _loss_sentence_count
        assert _loss_sentence_count(EN_PAR) == 6
        assert _loss_sentence_count(TR_PAR) == 6
        assert _loss_sentence_count(
            "As shown in Fig. 2.3 and Eq. (4.1), the value 3.14 holds, "
            "i.e. it is constant. Then $x$ grows.") == 2
