# -*- coding: utf-8 -*-
"""Taranmış sayfanın ikinci okuması: sıradan sözcüklerden kurulu, belgede
kısmen benzeri geçen kayıp paragraf ve satır içinden düşen birkaç sözcük.

Harf öbeği örtülmesi böyle satırda "belirsiz" kalıyordu ("the distance of the
planets …" cümlesinin benzeri sayfada zaten var) ve satır ne geri konuyor ne
listeleniyordu. Sayfalar sentetiktir; metin tanıma çağrılmaz.
"""
import pytest

from latex_pipeline import kayip_kurtarma as kk
from latex_pipeline.sayfa_gozu import Okuma

# Üç paragraf: ikincisi öteki ikisinin sözleriyle kurulu.
BIR = [
    "The mean level of the water in the lower basin is measured every morning",
    "by the keeper of the station, who writes the number in the station book and",
    "sends the number to the office of the harbour at the end of every week.",
]
IKI = [
    "The mean level of the water follows the number written by the keeper of the",
    "station when the lower basin is measured at the end of the morning.",
]
UC = [
    "The level of the water in the upper basin depends on the rain and on the",
    "number of open gates, and the keeper of the station closes the gates when",
    "the water in the upper basin is above the mark painted on the station wall.",
]
DOLGU = [
    "Every spring the harbour office sends two painters to renew the mark, and",
    "they stay in the small house behind the pumps until the work is finished.",
]


def _okuma(*paragraflar):
    satirlar, y = [], 0.1
    for p in paragraflar:
        for k, m in enumerate(p):
            satirlar.append([m, 1.0, [0.12, round(y, 3),
                                      0.5 if k == len(p) - 1 and len(m) < 60 else 0.88,
                                      round(y + 0.015, 3)]])
            y += 0.02
        y += 0.02
    return Okuma("en", 1, {0: {"aci": 0, "en": 1, "boy": 1, "satir": satirlar}})


def _md(*paragraflar):
    return "\n\n".join(" ".join(p) for p in paragraflar)


def _bulunan(r):
    return " ".join(k.get("eksik") or k["metin"] for k in r.kayip + r.kurtarilan)


# Kayıp paragraf ("KAYIP_P") ortak sözünü ("the keeper of the station copies the
# table") sayfada iki satıra bölünmüş bir cümleyle paylaşıyor: harf örtülmesi
# yarıyı aşıyor, aynı yere oturan tek bir satır da yok.
KAYIP_P = [
    "Without fresh blue chalk the keeper of the station copies the table only twice.",
]
BENZER = [
    "At night the pumps stop, the lamps go out one by one, and then the keeper of",
    "the station copies the table into the thick book before he walks home slowly.",
]


def test_sozleri_sayfada_da_gecen_kayip_paragraf_yerine_konur():
    tam = _okuma(BIR, KAYIP_P, BENZER, DOLGU)
    md = _md(BIR, KAYIP_P, BENZER, DOLGU)
    yeni, r = kk.taranmis_denetle(_md(BIR, BENZER, DOLGU), tam)
    assert yeni == md and len(r.kurtarilan) == 1 and r.kayip == []
    yeni, r = kk.taranmis_denetle(md, tam)
    assert yeni == md and r.kayip == [] and r.kurtarilan == []


def test_eksiksiz_metinde_alarm_yok():
    tam = _okuma(BIR, IKI, UC, DOLGU)
    md = _md(BIR, IKI, UC, DOLGU)
    yeni, r = kk.taranmis_denetle(md, tam)
    assert yeni == md and r.kayip == [] and r.kurtarilan == []


def test_birkac_harfi_yanlis_okunmus_satir_kayip_degil():
    """İkinci okuma gürültülü: sözcüklerin yarıdan çoğu yerinde duruyor."""
    gurultulu = [m.replace("water", "wator").replace("number", "nurnber")
                 .replace("keeper", "keoper") for m in IKI]
    md = _md(BIR, IKI, UC, DOLGU)
    yeni, r = kk.taranmis_denetle(md, _okuma(BIR, gurultulu, UC, DOLGU))
    assert yeni == md and r.kayip == [] and r.kurtarilan == []


@pytest.mark.parametrize("dusen", [
    "closes the gates when",           # sözcükleri çevrede bir daha geçiyor
    "small house behind the pumps",
])
def test_satirdan_birlikte_dusen_sozcukler_bulunur(dusen):
    md = _md(BIR, IKI, UC, DOLGU)
    assert md.count(dusen) == 1
    eksik = md.replace(dusen + " ", "")
    yeni, r = kk.taranmis_denetle(eksik, _okuma(BIR, IKI, UC, DOLGU))
    assert yeni == md or dusen.split()[-1] in _bulunan(r)


def test_ayni_sozcukle_baslayan_iki_yan_dusme_sayilmaz():
    """"pressure P in the pump to the pressure": formülü ayrı yazılmış satırda
    öbek atlanınca da iki yan bitişik görünür; düşen bir şey yoktur."""
    satir = ["The gauge shows the change from the pressure Pk in the pump to the",
             "pressure Pa in the outer pipe, and the valve opens at the lower one."]
    md = _md(BIR, ["The gauge shows the change from the pressure $p_{\\kappa}$ in the pump "
                   "to the pressure $p_a$ in the outer pipe, and the valve opens at the "
                   "lower one."], UC, DOLGU)
    yeni, r = kk.taranmis_denetle(md, _okuma(BIR, satir, UC, DOLGU))
    assert yeni == md and r.kurtarilan == [] and r.kayip == []


def test_yeri_degismis_sozcuk_yerine_konmaz():
    """Çıkarım sözcükleri karıştırmış ama düşürmemişse ekleme yapılmaz."""
    md = _md(BIR, IKI, UC, DOLGU).replace(
        "closes the gates when the water", "the water closes the gates when")
    yeni, r = kk.taranmis_denetle(md, _okuma(BIR, IKI, UC, DOLGU))
    assert yeni == md and r.kurtarilan == []
