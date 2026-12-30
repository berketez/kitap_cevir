# -*- coding: utf-8 -*-
"""Kayıp onarımı: satır sonunun aralık seçeneği (``\\\\[2pt]``) display
matematiğin açılışı değildir. Paragraf boşuna "yapısal içerik" sayılıp
yeniden çevrilmeden kalıyor, komşusu da display komşusu sayılıyordu.

Model yok; cümleler sentetik."""
from __future__ import annotations

import pytest

from latex_pipeline import kayip_onarim


class TestSatirAraligi:
    @pytest.mark.parametrize("metin", [
        "The first line ends here.\\\\[2pt] The second line follows.",
        "Kuzey feneri\\\\[6pt]\nGüney feneri",
        "\\\\[0.5em]",
    ])
    def test_satir_araligi_yapisal_degil(self, metin):
        assert kayip_onarim._YAPISAL_RE.search(metin) is None
        assert not kayip_onarim._display_satiri(metin)

    @pytest.mark.parametrize("metin", [
        "\\[", "\\]", "\\[ a = b \\]", "x\\\\\\[ a = b", "$$ a = b $$",
        "\\begin{equation}", "\\end{align*}",
    ])
    def test_gercek_display_taninir(self, metin):
        assert kayip_onarim._YAPISAL_RE.search(metin) is not None
        assert kayip_onarim._display_satiri(metin)

    def test_aralikli_satir_display_komsusu_saymaz(self):
        satirlar = ["Adres satırı\\\\[2pt]", "", "Onarılacak paragraf.", "",
                    "Son paragraf."]
        assert not kayip_onarim._display_komsusu(satirlar, (3, 3))
        satirlar[0] = "\\]"
        assert kayip_onarim._display_komsusu(satirlar, (3, 3))
