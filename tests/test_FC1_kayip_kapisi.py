# -*- coding: utf-8 -*-
"""Kayıpsızlık kapısının yanlış alarmları ve paragraf düzeyinde kayıp denetimi.

* Bitişik satır içi formül ("$\\beta$${}_{K7}$"): sanitizer metin kipindeki
  Yunan harfini matematiğe sardığında, ardından gelen alt indis formülüyle
  bitişik iki satır içi formül oluşur. Kayıp denetimi bu çifti ayrıştırıp
  ikisini de görmelidir; gerçekten düşen formül yine kayıp sayılır.
* Parantez içi açıklama: kaynaktaki bir iki sözcüklük terim parantezi
  Türkçede üç sözcük olabilir; çeviride parantezin VARLIĞI sayılır.
  Parantezin gerçekten düşmesi yine kayıptır.

Bütün metinler sentetik (``tests/fakes/b2_belge.py`` üstüne).
"""
from __future__ import annotations

from latex_pipeline.qc_engine import (LOSS_FORMULA, LOSS_STRUCTURE, QCEngine,
                                      _loss_inline_tokens, _loss_math_stream,
                                      _loss_number_tokens,
                                      _loss_sentence_count)
from tests.fakes import b2_belge

# -- bitişik satır içi formül ------------------------------------------------

EN_BITISIK = (
    "The bearing β${}_{K7}$ of the lantern at $t_{3}$ is measured from the "
    "northern wall of the harbour. The angle μ${}_{4}$ has the same sign as "
    "the slope ω${}_{2}$ whenever the tide is rising.")
# Sanitizer'ın ürettiği biçim: Yunan harfi matematiğe sarılmış, alt indis
# formülüyle bitişik.
TR_BITISIK = (
    "$t_{3}$ anında fenerin $\\beta$${}_{K7}$ kerterizi limanın kuzey "
    "duvarından ölçülür. Gelgit yükselirken $\\mu$${}_{4}$ açısı, "
    "$\\omega$${}_{2}$ eğimiyle aynı işarete sahiptir.")


def _belge(en_para: str, tr_para: str):
    en, tr = b2_belge.belge(3)
    en_b, tr_b = b2_belge.bloklar(en), b2_belge.bloklar(tr)
    en_b[2:2] = [en_para]
    tr_b[2:2] = [tr_para]
    return b2_belge.birlestir(en_b), b2_belge.birlestir(tr_b)


def _kayiplar(en: str, tr: str, tur: str):
    rep = QCEngine().analyze(tr, en, manual_translation=False)
    return rep, [i for i in rep.losses if i.loss_kind == tur]


class TestBitisikSatirIciFormul:
    def test_bitisik_cift_ayrisir(self):
        assert _loss_inline_tokens("a $\\alpha$${}_{G0}$ b $t$") == [
            "\\alpha", "_{G0}", "t"]

    def test_duzyazi_formul_sanilmaz(self):
        akis = _loss_math_stream(TR_BITISIK)
        assert "anında" not in akis and "kerterizi" not in akis
        assert "_{K7}" in akis and "_{4}" in akis and "_{2}" in akis

    def test_satir_basi_display_ve_tek_dolar_degismez(self):
        # Satır ortasındaki "$$...$$" display'dir (satır içi değil), kaçışlı
        # dolar formül açmaz, kapanmayan "$" satır sonunda bırakılır.
        assert _loss_inline_tokens("x $$a+b$$ y $c_1$") == ["c_1"]
        assert _loss_inline_tokens("fiyat \\$5 ve $k$ değeri") == ["k"]
        assert _loss_inline_tokens("açık $a kalır\nsonra $b$") == ["b"]
        assert _loss_inline_tokens("bir \\(x^2\\) ve $y$") == ["x^2", "y"]

    def test_bitisik_ciftte_sayilar_ve_cumleler_yerinde(self):
        metin = "$\\alpha$${}_{1}$ açısı 1687 yılında ölçüldü. Sonra $t$ geldi."
        assert "1687" in _loss_number_tokens(metin)
        assert _loss_sentence_count(metin) == 2

    def test_dogru_ceviride_formul_kaybi_yok(self):
        en, tr = _belge(EN_BITISIK, TR_BITISIK)
        rep, kayip = _kayiplar(en, tr, LOSS_FORMULA)
        assert kayip == []
        assert not rep.loss_gate_failed

    def test_gercekten_dusen_formul_yakalanir(self):
        # Karşıt olgu: "${}_{4}$" çeviride hiç yok.
        tr_eksik = TR_BITISIK.replace("$\\mu$${}_{4}$", "$\\mu$")
        en, tr = _belge(EN_BITISIK, tr_eksik)
        _rep, kayip = _kayiplar(en, tr, LOSS_FORMULA)
        assert len(kayip) == 1
        assert "_{4}" in kayip[0].message


# -- parantez içi açıklama ---------------------------------------------------

EN_PARANTEZ = (
    "A second keeper (night watchman), who walks the full length of the "
    "pier, reports to the harbour master before dawn. The lamps on the three "
    "towers along the breakwater (outer beacons) are lit at dusk.")
# Doğru çeviri: iki sözcüklük terimler Türkçede üç sözcük.
TR_PARANTEZ = (
    "İskelenin tüm boyunca yürüyen ikinci bir bekçi (gece nöbet bekçisi), "
    "şafaktan önce liman başkanına rapor verir. Dalgakıran boyunca uzanan üç "
    "kuledeki lambalar (dış işaret fenerleri) alacakaranlıkta yakılır.")


class TestParantezIciAciklama:
    def test_turkcede_uzayan_parantez_kayip_degil(self):
        en, tr = _belge(EN_PARANTEZ, TR_PARANTEZ)
        rep, kayip = _kayiplar(en, tr, LOSS_STRUCTURE)
        assert kayip == []
        assert not rep.loss_gate_failed

    def test_gercekten_dusen_parantez_yakalanir(self):
        # Karşıt olgu: "(dış işaret fenerleri)" çeviride yok.
        tr_eksik = TR_PARANTEZ.replace(" (dış işaret fenerleri)", "")
        en, tr = _belge(EN_PARANTEZ, tr_eksik)
        _rep, kayip = _kayiplar(en, tr, LOSS_STRUCTURE)
        assert len(kayip) == 1
        assert "parantez 1" in kayip[0].message

    def test_kisaltma_parantezi_duserse_yakalanir(self):
        en_para = ("The keepers of this northern (NTL) lantern meet every "
                   "winter in the old customs house by the quay.")
        tr_para = ("Bu kuzey fenerinin bekçileri her kış rıhtımın yanındaki "
                   "eski gümrük binasında toplanır.")
        en, tr = _belge(en_para, tr_para)
        _rep, kayip = _kayiplar(en, tr, LOSS_STRUCTURE)
        assert len(kayip) == 1

    def test_uzun_ara_soz_kisa_terimin_yerini_tutmaz(self):
        # Kaynakta hem kısa terim parantezi hem uzun ara söz var; çeviri kısa
        # terimi düşürüp uzun ara sözü parantezde bırakmış: kayıp.
        en_para = ("The northern (NTL) lantern is lit every evening (at least "
                   "in the dark months of the year) by the second keeper.")
        tr_para = ("Kuzey feneri her akşam (en azından yılın karanlık "
                   "aylarında) ikinci bekçi tarafından yakılır.")
        en, tr = _belge(en_para, tr_para)
        _rep, kayip = _kayiplar(en, tr, LOSS_STRUCTURE)
        assert len(kayip) == 1

    def test_ceviri_yani_sozcuk_siniri_olmadan_sayilir(self):
        from latex_pipeline.qc_engine import (latex_yapi_eksigi,
                                              latex_yapi_sayimi_iki_yan)
        sayim = latex_yapi_sayimi_iki_yan(
            "bir model (sınırlı itiş manevrası) ve (bkz. Şekil 2) ile "
            "(\\textit{odak}) ve (s) ve $f(x)$")
        # Rakamlı, kısa ve matematik içi parantez sayılmaz.
        assert sayim["parantez"] == 1
        assert sayim["uzun parantez"] == 1
        assert sayim["italik"] == 1
        assert latex_yapi_eksigi("a (finite-thrust maneuver) b",
                                 "a (sınırlı itiş manevrası) b") == {}
        assert latex_yapi_eksigi("a (finite-thrust maneuver) b",
                                 "a sınırlı itiş manevrası b") == {
                                     "parantez": 1}
        # Kaynakta da uzun olan ara söz kısa terimin yerini tutmaz.
        assert latex_yapi_eksigi(
            "x (NTL) y (at least in the dark months) z",
            "x y (en azından karanlık aylarda) z") == {"parantez": 1}

    def test_turkce_kisaltmali_uzun_parantez_acik_kapatmaz(self):
        # Kaynakta Latince kısaltmalı parantez sayılmaz; çevirideki Türkçe
        # karşılığı ("(örneğin, …)") da uzun parantez olarak açık kapatmaz.
        from latex_pipeline.qc_engine import latex_yapi_eksigi
        assert latex_yapi_eksigi(
            "x (NTL) y (e.g. the pull of the far moon) z",
            "x y (örneğin, uzak ayın kütleçekimsel çekimi) z") == {
                "parantez": 1}
        # Kısa sayım değişmez: biçimli kısa parantez sayılır.
        assert latex_yapi_eksigi("x (the \\textit{inner beacon}) y",
                                 "x (yani \\textit{iç fener}) y") == {}


# -- özel ad denetimi --------------------------------------------------------

def _ad_belgesi(adlar):
    """Kısa belge: her ad kaynakta iki kez geçer, çeviride karşılığıyla."""
    en = ["\\chapter{Foundations of the Harbour}"]
    tr = ["\\chapter{Limanın Temelleri}"]
    for ad_en, ad_tr in adlar:
        en.append(f"The pilots learned the {ad_en} in their first winter. "
                  f"Later every keeper applied the {ad_en} to the tides.")
        tr.append(f"Kılavuzlar {ad_tr} kavramını ilk kışlarında öğrendi. "
                  f"Sonra her bekçi {ad_tr} kavramını gelgitlere uyguladı.")
    return "\n\n".join(en) + "\n", "\n\n".join(tr) + "\n"


class TestOzelAd:
    ADLAR = [("Law of Tidal Balance", "Gelgit Dengesi Yasası"),
             ("Theory of Harbour Currents", "Liman Akıntıları Kuramı"),
             ("Guild of Lantern Keepers", "Fener Bekçileri Loncası")]

    def test_cevrilen_ad_obegi_bulgu_degil(self):
        en, tr = _ad_belgesi(self.ADLAR)
        rep = QCEngine().analyze(tr, en, manual_translation=False)
        assert [i for i in rep.issues
                if i.check_name == "name_ref_corruption"] == []
        assert rep.score >= 90

    def test_bozulan_kisi_adi_yakalanir(self):
        # Kişi adı taneciği ("von") taşıyan ad denetlenmeye devam eder.
        en, tr = _ad_belgesi([("Arvid von Halberg", "Arvid von Halberg")])
        rep = QCEngine().analyze(tr, en, manual_translation=False)
        assert [i for i in rep.issues
                if i.check_name == "name_ref_corruption"] == []
        tr_bozuk = tr.replace("Arvid von Halberg", "Arfit fon Halberk")
        rep = QCEngine().analyze(tr_bozuk, en, manual_translation=False)
        bulgu = [i for i in rep.issues if i.check_name == "name_ref_corruption"]
        assert len(bulgu) == 1 and bulgu[0].severity == "high"
