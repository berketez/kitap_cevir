"""Çekirdeğin birim koruması yalnız gerçek birimi yer tutucuya alır.

Desen harf büyüklüğüne duyarsızdı ve tek harfli birimleri (A, s, m ...)
serbest boşlukla kabul ediyordu: sayıdan sonraki İngilizce tanımlık
("In 2005 a new"), cümle başı "A" ("1687 A new"), on yıl yazımı ("1990s")
ve İspanyolca/İtalyanca/Fransızca "N a M" aralığı birim sanılıp modelden
saklanıyor, geri yazımda kaynak dilin sözcüğü Türkçe cümlede kalıyordu.
Şimdi birim simgesi harf büyüklüğüne duyarlıdır; tek harfli birim sayıya
bitişikse (dört haneli yıl + "s" hariç) ya da tek boşluklu ve ardından
harfle başlayan sözcük gelmiyorsa korunur. Korunmayan gerçek birim modele
gider (zararsız). Girdiler sentetiktir.
"""

from __future__ import annotations

import pytest

from core.translator import BookTranslator


def _koru(metin):
    bt = BookTranslator.__new__(BookTranslator)
    return bt._protect_units(metin)


@pytest.mark.parametrize("metin", [
    "In 2004 a small team built the first prototype.",
    "After 1666 A short period of calm followed.",
    "Throughout the 1980s the device was popular.",
    "El caudal pasa de 4 a 12 litros en la prueba.",
    "La pressione sale da 80 a 140 bar durante il test.",
    "En 1912 a commencé une nouvelle étape du projet.",
])
def test_birim_olmayan_kalip_korunmaz(metin):
    korunan, birimler = _koru(metin)
    assert birimler == [] and korunan == metin


@pytest.mark.parametrize("metin,birim", [
    ("The bar is 2.5 m.", "2.5 m"),
    ("Speed 12 m/s along the axis.", "12 m"),
    ("Hold for 30s, then release.", "30s"),
    ("The coil carries 3 A, which is safe.", "3 A"),
    ("The sample is cooled to 77 K.", "77 K"),
    ("The pump delivers 4 kW at full load.", "4 kW"),
    ("The sample mass is 250 g.", "250 g"),
])
def test_gercek_birim_korunur(metin, birim):
    korunan, birimler = _koru(metin)
    assert birim in birimler, (birimler, korunan)


def test_ters_cevrim_ayni():
    bt = BookTranslator.__new__(BookTranslator)
    metin = "Use 5 kg and 10 m/s at 300 K."
    korunan, birimler = bt._protect_units(metin)
    assert bt._restore_units(korunan, birimler) == metin
