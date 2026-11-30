"""Yeniden çeviri kabul kapısı: cümle düzeyi kanıt.

Kapı yalnız uzunluk oranının uçlarına (0,3 ve 3,0) bakıyordu; son cümlesi
düşmüş aday (oran ~0,5) kabul ediliyordu. Yeni kanıt: kaynakta en az iki
cümle varken aday daha AZ cümleli VE belirgin kısa ise (cümle düşmüş) ya da
daha ÇOK cümleli VE belirgin uzunsa (kaynakta karşılığı olmayan cümle)
reddedilir. Türkçe çeviri cümle birleştirip bölebilir: oran normal
aralıktaysa sayı farkı tek başına ret nedeni değildir. Girdiler sentetiktir.
"""

from __future__ import annotations

from latex_pipeline.autofix import AutoFixer
from latex_pipeline.retranslator import yeniden_ceviri_guvenlik_sorunu

KAYNAK = ("The pump moves the coolant through the closed loop at a steady "
          "rate during the whole test. A valve on the return line limits "
          "the pressure in the reservoir. The operator reads both gauges "
          "every ten minutes and writes the values into the log.")
TAM = ("Pompa, deney boyunca soğutucuyu kapalı devre içinde sabit bir hızla "
       "dolaştırır. Dönüş hattındaki bir vana depodaki basıncı sınırlar. "
       "Operatör iki göstergeyi her on dakikada bir okur ve değerleri "
       "kayda geçirir.")


def _kabul(aday: str, kaynak: str = KAYNAK) -> bool:
    return AutoFixer._accept_retranslation(kaynak, aday, source_lang="en")


def test_tam_ceviri_kabul():
    assert _kabul(TAM)


def test_son_cumlesi_dusmus_aday_reddedilir():
    aday = ("Pompa, deney boyunca soğutucuyu kapalı devre içinde sabit bir "
            "hızla dolaştırır. Dönüş hattındaki bir vana depodaki basıncı "
            "sınırlar.")
    assert yeniden_ceviri_guvenlik_sorunu(KAYNAK, aday) is not None
    assert not _kabul(aday)


def test_cumle_birlestiren_tam_ceviri_kabul():
    # Üç cümle iki cümleye birleşmiş, içerik tam (oran olağan).
    aday = ("Pompa, deney boyunca soğutucuyu kapalı devre içinde sabit bir "
            "hızla dolaştırır; dönüş hattındaki bir vana da depodaki "
            "basıncı sınırlar. Operatör iki göstergeyi her on dakikada bir "
            "okur ve değerleri kayda geçirir.")
    assert yeniden_ceviri_guvenlik_sorunu(KAYNAK, aday) is None


def test_cumle_bolen_tam_ceviri_kabul():
    # Son cümle ikiye bölünmüş, içerik tam (oran olağan).
    aday = ("Pompa, deney boyunca soğutucuyu kapalı devre içinde sabit bir "
            "hızla dolaştırır. Dönüş hattındaki bir vana depodaki basıncı "
            "sınırlar. Operatör iki göstergeyi her on dakikada bir okur. "
            "Değerleri de kayda geçirir.")
    assert yeniden_ceviri_guvenlik_sorunu(KAYNAK, aday) is None


def test_belirgin_uydurma_ekli_aday_reddedilir():
    ek = (" Bu düzenek laboratuvarın en eski parçalarından biridir ve yıllar "
          "boyunca pek çok öğrenci tarafından kullanılmıştır. Bakımı her yaz "
          "dönemi başında teknik ekip tarafından yapılır ve bütün parçaları "
          "tek tek denetlenir.")
    aday = TAM + ek
    assert len(aday) / len(KAYNAK) > 1.4
    assert yeniden_ceviri_guvenlik_sorunu(KAYNAK, aday) is not None


def test_tek_cumlelik_kaynakta_cumle_sayimi_yapilmaz():
    kaynak = ("The operator reads both gauges every ten minutes and writes "
              "the values into the log of the facility.")
    aday = ("Operatör iki göstergeyi her on dakikada bir okur. Değerleri "
            "tesisin kayıt defterine geçirir.")
    assert yeniden_ceviri_guvenlik_sorunu(kaynak, aday) is None
