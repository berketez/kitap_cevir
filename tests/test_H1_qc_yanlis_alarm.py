# -*- coding: utf-8 -*-
"""Kayıpsızlık kapısının iki yanlış alarm sınıfı (yerel model yolu).

1. Parantez içi açıklama cümleye katılınca "biçim ya da açıklama" kaybı.
   Türkçe çeviri kısa açıklamayı çoğu kez parantezsiz kurar: "the main
   harbour (Valdora)" -> "ana liman olan Valdora", "the (constant) values"
   -> "sabit değerler". Parantez sayısı düşer ama içerik yerindedir. Kural:
   eksik sayılan parantez öğesinin içeriği çeviride parantez DIŞINDA da
   bulunuyorsa (sayıma dayalı kanıt) öğe eksikten düşer. Kanıt iki türlü:
   kimlik belirteci (kısaltma, büyük harfle başlayan ad; her kaynak dilde)
   ve İngilizce kaynakta genel sözlükteki karşılık. Kanıt yoksa eski
   davranış (kayıp). Kayıp kapısı ve yeniden çeviri kabulü aynı yardımcıyı
   kullanır.

2. Metin display matematiğin öbür yanına taşınınca paragraf kaybı ya da
   "eklenen içerik". Türkçe söz dizimi display'den sonraki yan cümleyi
   display'den önceki paragrafa taşır (ya da tersine). Taşınan parça kısa,
   komşu paragraf uzunsa komşu tek başına bandın dışına çıkmaz. Kanıt
   içerikten gelir: kısa kalan paragrafın kaynağındaki satır içi formül,
   sayı ya da özel ad belirteçleri aynı display'in öbür yanındaki çeviri
   paragrafında, o paragrafın kendi kaynağındakinden fazla duruyorsa içerik
   taşınmıştır (uzayan paragraf için tersi). Belirteç kanıtı yoksa eski
   sıkı kural kalır; gerçek kayıp kayıp vermeye devam eder.

Bütün metinler sentetiktir.
"""
from __future__ import annotations

import json

import pytest

from latex_pipeline import qc_engine
from latex_pipeline.qc_engine import (LOSS_ADDED, LOSS_PARAGRAPH,
                                      LOSS_STRUCTURE, QCEngine,
                                      latex_yapi_eksigi)
from latex_pipeline.retranslator import yeniden_ceviri_guvenlik_sorunu
from tests.fakes import b2_belge

# Sözlük testlerde sabit tutulur (genel sözlük dosyası depoda yoktur).
SAHTE_SOZLUK = {
    "constant": ("sabit", "durağan", "değişmez"),
    "ram": ("koç", "koçbaşı"),
    "definition": ("tanım", "netlik"),
    "konstanten": ("sabit",),
    "old": ("eski", "yaşlı"),
    "sailor": ("denizci", "gemici"),
}


@pytest.fixture
def sozluk(monkeypatch):
    monkeypatch.setattr(qc_engine, "_LOSS_PAREN_DICT", dict(SAHTE_SOZLUK),
                        raising=False)


@pytest.fixture
def sozluk_yok(monkeypatch):
    monkeypatch.setattr(qc_engine, "_LOSS_PAREN_DICT", {}, raising=False)


def _yapi_kaybi(kaynak: str, ceviri: str):
    return [i for i in QCEngine().paragraf_kayiplari(kaynak, ceviri)
            if i.loss_kind == LOSS_STRUCTURE]


# --- 1. parantez içi açıklama ---------------------------------------------

AD_EN = ("After the war the old northern harbour (Valdora) remained on "
         "foreign soil, while the second harbour was too small for the "
         "large grain ships.")
AD_TR = ("Savaştan sonra eski kuzey limanı olan Valdora yabancı topraklarda "
         "kaldı; ikinci liman ise büyük tahıl gemileri için fazla küçüktü.")
AD_TR_EKLI = ("Savaştan sonra eski kuzey limanı Valdora'nın yabancı "
              "topraklarda kalması, ikinci limanı büyük tahıl gemileri için "
              "fazla küçük bıraktı.")
AD_TR_DUSMUS = ("Savaştan sonra eski kuzey limanı yabancı topraklarda "
                "kaldı; ikinci liman ise büyük tahıl gemileri için fazla "
                "küçüktü.")
KISALTMA_EN = ("At this height the slow drifting lantern (SDL) sees almost "
               "half of the coast, and three such lanterns cover all of it.")
KISALTMA_TR_DUSMUS = ("Bu yükseklikte yavaş sürüklenen fener kıyının "
                      "neredeyse yarısını görür ve böyle üç fener kıyının "
                      "tamamını kapsar.")
KISALTMA_TR_EKLI = ("Bu yükseklikte yavaş sürüklenen fener, yani SDL'nin "
                    "gördüğü alan kıyının neredeyse yarısıdır ve böyle üç "
                    "fener kıyının tamamını kapsar.")
SOZ_EN = ("From the (constant) values of the flow along the channel, the "
          "miller finds the width of the lower gate.")
SOZ_TR = ("Kanal boyunca akışın sabit değerlerinden yola çıkan değirmenci, "
          "alt kapağın genişliğini bulur.")
SOZ_TR_DUSMUS = ("Kanal boyunca akışın değerlerinden yola çıkan değirmenci, "
                 "alt kapağın genişliğini bulur.")


class TestParantezKaniti:
    def test_ozel_ad_cumleye_katilinca_kayip_degil(self, sozluk_yok):
        assert _yapi_kaybi(AD_EN, AD_TR) == []
        assert _yapi_kaybi(AD_EN, AD_TR_EKLI) == []

    def test_ozel_ad_dusmusse_kayip(self, sozluk_yok):
        kayip = _yapi_kaybi(AD_EN, AD_TR_DUSMUS)
        assert len(kayip) == 1 and "parantez 1" in kayip[0].message

    def test_kisaltma_dusmusse_kayip(self, sozluk):
        # Kısaltma yalnız kimlik belirteciyle kanıtlanır (sözlüğe gidilmez).
        kayip = _yapi_kaybi(KISALTMA_EN, KISALTMA_TR_DUSMUS)
        assert len(kayip) == 1 and "(SDL)" in kayip[0].message

    def test_kisaltma_ek_alarak_kalirsa_kayip_degil(self, sozluk_yok):
        assert _yapi_kaybi(KISALTMA_EN, KISALTMA_TR_EKLI) == []

    def test_ad_kaynakta_iki_kez_ceviride_bir_kez_kayip(self, sozluk_yok):
        en = ("The harbour (Valdora) was closed in winter, and Valdora "
              "stayed empty for many years after the flood.")
        tr = ("Valdora limanı kışın kapandı ve selden sonra uzun yıllar "
              "boş kaldı.")
        assert len(_yapi_kaybi(en, tr)) == 1

    def test_sozluk_karsiligi_cumlede_kayip_degil(self, sozluk):
        assert _yapi_kaybi(SOZ_EN, SOZ_TR) == []

    def test_sozluk_karsiligi_yoksa_kayip(self, sozluk):
        assert len(_yapi_kaybi(SOZ_EN, SOZ_TR_DUSMUS)) == 1

    def test_sozluk_sayima_dayali(self, sozluk):
        # "constant" kaynakta iki kez (biri parantezde); çeviride bir
        # "sabit": açıklama düşmüştür.
        en = ("From the (constant) values and the constant width of the "
              "channel, the miller finds the flow of the lower gate.")
        tr = ("Kanalın sabit genişliğinden ve değerlerinden yola çıkan "
              "değirmenci, alt kapağın akışını bulur.")
        assert len(_yapi_kaybi(en, tr)) == 1

    def test_sozluk_yoksa_eski_davranis(self, sozluk_yok):
        assert len(_yapi_kaybi(SOZ_EN, SOZ_TR)) == 1

    def test_islev_sozcugu_kanit_degil_icerik_sozcugu_kanit(self, sozluk):
        en = ("The bright star of the northern sky points towards the old "
              "constellation of the herd (the ram) in every spring night.")
        tr = ("Kuzey göğünün parlak yıldızı her bahar gecesinde eski sürü "
              "takımyıldızı Koç'a doğru işaret eder.")
        assert _yapi_kaybi(en, tr) == []
        tr_dusmus = tr.replace("Koç'a", "kümeye")
        assert len(_yapi_kaybi(en, tr_dusmus)) == 1

    def test_iki_sozcuklu_aciklamada_her_icerik_sozcugu_gerekir(self, sozluk):
        en = "The keeper (old sailor) wrote everything down in the ledger."
        tr_tam = "Eski bir denizci olan bekçi her şeyi deftere yazdı."
        tr_yarim = "Eski bekçi her şeyi deftere yazdı."
        assert _yapi_kaybi(en, tr_tam) == []
        assert len(_yapi_kaybi(en, tr_yarim)) == 1

    def test_ingilizce_disi_kaynakta_sozluk_kullanilmaz(self, sozluk):
        en = ("Aus den (konstanten) Werten des Flusses findet der Müller "
              "die Breite des unteren Tores.")
        tr = ("Akışın sabit değerlerinden yola çıkan değirmenci alt kapağın "
              "genişliğini bulur.")
        assert len(_yapi_kaybi(en, tr)) == 1

    def test_ingilizce_disi_kaynakta_ad_kaniti_calisir(self, sozluk_yok):
        en = ("Nach dem Krieg blieb der alte Nordhafen (Valdora) auf "
              "fremdem Boden, und der zweite Hafen war zu klein.")
        tr = ("Savaştan sonra Valdora olan eski kuzey limanı yabancı "
              "topraklarda kaldı ve ikinci liman fazla küçüktü.")
        assert _yapi_kaybi(en, tr) == []

    def test_parantez_ici_italik_dogus_olgusu_kayip_kalir(self, sozluk):
        en = ("A lantern is the set of points P such that the ratio of "
              "their distance r from a given point F (\\textit{beacon}) to "
              "their distance d from a given wall a (\\textit{baseline}) is "
              "a positive constant e (\\textit{glow}), r/d = e.")
        tr = ("Bir fener, verilen bir F noktasına (\\textit{işaret}) olan "
              "uzaklıkları r ile verilen bir a duvarına olan uzaklıkları d "
              "arasındaki oranın pozitif bir e sabiti (\\textit{parıltı}) "
              "olduğu P noktalarının kümesidir, r/d = e.")
        kayip = _yapi_kaybi(en, tr)
        assert len(kayip) == 1
        assert "italik 1" in kayip[0].message
        assert "parantez 1" in kayip[0].message

    def test_yeniden_ceviri_kabulu_ayni_kaniti_kullanir(self, sozluk):
        assert yeniden_ceviri_guvenlik_sorunu(AD_EN, AD_TR) is None
        assert yeniden_ceviri_guvenlik_sorunu(SOZ_EN, SOZ_TR) is None
        sorun = yeniden_ceviri_guvenlik_sorunu(KISALTMA_EN,
                                               KISALTMA_TR_DUSMUS)
        assert sorun is not None and "parantez" in sorun
        assert latex_yapi_eksigi(SOZ_EN, SOZ_TR_DUSMUS) == {"parantez": 1}

    def test_belge_duzeyinde_kapi(self, sozluk):
        en, tr = b2_belge.belge(3)
        en_b, tr_b = b2_belge.bloklar(en), b2_belge.bloklar(tr)
        en_b[2:2] = [AD_EN, KISALTMA_EN, SOZ_EN]
        tr_b[2:2] = [AD_TR, KISALTMA_TR_DUSMUS, SOZ_TR]
        rep = QCEngine().analyze(b2_belge.birlestir(tr_b),
                                 b2_belge.birlestir(en_b),
                                 manual_translation=False)
        kayip = [i for i in rep.losses if i.loss_kind == LOSS_STRUCTURE]
        assert len(kayip) == 1 and "(SDL)" in kayip[0].message


class TestSozlukOkuma:
    def test_ilk_tek_sozcukluk_karsiliklar(self, tmp_path):
        kayitlar = [
            {"word": "lamp", "category": "General", "tr": "lamba"},
            {"word": "lamp", "category": "General", "tr": "yağ kandili"},
            {"word": "lamp", "category": "General", "tr": "lamp"},
            {"word": "lamp", "category": "General", "tr": "Kandil"},
            {"word": "lamp", "category": "General", "tr": "fener"},
            {"word": "lamp", "category": "General", "tr": "ışık"},
            {"word": "Wick", "category": "General", "tr": "fitil"},
        ]
        yol = tmp_path / "sozluk.json"
        yol.write_text("[" + ",\n".join(json.dumps(k, ensure_ascii=False)
                                         for k in kayitlar) + "]\n",
                       encoding="utf-8")
        dizin = qc_engine._loss_paren_dictionary_read(yol)
        n = qc_engine._LOSS_PAREN_DICT_SENSES
        assert dizin["lamp"] == ("lamba", "kandil", "fener", "ışık")[:n]
        assert dizin["wick"] == ("fitil",)

    def test_dosya_yoksa_ya_da_bozuksa_bos(self, tmp_path):
        assert qc_engine._loss_paren_dictionary_read(
            tmp_path / "yok.json") == {}
        bozuk = tmp_path / "bozuk.json"
        bozuk.write_text("bu bir sözlük değil\n", encoding="utf-8")
        assert qc_engine._loss_paren_dictionary_read(bozuk) == {}


# --- 2. display'in öbür yanına taşınan metin -------------------------------

ONCE_EN = ("The third balance condition requires that $\\zeta=0$. If also "
           "$\\eta=0$ one finds that $\\partial V/\\partial \\eta=0$ as "
           "well, so that only the first relation, $\\partial V/\\partial "
           "\\xi=0$, is needed to locate the rest points along the main "
           "axis. With $\\eta=\\zeta=0$ one gets")
TASINMA_DENKLEMI = ("\\[\n\\xi - (1 - \\kappa) \\frac{\\xi + \\kappa}{d_1^3} - "
           "\\kappa \\frac{\\xi - (1 - \\kappa)}{d_2^3} = 0\n\\]")
SONRA_EN = ("with $d_1 = |\\xi + \\kappa|$ and $d_2 = |1 - \\kappa - "
            "\\xi|$ for both bodies.")
ONCE_TR_TASINMIS = (
    "Üçüncü denge koşulu $\\zeta=0$ olmasını gerektirir. Ayrıca $\\eta=0$ "
    "ise $\\partial V/\\partial \\eta=0$ da bulunur; böylece ana eksen "
    "boyunca durma noktalarını bulmak için yalnız ilk bağıntı olan "
    "$\\partial V/\\partial \\xi=0$ yeterlidir. $\\eta=\\zeta=0$ ile iki "
    "cisim için $d_1 = |\\xi + \\kappa|$ ve $d_2 = |1 - \\kappa - \\xi|$ "
    "kullanılarak")
ONCE_TR_DUZ = (
    "Üçüncü denge koşulu $\\zeta=0$ olmasını gerektirir. Ayrıca $\\eta=0$ "
    "ise $\\partial V/\\partial \\eta=0$ da bulunur; böylece ana eksen "
    "boyunca durma noktalarını bulmak için yalnız ilk bağıntı olan "
    "$\\partial V/\\partial \\xi=0$ yeterlidir. $\\eta=\\zeta=0$ ile")
SONRA_TR = "elde edilir."


def _display_belgesi(once_en, denklem_en, sonra_en, once_tr, denklem_tr,
                     sonra_tr, ek_en=(), ek_tr=()):
    en, tr = b2_belge.belge(3)
    en_b, tr_b = b2_belge.bloklar(en), b2_belge.bloklar(tr)
    en_b[2:2] = [once_en, denklem_en, sonra_en, *ek_en]
    tr_b[2:2] = [once_tr, denklem_tr, sonra_tr, *ek_tr]
    return b2_belge.birlestir(en_b), b2_belge.birlestir(tr_b)


def _paragraf_bulgulari(en: str, tr: str):
    rep = QCEngine().analyze(tr, en, manual_translation=False)
    yanilgi = [i for i in rep.issues
               if i.check_name == "hallucination" and i.severity == "critical"]
    kayip = [i for i in rep.losses
             if i.loss_kind in (LOSS_PARAGRAPH, LOSS_ADDED)]
    return yanilgi, kayip


class TestDisplayTasinmasi:
    def test_yan_cumle_display_oncesine_tasinmis_kayip_degil(self):
        en, tr = _display_belgesi(ONCE_EN, TASINMA_DENKLEMI, SONRA_EN,
                                  ONCE_TR_TASINMIS, TASINMA_DENKLEMI, SONRA_TR)
        yanilgi, kayip = _paragraf_bulgulari(en, tr)
        assert yanilgi == [] and kayip == []

    def test_belirtecler_hicbir_yanda_yoksa_kayip(self):
        en, tr = _display_belgesi(ONCE_EN, TASINMA_DENKLEMI, SONRA_EN,
                                  ONCE_TR_DUZ, TASINMA_DENKLEMI, SONRA_TR)
        yanilgi, kayip = _paragraf_bulgulari(en, tr)
        assert len(yanilgi) + len(kayip) >= 1

    def test_belirtec_obur_yanin_kendi_kaynaginda_varsa_kanit_degil(self):
        # Öbür yandaki formüller o paragrafın kendi kaynağında da var:
        # fazlası yok, taşınma kanıtı yok.
        once_en = ONCE_EN + (" with $d_1 = |\\xi + \\kappa|$ and $d_2 = "
                             "|1 - \\kappa - \\xi|$")
        en, tr = _display_belgesi(once_en, TASINMA_DENKLEMI, SONRA_EN,
                                  ONCE_TR_TASINMIS, TASINMA_DENKLEMI, SONRA_TR)
        yanilgi, kayip = _paragraf_bulgulari(en, tr)
        assert len(yanilgi) + len(kayip) >= 1

    def test_belirtecin_yalniz_bir_kismi_tasinmissa_kayip(self):
        once_tr = ONCE_TR_TASINMIS.replace(
            " ve $d_2 = |1 - \\kappa - \\xi|$", "")
        en, tr = _display_belgesi(ONCE_EN, TASINMA_DENKLEMI, SONRA_EN,
                                  once_tr, TASINMA_DENKLEMI, SONRA_TR)
        yanilgi, kayip = _paragraf_bulgulari(en, tr)
        assert len(yanilgi) + len(kayip) >= 1

    def test_duz_metinde_eski_siki_kural(self):
        sonra_en = ("and the rest points then follow from the first "
                    "relation alone.")
        once_tr = ONCE_TR_DUZ + (" dinlenme noktaları yalnız ilk "
                                 "bağıntıdan çıkar ve")
        en, tr = _display_belgesi(ONCE_EN, TASINMA_DENKLEMI, sonra_en,
                                  once_tr, TASINMA_DENKLEMI, SONRA_TR)
        yanilgi, kayip = _paragraf_bulgulari(en, tr)
        assert len(yanilgi) + len(kayip) >= 1

    def test_ad_belirteci_ortam_degisen_display_sonrasina_tasinmis(self):
        once_en = ("Substituting the shifted values of the position "
                   "components into the motion law of the small body,")
        once_tr = ("Küçük cismin hareket yasasına konum bileşenlerinin "
                   "kaydırılmış değerleri yerleştirilerek,")
        denklem_en = ("\\[\n\\xi = \\xi_i + \\epsilon_\\xi\n\\]")
        sonra_en = "and evaluating the Kelvane matrix of the scalar potential"
        sonra_tr = "ve potansiyelin"
        uzun_en = ("\\[\n\\epsilon_{\\xi}'' - 2\\epsilon_{\\eta}' = "
                   "\\frac{\\partial^{2} V}{\\partial \\xi^{2}} "
                   "\\epsilon_{\\xi} + \\frac{\\partial^{2} V}{\\partial \\xi "
                   "\\partial \\eta} \\epsilon_{\\eta} "
                   "\\epsilon_{\\eta}'' + 2\\epsilon_{\\xi}' = "
                   "\\frac{\\partial^{2} V}{\\partial \\xi \\partial \\eta} "
                   "\\epsilon_{\\xi} + \\frac{\\partial^{2} V}{\\partial "
                   "\\eta^{2}} \\epsilon_{\\eta}\n\\]")
        uzun_tr = ("\\begin{multline*}\n\\epsilon_{\\xi}'' - "
                   "2\\epsilon_{\\eta}' = \\frac{\\partial^{2} V}{\\partial "
                   "\\xi^{2}} \\epsilon_{\\xi} + \\frac{\\partial^{2} V}"
                   "{\\partial \\xi \\partial \\eta} \\epsilon_{\\eta} "
                   "\\epsilon_{\\eta}'' \\\\\n+ 2\\epsilon_{\\xi}' = "
                   "\\frac{\\partial^{2} V}{\\partial \\xi \\partial \\eta} "
                   "\\epsilon_{\\xi} + \\frac{\\partial^{2} V}{\\partial "
                   "\\eta^{2}} \\epsilon_{\\eta}\n\\end{multline*}")
        sonraki_en = "The eigenvalues of the symmetric kelvane matrix are"
        sonraki_tr = ("Kelvane matrisinin hesaplanması; simetrik Kelvane "
                      "matrisinin özdeğerleri")
        en, tr = _display_belgesi(
            once_en, denklem_en, sonra_en, once_tr, denklem_en, sonra_tr,
            ek_en=(uzun_en, sonraki_en), ek_tr=(uzun_tr, sonraki_tr))
        yanilgi, kayip = _paragraf_bulgulari(en, tr)
        assert yanilgi == [] and kayip == []
        # Ad öbür yanda yoksa kayıp kalır.
        en2, tr2 = _display_belgesi(
            once_en, denklem_en, sonra_en, once_tr, denklem_en, sonra_tr,
            ek_en=(uzun_en, sonraki_en),
            ek_tr=(uzun_tr, "Simetrik matrisin hesaplanan özdeğerleri"))
        yanilgi, kayip = _paragraf_bulgulari(en2, tr2)
        assert len(yanilgi) + len(kayip) >= 1


UZUN_ONCE_EN = "where the coordinate conversion matrix is simply obtained,"
UZUN_DENKLEM = ("\\[\n\\bm{T}_{UU'} = \\bm{T}_3(\\Theta) = \\left[ "
                "\\begin{array}{ccc} \\cos \\Theta & \\sin \\Theta & 0 \\\\ "
                "-\\sin \\Theta & \\cos \\Theta & 0 \\\\ 0 & 0 & 1 "
                "\\end{array} \\right]\n\\]")
UZUN_SONRA_EN = (
    "since $\\hat{u}_3 = \\hat{u}_3'$ are normal to the first and second "
    "unit vectors of both frames and the inner products $\\hat{u}_1 \\cdot "
    "\\hat{u}_1' = \\hat{u}_2 \\cdot \\hat{u}_2' = \\cos \\Theta$. Finally, "
    "the angle between $\\hat{u}_1'$ and $\\hat{u}_2$ is $\\pi/2 - "
    "\\Theta$, and $\\cos(\\pi/2 - \\Theta) = \\sin \\Theta$ holds for the "
    "last entry of the second row. The same matrix is used again for the "
    "third rotation, with the angle measured in the new plane.")
UZUN_ONCE_TR = (
    "Burada koordinat dönüşüm matrisi, her iki çerçevenin birinci ve ikinci "
    "birim vektörlerine $\\hat{u}_3 = \\hat{u}_3'$ ve $\\hat{u}_1 \\cdot "
    "\\hat{u}_1' = \\hat{u}_2 \\cdot \\hat{u}_2' = \\cos \\Theta$ iç "
    "çarpımları nedeniyle dik oldukları için")
# Model display'den sonraki formülleri de yinelemiş (öbür yanda da duruyor);
# yineleme kayıp değildir, buradaki ölçünün konusu da değildir.
UZUN_SONRA_TR = (
    "şeklinde $\\hat{u}_3 = \\hat{u}_3'$ ve $\\hat{u}_1 \\cdot \\hat{u}_1' = "
    "\\hat{u}_2 \\cdot \\hat{u}_2' = \\cos \\Theta$ ile kolayca elde edilir. "
    "Son olarak, $\\hat{u}_1'$ ile $\\hat{u}_2$ arasındaki açı $\\pi/2 - "
    "\\Theta$ olup, ikinci satırın son öğesi için $\\cos(\\pi/2 - \\Theta) "
    "= \\sin \\Theta$ bağıntısı her zaman geçerlidir. Aynı matris üçüncü "
    "dönmede, açı yeni düzlemde ölçülerek yeniden kullanılır.")


class TestDisplayOncesiUzama:
    def test_display_sonrasindan_gelen_icerik_eklenen_degil(self):
        en, tr = _display_belgesi(UZUN_ONCE_EN, UZUN_DENKLEM, UZUN_SONRA_EN,
                                  UZUN_ONCE_TR, UZUN_DENKLEM, UZUN_SONRA_TR)
        yanilgi, kayip = _paragraf_bulgulari(en, tr)
        assert yanilgi == [] and kayip == []

    def test_obur_yanda_olmayan_formul_eklenmisse_kalir(self):
        once_tr = UZUN_ONCE_TR + (" ve $\\hat{w}_9 = \\lambda_{77}$ "
                                  "bağıntısıyla birlikte kurulan dönüşüm")
        en, tr = _display_belgesi(UZUN_ONCE_EN, UZUN_DENKLEM, UZUN_SONRA_EN,
                                  once_tr, UZUN_DENKLEM, UZUN_SONRA_TR)
        yanilgi, kayip = _paragraf_bulgulari(en, tr)
        assert len(yanilgi) + len(kayip) >= 1

    def test_belirtecsiz_duz_metin_eklenmisse_kalir(self):
        once_tr = ("Burada koordinat dönüşüm matrisi, bütün çerçevelerde ve "
                   "bütün durumlarda her zaman aynı biçimde, hiçbir ek "
                   "varsayım gerektirmeden, kolayca ve doğrudan, el ile "
                   "hesap yapmaya gerek kalmadan, okurun ayrıca "
                   "denetlemesine gerek olmadan elde edilir ve")
        en, tr = _display_belgesi(UZUN_ONCE_EN, UZUN_DENKLEM, UZUN_SONRA_EN,
                                  once_tr, UZUN_DENKLEM, UZUN_SONRA_TR)
        yanilgi, kayip = _paragraf_bulgulari(en, tr)
        assert len(yanilgi) + len(kayip) >= 1
