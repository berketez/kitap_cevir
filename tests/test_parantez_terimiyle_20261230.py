# -*- coding: utf-8 -*-
"""Kayıpsızlık kapısı: parantez açıklamasının, açıkladığı terimle birlikte
sorularak kanıtlanması.

Yabancı bir adın anlamını veren açıklama Türkçede adın kendisine iner:
"the constellation Lupus (the wolf)" -> "Kurt takımyıldızı". Açıklama tek
başına sorulunca model başka bir karşılık verebilir ("the wolf" -> "canavar")
ve içerik bulunamaz. Terimle birlikte, iki sırada da ("terim (açıklama)" ve
"açıklama (terim)") sorulan çeviride açıklamanın karşılığı görünür; terimin
karşılığıyla aynı sözcükse çeviride tek sözcük kalması kayıp değildir. Model
açıklamayı kendisi düşürdüyse ("Kepler (the astronomer)" -> "Kepler") kanıt
yoktur ve kayıp kayıp kalır; ancak birlikte sorulunca terimin karşılığı
değişiyorsa ("Köpek takımyıldızı" -> "Kurt takımyıldızı") değişen sözcük
açıklamanın payıdır.
"""
import pytest

from latex_pipeline import qc_engine as Q
from latex_pipeline.retranslator import YAPI_PARANTEZ


@pytest.fixture(autouse=True)
def _sozluksuz(monkeypatch):
    monkeypatch.setattr(Q, "_LOSS_PAREN_DICT", {})
    Q.parantez_sondasi_kur(None)
    yield
    Q.parantez_sondasi_kur(None)


def _kur(harita, onsoz=""):
    cagrilar = []

    def _f(metin):
        cagrilar.append(metin)
        cevap = harita.get(metin, "")
        return onsoz + cevap if cevap else ""
    Q.parantez_sondasi_kur(_f)
    return cagrilar


def _eksik(kaynak, ceviri):
    return Q.latex_yapi_eksigi(kaynak, ceviri).get(YAPI_PARANTEZ, 0)


KAYNAK = "The first axis points towards the constellation Lupus (the wolf)."
CEVIRI = "Birinci eksen Kurt takımyıldızına doğru yönelir."
TERIM = "constellation Lupus"
HARITA = {
    "the wolf": "canavar",
    TERIM: "Kurt takımyıldızı",
    f"{TERIM} (the wolf)": "Kurt takımyıldızı (kurt)",
    f"the wolf ({TERIM})": "kurt (Kurt takımyıldızı)",
}


@pytest.mark.parametrize("onsoz", ["", "İşte çevirisi: ", "Elbette.\n\n**Çeviri:** "])
def test_terimle_ayni_sozcuge_inen_aciklama_kayip_degil(onsoz):
    cagrilar = _kur(HARITA, onsoz)
    assert _eksik(KAYNAK, CEVIRI) == 0
    assert len(cagrilar) <= 4
    assert Q.parantez_sondasi_sayaclari()["kanit"] == 1


def test_bir_sirada_aciklama_dusse_de_oteki_sira_kanitlar():
    _kur({**HARITA, f"{TERIM} (the wolf)": "Kurt takımyıldızı"})
    assert _eksik(KAYNAK, CEVIRI) == 0


def test_model_aciklamayi_dusurduyse_kanit_yok():
    """İki sırada da açıklamanın karşılığı görünmüyor: birleşme gösterilemez."""
    _kur({**HARITA, f"{TERIM} (the wolf)": "Kurt takımyıldızı",
          f"the wolf ({TERIM})": "Kurt takımyıldızı"})
    assert _eksik(KAYNAK, CEVIRI) == 1


TEK_SOZ = {**HARITA, TERIM: "Köpek takımyıldızı",
           f"{TERIM} (the wolf)": "Kurt takımyıldızı",
           f"the wolf ({TERIM})": "Kurt takımyıldızı"}


@pytest.mark.parametrize("onsoz", ["", "İşte çevirisi: ", "Elbette.\n\n**Çeviri:** "])
def test_iki_sirada_da_ayni_tek_soz_aciklamanin_payini_gosterir(onsoz):
    """Model terimi tek başına başka anlamıyla çeviriyor; açıklamayla birlikte
    iki sırada da aynı tek sözü veriyor. Terimin tek başına karşılığında
    olmayan sözcük ("Kurt") açıklamadan gelmiştir ve çeviride duruyor."""
    _kur(TEK_SOZ, onsoz)
    assert _eksik(KAYNAK, CEVIRI) == 0


@pytest.mark.parametrize("degisen,ceviri", [
    # çeviride açıklamanın payı yok
    ({}, "Birinci eksen Köpek takımyıldızına doğru yönelir."),
    # sözcükler çeviride dağınık: tek söz olarak durmuyor
    ({}, "Kurt adını taşıyan eksen bir takımyıldızına doğru yönelir."),
    # iki sıranın yanıtı ayrı
    ({f"the wolf ({TERIM})": "Kurt"}, CEVIRI),
    ({f"the wolf ({TERIM})": "Köpek takımyıldızı"}, CEVIRI),
    # terim özgün yazımıyla yinelenmiş: yeni sözcük açıklamadan gelmiyor
    ({f"{TERIM} (the wolf)": "Lupus takımyıldızı",
      f"the wolf ({TERIM})": "Lupus takımyıldızı"},
     "Birinci eksen Lupus takımyıldızına doğru yönelir."),
])
def test_tek_soz_kaniti_dar(degisen, ceviri):
    _kur({**TEK_SOZ, **degisen})
    assert _eksik(KAYNAK, ceviri) == 1


def test_karsiligin_bir_bolumu_yineleme_degildir():
    """"Kurt takımyıldızı (kurt)": model terimi yineleseydi bütününü yazardı;
    ters sıradaki başka anlam ("canavar") kanıtı bozmaz. Bütünüyle yinelenen
    terim ise kanıt değildir."""
    ters = {f"the wolf ({TERIM})": "canavar (Kurt takımyıldızı)"}
    cagrilar = _kur({**HARITA, **ters})
    assert _eksik(KAYNAK, CEVIRI) == 0 and len(cagrilar) == 3
    _kur({**HARITA, **ters,
          f"{TERIM} (the wolf)": "Kurt takımyıldızı (Kurt takımyıldızı)"})
    assert _eksik(KAYNAK, CEVIRI) == 1


def test_onsozlu_yanit_tek_basina_soruda_da_okunur():
    _kur({"constant": "sabit"}, "İşte çevirisi: ")
    kaynak = "From the (constant) values of energy the orbit follows."
    assert _eksik(kaynak, "Enerjinin sabit değerlerinden yörünge elde edilir.") == 0
    assert _eksik(kaynak, "Enerjinin değerlerinden yörünge elde edilir.") == 1


def test_terim_ceviride_ozgun_kaldiysa_aciklama_kayip():
    _kur(HARITA)
    assert _eksik(KAYNAK, "Birinci eksen Lupus takımyıldızına doğru yönelir.") == 1


ASTRONOM = "The law was first stated by Kepler (the astronomer) in his book."
ASTRONOM_CEVIRI = "Yasa ilk kez Kepler tarafından kitabında dile getirildi."


@pytest.mark.parametrize("birlikte,ters", [
    ("Kepler", "Kepler"),                          # ikisinde de düşmüş
    ("Kepler", "gökbilimci (Kepler)"),             # birinde düşmüş
    ("Kepler (gökbilimci)", "gökbilimci (Kepler)"),
    ("Kepler (Kepler)", "gökbilimci (Kepler)"),    # terim yinelenmiş
    ("Kepler (Kepler)", "Kepler (Kepler)"),
    ("gökbilimci (Kepler)", "Kepler (gökbilimci)"),  # sıra değişmiş
    ("Gökbilimci Kepler", "Gökbilimci Kepler"),    # parantezsiz
])
def test_gercekten_dusen_aciklama_kayip_kalir(birlikte, ters):
    _kur({"the astronomer": "gökbilimci", "Kepler": "Kepler",
          "Kepler (the astronomer)": birlikte, "the astronomer (Kepler)": ters})
    assert _eksik(ASTRONOM, ASTRONOM_CEVIRI) == 1


@pytest.mark.parametrize("birlikte,ters", [
    ("enerji (enerji)", "toplam (enerji)"),   # terimin karşılığı yinelenmiş
    ("toplam (enerji)", "enerji (toplam)"),   # sıra değişmiş
    ("enerji", "toplam enerji"),
])
def test_cevrilen_terimin_yinelenmesi_kanit_degil(birlikte, ters):
    kaynak = "The motion conserves the energy (the total) at every point."
    ceviri = "Hareket her noktada enerjiyi korur."
    _kur({"the total": "toplam", "energy": "enerji",
          "energy (the total)": birlikte, "the total (energy)": ters})
    assert _eksik(kaynak, ceviri) == 1


def test_terimle_sorulunca_anlami_duzelen_aciklama_bulunur():
    """Açıklamanın kendi sözcüğü çeviride parantez dışında duruyor; tek başına
    sorulunca başka anlamıyla çevriliyor."""
    kaynak = "The pump feeds the rotor (the wheel) from the lower side."
    ceviri = "Pompa, rotoru yani çarkı alt yandan besler."
    harita = {"the wheel": "tekerlek", "rotor": "rotor",
              "rotor (the wheel)": "rotor (çark)", "the wheel (rotor)": "çark (rotor)"}
    _kur(harita)
    assert _eksik(kaynak, ceviri) == 0
    assert _eksik(kaynak, "Pompa, rotoru alt yandan besler.") == 1


@pytest.mark.parametrize("kaynak,terim,aciklama", [
    ("Die erste Achse zeigt auf das Sternbild Lupus (der Wolf).",
     "Sternbild Lupus", "der Wolf"),
    ("Le premier axe pointe vers la constellation Lupus (le loup).",
     "constellation Lupus", "le loup"),
    ("El primer eje apunta hacia la constelación Lupus (el lobo).",
     "constelación Lupus", "el lobo"),
    ("Il primo asse punta verso la costellazione Lupus (il lupo).",
     "costellazione Lupus", "il lupo"),
    ("Первая ось направлена к созвездию Люпус (волк).",
     "созвездию Люпус", "волк"),
])
def test_butun_kaynak_dillerde(kaynak, terim, aciklama):
    _kur({aciklama: "canavar", terim: "Kurt takımyıldızı",
          f"{terim} ({aciklama})": "Kurt takımyıldızı (kurt)",
          f"{aciklama} ({terim})": "kurt (Kurt takımyıldızı)"})
    assert _eksik(kaynak, CEVIRI) == 0
    assert _eksik(kaynak, "Birinci eksen Lupus takımyıldızına yönelir.") == 1


def test_ayni_aciklama_iki_terimde_ayri_ayri_aranir():
    """Açıklamanın sözcüğü başka yerde de geçiyorsa o kadar karşılık aranır."""
    kaynak = ("The wolf is drawn on the old map. The axis points towards the "
              "constellation Lupus (the wolf).")
    _kur(HARITA)
    assert _eksik(kaynak, "Hayvan eski haritada çizilidir. Eksen Kurt "
                          "takımyıldızına yönelir.") == 1
    assert _eksik(kaynak, "Kurt eski haritada çizilidir. Eksen Kurt "
                          "takımyıldızına yönelir.") == 0


def test_kisaltma_ve_terimsiz_aciklama_terimle_sorulmaz():
    cagrilar = _kur({"GEO": "GEO", "constant": "değişmez"})
    assert _eksik("This geostationary (GEO) satellite sees half of the surface.",
                  "Bu jeostasyoner uydu geometrik olarak yüzeyin yarısını görür.") == 1
    assert cagrilar == []
    assert _eksik("From the (constant) values of energy the orbit follows.",
                  "Enerjinin sabit değerlerinden yörünge elde edilir.") == 1
    assert cagrilar == ["constant"]


def test_tavan_ve_baglam_payi(monkeypatch):
    cagrilar = _kur(HARITA)
    monkeypatch.setattr(Q, "_LOSS_PAREN_PROBE_MAX", 2)
    assert _eksik(KAYNAK, CEVIRI) == 1   # yanıt yarım: kanıt yok
    assert len(cagrilar) <= 2
    monkeypatch.setattr(Q, "_LOSS_PAREN_PROBE_MAX", 80)
    monkeypatch.setattr(Q, "_LOSS_PAREN_PROBE_CONTEXT_MAX", 0)
    cagrilar = _kur(HARITA)
    assert _eksik(KAYNAK, CEVIRI) == 1
    assert cagrilar == ["the wolf"]


def test_pay_dolunca_onceki_karar_degismez(monkeypatch):
    """Denetim bir koşuda birkaç kez çalışır: kanıtlanmış açıklama, araya
    giren sorular payı doldurdu diye yeniden kayıp olmaz."""
    cagrilar = _kur(HARITA)
    assert _eksik(KAYNAK, CEVIRI) == 0
    sayi = len(cagrilar)
    monkeypatch.setattr(Q, "_LOSS_PAREN_PROBE_CONTEXT_MAX", 1)
    assert _eksik(KAYNAK, CEVIRI) == 0
    assert len(cagrilar) == sayi


def test_kapi_sondayla_susar_sondasiz_kayip_yazar():
    motor = Q.QCEngine()

    def _kayip():
        return [i for i in motor.paragraf_kayiplari(KAYNAK, CEVIRI)
                if i.loss_kind == Q.LOSS_STRUCTURE]
    assert _kayip()
    _kur(HARITA)
    assert not _kayip()
