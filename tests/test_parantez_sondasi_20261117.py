# -*- coding: utf-8 -*-
"""Kayıpsızlık kapısı: cümleye katılan kısa parantez açıklamasının model
sondasıyla kanıtlanması.

Genel İngilizce-Türkçe sözlük paketli uygulamada yoktur. "the (constant)
values" -> "sabit değerler" gibi parantezi kalkmış ama içeriği yerinde duran
açıklama orada yalnız model sondasıyla kanıtlanabilir: açıklamanın içi
modele tek başına çevirtilir, karşılığı çeviri bölgesinde aranır. Sonda
yalnız kanıt ekler; gerçek düşme kayıp kalır.
"""
import gc

import pytest

from latex_pipeline import kayip_onarim as K
from latex_pipeline import qc_engine as Q
from latex_pipeline.retranslator import YAPI_PARANTEZ


@pytest.fixture(autouse=True)
def _sozluksuz(monkeypatch):
    """Kullanıcı ortamı: genel sözlük yok, sonda testin kurduğu."""
    monkeypatch.setattr(Q, "_LOSS_PAREN_DICT", {})
    Q.parantez_sondasi_kur(None)
    yield
    Q.parantez_sondasi_kur(None)


def _sonda(harita, cagrilar=None):
    def _f(metin):
        if cagrilar is not None:
            cagrilar.append(metin)
        return harita.get(metin, "")
    return _f


SONDA_KAYNAK = ("From the (constant) values of energy and momentum, the orbit "
          "parameters follow directly.")
SONDA_CEVIRI = ("Enerji ve momentumun sabit değerlerinden yörünge parametreleri "
          "doğrudan elde edilir.")


def _parantez_eksigi(kaynak, ceviri):
    return Q.latex_yapi_eksigi(kaynak, ceviri).get(YAPI_PARANTEZ, 0)


def test_sondasiz_ve_sozluksuz_eski_davranis():
    assert _parantez_eksigi(SONDA_KAYNAK, SONDA_CEVIRI) == 1


def test_sonda_cumleye_katilan_icerigi_bulur():
    Q.parantez_sondasi_kur(_sonda({"constant": "sabit"}))
    assert _parantez_eksigi(SONDA_KAYNAK, SONDA_CEVIRI) == 0
    assert Q.parantez_sondasi_sayaclari() == {"cagri": 1, "kanit": 1}


def test_gercek_dusme_kayip_kalir():
    Q.parantez_sondasi_kur(_sonda({"constant": "sabit"}))
    ceviri = ("Enerji ve momentumun değerlerinden yörünge parametreleri "
              "doğrudan elde edilir.")
    assert _parantez_eksigi(SONDA_KAYNAK, ceviri) == 1


def test_kanit_sayima_dayali():
    kaynak = ("The constant term and the (constant) values of energy are "
              "given in the table.")
    ceviri = "Sabit terim ve enerjinin değerleri tabloda verilir."
    Q.parantez_sondasi_kur(_sonda({"constant": "sabit"}))
    assert _parantez_eksigi(kaynak, ceviri) == 1


def test_kisaltma_sondalanmaz():
    kaynak = "This geostationary (GEO) satellite sees half of the surface."
    ceviri = "Bu jeostasyoner uydu geometrik olarak yüzeyin yarısını görür."
    cagrilar = []
    Q.parantez_sondasi_kur(_sonda({"GEO": "GEO"}, cagrilar))
    assert _parantez_eksigi(kaynak, ceviri) == 1
    assert cagrilar == []


def test_yazimi_degisen_ozel_ad_bulunur():
    kaynak = "The program left the old launch site (Valdora) abroad."
    ceviri = "Program eski fırlatma üssü olan Valdorra'yı yurt dışında bıraktı."
    Q.parantez_sondasi_kur(_sonda({"Valdora": "Valdorra"}))
    assert _parantez_eksigi(kaynak, ceviri) == 0


def test_iki_sozcuklu_aciklama_butun_icerik_aranir():
    kaynak = "Table 6.1: Planetary spheres of influence (Laplace definition)"
    ceviri = "Tablo 6.1: Laplace tanımına göre gezegensel etki alanları"
    Q.parantez_sondasi_kur(_sonda({"Laplace definition": "Laplace tanımı"}))
    assert _parantez_eksigi(kaynak, ceviri) == 0
    # Karşılığın bir parçası çeviride yoksa kanıt yok.
    ceviri_eksik = "Tablo 6.1: Laplace'a göre gezegensel etki alanları"
    assert _parantez_eksigi(kaynak, ceviri_eksik) == 1


def test_sonda_hatasi_kaybi_gizlemez():
    def _bozuk(metin):
        raise RuntimeError("model düştü")
    Q.parantez_sondasi_kur(_bozuk)
    assert _parantez_eksigi(SONDA_KAYNAK, SONDA_CEVIRI) == 1


def test_bos_ya_da_kaynak_dilde_sonda_cevabi_kanit_degil():
    Q.parantez_sondasi_kur(_sonda({"constant": "constant"}))
    assert _parantez_eksigi(SONDA_KAYNAK, SONDA_CEVIRI) == 1
    Q.parantez_sondasi_kur(_sonda({}))
    assert _parantez_eksigi(SONDA_KAYNAK, SONDA_CEVIRI) == 1


def test_onbellek_ve_tavan(monkeypatch):
    cagrilar = []
    Q.parantez_sondasi_kur(_sonda({"constant": "sabit"}, cagrilar))
    for _ in range(3):
        assert _parantez_eksigi(SONDA_KAYNAK, SONDA_CEVIRI) == 0
    assert cagrilar == ["constant"]
    assert Q.parantez_sondasi_sayaclari() == {"cagri": 1, "kanit": 1}
    monkeypatch.setattr(Q, "_LOSS_PAREN_PROBE_MAX", 0)
    Q.parantez_sondasi_kur(_sonda({"constant": "sabit"}, cagrilar))
    assert _parantez_eksigi(SONDA_KAYNAK, SONDA_CEVIRI) == 1
    assert cagrilar == ["constant"]


def test_paragraf_denetimi_de_sondayi_kullanir():
    motor = Q.QCEngine()
    assert any(i.loss_kind == Q.LOSS_STRUCTURE
               for i in motor.paragraf_kayiplari(SONDA_KAYNAK, SONDA_CEVIRI))
    Q.parantez_sondasi_kur(_sonda({"constant": "sabit"}))
    assert not any(i.loss_kind == Q.LOSS_STRUCTURE
                   for i in motor.paragraf_kayiplari(SONDA_KAYNAK, SONDA_CEVIRI))


class _SahteCevirmen:
    def __init__(self, harita):
        self.harita = harita
        self.cagri = 0

    def _safe_translate(self, metin):
        self.cagri += 1
        return self.harita.get(metin, metin)


def test_onarim_sondasi_cevirmenin_tekli_yolunu_kullanir():
    cevirmen = _SahteCevirmen({"constant": "sabit"})
    sonda = K.parantez_sondasi(cevirmen)
    assert sonda("constant") == "sabit" and cevirmen.cagri == 1


def test_onarim_sondasi_cevirmeni_bellekte_tutmaz():
    cevirmen = _SahteCevirmen({"constant": "sabit"})
    sonda = K.parantez_sondasi(cevirmen)
    del cevirmen
    gc.collect()
    assert sonda("constant") == ""


def test_onarim_sondasi_hatada_bos_doner():
    class _Bozuk:
        def _safe_translate(self, metin):
            raise RuntimeError("arka uç yok")
    bozuk = _Bozuk()
    assert K.parantez_sondasi(bozuk)("constant") == ""


def test_cevirmen_yoksa_sonda_yok():
    assert K.parantez_sondasi(None) is None
    assert K.parantez_sondasi(object()) is None
