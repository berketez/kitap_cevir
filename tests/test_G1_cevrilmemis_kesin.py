# -*- coding: utf-8 -*-
"""Kaynak dilde kalmış kısa cümle (yerel model yolu).

Tek satırlık kısa çevrilmemiş birim yalnız "muhtemelen çevrilmemiş" (medium)
sayılıyor, uzun belgede düşümü ölçekle eriyor ve belge geçer karar alıyordu.
Satır kaynak gövdede sözcüğü sözcüğüne aynen geçen bir CÜMLE ise belirsizlik
yoktur: bulgu critical olur ve düşümü ölçeklenmez. Kaynak dilde bırakılması
olağan satırlar (her sözcüğü büyük harfli ad, cümle olmayan kısa satır) ve
elle çeviri kipi eskisi gibidir. Girdiler sentetiktir.
"""
from __future__ import annotations

from config.defaults import QC_MIN_SCORE
from latex_pipeline.qc_engine import QCEngine

MADDELER_EN = [
    "The sluice is opened only after the lower pond has been measured.",
    "The miller records the level of the upper pond every morning.",
    "The wheel must never turn while the race is being cleaned.",
    "The grain is weighed twice before it reaches the upper floor.",
]
MADDELER_TR = [
    "Savak ancak alt gölet ölçüldükten sonra açılır.",
    "Değirmenci her sabah üst göletin seviyesini kaydeder.",
    "Ark temizlenirken çark asla dönmemelidir.",
    "Tahıl üst kata çıkmadan önce iki kez tartılır.",
]


def _belge(dolgu: int, kaynak_dilde: dict):
    """*kaynak_dilde*: {madde sırası: çeviride duracak metin}."""
    en = ["\\chapter{Rules of the Mill}",
          "The following rules hold for every working day of the mill:",
          "\\begin{itemize}"]
    tr = ["\\chapter{Değirmenin Kuralları}",
          "Değirmenin her iş günü için aşağıdaki kurallar geçerlidir:",
          "\\begin{itemize}"]
    for k, (e, t) in enumerate(zip(MADDELER_EN, MADDELER_TR)):
        en.append("  \\item " + e)
        tr.append("  \\item " + kaynak_dilde.get(k, t))
    en.append("\\end{itemize}")
    tr.append("\\end{itemize}")
    for k in range(dolgu):
        n = 201 + k
        en.append(f"Tally sheet {n} was filled in at gate {n + 300} on a dry "
                  f"evening, and the count of cart {n + 700} matched the ledger.")
        tr.append(f"{n} numaralı çetele kuru bir akşam {n + 300} numaralı "
                  f"kapıda dolduruldu ve {n + 700} numaralı arabanın sayımı "
                  "defterle uyuştu.")
    return "\n".join(en) + "\n", "\n".join(tr) + "\n"


def _rapor(dolgu: int, kaynak_dilde: dict, elle: bool = False):
    en, tr = _belge(dolgu, kaynak_dilde)
    rep = QCEngine().analyze(tr, en, manual_translation=elle)
    return rep, [i for i in rep.issues if i.check_name == "untranslated"]


def test_temiz_ceviri_bulgusuz():
    rep, bulgular = _rapor(0, {})
    assert not bulgular and rep.score == 100.0


def test_kaynakla_ayni_kalan_madde_critical_ve_gecmez():
    rep, bulgular = _rapor(0, {2: MADDELER_EN[2]})
    assert [i.severity for i in bulgular] == ["critical"]
    assert bulgular[0].unscaled
    assert rep.score < QC_MIN_SCORE
    # Çevrilmemiş içerik kayıp defterine girmez (kayıp değil).
    assert not rep.losses


def test_uzun_belgede_dusum_olceklenmez():
    rep, bulgular = _rapor(280, {2: MADDELER_EN[2]})
    assert rep.length_scale < 0.2
    assert [i.severity for i in bulgular] == ["critical"]
    assert rep.score < QC_MIN_SCORE


def test_kaynakta_aynen_gecmeyen_satir_yukselmez():
    # Kaynak dilde ama kaynaktaki cümlenin aynısı değil: belirsiz kalır.
    rep, bulgular = _rapor(0, {2: "The wheel is usually painted green in the spring."})
    assert all(i.severity != "critical" and not i.unscaled for i in bulgular)


def test_her_sozcugu_buyuk_harfli_ad_yukselmez():
    # Dizi / kurum adı kaynak dilde bırakılabilir; cümle değildir.
    ad = "Proceedings of the Royal Society for Water Mills and Sluice Gates."
    en, tr = _belge(0, {})
    en = en.replace("\\begin{itemize}", ad + "\n\\begin{itemize}", 1)
    tr = tr.replace("\\begin{itemize}", ad + "\n\\begin{itemize}", 1)
    rep = QCEngine().analyze(tr, en, manual_translation=False)
    assert not [i for i in rep.issues
                if i.check_name == "untranslated" and i.severity == "critical"]
    assert rep.score >= QC_MIN_SCORE


def test_elle_ceviri_kipinde_degismez():
    rep, bulgular = _rapor(0, {2: MADDELER_EN[2]}, elle=True)
    assert bulgular and all(i.severity == "medium" and not i.unscaled
                            for i in bulgular)
    assert rep.score >= QC_MIN_SCORE
