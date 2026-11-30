"""Türkçe yüzde onarımı: aralık ve binlik gruplu sayı bütün olarak alınır.

"10--20 \\%" (LaTeX aralık çizgisi) eskiden "10--\\%20", "1 000 \\%"
(boşlukla gruplanmış binlik) "1 \\%000" oluyordu. Yüzde işareti sayının
TAMAMININ önüne gelir; emin olunamayan biçime dokunulmaz. Girdiler
sentetiktir.
"""

from __future__ import annotations

import pytest

from latex_pipeline.autofix import AutoFixer


def _yuzde(satir: str) -> str:
    out, _ = AutoFixer(manual_translation=False)._fix_turkish_percent(satir)
    return out


@pytest.mark.parametrize("girdi,beklenen", [
    ("Verim 15--25 \\% aralığındadır.", "Verim \\%15--25 aralığındadır."),
    ("Verim 15 -- 25 \\% aralığındadır.", "Verim \\%15--25 aralığındadır."),
    ("Kazanç 2 500 \\% oldu.", "Kazanç \\%2 500 oldu."),
    ("Kazanç 12~500 \\% oldu.", "Kazanç \\%12~500 oldu."),
    # Var olan davranış korunur.
    ("Oran 37 \\% oldu.", "Oran \\%37 oldu."),
    ("Oran 10-20 \\% arasıdır.", "Oran \\%10-20 arasıdır."),
    ("Oran 37,5 \\% oldu.", "Oran \\%37,5 oldu."),
])
def test_yuzde_sayinin_tamaminin_onune(girdi, beklenen):
    assert _yuzde(girdi) == beklenen


@pytest.mark.parametrize("girdi", [
    "Değişim -5 \\% oldu.",            # eksi işaretli: biçim belirsiz
    "Sıra 3 45 \\% değerindedir.",     # iki ayrı sayı mı binlik mi belirsiz
    "Aralık 10---20 \\% olarak yazılmış.",   # uzun çizgi aralık değil
])
def test_emin_olunamayan_bicime_dokunulmaz(girdi):
    assert _yuzde(girdi) == girdi
