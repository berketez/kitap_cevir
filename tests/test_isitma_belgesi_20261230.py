# -*- coding: utf-8 -*-
"""Kurulumun ısıtma belgesi (``packaging/tex/isitma.tex``) şablonla aynı mı?

Hafif TeX'in paket önbelleği kurulumda bu belge derlenerek dolar. Şablona
paket eklenip belge eski kalırsa ilk kitap internet yokken derlenmez.
"""
import importlib.util
import re
from pathlib import Path

DEPO = Path(__file__).resolve().parents[1]


def _uretici():
    spec = importlib.util.spec_from_file_location(
        "isitma_uret", DEPO / "packaging" / "surum" / "isitma_uret.py")
    modul = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(modul)
    return modul


def test_isitma_belgesi_sablonla_guncel():
    u = _uretici()
    assert u.BELGE.read_text(encoding="utf-8") == u.uret(), (
        "Şablon değişmiş: ./venv/bin/python packaging/surum/isitma_uret.py")


def test_sablonun_butun_paketleri_belgede():
    """Koşullu eklenenler (kapak, yan sayfa) dahil her paket ısıtılır."""
    def paketler(metin):
        metin = re.sub(r"(?<!\\)%.*", "", metin)
        return {p.strip() for m in re.finditer(
            r"\\(?:usepackage|RequirePackage)\s*(?:\[[^\]]*\])?\{([^}]*)\}", metin)
            for p in m.group(1).split(",")}
    sablon = (DEPO / "latex_pipeline" / "templates" / "turkish_book.tex").read_text(
        encoding="utf-8")
    belge = _uretici().BELGE.read_text(encoding="utf-8")
    assert paketler(sablon) <= paketler(belge)
    assert {"pdfpages", "pdflscape"} <= paketler(belge)
