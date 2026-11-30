"""C2 (11 Kasım 2026) — kitap sözlüğü: karşılık doğrulaması (bulgu B-11).

Ölçüm: sözlük modelin bozuk ya da tutarsız cevaplarını da yazıyor, sözlük-
önce bunları kitabın her yerine taşıyordu (bozuk biçim, cümle, başka dilde
sözcük, aynı kavrama iki karşılık). Kural: bozuk ya da olanaksız karşılık
sözlüğe girmez (yanlış giriş, hiç girişten kötüdür); elenen terim sözlük
raporuna ve günlüğe yazılır. Anlam doğruluğu modelin işidir; burada yalnız
mekanik olarak görülebilen bozukluk elenir.

Bütün metinler SENTETİKTİR (kitap metni kopyalanmadı; adlar uydurmadır).
Model yüklenmez.
"""

from __future__ import annotations

import json
import logging

import pytest

from latex_pipeline import kitap_sozlugu as ks
from latex_pipeline.kitap_sozlugu import KitapSozlugu, SozlukGirdisi, TerimAdayi
from tests.fakes.c2_sahte_sozluk_motoru import SahteSozlukMotoru


def _aday(terim, buyuk=False, ozel=(), cumle="A sentence.", **kw):
    return TerimAdayi(terim=terim, siklik=3, sozcuk_sayisi=len(terim.split()),
                      ilk_cumle=cumle, buyuk_harfli=buyuk,
                      ozel_sozcukler=tuple(ozel), **kw)


def _g(kaynak, hedef, tur=ks.KAYNAK_MODEL):
    return SozlukGirdisi(kaynak, hedef, kaynak_turu=tur)


# ===========================================================================
# Tek karşılığın denetimi
# ===========================================================================

class TestKarsilikDenetimi:
    @pytest.mark.parametrize("dil,terim,hedef", [
        ("en", "heat flux", "ısı akısı"),
        ("en", "orbit plane", "yörünge düzlemi"),
        ("en", "line integral", "hat integrali"),      # "hat" Türkçe ad
        ("en", "x axis", "x ekseni"),                  # tek harfli simge
        ("en", "kilowatt hour", "kilowatt saat"),      # uluslararası birim
        ("de", "Spannung", "gerilim"),
        ("en", "least squares", "en küçük kareler"),
        ("en", "locus of points", "noktaların geometrik yeri"),
        ("en", "engine power", "motorların gücü"),
    ])
    def test_gecerli_karsilik(self, dil, terim, hedef):
        assert ks.karsiligi_denetle(hedef, _aday(terim), dil) is None

    def test_ozel_ad_yabanci_harfle_gecerli(self):
        a = _aday("Wexford number", ozel=("Wexford",))
        assert ks.karsiligi_denetle("Wexford sayısı", a, "en") is None

    @pytest.mark.parametrize("dil,terim,hedef", [
        ("de", "Beiwert", "waarbij katsayısı"),       # Türkçede olmayan harf
        ("de", "Wärmefluss", "wärme akısı"),          # çevrilmemiş sözcük
        ("ru", "поток", "flux yoğunluğu"),
        ("de", "Umlaufbahn", "orbit of gezegen"),     # başka dilin işlev sözcüğü
        ("ru", "давление", "pression du gaz"),
    ])
    def test_baska_dilde_sozcuk_reddedilir(self, dil, terim, hedef):
        assert ks.karsiligi_denetle(hedef, _aday(terim), dil) == \
            ks.NEDEN_BASKA_DIL

    @pytest.mark.parametrize("hedef", [
        "uydu hareket eder",            # yüklem
        "akış hızı daha yüksek",        # karşılaştırma
        "hız, sürat",                   # iki karşılık
        "basınç / tazyik",
        "hız veya sürat",
        "sıcaklık artmış olur",
    ])
    def test_cumle_ya_da_iki_karsilik_reddedilir(self, hedef):
        assert ks.karsiligi_denetle(hedef, _aday("term"), "en") == \
            ks.NEDEN_CUMLE

    @pytest.mark.parametrize("hedef", [
        "noktaların yeriy",             # tamlayan eki var, iyelik yok
        "Tarvel'in lüle",
        "aracının hız",
    ])
    def test_tamlama_uyumu_bozuk_bicim_reddedilir(self, hedef):
        assert ks.karsiligi_denetle(hedef, _aday("locus of points"), "en") == \
            ks.NEDEN_TAMLAMA

    def test_almancada_ad_yankisi_reddedilir(self):
        # Almancada her ad büyük harfli: yankı özel ad kanıtı değildir.
        motor = SahteSozlukMotoru({"Kupferrohr": "Kupferrohr"})
        assert ks.terimleri_cevir([_aday("Kupferrohr", buyuk=True)], motor,
                                  "de") == []

    def test_ozel_ad_yankisi_oteki_dillerde_kalir(self):
        motor = SahteSozlukMotoru({"Tarvel": "Tarvel"})
        g = ks.terimleri_cevir([_aday("Tarvel", buyuk=True, ozel=("Tarvel",))],
                               motor, "fr")
        assert [(x.kaynak, x.hedef) for x in g] == [("Tarvel", "Tarvel")]


# ===========================================================================
# Sözlük içi tutarlılık
# ===========================================================================

class TestSozlukIciTutarlilik:
    def test_tutarli_sozluk_degismez(self):
        girdiler = [_g("heat flux", "ısı akısı"), _g("heat pump", "ısı pompası"),
                    _g("flux", "akı"), _g("pump", "pompa")]
        kalan, elenen = ks.sozluk_ici_tutarlilik(girdiler, "en")
        assert kalan == girdiler and elenen == []

    def test_es_terimin_iki_farkli_karsiligi_elenir(self):
        girdiler = [_g("semi-major axis", "yarı büyük eksen"),
                    _g("semimajor axis", "büyük yarı eksen"),
                    _g("flow rate", "debi")]
        kalan, elenen = ks.sozluk_ici_tutarlilik(girdiler, "en")
        assert [g.kaynak for g in kalan] == ["flow rate"]
        assert {n for _g, n, _a in elenen} == {ks.NEDEN_ES_TERIM}

    def test_es_terimin_ayni_karsiligi_kalir(self):
        girdiler = [_g("semi-major axis", "yarı büyük eksen"),
                    _g("semimajor axis", "yarı büyük eksen")]
        kalan, elenen = ks.sozluk_ici_tutarlilik(girdiler, "en")
        assert [g.kaynak for g in kalan] == ["semi-major axis", "semimajor axis"]
        assert elenen == []

    def test_bilesikle_celisen_tek_sozcuk_elenir(self):
        # "viscosity" tek başına bir karşılık, bileşikte başka bir karşılık:
        # tek sözcüklü giriş elenir (bileşik bağlamıyla daha güvenilirdir).
        girdiler = [_g("viscosity", "akmazlık"),
                    _g("viscosity index", "viskozite indeksi"),
                    _g("flow rate", "debi")]
        kalan, elenen = ks.sozluk_ici_tutarlilik(girdiler, "en")
        assert [g.kaynak for g in kalan] == ["viscosity index", "flow rate"]
        assert [(g.kaynak, n) for g, n, _a in elenen] == [
            ("viscosity", ks.NEDEN_CELISKI)]

    def test_cogunluga_uymayan_bilesik_elenir(self):
        girdiler = [_g("relative", "göreli"),
                    _g("relative motion", "göreli hareket"),
                    _g("relative speed", "göreli hız"),
                    _g("relative position", "göreceli konum")]
        kalan, elenen = ks.sozluk_ici_tutarlilik(girdiler, "en")
        assert [e[0].kaynak for e in elenen] == ["relative position"]
        assert "relative" in [g.kaynak for g in kalan]

    def test_bas_sozcugu_cogunluktan_ayrilan_bilesik_elenir(self):
        girdiler = [_g("central body", "merkezi cisim"),
                    _g("secondary body", "ikincil cisim"),
                    _g("rigid body", "katı cisim"),
                    _g("celestial bodies", "gök cisimleri"),
                    _g("primary body", "birincil gövde")]
        kalan, elenen = ks.sozluk_ici_tutarlilik(girdiler, "en")
        assert [e[0].kaynak for e in elenen] == ["primary body"]
        assert elenen[0][1] == ks.NEDEN_CELISKI
        assert len(kalan) == 4

    def test_kucuk_grupta_cogunluk_aranmaz(self):
        # Üç girişte çoğunluk kanıtı zayıf: bileşik olmayan karşılık
        # ("heat exchanger" -> "eşanjör") korunur.
        girdiler = [_g("heat flux", "ısı akısı"), _g("heat pump", "ısı pompası"),
                    _g("heat exchanger", "eşanjör")]
        kalan, elenen = ks.sozluk_ici_tutarlilik(girdiler, "en")
        assert len(kalan) == 3 and elenen == []

    def test_elle_dogrulanmis_giris_elenmez(self):
        girdiler = [_g("viscosity", "akmazlık", ks.KAYNAK_CURATED),
                    _g("viscosity index", "viskozite indeksi")]
        kalan, elenen = ks.sozluk_ici_tutarlilik(girdiler, "en")
        assert [g.kaynak for g in kalan] == ["viscosity"]
        assert [e[0].kaynak for e in elenen] == ["viscosity index"]

    def test_rusca_cekimli_bilesen_ayni_sozcuk_sayilir(self):
        girdiler = [_g("клапан", "vana"),
                    _g("корпус клапана", "vana gövdesi"),
                    _g("седло клапана", "supap yuvası")]
        kalan, elenen = ks.sozluk_ici_tutarlilik(girdiler, "ru")
        # bir bileşik uyuyor, biri uymuyor: eşitlikte tek sözcüklü giriş elenir
        assert [e[0].kaynak for e in elenen] == ["клапан"]


# ===========================================================================
# Rapor ve günlük
# ===========================================================================

POMPA_INGILIZCE_GOVDE = "\n\n".join([
    "The flow rate rises with the head. We plot the flow rate against speed.",
    "The pump curve bends near the limit. Each pump curve has one peak.",
    "The duty point lies on the curve. We mark the duty point in red.",
    "The shaft seal keeps the oil in. A worn shaft seal leaks at once.",
])

POMPA_MODEL_CEVAPLARI = {
    "flow rate": "Debi",                       # küçük harfe iner
    "pump curve": "pompa eğrisi of",           # kaynak dilin işlev sözcüğü
    "duty point": "çalışma noktası, işletme noktası",   # iki karşılık
    "shaft seal": "Mil keçesi",
}


class TestRaporVeGunluk:
    def _hazirla(self, tmp_path, profil="hymt"):
        motor = SahteSozlukMotoru(POMPA_MODEL_CEVAPLARI, profil=profil)
        sozluk = ks.kitap_sozlugu_hazirla(POMPA_INGILIZCE_GOVDE, "en", tmp_path,
                                          cevirmen_saglayici=lambda: motor,
                                          curated={})
        return sozluk, motor

    @pytest.mark.parametrize("profil", ["hymt", "sohbet"])
    def test_elenen_terim_sozlukte_yok(self, tmp_path, profil):
        sozluk, _motor = self._hazirla(tmp_path, profil)
        assert sozluk.sozluk() == {"flow rate": "debi",
                                   "shaft seal": "mil keçesi"}
        tsv = (tmp_path / ks.SOZLUK_DOSYA_ADI).read_text(encoding="utf-8")
        assert "pump curve" not in tsv and "duty point" not in tsv

    def test_rapor_dosyasi_girisleri_ve_elenenleri_yazar(self, tmp_path):
        self._hazirla(tmp_path)
        rapor = json.loads((tmp_path / ks.SOZLUK_RAPOR_ADI)
                           .read_text(encoding="utf-8"))
        girisler = {g["kaynak"]: g for g in rapor["girisler"]}
        assert girisler["flow rate"]["hedef"] == "debi"
        assert girisler["flow rate"]["ham"] == "Debi"
        assert ks.DUZELTME_KUCUK_HARF in girisler["flow rate"]["duzeltmeler"]
        elenen = {e["kaynak"]: e for e in rapor["elenenler"]}
        assert elenen["pump curve"]["neden"] == ks.NEDEN_KAYNAK_DILI
        assert elenen["duty point"]["neden"] == ks.NEDEN_CUMLE
        assert elenen["duty point"]["ham"].startswith("çalışma noktası")
        assert rapor["kaynak_dil"] == "en"
        assert rapor["giris"] == 2 and rapor["elenen"] == 2

    def test_elenenler_gunluge_yazilir(self, tmp_path, caplog):
        with caplog.at_level(logging.INFO, logger="latex_pipeline.kitap_sozlugu"):
            self._hazirla(tmp_path)
        metin = "\n".join(r.getMessage() for r in caplog.records)
        assert "2 terim elendi" in metin
        assert "pump curve" in metin and "duty point" in metin
        assert "sözlük yazımına" in metin      # düzeltme özeti

    def test_rapor_sozluk_yazilmadiysa_yazilmaz(self, tmp_path):
        # Kullanıcının sözlüğü varken kurulum yapılmaz: rapor da yazılmaz.
        (tmp_path / ks.SOZLUK_DOSYA_ADI).write_text("flow rate\takış debisi\n",
                                                    encoding="utf-8")
        sozluk, motor = self._hazirla(tmp_path)
        assert sozluk.sozluk() == {"flow rate": "akış debisi"}
        assert motor.cagrilar == []
        assert not (tmp_path / ks.SOZLUK_RAPOR_ADI).exists()


# ===========================================================================
# Sözlük onayı korunur (dalga B, B3)
# ===========================================================================

class TestSozlukOnayiKorunur:
    def test_duzenlenmis_sozluk_ezilmez_ve_duzeltilmez(self, tmp_path):
        motor = SahteSozlukMotoru(POMPA_MODEL_CEVAPLARI)
        ks.kitap_sozlugu_hazirla(POMPA_INGILIZCE_GOVDE, "en", tmp_path,
                                 cevirmen_saglayici=lambda: motor, curated={})
        # Kullanıcı düzenler: büyük harfli, çoğul karşılık yazar.
        yol = tmp_path / ks.SOZLUK_DOSYA_ADI
        yol.write_text("flow rate\tDebiler\nshaft seal\tMil Keçesi\n",
                       encoding="utf-8")
        motor2 = SahteSozlukMotoru(POMPA_MODEL_CEVAPLARI)
        sozluk = ks.kitap_sozlugu_hazirla(POMPA_INGILIZCE_GOVDE, "en", tmp_path,
                                          cevirmen_saglayici=lambda: motor2,
                                          curated={})
        # Kullanıcının yazdığı AYNEN geçerlidir (düzeltme yalnız model cevabına).
        assert sozluk.sozluk() == {"flow rate": "Debiler",
                                   "shaft seal": "Mil Keçesi"}
        assert motor2.cagrilar == []
        assert ks.sozluk_kimligini_denetle(
            tmp_path, ks.kitap_kaynak_kimligi(tmp_path, POMPA_INGILIZCE_GOVDE)
        ).duzenlenmis

    def test_kimlik_dosyasi_yazilir(self, tmp_path):
        motor = SahteSozlukMotoru(POMPA_MODEL_CEVAPLARI)
        ks.kitap_sozlugu_hazirla(POMPA_INGILIZCE_GOVDE, "en", tmp_path,
                                 cevirmen_saglayici=lambda: motor, curated={})
        kimlik = ks.sozluk_kimligi_oku(tmp_path)
        assert kimlik["olusturan"] == ks.OLUSTURAN_MODEL
        assert kimlik["terim"] == 2
        durum = ks.sozluk_kimligini_denetle(
            tmp_path, ks.kitap_kaynak_kimligi(tmp_path, POMPA_INGILIZCE_GOVDE))
        assert durum.var and not durum.duzenlenmis and not durum.baska_kaynak

    def test_arayuz_kaydi_calisir(self, tmp_path):
        assert ks.sozlugu_kaydet(tmp_path, [("flow rate", "debi", ""),
                                            ("shaft seal", "mil keçesi", "")]) == []
        assert KitapSozlugu.dosyadan_yukle(
            tmp_path / ks.SOZLUK_DOSYA_ADI, "en").sozluk() == {
                "flow rate": "debi", "shaft seal": "mil keçesi"}


# ===========================================================================
# Bağlam denetimi (isteğe bağlı; varsayılan KAPALI)
# ===========================================================================

BAGLAM_CUMLESI = "The pump curve bends near the limit."
BAGLAM_CEVIRISI = "Pompa eğrisinin ucu sınıra yakın yerde bükülür."


def _egri_adayi():
    return _aday("pump curve", cumle=BAGLAM_CUMLESI)


class TestBaglamDenetimi:
    def test_varsayilan_kapali_davranis_degismez(self, monkeypatch):
        monkeypatch.delenv(ks.BAGLAM_DENETIMI_ORTAM_DEGISKENI, raising=False)
        assert ks.baglam_denetimi_acik() is False
        motor = SahteSozlukMotoru({"pump curve": "pompa karakteristiği"},
                                  cumleler={BAGLAM_CUMLESI: BAGLAM_CEVIRISI})
        g = ks.terimleri_cevir([_egri_adayi()], motor, "en")
        assert [x.hedef for x in g] == ["pompa karakteristiği"]

    def test_acikken_cumle_cevirisinde_gecen_karsilik_kalir(self, monkeypatch):
        monkeypatch.setenv(ks.BAGLAM_DENETIMI_ORTAM_DEGISKENI, "1")
        motor = SahteSozlukMotoru({"pump curve": "Pompa eğrisi"},
                                  cumleler={BAGLAM_CUMLESI: BAGLAM_CEVIRISI})
        g = ks.terimleri_cevir([_egri_adayi()], motor, "en")
        # cümlede "pompa eğrisinin": son sözcük ek almış, eşleşir
        assert [x.hedef for x in g] == ["pompa eğrisi"]

    def test_acikken_cumlede_gecmeyen_karsilik_elenir(self, monkeypatch):
        monkeypatch.setenv(ks.BAGLAM_DENETIMI_ORTAM_DEGISKENI, "1")
        motor = SahteSozlukMotoru({"pump curve": "pompa karakteristiği"},
                                  cumleler={BAGLAM_CUMLESI: BAGLAM_CEVIRISI})
        rapor = ks.SozlukRaporu("en")
        assert ks.terimleri_cevir([_egri_adayi()], motor, "en",
                                  rapor=rapor) == []
        assert rapor.elenenler[0]["neden"] == ks.NEDEN_BAGLAM
        # yalnız terim de soruldu (ikinci deneme), o da cümleyle uyuşmadı
        assert motor.cagrilar[-1] == ["pump curve"]

    def test_acikken_yalniz_terim_cevabi_cumleyle_uyusursa_kalir(self, monkeypatch):
        monkeypatch.setenv(ks.BAGLAM_DENETIMI_ORTAM_DEGISKENI, "1")
        motor = SahteSozlukMotoru({"pump curve": "pompa karakteristiği"},
                                  cumleler={BAGLAM_CUMLESI: BAGLAM_CEVIRISI},
                                  yalniz={"pump curve": "pompa eğrisi"})
        g = ks.terimleri_cevir([_egri_adayi()], motor, "en")
        assert [x.hedef for x in g] == ["pompa eğrisi"]
