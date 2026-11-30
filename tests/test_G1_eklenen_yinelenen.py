# -*- coding: utf-8 -*-
"""Kayıpsızlık kapısının öbür yönü: çeviride olup kaynakta olmayan içerik.

* İki kez yazılmış paragraf ya da liste maddesi (iki yol).
* Kaynakta karşılığı olmayan paragraf (yalnız yerel model yolu: elle çeviri
  kipinde çevirmen paragrafı böler, taramanın düşürdüğü metni geri getirir).
* Kaynağın hiçbir yerinde geçmeyen sayı taşıyan, cümle sayısı artmış satır
  (iki yol).

Her kanıt kaynakla karşılaştırılır: kaynak da yineliyorsa, sayı kaynakta
başka yerde geçiyorsa ya da yalnız yazım dönüşümüyse (saat, onyıl) bulgu
yoktur. Bütün metinler sentetiktir (``tests/fakes/b2_belge.py`` üstüne).
"""
from __future__ import annotations

import pytest

from latex_pipeline.qc_engine import LOSS_ADDED, QCEngine, _LossContext
from tests.fakes import b2_belge

IKI_YOL = pytest.mark.parametrize("elle", [False, True],
                                  ids=["yerel", "elle"])

EN_P = ("The ferryman keeps a tally of every crossing on a knotted cord. "
        "Each knot stands for one cart, and a red thread marks the carts "
        "that paid in grain.")
TR_P = ("Salcı her geçişin çetelesini düğümlü bir ipte tutar. Her düğüm bir "
        "arabayı gösterir; kırmızı bir iplik ise tahılla ödeme yapan "
        "arabaları işaretler.")
EN_LISTE = ("\\begin{itemize}\n"
            "  \\item The cord is renewed at the first frost of the year.\n"
            "  \\item The old cords are stored in the loft of the toll house.\n"
            "  \\item Nobody but the ferryman may untie a knot.\n"
            "\\end{itemize}")
TR_LISTE = ("\\begin{itemize}\n"
            "  \\item İp, yılın ilk kırağısında yenilenir.\n"
            "  \\item Eski ipler geçiş ücreti evinin tavan arasında saklanır.\n"
            "  \\item Düğümü salcıdan başkası çözemez.\n"
            "\\end{itemize}")
UYDURMA = ("Bu yüzden konunun ayrıntılı biçimde ele alınması, okurun sonraki "
           "bölümleri çok daha kolay kavramasını sağlayacaktır.")


def _belge(en_bloklar, tr_bloklar):
    en, tr = b2_belge.belge(3)
    en_b, tr_b = b2_belge.bloklar(en), b2_belge.bloklar(tr)
    en_b[2:2] = list(en_bloklar)
    tr_b[2:2] = list(tr_bloklar)
    return b2_belge.birlestir(en_b), b2_belge.birlestir(tr_b)


def _eklenen(en_bloklar, tr_bloklar, elle):
    en, tr = _belge(en_bloklar, tr_bloklar)
    rep = QCEngine().analyze(tr, en, manual_translation=elle)
    return rep, [i for i in rep.losses if i.loss_kind == LOSS_ADDED]


class TestYinelenenIcerik:
    @IKI_YOL
    def test_temiz_ceviri(self, elle):
        rep, _ek = _eklenen([EN_P, EN_LISTE], [TR_P, TR_LISTE], elle)
        assert not rep.losses

    @IKI_YOL
    def test_iki_kez_yazilan_paragraf(self, elle):
        rep, ek = _eklenen([EN_P], [TR_P, TR_P], elle)
        assert len(ek) == 1 and "Yinelenen" in ek[0].message

    @IKI_YOL
    def test_bos_satirsiz_iki_kez_yazilan_paragraf(self, elle):
        # Yerel yolda aynı paragrafın uzunluk fazlası da ayrıca yazılabilir.
        rep, ek = _eklenen([EN_P], [TR_P + "\n" + TR_P], elle)
        assert [i for i in ek if "Yinelenen" in i.message]

    @IKI_YOL
    def test_iki_kez_yazilan_liste_maddesi(self, elle):
        madde = "  \\item Eski ipler geçiş ücreti evinin tavan arasında saklanır.\n"
        rep, ek = _eklenen([EN_LISTE], [TR_LISTE.replace(madde, madde + madde)],
                           elle)
        assert len(ek) == 1 and "Yinelenen" in ek[0].message

    @IKI_YOL
    def test_noktalama_ve_bosluk_farkiyla_yineleme(self, elle):
        ikinci = TR_P.replace("; kırmızı", " ;  kırmızı").rstrip(".") + " ."
        rep, ek = _eklenen([EN_P], [TR_P, ikinci], elle)
        assert len(ek) == 1

    @IKI_YOL
    def test_kaynakta_da_yinelenen_satir_kayip_degil(self, elle):
        # Kaynakçada aynı künye iki kez (ayrı numarayla) geçiyor.
        en = ("\\begin{itemize}\n"
              "  \\item 14. A. Miller, The tally cords of the lower ferry, River Press\n"
              "  \\item 15. A. Miller, The tally cords of the lower ferry, River Press\n"
              "\\end{itemize}")
        tr = ("\\begin{itemize}\n"
              "  \\item[14.] A. Miller, The tally cords of the lower ferry, River Press\n"
              "  \\item[15.] A. Miller, The tally cords of the lower ferry, River Press\n"
              "\\end{itemize}")
        rep, ek = _eklenen([en], [tr], elle)
        assert not ek

    @IKI_YOL
    def test_kisa_satir_yinelemesi_kayip_degil(self, elle):
        # İki farklı kısa kaynak satırı aynı Türkçeye çevrilebilir.
        rep, ek = _eklenen(["We obtain the following.", EN_P, "This yields the following."],
                           ["Şunu elde ederiz.", TR_P, "Şunu elde ederiz."], elle)
        assert not ek


class TestEklenenParagraf:
    def test_yerel_yolda_araya_eklenen_paragraf(self):
        rep, ek = _eklenen([EN_P], [TR_P, UYDURMA], False)
        assert len(ek) == 1 and "karşılığı olmayan paragraf" in ek[0].message

    def test_yerel_yolda_bos_satirsiz_govdede_eklenen_satir(self):
        en = "The crossing takes a quarter of an hour in calm weather.\n" + EN_P
        tr = ("Sakin havada geçiş çeyrek saat sürer.\n" + TR_P + "\n" + UYDURMA)
        rep, ek = _eklenen([en], [tr], False)
        assert len(ek) == 1 and "karşılığı olmayan paragraf" in ek[0].message

    def test_elle_kipte_bolunen_paragraf_kayip_degil(self):
        # Çevirmen uzun paragrafı ikiye bölebilir; taramanın düşürdüğü metni
        # kaynak PDF'ten geri de getirebilir: elle kipte kanıt değildir.
        rep, ek = _eklenen([EN_P], [TR_P, UYDURMA], True)
        assert not ek

    def test_display_komsusu_devam_metni_kayip_degil(self):
        # Türkçe söz dizimi yüklemi denklemin ardına taşır; kaynakta
        # karşılığı olmayan kısa devam paragrafı ekleme değildir.
        en = ["The toll for a loaded cart follows from the weight and the "
              "season, as the next relation shows.",
              "\\[\nT = k w + s\n\\]"]
        tr = ["Yüklü bir arabanın geçiş ücreti, ağırlık ile mevsimden",
              "\\[\nT = k w + s\n\\]",
              "bağıntısının gösterdiği biçimde ve salcının her yıl ilkbaharda "
              "yeniden belirlediği katsayılarla birlikte elde edilir."]
        rep, ek = _eklenen(en, tr, False)
        assert not ek

    def test_satir_birimleri(self):
        ctx = _LossContext(("a b c d e f g h i j.\n" * 3).split("\n"),
                           ("a b c d e f g h i j.\n" * 3).split("\n"))
        ciftler, fazlalar = ctx.line_units()
        assert [(a, b) for a, b, _x, _y in ciftler] == [(1, 1), (2, 2), (3, 3)]
        assert fazlalar == []


class TestEklenenSayi:
    EK = " Bu yöntem ilk kez 1687 yılında aşağı geçitte denenmiştir."

    @IKI_YOL
    def test_kaynakta_olmayan_sayili_cumle(self, elle):
        rep, ek = _eklenen([EN_P], [TR_P + self.EK], elle)
        assert len(ek) == 1 and "1687" in ek[0].message

    @IKI_YOL
    def test_sayi_kaynakta_baska_yerde_geciyorsa_kayip_degil(self, elle):
        en2 = "The lower ferry was first mentioned in 1687."
        tr2 = "Aşağı geçitten ilk kez 1687 yılında söz edilir."
        rep, ek = _eklenen([EN_P, en2], [TR_P + self.EK, tr2], elle)
        assert not ek

    @IKI_YOL
    def test_cumle_bolme_tek_basina_kayip_degil(self, elle):
        tr = TR_P.replace("gösterir; kırmızı bir iplik ise",
                          "gösterir. Kırmızı bir iplik ise")
        rep, ek = _eklenen([EN_P], [tr], elle)
        assert not ek

    @IKI_YOL
    def test_saat_ve_onyil_yazimi_kayip_degil(self, elle):
        en = ("The last ferry left at 5pm in the twenties, and the ferryman "
              "then walked home along the dyke with his lantern.")
        tr = ("1920'li yıllarda son sal 17.00'de kalkardı. Salcı sonra "
              "feneriyle set boyunca evine yürürdü.")
        rep, ek = _eklenen([en], [tr], elle)
        assert not ek
