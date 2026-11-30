"""Otomatik düzeltmenin satır içi formül onarımı: formül metne eklenmez.

Türkçe söz dizimi bir yan cümleyi (formülleriyle birlikte) display
denklemin öbür yanına taşıyabilir. Satır hizalamasıyla "eksik" sanılan
formül aslında çeviride durur; onarım onu ikinci kez, cümlenin anlamsız
bir yerine ekliyordu. Çevrilmiş bir cümlede modelin atladığı formülün
yerini kod bilemez: onarım artık formül EKLEMEZ, eksik görünen formülleri
günlüğe yazar (kayıp, kalite denetiminin kayıp listesinde görünür ve
kayıp onarımı paragrafı yeniden çevirtir). Birleşmiş formülün kaynaktaki
gibi ayrılması (birinci aşama) sürer. Girdiler sentetiktir.
"""

from __future__ import annotations

import collections
import logging
import re

from latex_pipeline.autofix import AutoFixer, _find_math_spans
from latex_pipeline.qc_engine import QCEngine, QCIssue

_MAT = re.compile(r"(?<![\$\\])\$(?!\$)(.+?)(?<![\$\\])\$(?!\$)")

# Kaynak: display ile bölünmüş cümle ("... is found, \[..\] provided that
# $p > 0$ and $q < 1$. Then ...") + başka paragrafta bir formül ($w$).
EN = "\n".join([
    "\\section{Sample}",
    "The ratio of the two quantities is found directly,",
    "",
    "\\[",
    "R = \\frac{p}{q}",
    "\\]",
    "",
    "provided that $p > 0$ and $q < 1$ hold. Then the ratio between $p$ "
    "and $q$ is positive.",
    "\\section{Notes}",
    "The same rule holds when the weight $w$ multiplies the ratio.",
])

# Doğru Türkçe çeviri: koşul yan cümlesi display'in ÖNÜNE taşınmış; son
# paragrafta model $w$'yi yazmamış (gerçek eksik).
TR = "\n".join([
    "\\section{Örnek}",
    "$p > 0$ ve $q < 1$ olması koşuluyla iki niceliğin oranı",
    "",
    "\\[",
    "R = \\frac{p}{q}",
    "\\]",
    "",
    "biçiminde doğrudan bulunur. Böylece $p$ ile $q$ arasındaki oran "
    "pozitiftir.",
    "\\section{Notlar}",
    "Ağırlık oranı çarptığında da aynı kural geçerlidir.",
])


def _fixer(source: str, manual: bool = False) -> AutoFixer:
    fx = AutoFixer(qc_engine=QCEngine(glossary_dir=None),
                   manual_translation=manual)
    fx._source_body = source
    return fx


def _issue(en: int, tr: int) -> QCIssue:
    return QCIssue("inline_math_loss", "low", 1, "sentetik", True, 0.9, "",
                   f"en={en},tr={tr}")


def _counts(text: str) -> collections.Counter:
    return collections.Counter(_MAT.findall(text))


def test_tasinmis_formul_ikinci_kez_eklenmez():
    en_n, tr_n = len(_MAT.findall(EN)), len(_MAT.findall(TR))
    assert en_n - tr_n == 1
    fx = _fixer(EN)
    out, fixes = fx._fix_inline_math_loss(TR, [_issue(en_n, tr_n)],
                                          _find_math_spans(TR))
    fazla = _counts(out) - _counts(EN)
    assert not fazla, fazla
    assert out == TR
    assert [f for f in fixes if f.method == "restore"] == []


def test_gercekten_eksik_formul_eklenmez_gunluge_yazilir(caplog):
    en_n, tr_n = len(_MAT.findall(EN)), len(_MAT.findall(TR))
    fx = _fixer(EN)
    with caplog.at_level(logging.WARNING, logger="latex_pipeline.autofix"):
        out, _ = fx._fix_inline_math_loss(TR, [_issue(en_n, tr_n)],
                                          _find_math_spans(TR))
    assert "$w$" not in out
    kayit = "\n".join(r.getMessage() for r in caplog.records)
    assert "$w$" in kayit
    # Taşınmış formüller eksik diye yazılmaz (gövde genelinde tam sayıda).
    assert "$p > 0$" not in kayit and "$q < 1$" not in kayit


def test_birlesmis_formul_kaynaktaki_gibi_ayrilir():
    en = "Both $a$ $b$ appear here.\nNext line."
    tr = "Her ikisi $a b$ burada görünür.\nSonraki satır."
    fx = _fixer(en)
    out, fixes = fx._fix_inline_math_loss(tr, [_issue(2, 1)],
                                          _find_math_spans(tr))
    assert out == "Her ikisi $a$ $b$ burada görünür.\nSonraki satır."
    assert [f.method for f in fixes] == ["merged_math_split"]


def test_elle_ceviri_kipinde_onarim_kapali():
    fx = _fixer(EN, manual=True)
    en_n, tr_n = len(_MAT.findall(EN)), len(_MAT.findall(TR))
    out, fixes = fx._apply_fixes(TR, [_issue(en_n, tr_n)])
    assert out == TR and fixes == []


def test_tam_dongude_formul_sayisi_kaynagi_asmaz():
    """QC + AutoFix tam döngüsü (yerel model kipi): hiçbir formül
    kaynaktakinden fazla basılmaz."""
    qc = QCEngine(glossary_dir=None, book_type="science")
    govde = TR
    for _tur in range(2):
        rapor = qc.analyze(govde, EN, manual_translation=False)
        fixer = AutoFixer(qc_engine=qc, translator=None)
        govde, _ = fixer.run(govde, EN, initial_report=rapor)
    fazla = _counts(govde) - _counts(EN)
    assert not fazla, fazla
