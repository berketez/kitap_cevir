"""Şekil/tablo cümlenin ortasına girince cümle bütünlenir, float ardına taşınır.

Sentetik cümleler; ölçüt: marker_onarim._float_devami.
"""
from __future__ import annotations

import re

import pytest

from latex_pipeline import marker_onarim as M

SEKIL = "![](_page_5_Figure_2.jpeg)\n\nРис. 2.1. Схема испытательного стенда"
TABLO = "| Насос | Масса |\n|---|---|\n| А | 12 |\n| Б | 15 |"
# Sözcük sıklığı ölçütleri için belgenin geri kalanı.
GOVDE = ("ТНА создает давление. Насос ТНА подает воду. Работа ТНА важна. Если ТНА стоит, "
         "вода не идет. Масса ТНА мала. Другой насос стоит рядом и работает долго.")
ON = "Насос стоит на стенде и работает долго. "


def _onar(sol: str, ara: str, sag: str) -> str:
    md = f"{GOVDE}\n\n{sol}\n\n{ara}\n\n{sag}\n\nДругой насос стоит. {GOVDE}"
    sonuc, _ = M.onar_rapor(md)
    # Kayıpsızlık: harf ve rakam dizisi (sıradan bağımsız) değişmez.
    say = lambda t: sorted(re.findall(r"\w", t))
    assert say(sonuc) == say(md)
    assert M.onar(sonuc) == sonuc
    return sonuc


@pytest.mark.parametrize("ara", [SEKIL, TABLO, "Таблица 2.1\n\n" + TABLO,
                                 TABLO + "\n\nПримечание. Масса дана без воды.\n\n" + TABLO])
def test_kucuk_harfle_suren_cumle(ara):
    sonuc = _onar(ON + "Вода подается к стенке камеры", ara, "насоса долго и работает.")
    assert "к стенке камеры насоса долго" in sonuc
    assert sonuc.index("насоса долго") < sonuc.index(ara.split("\n")[0], sonuc.index("Вода подается"))


@pytest.mark.parametrize("sol,sag,beklenen", [
    # uzun tireyle kesilmiş uç
    (ON + "По оси отложена масса, а по другой оси—", "давление воды и работа.", "оси— давление воды"),
    # matematik + virgülle kesilmiş uç
    (ON + "Работа зависит от величины $\\phi_a$ ,", "давление воды мало.", "$\\phi_a$ , давление воды"),
    # cümle ortasındaki noktalı kısaltma
    (ON + "Вода нужна для первого, второго и т. д.", "насоса на стенде.", "и т. д. насоса"),
    # simgeyle başlayan ama düzyazı olan ilk yarı, heceleme tiresi
    ("$\\Phi$ РГ. " + ON + "Вода подается с помощью дав-", "ления воды.", "дав-ления воды"),
    # belgede geçmeyen sözcük, virgülden sonra
    (ON + "Вода идет к точке 3 (рис. 2.1),", "лежашей на стенде.", "(рис. 2.1), лежашей"),
    # noktalı virgülle süren cümle
    (ON + "На первом стенде установлен насос А, его масса 12 кг;", "на втором стоит насос Б.",
     "12 кг; на втором стоит"),
    # ayraç, tırnak, matematik, sayı ve kısaltmayla süren cümle
    (ON + "Насосы делят на водяные", "(центробежные) и другие насосы.", "водяные (центробежные)"),
    (ON + "Насос работает долго, если нет", "«внутреннего» давления.", "нет «внутреннего»"),
    (ON + "Работа зависит от отношения длины к диаметру", " $l_c/d_c$ . Так, насос работает.",
     "к диаметру $l_c/d_c$ . Так"),
    (ON + "На стенде стоит насос с массой", "690 т, показанный на рисунке.", "с массой 690 т, показанный"),
    (ON + "Перемещение воды от точек", "1, 2, 3 приводит к работе насоса.", "от точек 1, 2, 3 приводит"),
    (ON + "Давление воды в условиях", "ТНА определяется работой.", "в условиях ТНА определяется"),
])
def test_kesilmis_uclar_sekille(sol, sag, beklenen):
    assert beklenen in _onar(sol, SEKIL, sag)


def test_matematik_simgeli_lejant_ara_bloktur():
    ara = (SEKIL + ":\n\na—с углом $2\\alpha=30$ ;  $\\delta$ —с углом $2\\alpha=14$")
    sonuc = _onar(ON + "Вода подается к стенке", ara, "насоса долго.")
    assert "к стенке насоса долго." in sonuc


@pytest.mark.parametrize("sol,ara,sag", [
    # kapanmış cümle
    (ON + "Вода подается к стенке камеры.", SEKIL, "(центробежные) насосы стоят рядом."),
    # yeni paragraf büyük harfle başlar
    (ON + "Вода подается к стенке камеры", SEKIL, "Другой насос стоит рядом."),
    # iki noktayla açılmış sıralama: ayrı maddeler
    (ON + "На стенде стоят насосы: водяной насос с массой 12 кг;", SEKIL, "другой насос с массой 15 кг."),
    # tablonun noktasız adı cümle yarısı değildir
    ("Масса насоса и давление воды на стенде", TABLO, "работает долго."),
    # lejant ve değişken tanımı devam değildir
    (ON + "Вода подается к стенке камеры", SEKIL, "а — насос; б — стенд; в — вода"),
    (ON + "Вода подается к стенке камеры", SEKIL, "$m$ — масса насоса."),
    # iki rakamlı madde numarası / yıl devam değildir
    (ON + "Вода подается к стенке камеры", SEKIL, "1936 год был хорошим."),
])
def test_birlesmeyenler(sol, ara, sag):
    sonuc = _onar(sol, ara, sag)
    assert sol in sonuc.split("\n") and sag in sonuc.split("\n")


def test_float_yoksa_yeni_olcutler_uygulanmaz():
    sol, sag = ON + "Насосы делят на водяные", "(центробежные) и другие насосы."
    sonuc, _ = M.onar_rapor(f"{GOVDE}\n\n{sol}\n\n{sag}\n\nДругой насос стоит. {GOVDE}")
    assert sol in sonuc.split("\n") and sag in sonuc.split("\n")
