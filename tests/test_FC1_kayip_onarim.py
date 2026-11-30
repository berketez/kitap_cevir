# -*- coding: utf-8 -*-
"""Kayıp onarımı (``latex_pipeline.kayip_onarim``): kayıpsızlık denetiminin
bulduğu kaybı yeniden çeviriyle giderme.

Model yok: çevirmen ``tests/fakes`` altındaki sahte motorlardır (iki profil:
yalnız çeviriyi döndüren ve çeviriyi saran / not ekleyen ya da parantezi
yine atlayan). Bütün metinler sentetik (``tests/fakes/b2_belge.py`` üstüne).

Sınananlar: yer kayıp denetiminin hizalamasından gelir (satır kayması
onarımı başka paragrafa yazdırmaz), aday ancak paragraf çifti kayıp
denetimini geçerse yazılır, onarılamayan kayıp olduğu gibi kalır (kod içerik
eklemez), model hatası turu keser ama istisna sızmaz, bütçe uyulur.
"""
from __future__ import annotations

import contextlib

import pytest

from latex_pipeline import kayip_onarim
from latex_pipeline.qc_engine import LOSS_FORMULA, LOSS_STRUCTURE, QCEngine
from tests.fakes import b2_belge
from tests.fakes.b2_sahte_cevirmen import SahteCevirmen
from tests.fakes.c3_sahte_motor import SahteYapiMotoru

EN_BEKCI = ("The keepers of the northern (NTL) lantern meet every winter in "
           "the old customs house by the quay. They compare the logbooks of "
           "the season and agree on the repairs for spring.")
EN_S1, EN_S2 = EN_BEKCI.split(". ", 1)
EN_S1 += "."
TR_BEKCI = ("Kuzey (NTL) fenerinin bekçileri her kış rıhtımın yanındaki eski "
           "gümrük binasında toplanır. Mevsimin seyir defterlerini "
           "karşılaştırır ve ilkbahar onarımları üzerinde anlaşırlar.")
TR_S1, TR_S2 = TR_BEKCI.split(". ", 1)
TR_S1 += "."
TR_KAYIPLI = TR_BEKCI.replace(" (NTL)", "")

EN_FORMUL = ("Here $h_{7}$ is the height of the tower and $r_{7}$ its radius "
             "at the base, both measured with the same chain.")
TR_FORMUL = ("Burada $h_{7}$ kulenin yüksekliği, $r_{7}$ ise tabandaki "
             "yarıçapıdır; ikisi de aynı zincirle ölçülür.")
TR_FORMUL_KAYIPLI = TR_FORMUL.replace("$h_{7}$ ", "")


def _belge(tr_para: str = TR_KAYIPLI, en_para: str = EN_BEKCI,
           kayma: bool = False, yer: int = 2):
    """Sentetik belgeye bir paragraf çifti ekle (varsayılan yer: ilk
    paragrafla ilk alt başlık arası; display formüle komşu değil)."""
    en, tr = b2_belge.belge(3)
    en_b, tr_b = b2_belge.bloklar(en), b2_belge.bloklar(tr)
    en_b[yer:yer] = [en_para]
    tr_b[yer:yer] = [tr_para]
    if kayma:
        # Çeviride eklenen paragraftan önce fazladan boş satırlar: satır
        # numaraları kaynaktan kayar, paragraf hizası aynı kalır.
        tr_b[0] = tr_b[0] + "\n"
        tr_b[1] = "\n" + tr_b[1]
    return b2_belge.birlestir(en_b), b2_belge.birlestir(tr_b)


def _analiz(en: str):
    motor = QCEngine()
    return lambda govde: motor.analyze(govde, en, manual_translation=False)


def _onar(en: str, tr: str, cevirmen, **kw):
    return kayip_onarim.onar(tr, en, translator=cevirmen, analiz=_analiz(en),
                             source_lang="en", **kw)


class TestYer:
    def test_kayip_bulgusu_hizalama_araligini_tasir(self):
        en, tr = _belge(kayma=True)
        rep = QCEngine().analyze(tr, en, manual_translation=False)
        kayip = [i for i in rep.losses if i.loss_kind == LOSS_STRUCTURE]
        assert len(kayip) == 1
        k = kayip[0]
        en_satirlar, tr_satirlar = en.split("\n"), tr.split("\n")
        assert en_satirlar[k.source_span[0] - 1:k.source_span[1]] == [EN_BEKCI]
        assert tr_satirlar[k.target_span[0] - 1:k.target_span[1]] == [TR_KAYIPLI]
        assert k.source_span != k.target_span   # satırlar kaymış


class TestOnarim:
    @pytest.mark.parametrize("profil", ["hymt", "sohbet"])
    def test_parantez_kaybi_onarilir(self, profil):
        en, tr = _belge()
        motor = SahteYapiMotoru({EN_BEKCI: TR_BEKCI}, profil=profil)
        rapor = _onar(en, tr, motor)
        assert rapor.degisti and rapor.onarilan == 1 and rapor.kalan == 0
        assert TR_BEKCI in rapor.govde
        assert rapor.kayip_once == 1 and rapor.kayip_sonra == 0
        son = QCEngine().analyze(rapor.govde, en, manual_translation=False)
        assert not son.loss_gate_failed
        # Yalnız kayıplı paragraf değişti.
        assert rapor.govde == tr.replace(TR_KAYIPLI, TR_BEKCI)

    def test_satir_kaymasinda_dogru_paragrafa_yazar(self):
        en, tr = _belge(kayma=True)
        rapor = _onar(en, tr, SahteYapiMotoru({EN_BEKCI: TR_BEKCI}))
        assert rapor.onarilan == 1
        assert rapor.govde == tr.replace(TR_KAYIPLI, TR_BEKCI)

    def test_formul_kaybi_onarilir(self):
        en, tr = _belge(TR_FORMUL_KAYIPLI, EN_FORMUL)
        rep = QCEngine().analyze(tr, en, manual_translation=False)
        assert [i.loss_kind for i in rep.losses] == [LOSS_FORMULA]
        motor = SahteCevirmen({EN_FORMUL: TR_FORMUL})
        rapor = _onar(en, tr, motor)
        assert rapor.onarilan == 1
        assert rapor.govde == tr.replace(TR_FORMUL_KAYIPLI, TR_FORMUL)

    def test_ikinci_bolme_denenir(self):
        # Bütün paragraf yine kayıplı çevriliyor; cümle cümle çeviri doğru.
        en, tr = _belge()
        motor = SahteYapiMotoru({EN_BEKCI: TR_KAYIPLI, EN_S1: TR_S1,
                                 EN_S2: TR_S2})
        rapor = _onar(en, tr, motor)
        assert rapor.onarilan == 1
        assert rapor.paragraflar[0]["deneme"] == 2
        assert rapor.paragraflar[0]["strateji"] == "cumle"
        assert TR_BEKCI in rapor.govde


class TestReddedilenAday:
    def _degismedi(self, rapor, tr):
        assert not rapor.degisti and rapor.govde == tr
        assert rapor.onarilan == 0 and rapor.kalan == 1

    def test_parantezi_yine_atlayan_model(self):
        en, tr = _belge()
        motor = SahteYapiMotoru({EN_BEKCI: TR_BEKCI, EN_S1: TR_S1, EN_S2: TR_S2},
                                davranis="yapi_dusur")
        rapor = _onar(en, tr, motor)
        self._degismedi(rapor, tr)
        assert "kayıp sürüyor" in rapor.ayrinti[0]
        # Bütçe: paragraf başına en çok KAYIP_ONARIM_DENEME deneme.
        assert rapor.paragraflar[0]["deneme"] <= kayip_onarim.KAYIP_ONARIM_DENEME

    @pytest.mark.parametrize("davranis", ["not", "on_soz", "yanki"])
    def test_not_on_soz_ve_yanki_kabul_edilmez(self, davranis):
        en, tr = _belge()
        motor = SahteCevirmen({EN_BEKCI: TR_BEKCI, EN_S1: TR_S1, EN_S2: TR_S2},
                              profil="sohbet", davranis=davranis)
        rapor = _onar(en, tr, motor)
        self._degismedi(rapor, tr)

    def test_model_hatasi_turu_keser_istisna_sizmaz(self):
        en, tr = _belge()
        motor = SahteCevirmen({EN_BEKCI: TR_BEKCI}, davranis="hata")
        rapor = _onar(en, tr, motor)
        assert not rapor.degisti and rapor.govde == tr
        assert rapor.durdu.startswith("model kullanılamıyor")
        assert rapor.denenen == 0 and rapor.atlanan == 1 and rapor.kalan == 1

    def test_arka_uc_dustu_bildirimi_turu_keser(self):
        class Dusen(SahteYapiMotoru):
            def backend_health(self):
                return "sunucu kapandı" if self.cagrilar else None

        en, tr = _belge()
        rapor = _onar(en, tr, Dusen({EN_BEKCI: TR_BEKCI}))
        assert not rapor.degisti
        assert "sunucu kapandı" in rapor.durdu


class TestBellekVeButce:
    def test_cagri_bellek_okunmadan_yapilir(self):
        class Bellekli(SahteYapiMotoru):
            atlanirken = []
            _acik = False

            @contextlib.contextmanager
            def _memory_bypassed(self):
                type(self)._acik = True
                try:
                    yield
                finally:
                    type(self)._acik = False

            def _safe_translate(self, metin):
                self.atlanirken.append(type(self)._acik)
                return super()._safe_translate(metin)

        en, tr = _belge()
        rapor = _onar(en, tr, Bellekli({EN_BEKCI: TR_BEKCI}))
        assert rapor.onarilan == 1
        assert Bellekli.atlanirken and all(Bellekli.atlanirken)

    def test_paragraf_butcesi(self, monkeypatch):
        en, tr = _belge()
        en_b, tr_b = b2_belge.bloklar(en), b2_belge.bloklar(tr)
        en_b[12:12] = [EN_FORMUL]
        tr_b[12:12] = [TR_FORMUL_KAYIPLI]
        assert not en_b[11].startswith("\\[") and not en_b[13].startswith("\\[")
        en, tr = b2_belge.birlestir(en_b), b2_belge.birlestir(tr_b)
        monkeypatch.setattr(kayip_onarim, "KAYIP_ONARIM_EN_COK_PARAGRAF", 1)
        motor = SahteCevirmen({EN_BEKCI: TR_BEKCI, EN_FORMUL: TR_FORMUL})
        rapor = _onar(en, tr, motor)
        assert rapor.onarilan == 1 and rapor.atlanan == 1
        assert rapor.durdu.startswith("paragraf bütçesi")
        assert TR_BEKCI in rapor.govde and TR_FORMUL_KAYIPLI in rapor.govde

    def test_sure_butcesi_yeni_cagri_baslatmaz(self, monkeypatch):
        en, tr = _belge()
        # Süre bütçesi = taban + uygun hedef başına pay: ikisi de sıfır.
        monkeypatch.setattr(kayip_onarim, "KAYIP_ONARIM_SURE_SN", 0.0)
        monkeypatch.setattr(kayip_onarim, "KAYIP_ONARIM_SURE_HEDEF_BASI_SN", 0.0)
        motor = SahteYapiMotoru({EN_BEKCI: TR_BEKCI})
        rapor = _onar(en, tr, motor)
        assert motor.cagrilar == [] and not rapor.degisti
        assert rapor.durdu.startswith("süre bütçesi")


class TestDokunulmayan:
    def test_kayip_yoksa_cagri_yok(self):
        en, tr = _belge(TR_BEKCI)
        motor = SahteYapiMotoru({EN_BEKCI: TR_BEKCI})
        rapor = _onar(en, tr, motor)
        assert motor.cagrilar == [] and not rapor.degisti
        assert rapor.kayip_once == 0

    def test_yapisal_kayip_denenmez(self):
        # Altyazı kaybı paragraf çevirisiyle onarılmaz; raporda kalır.
        en, tr = b2_belge.belge(3)
        tr = tr.replace("  \\caption{Savak kapağının alt kıyıdan görünüşü, "
                        "2. yıl}\n", "", 1)
        motor = SahteYapiMotoru({})
        rapor = _onar(en, tr, motor)
        assert motor.cagrilar == [] and not rapor.degisti
        assert rapor.atlanan >= 1 and "yapısal öğe kaybı" in rapor.ayrinti[0]

    def test_display_komsusu_paragraf_denenmez(self):
        # İki display formülün arasındaki paragraf: çevirisi formülün öbür
        # yanından taşınmış metin taşıyabilir; yeniden çevrilip yerine
        # yazılırsa taşınan içerik silinirdi.
        en, tr = _belge(yer=6)
        assert en.split("\n\n")[5].startswith("\\[")
        motor = SahteYapiMotoru({EN_BEKCI: TR_BEKCI})
        rapor = _onar(en, tr, motor)
        assert motor.cagrilar == [] and not rapor.degisti
        assert "display formüle komşu" in rapor.ayrinti[0]

    def test_tasinmis_icerikli_paragraf_denenmez(self):
        # Eski çeviri kendi kaynağında olmayan bir formül taşıyor (komşu
        # paragraftan taşınmış): yerine yalnız kendi kaynağının çevirisi
        # yazılırsa o formül kaybolurdu.
        en, tr = _belge(TR_KAYIPLI + " Burada $q_{9}$ yükseklik farkıdır.")
        motor = SahteYapiMotoru({EN_BEKCI: TR_BEKCI})
        rapor = _onar(en, tr, motor)
        assert motor.cagrilar == [] and not rapor.degisti
        assert any("taşınmış" in a for a in rapor.ayrinti)

    def test_cevirmen_yoksa_dokunulmaz(self):
        en, tr = _belge()
        rapor = kayip_onarim.onar(tr, en, translator=None,
                                  analiz=_analiz(en))
        assert rapor.govde == tr and not rapor.degisti


class TestGercekCevirmenSinifi:
    """Gerçek ``LatexTranslator`` (çekirdeği sahte model; model yüklenmez):
    onarım çevirmenin bekçili ``_safe_translate`` yolundan geçer ve çeviri
    belleğini okumaz."""

    def test_onarim_gercek_cevirmen_yolundan_gecer(self):
        from tests.fakes.b1_sahte_model import SahteModel, sahte_cevirmenli

        model = SahteModel()
        lt = sahte_cevirmenli(model)
        en, tr = _belge()
        rapor = _onar(en, tr, lt)
        assert rapor.onarilan == 1 and rapor.degisti
        assert any("(NTL)" in g for g in model.gelen)
        assert lt._translator.memory_bypass.called
        yeni = [s for s in rapor.govde.split("\n") if s not in tr.split("\n")]
        assert len(yeni) == 1 and "(" in yeni[0] and ")" in yeni[0]

    def test_model_yuklenemediyse_tur_kesilir(self):
        from tests.fakes.b1_sahte_model import SahteModel, sahte_cevirmenli

        lt = sahte_cevirmenli(SahteModel())
        lt._translator_error = "model dosyası bulunamadı"
        en, tr = _belge()
        rapor = _onar(en, tr, lt)
        assert not rapor.degisti and rapor.govde == tr
        assert "model dosyası bulunamadı" in rapor.durdu
