# -*- coding: utf-8 -*-
"""C3 kalem 3 (2026-11-11): kayıp kapısının kaçırdığı yapı kaybı.

Olgu (saklı bir yerel model koşusu): bir tanım paragrafında kaynakta üç
``(\\textit{…})`` açıklaması vardı, kitaba giren çeviride iki; kayıp
denetimi "kayıp bulunmadı" dedi. Paragraf düzeyinde biçim komutu (italik,
kalın) ve parantez içi açıklama sayılmıyordu.

Kural: hizalı paragrafta kaynağın italik/kalın komutu ya da parantez içi
açıklaması çeviride eksikse ve eksik komşu paragraflarla birlikte
sayıldığında da kapanmıyorsa (taşınmamışsa) kayıptır
(``LOSS_STRUCTURE``). Kısaltma italiği (``\\textit{i.e.}``) ve rakamlı
parantez ("(see Fig. 1.9)") sayılmaz (çeviride biçimleri meşru olarak
değişir; bkz. ``retranslator.latex_yapi_sayimi``).

Bütün metinler sentetik (``tests/fakes/b2_belge.py`` üstüne).
"""
from __future__ import annotations

import pytest

from latex_pipeline.qc_engine import LOSS_STRUCTURE, QCEngine
from tests.fakes import b2_belge

EN_PARA = (
    "A lantern is the set of points P such that the ratio of their "
    "distance r from a given point F (\\textit{beacon}) to their distance d "
    "from a given wall a (\\textit{baseline}) is a positive constant e "
    "(\\textit{glow}), so the keeper can always find it (see Fig. 4.2).")
TR_PARA = (
    "Bir fener, verilen bir F noktasına (\\textit{işaret}) olan uzaklıkları "
    "r ile verilen bir a duvarına (\\textit{taban çizgisi}) olan uzaklıkları "
    "d arasındaki oranın pozitif bir e sabiti (\\textit{parıltı}) olduğu P "
    "noktalarının kümesidir; bu yüzden bekçi onu her zaman bulabilir "
    "(bkz. Şek. 4.2).")
TR_PARA_EKSIK = TR_PARA.replace(" (\\textit{taban çizgisi})", "")
EN_KALIN = ("The \\textbf{keeper} of the northern tower wrote that the "
            "\\textbf{lamp} must be cleaned before every evening bell.")
TR_KALIN = ("Kuzey kulesinin \\textbf{bekçisi}, \\textbf{lambanın} her "
            "akşam çanından önce temizlenmesi gerektiğini yazdı.")


def _belge(tr_para: str, en_para: str = EN_PARA, tr_kalin: str = TR_KALIN,
           sonraki_tr: str = ""):
    en, tr = b2_belge.belge(3)
    en_b, tr_b = b2_belge.bloklar(en), b2_belge.bloklar(tr)
    en_b[2:2] = [en_para, EN_KALIN]
    tr_b[2:2] = [tr_para, tr_kalin]
    if sonraki_tr:
        tr_b[3] = tr_b[3] + " " + sonraki_tr
    return b2_belge.birlestir(en_b), b2_belge.birlestir(tr_b)


def _yapi_kayiplari(en: str, tr: str, manual: bool = False):
    rep = QCEngine().analyze(tr, en, manual_translation=manual)
    return rep, [i for i in rep.losses if i.loss_kind == LOSS_STRUCTURE]


class TestYerelYol:
    def test_temiz_ceviri_kayip_yok(self):
        en, tr = _belge(TR_PARA)
        rep, kayip = _yapi_kayiplari(en, tr)
        assert kayip == []
        assert not rep.loss_gate_failed

    def test_eksik_parantez_ici_italik_kayiptir(self):
        en, tr = _belge(TR_PARA_EKSIK)
        rep, kayip = _yapi_kayiplari(en, tr)
        assert len(kayip) == 1
        k = kayip[0]
        assert "italik 1" in k.message and "parantez 1" in k.message
        assert tr.split("\n")[k.line_num - 1].startswith("Bir fener")
        assert en.split("\n")[k.source_line - 1].startswith("A lantern")
        assert rep.loss_gate_failed
        assert rep.score < 90

    def test_eksik_kalin_kayiptir(self):
        en, tr = _belge(TR_PARA, tr_kalin=TR_KALIN.replace(
            "\\textbf{lambanın}", "lambanın"))
        _rep, kayip = _yapi_kayiplari(en, tr)
        assert len(kayip) == 1 and "kalın 1" in kayip[0].message

    def test_komsu_paragrafa_tasinan_yapi_kayip_degil(self):
        # Açıklama bir sonraki paragrafa taşınmış (metin kaymış): pencere
        # dengesi kapanır.
        en, tr = _belge(TR_PARA_EKSIK,
                        sonraki_tr="(\\textit{taban çizgisi})")
        _rep, kayip = _yapi_kayiplari(en, tr)
        assert kayip == []

    def test_kisaltma_italigi_ve_rakamli_parantez_sayilmaz(self):
        en_para = EN_PARA.replace(
            "so the keeper", "(\\textit{i.e.} the light) so the keeper")
        tr_para = TR_PARA.replace("(bkz. Şek. 4.2)", "Şek. 4.2'de")
        tr_para = tr_para.replace("bu yüzden bekçi",
                                  "yani ışık; bu yüzden bekçi")
        # "(\textit{i.e.} the light)" -> ", yani ışık": kısaltmayla başlayan
        # parantez Türkçede ara söze döner; "(see Fig. 4.2)" -> "Şek. 4.2'de".
        en, tr = _belge(tr_para, en_para=en_para)
        _rep, kayip = _yapi_kayiplari(en, tr)
        assert kayip == []

    def test_simge_italigi_matematige_donerse_kayip_degil(self):
        # Metin kipindeki tek harf/simge italiği ("\textit{t}") boru hattında
        # matematiğe sarılır: içerik yerinde.
        en_para = EN_PARA.replace("so the keeper", "so after \\textit{t} "
                                  "seconds the keeper")
        tr_para = TR_PARA.replace("bu yüzden bekçi", "bu yüzden $t$ saniye "
                                  "sonra bekçi")
        en, tr = _belge(tr_para, en_para=en_para)
        _rep, kayip = _yapi_kayiplari(en, tr)
        assert kayip == []

    def test_kod_adi_tasiyan_parantez_yeniden_kurulabilir(self):
        en_para = EN_PARA.replace("so the keeper", "(called \\texttt{lampd}) "
                                  "so the keeper")
        tr_para = TR_PARA.replace("bu yüzden bekçi", "\\texttt{lampd} adlı; "
                                  "bu yüzden bekçi")
        en, tr = _belge(tr_para, en_para=en_para)
        _rep, kayip = _yapi_kayiplari(en, tr)
        assert kayip == []

    def test_fazla_yapi_kayip_degil(self):
        en, tr = _belge(TR_PARA.replace("kümesidir", "(\\textit{küme})"
                                        " kümesidir"))
        _rep, kayip = _yapi_kayiplari(en, tr)
        assert kayip == []


class TestRaporVeYol:
    def test_yerel_yolda_rapor_bolumunde_gorunur(self):
        en, tr = _belge(TR_PARA_EKSIK)
        rep, kayip = _yapi_kayiplari(en, tr)
        assert len(kayip) == 1
        assert LOSS_STRUCTURE in rep.loss_summary()
        assert LOSS_STRUCTURE in rep.loss_counts()

    def test_tex_yolunda_sayilmaz(self):
        # TeX yolunda çevirmen (insan ya da asistan) vurguyu ve ara sözü
        # serbestçe yeniden kurar; satır içi formül gibi bu sinyal de yalnız
        # yerel model yolunda kanıttır.
        en, tr = _belge(TR_PARA_EKSIK)
        _rep, kayip = _yapi_kayiplari(en, tr, manual=True)
        assert kayip == []

    def test_uzun_ara_soz_virgulle_kurulursa_kayip_degil(self):
        en_para = EN_PARA.replace("so the keeper",
                                  "(at least approximately) so the keeper")
        tr_para = TR_PARA.replace("bu yüzden bekçi",
                                  "en azından yaklaşık olarak; bu yüzden bekçi")
        en, tr = _belge(tr_para, en_para=en_para)
        _rep, kayip = _yapi_kayiplari(en, tr)
        assert kayip == []
