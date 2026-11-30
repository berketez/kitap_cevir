# -*- coding: utf-8 -*-
"""B2 (2026-11-11), kalem 4: Türkçe cümlede kaynak dilde kalan öbek.

Dalga A'nın öbek denetimi (``_check_source_phrases``) Türkçe eş yazımlı
işlev sözcüklerini ("la", "de", "en", "der") hiç saymadığı için Fransızca,
İspanyolca, İtalyanca ve Almanca öbekleri kaçırıyordu (20 sentetik öbeğin
8'i yakalanıyordu). Kural 6: kaynağın baskın dilinde, kaynakta BİREBİR geçen
en az üç sözcüklük dizi. Özel ad, birim, kısaltma, alıntı ve kaynağın
içindeki yabancı dil sözü bulgu vermez. Cümleler sentetiktir.
"""
from __future__ import annotations

import logging

import pytest

from latex_pipeline.qc_engine import QCEngine

DOLGU_TR = ("Atölyedeki eski tezgâhın üstünde her sabah yeni bir ölçüm "
            "yapılır ve sonuç deftere yazılır. Usta, çıraklarına ölçümün "
            "neden yinelendiğini sabırla anlatır.")
KAYNAK = {
    "de": ("Die Wärmeleitung in einer ebenen Wand wird durch das Gesetz von "
           "Fourier beschrieben. Das Ohm'sche Gesetz verknüpft die Spannung "
           "mit dem Strom, und die Dichte wird in kg/m³ angegeben. Die "
           "Biot-Zahl ist klein, wenn der Widerstand der Schicht gering "
           "bleibt. Der Meister erklärt den Lehrlingen jeden Morgen, warum "
           "die Messung wiederholt wird."),
    "en": ("The boundary layer grows along the plate while the flow remains "
           "attached to the wall. The drag coefficient depends on the "
           "Reynolds number of the flow, and the density is given in kg per "
           "cubic metre. The master explains to the apprentices every "
           "morning why the measurement is repeated."),
    "fr": ("La couche limite se développe le long de la plaque tant que "
           "l'écoulement reste attaché à la paroi. Le coefficient de traînée "
           "dépend du nombre de Reynolds, et la masse volumique est donnée "
           "en kg par mètre cube. Le maître explique chaque matin aux "
           "apprentis pourquoi la mesure est répétée."),
    "es": ("La capa límite crece a lo largo de la placa mientras el flujo "
           "permanece adherido a la pared. El coeficiente de arrastre "
           "depende del número de Reynolds, y la densidad se da en kg por "
           "metro cúbico. El maestro explica cada mañana a los aprendices "
           "por qué se repite la medición."),
    "it": ("Lo strato limite cresce lungo la lastra finché il flusso rimane "
           "attaccato alla parete. Il coefficiente di resistenza dipende dal "
           "numero di Reynolds, e la densità è data in kg per metro cubo. Il "
           "maestro spiega ogni mattina agli apprendisti perché la misura "
           "viene ripetuta."),
    "ru": ("Пограничный слой растёт вдоль пластины, пока поток остаётся "
           "присоединённым к стенке. Коэффициент сопротивления зависит от "
           "числа Рейнольдса, а плотность задаётся в кг на кубический метр. "
           "Мастер каждое утро объясняет ученикам, почему измерение "
           "повторяется."),
}
KALAN_OBEK = [
    ("de", "Ohm's Gesetz gerilim ile akımı birbirine bağlar."),
    ("de", "Yoğunluk in kg/m³ olarak verilir."),
    ("de", "Bu durumda der Widerstand der Schicht düşük kalır."),
    ("en", "Bu bölgede the boundary layer levha boyunca büyür."),
    ("en", "Sürükleme katsayısı depends on the Reynolds sayısına."),
    ("en", "Yoğunluk in kg per cubic metre olarak verilir."),
    ("fr", "Bu bölgede la couche limite levha boyunca gelişir."),
    ("fr", "Sürükleme katsayısı dépend du nombre de Reynolds."),
    ("fr", "Yoğunluk en kg par mètre cube olarak verilir."),
    ("es", "Bu bölgede la capa límite levha boyunca büyür."),
    ("es", "Sürükleme katsayısı depende del número de Reynolds."),
    ("es", "Yoğunluk en kg por metro cúbico olarak verilir."),
    ("it", "Bu bölgede lo strato limite levha boyunca büyür."),
    ("it", "Sürükleme katsayısı dipende dal numero di Reynolds."),
    ("it", "Yoğunluk in kg per metro cubo olarak verilir."),
    ("ru", "Bu bölgede пограничный слой levha boyunca büyür."),
    ("ru", "Sürükleme katsayısı зависит от числа Рейнольдса."),
    ("ru", "Burada плотность metreküp başına kilogramla verilir."),
]
# Bulgu ÇIKMAMASI gereken satırlar: özel ad, birim, kısaltma, alıntı.
TEMIZ = [
    "Reynolds sayısı büyüdükçe akış Fourier yasasından bağımsız davranır.",
    "Deney, Max Planck Institut für Physik laboratuvarında yinelendi.",
    "Yoğunluk 1,2 kg/m³, ısıl iletkenlik ise 0,6 W/(m K) olarak ölçüldü.",
    "Sonuçlar CFD ve PIV ölçümleriyle karşılaştırıldı.",
    "Usta her sabah \\textit{Die Messung wird wiederholt} sözünü yinelerdi.",
    "Kapıdaki levhada “La mesure est répétée” yazıyordu.",
    "Bu sonuç in situ ölçümlerle ve et al. çalışmalarıyla uyumludur.",
]
OBEK_DENETIMLERI = ("mixed_language_line", "untranslated",
                    "source_language_sentence", "foreign_language_leakage",
                    "turkish_naturalness")


@pytest.fixture(autouse=True)
def _sessiz_gunluk():
    logging.disable(logging.CRITICAL)
    yield
    logging.disable(logging.NOTSET)


def _bulgular(lang: str, satir: str, manual: bool, kaynak_eki: str = ""):
    kaynak = (KAYNAK[lang] + kaynak_eki + "\n\n"
              + KAYNAK[lang].split(". ")[0] + ".\n") * 3
    ceviri = DOLGU_TR + "\n\n" + satir + "\n\n" + DOLGU_TR + "\n"
    rep = QCEngine().analyze(ceviri, kaynak, manual_translation=manual)
    return [i for i in rep.issues
            if i.line_num == 3 and i.check_name in OBEK_DENETIMLERI], rep


@pytest.mark.parametrize("manual", [True, False], ids=["tex_yolu", "yerel_model"])
@pytest.mark.parametrize("lang,satir", KALAN_OBEK)
def test_kaynak_dilde_kalan_obek_yakalanir(lang, satir, manual):
    hits, _rep = _bulgular(lang, satir, manual)
    assert hits, f"{lang}: öbek görülmedi: {satir}"


@pytest.mark.parametrize("manual", [True, False], ids=["tex_yolu", "yerel_model"])
@pytest.mark.parametrize("lang", sorted(KAYNAK))
@pytest.mark.parametrize("satir", TEMIZ)
def test_ozel_ad_birim_kisaltma_alinti_bulgu_vermez(lang, satir, manual):
    hits, _rep = _bulgular(lang, satir, manual)
    assert hits == [], [(i.check_name, i.message) for i in hits]


def test_kaynaktaki_yabanci_dil_sozu_bulgu_vermez():
    """İtalyanca kitaptaki Fransızca söz çeviride aynen kalır: kaynağın
    baskın dilinde olmayan dizi çevrilmemiş metin değildir."""
    ek = (" Sul portale si leggeva ancora: faire converger toutes les "
          "lumières de la raison.")
    satir = ("Kapının üstünde hâlâ şu okunuyordu: faire converger toutes les "
             "lumières de la raison.")
    hits, _rep = _bulgular("it", satir, True, kaynak_eki=ek)
    assert hits == [], [(i.check_name, i.message) for i in hits]


def test_obek_kaynak_dilde_kalan_paya_girer():
    """Öbek bulgusu bütünlük tavanının payına sözcük olarak yazılır."""
    hits, rep = _bulgular("fr", "Sürükleme katsayısı dépend du nombre de "
                          "Reynolds.", False)
    assert hits and rep.untranslated_share > 0


def test_etiketi_turkce_metni_kaynak_dilde_altyazi_yakalanir():
    """Altyazının etiketi çevrilmiş, metni kaynak dilde kalmış: satırdaki
    tek Türkçe sözcük etikettir; öbek yine de yakalanır."""
    ek = " Figure 3 shows the gate of the old mill from above."
    satir = "\\caption*{Şekil 3: the gate of the old mill from above.}"
    hits, _rep = _bulgular("en", satir, False, kaynak_eki=ek)
    assert hits, "kaynak dilde kalan altyazı metni görülmedi"
