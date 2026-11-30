# -*- coding: utf-8 -*-
"""Kayıp onarımının zamanlaması (``latex_pipeline.kayip_onarim``).

Süre bütçesi tek pahalı paragrafta tükenmemeli: denemeler turlara dağıtılır
(önce bütün uygun hedeflere birinci bölme, sonra onarılamayanlara ikincisi,
sonra üçüncüsü), tur içinde kısa kaynaklı hedef önce gelir, bütçe uygun hedef
sayısıyla ölçeklenir ve bir tavanla sınırlanır, her model çağrısından önce
denetlenir.

Model yok: çevirmen ``tests/fakes`` altındaki sahte motordur; saat sahtedir
(``kayip_onarim.time`` yerine çağrı başına ilerleyen sahte nesne). Bütün
metinler sentetiktir (``tests/fakes/b2_belge.py`` üstüne).
"""
from __future__ import annotations

from types import SimpleNamespace
from typing import Callable, Dict, List, Tuple

import pytest

from latex_pipeline import kayip_onarim
from latex_pipeline.qc_engine import QCEngine
from tests.fakes import b2_belge
from tests.fakes.c3_sahte_motor import SahteYapiMotoru

# İki cümlelik paragraf; parantez içi kısaltması düşmüş çeviri kayıplıdır.
EN_BEKCI = ("The keepers of the northern (NTL) lantern meet every winter in "
            "the old customs house by the quay. They compare the logbooks of "
            "the season and agree on the repairs for spring.")
EN_B1, EN_B2 = EN_BEKCI.split(". ", 1)
EN_B1 += "."
TR_BEKCI = ("Kuzey (NTL) fenerinin bekçileri her kış rıhtımın yanındaki eski "
            "gümrük binasında toplanır. Mevsimin seyir defterlerini "
            "karşılaştırır ve ilkbahar onarımları üzerinde anlaşırlar.")
TR_B1, TR_B2 = TR_BEKCI.split(". ", 1)
TR_B1 += "."
TR_BEKCI_KAYIPLI = TR_BEKCI.replace(" (NTL)", "")

# Aynı uzunlukta ikinci paragraf (tur içi eşitlikte belge sırası).
EN_GUNEY = EN_BEKCI.replace("northern (NTL)", "southern (STL)")
TR_GUNEY = TR_BEKCI.replace("Kuzey (NTL)", "Güney (STL)")
TR_GUNEY_KAYIPLI = TR_GUNEY.replace(" (STL)", "")

# Üç cümlelik uzun paragraf (üç bölme de farklı plan üretir).
EN_L1 = ("The harbour pilots of the eastern channel (EPC) keep a record of "
         "every vessel that enters the bay after sunset.")
EN_L2 = ("Their record lists the draught of the vessel, the name of the "
         "master and the hour of the tide.")
EN_L3 = ("At the end of each month the record is copied into the great "
         "register of the port authority.")
EN_LIMAN = " ".join([EN_L1, EN_L2, EN_L3])
TR_L1 = ("Doğu kanalının liman kılavuzları (EPC), gün batımından sonra koya "
         "giren her geminin kaydını tutar.")
TR_L1_KAYIPLI = TR_L1.replace(" (EPC)", "")
TR_L2 = "Kayıtta geminin su çekimi, kaptanın adı ve gelgitin saati yer alır."
TR_L3 = "Her ayın sonunda kayıt, liman idaresinin büyük siciline geçirilir."
TR_LIMAN = " ".join([TR_L1, TR_L2, TR_L3])
TR_LIMAN_KAYIPLI = " ".join([TR_L1_KAYIPLI, TR_L2, TR_L3])

# Tek cümlelik kısa paragraf; düşen satır içi formül kayıptır.
EN_FORMUL = ("Here $h_{7}$ is the height of the tower and $r_{7}$ its radius "
             "at the base, both measured with the same chain.")
TR_FORMUL = ("Burada $h_{7}$ kulenin yüksekliği, $r_{7}$ ise tabandaki "
             "yarıçapıdır; ikisi de aynı zincirle ölçülür.")
TR_FORMUL_KAYIPLI = TR_FORMUL.replace("$h_{7}$ ", "")

# Sözlükler: bütün paragraf her zaman kayıplı çevrilir; cümle cümle çeviri
# doğrudur (ikinci bölmede onarılır) ya da (``_KALICI``) yine kayıplıdır.
_BEKCI_CUMLE = {EN_BEKCI: TR_BEKCI_KAYIPLI, EN_B1: TR_B1, EN_B2: TR_B2}
_LIMAN_CUMLE = {EN_LIMAN: TR_LIMAN_KAYIPLI, EN_L1: TR_L1, EN_L2: TR_L2,
                EN_L3: TR_L3}
_LIMAN_KALICI = {EN_LIMAN: TR_LIMAN_KAYIPLI, EN_L1: TR_L1_KAYIPLI,
                 EN_L2: TR_L2, EN_L3: TR_L3,
                 EN_L1 + " " + EN_L2: TR_L1_KAYIPLI + " " + TR_L2}

# Kayıplı paragrafların konacağı blok yerleri (``b2_belge.belge(3)``):
# hiçbiri display formüle komşu değil.
_YER_A, _YER_B, _YER_C = 2, 12, 14
# İki display formülün arası (komşu paragraf onarılmaz, uygun hedef değil).
_YER_DISPLAY = 6


def _duz(metin: str) -> str:
    return " ".join(metin.split())


def _belge(ciftler: List[Tuple[int, str, str]]) -> Tuple[str, str]:
    """Sentetik belgeye ``(blok yeri, kaynak, çeviri)`` çiftlerini ekle."""
    en, tr = b2_belge.belge(3)
    en_b, tr_b = b2_belge.bloklar(en), b2_belge.bloklar(tr)
    for yer, e, t in sorted(ciftler, key=lambda c: -c[0]):
        en_b[yer:yer] = [e]
        tr_b[yer:yer] = [t]
    return b2_belge.birlestir(en_b), b2_belge.birlestir(tr_b)


def _analiz(en: str):
    motor = QCEngine()
    return lambda govde: motor.analyze(govde, en, manual_translation=False)


class _Saat:
    def __init__(self) -> None:
        self.t = 0.0

    def monotonic(self) -> float:
        return self.t


class _SaatliMotor(SahteYapiMotoru):
    """Her çağrı sahte saati ``maliyet(metin)`` saniye ilerletir."""

    def __init__(self, sozluk: Dict[str, str], saat: _Saat,
                 maliyet: Callable[[str], float] = lambda m: 1.0) -> None:
        super().__init__(sozluk)
        self.saat = saat
        self.maliyet = maliyet
        self.zamanlar: List[float] = []

    def _safe_translate(self, metin: str) -> str:
        self.zamanlar.append(self.saat.t)
        sonuc = super()._safe_translate(metin)
        self.saat.t += self.maliyet(metin)
        return sonuc


@pytest.fixture
def saat(monkeypatch) -> _Saat:
    s = _Saat()
    monkeypatch.setattr(kayip_onarim, "time", s)
    return s


def _onar(en: str, tr: str, cevirmen, analiz=None):
    return kayip_onarim.onar(tr, en, translator=cevirmen,
                             analiz=analiz or _analiz(en), source_lang="en")


def _paragraf(rapor, tr: str, ceviri_paragrafi: str) -> dict:
    sira = tr.split("\n").index(ceviri_paragrafi) + 1
    bulunan = [p for p in rapor.paragraflar if p["ceviri"][0] == sira]
    assert len(bulunan) == 1, rapor.paragraflar
    return bulunan[0]


def _liman_mi(metin: str) -> bool:
    return any(_duz(c) in _duz(metin) for c in (EN_L1, EN_L2, EN_L3))


class TestTurDagitimi:
    def test_ikinci_bolme_birinci_turdan_sonra_gelir(self, saat):
        # İki hedef de ikinci bölmede (cümle cümle) onarılır. Birinci turda
        # ikisi de bütün paragraf olarak denenir; cümle çağrıları ancak
        # ondan sonra başlar.
        en, tr = _belge([(_YER_A, EN_LIMAN, TR_LIMAN_KAYIPLI),
                         (_YER_B, EN_BEKCI, TR_BEKCI_KAYIPLI)])
        motor = _SaatliMotor({**_BEKCI_CUMLE, **_LIMAN_CUMLE}, saat)
        rapor = _onar(en, tr, motor)
        cagrilar = [_duz(c) for c in motor.cagrilar]
        tam = [cagrilar.index(_duz(EN_BEKCI)), cagrilar.index(_duz(EN_LIMAN))]
        cumle = [i for i, c in enumerate(cagrilar)
                 if c not in (_duz(EN_BEKCI), _duz(EN_LIMAN))]
        assert cumle and max(tam) < min(cumle)
        assert rapor.onarilan == 2 and rapor.kalan == 0 and rapor.denenen == 2
        for kayipli in (TR_LIMAN_KAYIPLI, TR_BEKCI_KAYIPLI):
            p = _paragraf(rapor, tr, kayipli)
            assert p["durum"] == "onarıldı"
            assert p["deneme"] == 2 and p["strateji"] == "cumle"
        assert TR_LIMAN in rapor.govde and TR_BEKCI in rapor.govde

    def test_hedef_bir_turda_tek_bolme_alir_ve_tekrar_etmez(self, saat):
        # Onarılamayan üç cümlelik hedef üç farklı bölmeyle denenir (her
        # turda bir); tek cümlelik hedefin ikinci ve üçüncü bölmesi
        # birincisiyle aynı plandır, yeniden denenmez.
        en, tr = _belge([(_YER_A, EN_LIMAN, TR_LIMAN_KAYIPLI),
                         (_YER_C, EN_FORMUL, TR_FORMUL_KAYIPLI)])
        motor = _SaatliMotor({**_LIMAN_KALICI, EN_FORMUL: TR_FORMUL_KAYIPLI},
                             saat)
        rapor = _onar(en, tr, motor)
        assert [_duz(c) for c in motor.cagrilar].count(_duz(EN_FORMUL)) == 1
        p_formul = _paragraf(rapor, tr, TR_FORMUL_KAYIPLI)
        assert p_formul["durum"] == "kaldı" and p_formul["deneme"] == 1
        assert "eski çeviriyle aynı" in p_formul["sorun"]
        p_liman = _paragraf(rapor, tr, TR_LIMAN_KAYIPLI)
        assert p_liman["durum"] == "kaldı"
        assert p_liman["deneme"] == kayip_onarim.KAYIP_ONARIM_DENEME == 3
        assert p_liman["sorun"]
        assert not rapor.degisti and rapor.govde == tr
        assert rapor.kalan == 2 and rapor.onarilan == 0 and not rapor.durdu


class TestTurIciSira:
    def test_kisa_kaynak_once_ayrinti_belge_sirasinda(self, saat):
        en, tr = _belge([(_YER_A, EN_LIMAN, TR_LIMAN_KAYIPLI),
                         (_YER_B, EN_BEKCI, TR_BEKCI_KAYIPLI),
                         (_YER_C, EN_FORMUL, TR_FORMUL_KAYIPLI)])
        motor = _SaatliMotor({EN_LIMAN: TR_LIMAN, EN_BEKCI: TR_BEKCI,
                              EN_FORMUL: TR_FORMUL}, saat)
        rapor = _onar(en, tr, motor)
        assert [_duz(c) for c in motor.cagrilar] == [
            _duz(EN_FORMUL), _duz(EN_BEKCI), _duz(EN_LIMAN)]
        assert rapor.onarilan == 3
        # Okur için: ayrıntı ve paragraf kaydı belge sırasında.
        satirlar = [int(a.split("L", 1)[1].split("-", 1)[0])
                    for a in rapor.ayrinti if a.startswith("çeviri L")]
        assert len(satirlar) == 3 and satirlar == sorted(satirlar)
        assert [p["ceviri"][0] for p in rapor.paragraflar] == satirlar

    @pytest.mark.parametrize("once_gelen", ["kuzey", "guney"])
    def test_esit_boyda_belge_sirasi(self, saat, once_gelen):
        assert len(EN_BEKCI) == len(EN_GUNEY)
        ciftler = [(EN_BEKCI, TR_BEKCI_KAYIPLI), (EN_GUNEY, TR_GUNEY_KAYIPLI)]
        if once_gelen == "guney":
            ciftler.reverse()
        en, tr = _belge([(_YER_A,) + ciftler[0], (_YER_B,) + ciftler[1]])
        motor = _SaatliMotor({EN_BEKCI: TR_BEKCI, EN_GUNEY: TR_GUNEY}, saat)
        rapor = _onar(en, tr, motor)
        assert [_duz(c) for c in motor.cagrilar] == [
            _duz(ciftler[0][0]), _duz(ciftler[1][0])]
        assert rapor.onarilan == 2


class TestSureButcesi:
    def test_butce_hedef_sayisiyla_olceklenir_ve_tavanlanir(self):
        taban = kayip_onarim.KAYIP_ONARIM_SURE_SN
        pay = kayip_onarim.KAYIP_ONARIM_SURE_HEDEF_BASI_SN
        tavan = kayip_onarim.KAYIP_ONARIM_SURE_TAVAN_SN
        assert 0 < taban < tavan and pay > 0
        assert kayip_onarim._sure_butcesi(0) == taban
        assert kayip_onarim._sure_butcesi(1) == taban + pay
        assert kayip_onarim._sure_butcesi(3) == taban + 3 * pay
        assert kayip_onarim._sure_butcesi(10_000) == tavan

    def test_uygun_hedef_sayisi_atlanani_saymaz(self, saat, monkeypatch):
        # Tek uygun hedef (her çağrısı 100 sn, onarılamaz) + display formüle
        # komşu (denenmeyen) bir kayıplı paragraf: bütçe yalnız uygun hedefle
        # hesaplanır (300 + 60 = 360 sn; ikisi sayılsaydı 420). Üçüncü
        # bölmenin ilk çağrısı t=400'de bütçeye takılır.
        monkeypatch.setattr(kayip_onarim, "KAYIP_ONARIM_SURE_SN", 300.0)
        monkeypatch.setattr(kayip_onarim, "KAYIP_ONARIM_SURE_HEDEF_BASI_SN", 60.0)
        monkeypatch.setattr(kayip_onarim, "KAYIP_ONARIM_SURE_TAVAN_SN", 900.0)
        en, tr = _belge([(_YER_A, EN_LIMAN, TR_LIMAN_KAYIPLI),
                         (_YER_DISPLAY, EN_BEKCI, TR_BEKCI_KAYIPLI)])
        motor = _SaatliMotor(_LIMAN_KALICI, saat, lambda m: 100.0)
        rapor = _onar(en, tr, motor)
        assert rapor.durdu == "süre bütçesi doldu (360 sn)"
        assert max(motor.zamanlar) < 360.0
        p_display = _paragraf(rapor, tr, TR_BEKCI_KAYIPLI)
        assert p_display["durum"] == "atlandı"
        assert "display formüle komşu" in p_display["sorun"]
        p_liman = _paragraf(rapor, tr, TR_LIMAN_KAYIPLI)
        assert p_liman["durum"] == "kaldı" and p_liman["deneme"] == 2

    def test_tavan_uygulanir(self, saat, monkeypatch):
        monkeypatch.setattr(kayip_onarim, "KAYIP_ONARIM_SURE_TAVAN_SN", 150.0)
        en, tr = _belge([(_YER_A, EN_LIMAN, TR_LIMAN_KAYIPLI)])
        motor = _SaatliMotor(_LIMAN_KALICI, saat, lambda m: 100.0)
        rapor = _onar(en, tr, motor)
        assert rapor.durdu == "süre bütçesi doldu (150 sn)"
        assert max(motor.zamanlar) < 150.0

    def test_butce_dolunca_kalanlar_atlandi_yazilir(self, saat, monkeypatch):
        # İki uygun hedef, bütçe 100 sn. Kısa hedef önce: onarılır ama
        # 120 sn sürer; uzun hedef hiç denenmez.
        monkeypatch.setattr(kayip_onarim, "KAYIP_ONARIM_SURE_SN", 0.0)
        monkeypatch.setattr(kayip_onarim, "KAYIP_ONARIM_SURE_HEDEF_BASI_SN", 50.0)
        en, tr = _belge([(_YER_A, EN_LIMAN, TR_LIMAN_KAYIPLI),
                         (_YER_C, EN_FORMUL, TR_FORMUL_KAYIPLI)])
        motor = _SaatliMotor({EN_LIMAN: TR_LIMAN, EN_FORMUL: TR_FORMUL}, saat,
                             lambda m: 120.0)
        rapor = _onar(en, tr, motor)
        assert [_duz(c) for c in motor.cagrilar] == [_duz(EN_FORMUL)]
        assert rapor.durdu == "süre bütçesi doldu (100 sn)"
        p_liman = _paragraf(rapor, tr, TR_LIMAN_KAYIPLI)
        assert p_liman["durum"] == "atlandı" and p_liman["deneme"] == 0
        assert p_liman["sorun"] == rapor.durdu
        assert any(a.endswith("denenmedi (süre bütçesi doldu (100 sn))")
                   for a in rapor.ayrinti)
        assert _paragraf(rapor, tr, TR_FORMUL_KAYIPLI)["durum"] == "onarıldı"
        assert rapor.onarilan == 1 and rapor.atlanan == 1 and rapor.kalan == 1
        assert rapor.degisti and TR_FORMUL in rapor.govde
        assert TR_LIMAN_KAYIPLI in rapor.govde

    def test_butce_her_cagridan_once_denetlenir(self, saat, monkeypatch):
        # Bütçe cümle cümle adayın ortasında doluyor: kalan cümleler
        # çevrilmez, yarım aday yazılmaz; hedefin önceki denemesi sayılır.
        monkeypatch.setattr(kayip_onarim, "KAYIP_ONARIM_SURE_SN", 0.0)
        monkeypatch.setattr(kayip_onarim, "KAYIP_ONARIM_SURE_HEDEF_BASI_SN", 150.0)
        en, tr = _belge([(_YER_A, EN_LIMAN, TR_LIMAN_KAYIPLI)])
        motor = _SaatliMotor(_LIMAN_CUMLE, saat, lambda m: 100.0)
        rapor = _onar(en, tr, motor)
        assert [_duz(c) for c in motor.cagrilar] == [_duz(EN_LIMAN), _duz(EN_L1)]
        assert rapor.durdu == "süre bütçesi doldu (150 sn)"
        p = _paragraf(rapor, tr, TR_LIMAN_KAYIPLI)
        assert p["durum"] == "kaldı" and p["deneme"] == 1
        assert p["sorun"] == "eski çeviriyle aynı"
        assert not rapor.degisti and rapor.govde == tr


class TestModelKullanilamiyor:
    def test_model_dusunce_tur_kesilir(self, saat):
        # Birinci turda kısa hedef denenir (onarılamaz); sıradaki hedefin
        # çağrısında arka uç düşer: tur kesilir, istisna sızmaz, kısa
        # hedefin öteki bölmeleri denenmez.
        class Dusen(_SaatliMotor):
            def _safe_translate(self, metin):
                if self.cagrilar:
                    self.cagrilar.append(metin)
                    raise RuntimeError("sahte motor: bağlantı koptu")
                return super()._safe_translate(metin)

        en, tr = _belge([(_YER_A, EN_LIMAN, TR_LIMAN_KAYIPLI),
                         (_YER_C, EN_FORMUL, TR_FORMUL_KAYIPLI)])
        motor = Dusen({EN_FORMUL: TR_FORMUL_KAYIPLI, EN_LIMAN: TR_LIMAN}, saat)
        rapor = _onar(en, tr, motor)
        assert [_duz(c) for c in motor.cagrilar] == [_duz(EN_FORMUL),
                                                       _duz(EN_LIMAN)]
        assert rapor.durdu.startswith("model kullanılamıyor")
        p_formul = _paragraf(rapor, tr, TR_FORMUL_KAYIPLI)
        assert p_formul["durum"] == "kaldı" and p_formul["deneme"] == 1
        p_liman = _paragraf(rapor, tr, TR_LIMAN_KAYIPLI)
        assert p_liman["durum"] == "atlandı" and p_liman["deneme"] == 0
        assert p_liman["sorun"].startswith("model kullanılamıyor")
        assert rapor.denenen == 1 and rapor.atlanan == 1 and rapor.kalan == 2
        assert not rapor.degisti and rapor.govde == tr


class TestGeriAlma:
    def test_tam_analizde_kayip_artarsa_hepsi_geri_alinir(self, saat):
        # Farklı turlarda onarılan iki hedef; tur sonu tam analiz kayıp
        # sayısının arttığını bildirir: bütün değişiklik geri alınır.
        en, tr = _belge([(_YER_A, EN_LIMAN, TR_LIMAN_KAYIPLI),
                         (_YER_B, EN_BEKCI, TR_BEKCI_KAYIPLI)])
        gercek = _analiz(en)
        cagri: List[str] = []

        def analiz(govde):
            rep = gercek(govde)
            cagri.append(govde)
            if len(cagri) == 1:
                return rep
            fazla = [SimpleNamespace(loss_kind="paragraf")] * 3
            return SimpleNamespace(issues=list(rep.issues) + fazla)

        motor = _SaatliMotor({**_LIMAN_CUMLE, EN_BEKCI: TR_BEKCI}, saat)
        rapor = _onar(en, tr, motor, analiz=analiz)
        assert len(cagri) == 2 and cagri[1] != tr
        assert not rapor.degisti and rapor.govde == tr
        assert rapor.onarilan == 0 and rapor.kalan == 2
        assert rapor.kayip_sonra == rapor.kayip_once == 2
        assert "geri alındı" in rapor.ayrinti[-1]
