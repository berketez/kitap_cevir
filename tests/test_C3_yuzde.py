# -*- coding: utf-8 -*-
"""C3 kalem 5 (B-14, 2026-11-11): Türkçe yüzde yazımı AutoFix'te düzelir.

Olgu (saklı bir yerel model koşusu; kaynak Almanca): düzyazıda "37 \\%" ve
"5 \\%" kaldı. QC 17 Ekim'den beri LOW bulgu veriyor; düzelten adım yoktu
(dalga A önerisi uygulanmamıştı). Türkçede yüzde işareti sayının önüne
bitişik yazılır (TDK: "%37", "%10-20", "%37,5").

Kural: yalnız yerel model yolunda (TeX yolunda çevirmen otoriterdir; QC'nin
LOW bulgusu ona gösterilir), matematik, tablo, kod/verbatim ve yorum
dışında, sayı ve metin değişmeden yalnız işaretin yeri değişir.
"""
from __future__ import annotations

import pytest

from latex_pipeline.autofix import AutoFixer
from latex_pipeline.qc_engine import QCEngine
from tests.fakes import b2_belge


def _yapisal(body: str, manual: bool = False) -> str:
    fixer = AutoFixer(manual_translation=manual)
    out, _fixes = fixer._apply_structural_fixes(body)
    return out


@pytest.mark.parametrize("once,sonra", [
    ("sıcaklık yaklaşık 37 \\% seviyesine düşer.",
     "sıcaklık yaklaşık \\%37 seviyesine düşer."),
    ("kayıp 5\\% kadardır.", "kayıp \\%5 kadardır."),
    ("verim 37,5 \\% olur.", "verim \\%37,5 olur."),
    ("pay 10-20 \\% arasındadır.", "pay \\%10-20 arasındadır."),
    ("pay 10~\\% kadardır.", "pay \\%10 kadardır."),
])
def test_duzyazida_isaret_sayinin_onune(once, sonra):
    assert _yapisal(once + "\n") == sonra + "\n"


@pytest.mark.parametrize("govde", [
    "Oran $37 \\%$ olarak verilir.\n",                       # matematik
    "Kod \\texttt{fmt 37 \\%} biçimindedir.\n",              # kod argümanı
    "% yorum: 37 \\% eski değer\n",                          # yorum
    "\\begin{verbatim}\nprint(37 \\%)\n\\end{verbatim}\n",   # verbatim
    "\\begin{tabular}{l l}\nPay & 37 \\% \\\\\n\\end{tabular}\n",  # tablo
    "Zaten doğru: \\%37 ve \\%5.\n",
])
def test_dokunulmayan_yerler(govde):
    assert _yapisal(govde) == govde


def test_tex_yolunda_dokunulmaz():
    govde = "sıcaklık yaklaşık 37 \\% seviyesine düşer.\n"
    assert _yapisal(govde, manual=True) == govde


def test_uctan_uca_autofix_qc_bulgusu_kalkar():
    en, tr = b2_belge.belge(1)
    en = en.replace("first decade.", "first decade, about 37 % of them.")
    tr = tr.replace("yetiştirdi.", "yetiştirdi; bunların yaklaşık 37 \\%'i.")
    qc = QCEngine()
    once = qc.analyze(tr, en)
    assert any("yüzde" in i.message for i in once.issues)
    fixer = AutoFixer(qc_engine=qc, manual_translation=False)
    out, rapor = fixer.run(tr, en)
    assert "yaklaşık \\%37'i" in out
    sonra = qc.analyze(out, en)
    assert not any("yüzde" in i.message for i in sonra.issues)
    assert any(f.check_name == "turkish_naturalness" for f in rapor.fixes)
