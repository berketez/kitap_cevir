# -*- coding: utf-8 -*-
"""Kitap sözlüğü: alt terim ile bileşik terim arasındaki çelişkinin çözümü.

Ölçüm: alt terim kuralı çelişkide alt terimi eliyor, bileşiği bırakıyordu.
Sonuç iki kusur: (1) kitabın başlığında ve gövdesinde sık geçen tek sözcüklü
anahtar terim sözlüğe girmiyor, model her geçişte başka karşılık yazıyordu;
(2) alt terimiyle çelişen bileşik sözlükte kalıyordu. Ayrıca ek almış
karşılık ("ısı pompalarının") çelişki sayılıp doğru giriş eleniyordu.

Kurallar (modelden bağımsız, yalnız sözlüğün kendi içindeki kanıt):

* Bileşiğin karşılığı alt terimin karşılığını ek almış biçimde taşıyorsa
  çelişki yoktur.
* Tek sözcüklü terim, onu içeren bileşikle çelişiyorsa ve bileşiğin öteki
  sözcüğünün karşılığı sözlükte biliniyorsa terimin karşılığı bileşikten
  alınır (bileşik, bağlamıyla daha güvenilirdir); terim sözlükte KALIR.
* Alt terim sözlükte kalıyorsa onunla çelişen bileşik ya alt terimden
  türetilir (yalnız ek gerektirmeyen dizilişte) ya da elenir.
* Çok sözcüklü alt terim ile bileşik aynı sözcüğü paylaşıp yine de
  uyuşmuyorsa ikisi de elenir (hangisinin doğru olduğu bilinemez).
* Çelişkisi çözülemeyen anahtar terim (başlıkta geçen ya da en sık tek
  sözcüklü aday) elenir ve "sözlüğe giremeyen anahtar terim" olarak
  raporlanır; kendi karşılığıyla kalması isteğe bağlıdır.

Bütün terimler SENTETİKTİR. Model yüklenmez.
"""
from __future__ import annotations

import json
import logging

import pytest

from latex_pipeline import kitap_sozlugu as ks
from latex_pipeline.kitap_sozlugu import SozlukGirdisi
from tests.fakes.c2_sahte_sozluk_motoru import SahteSozlukMotoru


def _g(kaynak, hedef, tur=ks.KAYNAK_MODEL):
    return SozlukGirdisi(kaynak, hedef, kaynak_turu=tur)


def _calistir(girdiler, dil="en", **kw):
    turetilen = []
    kalan, elenen = ks.sozluk_ici_tutarlilik(girdiler, dil,
                                             turetilenler=turetilen, **kw)
    return ({g.kaynak: g.hedef for g in kalan},
            {g.kaynak: neden for g, neden, _a in elenen},
            {g.kaynak: (eski, g.hedef, tur) for g, eski, tur, _a in turetilen})


# ===========================================================================
# Ek almış karşılık çelişki değildir
# ===========================================================================

class TestEkAlmisKarsilik:
    def test_rusca_cogul_ve_tamlayan_ekli_bilesik(self):
        girdiler = [_g("тепловой насос", "ısı pompası"),
                    _g("корпус тепловых насосов", "ısı pompalarının gövdesi")]
        kalan, elenen, turetilen = _calistir(girdiler, "ru")
        assert kalan == {"тепловой насос": "ısı pompası",
                         "корпус тепловых насосов": "ısı pompalarının gövdesi"}
        assert elenen == {} and turetilen == {}

    def test_ingilizce_cogul_bilesik(self):
        girdiler = [_g("heat pump", "ısı pompası"),
                    _g("heat pump housings", "ısı pompalarının gövdeleri")]
        kalan, elenen, _t = _calistir(girdiler)
        assert len(kalan) == 2 and elenen == {}

    def test_araya_giren_sozcuk_celiski_degildir(self):
        # Bileşiğin öteki sözcüğü Türkçede araya girer: "indirgenmiş hız" ->
        # "indirgenmiş çıkış hızı". Karşılığın sözcükleri sırayla geçiyor.
        girdiler = [_g("приведённая скорость", "indirgenmiş hız"),
                    _g("приведённая скорость потока",
                       "indirgenmiş akış hızı")]
        kalan, elenen, turetilen = _calistir(girdiler, "ru")
        assert len(kalan) == 2 and elenen == {} and turetilen == {}

    def test_sirasi_bozuk_sozcukler_celiskidir(self):
        girdiler = [_g("heat pump", "ısı pompası"),
                    _g("heat pump unit", "pompa ısı birimi")]
        _kalan, elenen, _t = _calistir(girdiler)
        assert elenen

    def test_baska_sozcuk_yine_celiskidir(self):
        # İyelik eki hoşgörüsü başka sözcüğü örtmez: "pompası" / "tulumba".
        girdiler = [_g("heat pump", "ısı pompası"),
                    _g("heat pump housing", "ısı tulumbası gövdesi")]
        _kalan, elenen, _t = _calistir(girdiler)
        assert elenen  # çelişki görüldü


# ===========================================================================
# Tek sözcüklü terimin karşılığı bileşikten alınır
# ===========================================================================

class TestTekSozcukBilesiktenCozulur:
    def test_oteki_sozcuk_sozlukte_giris(self):
        girdiler = [_g("spring", "kaynak"), _g("constant", "sabit"),
                    _g("spring constant", "yay sabiti")]
        kalan, elenen, turetilen = _calistir(girdiler)
        assert kalan == {"spring": "yay", "constant": "sabit",
                         "spring constant": "yay sabiti"}
        assert elenen == {}
        assert turetilen == {"spring": ("kaynak", "yay",
                                        ks.DUZELTME_BILESIKTEN)}

    def test_rusca_ilgi_halindeki_terim(self):
        # "R + terim(ilgi hâli)": Türkçede terim başa geçer. Tamlayan ekli
        # biçim ("tankın") yalını sözlükte geçtiği için yalına iner.
        girdiler = [_g("длина", "uzunluk"), _g("стенка", "duvar"),
                    _g("сосуд", "damar"),
                    _g("длина сосуда", "tankın uzunluğu"),
                    _g("стенка сосуда", "tank duvarı")]
        kalan, elenen, turetilen = _calistir(girdiler, "ru")
        assert kalan["сосуд"] == "tank"
        assert kalan["длина сосуда"] == "tankın uzunluğu"
        assert kalan["стенка сосуда"] == "tank duvarı"
        assert elenen == {}
        assert turetilen["сосуд"][:2] == ("damar", "tank")

    def test_oteki_sozcuk_ortak_sozcuk_cogunluguyla_bilinir(self):
        # "vector" tek başına giriş değil; dört girişte "vektör".
        girdiler = [_g("radius vector", "yarıçap vektörü"),
                    _g("velocity vector", "hız vektörü"),
                    _g("position vector", "konum vektörü"),
                    _g("vorticity", "girdaplık"),
                    _g("vorticity vector", "çevrinti vektörü")]
        kalan, elenen, turetilen = _calistir(girdiler)
        assert kalan["vorticity"] == "çevrinti"
        assert kalan["vorticity vector"] == "çevrinti vektörü"
        assert elenen == {}
        assert "vorticity" in turetilen

    def test_elle_dogrulanmis_bilesikten_cozulur(self):
        girdiler = [_g("orbit", "yörünge çizgisi"), _g("period", "dönem"),
                    _g("orbit period", "yörünge dönemi", ks.KAYNAK_CURATED)]
        kalan, elenen, _t = _calistir(girdiler)
        assert kalan["orbit"] == "yörünge"
        assert kalan["orbit period"] == "yörünge dönemi"
        assert elenen == {}

    def test_oteki_sozcuk_bilinmiyorsa_cozulmez(self):
        # "index" sözlükte yok: hangi sözcüğün terime ait olduğu bilinemez.
        # Terim elenir, bağımsız okuma olan bileşik kalır.
        girdiler = [_g("viscosity", "akmazlık"),
                    _g("viscosity index", "viskozite indeksi")]
        kalan, elenen, turetilen = _calistir(girdiler)
        assert kalan == {"viscosity index": "viskozite indeksi"}
        assert elenen == {"viscosity": ks.NEDEN_CELISKI}
        assert turetilen == {}

    def test_bilesikler_anlasamiyorsa_cozulmez(self):
        girdiler = [_g("jet", "püskürtme"), _g("engine", "motor"),
                    _g("nozzle", "lüle"),
                    _g("jet engine", "tepkili motor"),
                    _g("jet nozzle", "fıskiye lülesi")]
        kalan, elenen, turetilen = _calistir(girdiler)
        assert "jet" not in kalan and elenen == {"jet": ks.NEDEN_CELISKI}
        assert turetilen == {}

    def test_kalan_cok_sozcukluyse_cozulmez(self):
        girdiler = [_g("thrust", "çekiş"), _g("force", "kuvvet"),
                    _g("thrust force", "itme gücü kuvveti")]
        kalan, elenen, turetilen = _calistir(girdiler)
        assert "thrust" not in kalan and turetilen == {}

    def test_belirsiz_tamlayan_eki_cozulmez(self):
        # "kabinin" yalın mı ("kabin" + in) çekimli mi bilinemez ve yalını
        # sözlükte başka yerde geçmiyor: uydurulmaz.
        girdiler = [_g("длина", "uzunluk"), _g("отсек", "bölme"),
                    _g("длина отсека", "kabinin uzunluğu")]
        kalan, _elenen, turetilen = _calistir(girdiler, "ru")
        assert "отсек" not in kalan and turetilen == {}

    def test_elle_dogrulanmis_terim_degismez(self):
        girdiler = [_g("spring", "kaynak", ks.KAYNAK_CURATED),
                    _g("constant", "sabit"),
                    _g("spring constant", "yay sabiti")]
        kalan, elenen, turetilen = _calistir(girdiler)
        assert kalan["spring"] == "kaynak"
        # bileşik alt terimden türetilir: "kaynak sabiti"
        assert kalan["spring constant"] == "kaynak sabiti"
        assert turetilen == {"spring constant": ("yay sabiti", "kaynak sabiti",
                                                 ks.DUZELTME_ALT_TERIMDEN)}
        assert elenen == {}


# ===========================================================================
# Alt terim sözlükte: çelişen bileşik türetilir ya da elenir
# ===========================================================================

class TestBilesikAltTerimdenTuretilir:
    def test_cogunlugun_destekledigi_alt_terimden_turetilir(self):
        girdiler = [_g("relative", "göreli"),
                    _g("relative motion", "göreli hareket"),
                    _g("relative speed", "göreli hız"),
                    _g("position", "konum"),
                    _g("relative position", "göreceli konum")]
        kalan, elenen, turetilen = _calistir(girdiler)
        assert kalan["relative position"] == "göreli konum"
        assert elenen == {}
        assert turetilen == {"relative position": (
            "göreceli konum", "göreli konum", ks.DUZELTME_ALT_TERIMDEN)}

    def test_oteki_sozcuk_bilinmiyorsa_bilesik_elenir(self):
        girdiler = [_g("relative", "göreli"),
                    _g("relative motion", "göreli hareket"),
                    _g("relative speed", "göreli hız"),
                    _g("relative position", "göreceli konum")]
        kalan, elenen, turetilen = _calistir(girdiler)
        assert elenen == {"relative position": ks.NEDEN_CELISKI}
        assert turetilen == {} and "relative" in kalan

    def test_ek_gerektiren_dizilis_turetilmez(self):
        # Bileşikte terimin yeri tamlayan ekli ("tulumbanın"): alt terimin
        # karşılığına ek üretmek gerekir; türetilmez, bileşik elenir.
        girdiler = [_g("pump", "pompa", ks.KAYNAK_CURATED),
                    _g("housing", "gövde"),
                    _g("pump housing", "tulumbanın gövdesi")]
        kalan, elenen, turetilen = _calistir(girdiler)
        assert elenen == {"pump housing": ks.NEDEN_CELISKI}
        assert turetilen == {} and kalan["pump"] == "pompa"

    def test_bas_ad_iyelik_ekliyse_turetilmez(self):
        # Terim bileşiğin baş adı ve karşılığı iyelik ekli ("basıncı"):
        # alt terimin karşılığına ek üretmek gerekir.
        girdiler = [_g("pressure", "basınç", ks.KAYNAK_CURATED),
                    _g("vapor", "buhar"),
                    _g("vapor pressure", "buhar tazyiki")]
        kalan, elenen, turetilen = _calistir(girdiler)
        assert elenen == {"vapor pressure": ks.NEDEN_CELISKI}
        assert turetilen == {}

    def test_elle_dogrulanmis_bilesik_degismez(self):
        girdiler = [_g("relative", "göreli", ks.KAYNAK_CURATED),
                    _g("position", "konum"),
                    _g("relative position", "göreceli konum",
                       ks.KAYNAK_CURATED)]
        kalan, elenen, turetilen = _calistir(girdiler)
        assert kalan["relative position"] == "göreceli konum"
        assert elenen == {} and turetilen == {}


# ===========================================================================
# Çok sözcüklü alt terim: çözülemeyen çelişki
# ===========================================================================

class TestCokSozcukluAltTerim:
    def test_ayni_sozcugu_paylasan_celiski_ikisini_de_eler(self):
        # Bileşik, alt terimin karşılığının bir sözcüğünü taşıyor ama
        # tamamını taşımıyor: bağımsız bir okuma değil, tutarsız bir kısaltma.
        girdiler = [_g("angular rate", "dönme oranı"),
                    _g("angular rate sensor", "dönme algılayıcısı"),
                    _g("flow rate", "debi")]
        kalan, elenen, turetilen = _calistir(girdiler)
        assert kalan == {"flow rate": "debi"}
        assert elenen == {"angular rate": ks.NEDEN_CELISKI,
                          "angular rate sensor": ks.NEDEN_CELISKI}
        assert turetilen == {}

    def test_ortak_sozcugu_olmayan_bilesik_elenir(self):
        # Tek uymayan bileşik ve hiçbir kanıt yok: ikisi de girmez.
        girdiler = [_g("heat flux", "ısı akısı"),
                    _g("heat flux density", "termal yoğunluk")]
        kalan, elenen, _t = _calistir(girdiler)
        assert kalan == {}
        assert elenen == {"heat flux": ks.NEDEN_CELISKI,
                          "heat flux density": ks.NEDEN_CELISKI}

    def test_elle_dogrulanmis_bilesik_elenmez(self):
        girdiler = [_g("angular rate", "dönme oranı"),
                    _g("angular rate sensor", "dönme algılayıcısı",
                       ks.KAYNAK_CURATED)]
        kalan, elenen, _t = _calistir(girdiler)
        assert kalan == {"angular rate sensor": "dönme algılayıcısı"}
        assert elenen == {"angular rate": ks.NEDEN_CELISKI}


# ===========================================================================
# Anahtar terim: çözülemeyen çelişkide kalması isteğe bağlıdır
# ===========================================================================

class TestAnahtarTerim:
    """``anahtar_terimler`` verilirse anahtar terim kendi karşılığıyla
    kalır (kurulumda varsayılan KAPALI: bkz. TestAnahtarTerimRaporu)."""

    SUPAP_GIRDILERI = [("valve", "supap"), ("valve seat", "vana yuvası")]

    def test_anahtar_terim_cozulemese_de_kalir(self):
        girdiler = [_g(k, h) for k, h in self.SUPAP_GIRDILERI]
        kalan, elenen, turetilen = _calistir(
            girdiler, anahtar_terimler={"valve"})
        assert kalan == {"valve": "supap"}
        assert elenen == {"valve seat": ks.NEDEN_CELISKI}
        assert turetilen == {}

    def test_anahtar_olmayan_terim_elenir(self):
        girdiler = [_g(k, h) for k, h in self.SUPAP_GIRDILERI]
        kalan, elenen, _t = _calistir(girdiler)
        assert kalan == {"valve seat": "vana yuvası"}
        assert elenen == {"valve": ks.NEDEN_CELISKI}

    def test_anahtar_terim_cozulebiliyorsa_bilesikten_alinir(self):
        girdiler = [_g("seat", "yuva"), _g("valve", "supap"),
                    _g("valve seat", "vana yuvası")]
        kalan, elenen, turetilen = _calistir(
            girdiler, anahtar_terimler={"valve"})
        assert kalan["valve"] == "vana" and elenen == {}
        assert "valve" in turetilen

    def test_cok_sozcuklu_terim_anahtar_sayilmaz(self):
        girdiler = [_g("angular rate", "dönme oranı"),
                    _g("angular rate sensor", "dönme algılayıcısı")]
        kalan, _elenen, _t = _calistir(
            girdiler, anahtar_terimler={"angular rate"})
        assert kalan == {}


ITKI_GOVDE = "\n\n".join([
    "\\chapter{Тяга и расход}",
    "Тяга меняется при запуске. Мы измеряем тягу на стенде. Значение тяги "
    "записывают каждую секунду. Тяга зависит от давления. Сила тяги "
    "приложена к раме. Эту силу тяги передаёт рама.",
    "Сила действует на раму. Величину силы показывает прибор. Под "
    "действием силы рама гнётся. Эта сила постоянна.",
    "Расход топлива постоянен. Величину расхода задаёт насос. От "
    "расхода зависит тяга. Этот расход измеряют датчиком.",
])

ITKI_CEVAPLARI = {
    "тяга": "çekim kuvveti",        # tek başına: başka anlam
    "сила тяги": "itiş kuvveti",    # bileşikte: bağlamıyla doğru okuma
    "сила": "kuvvet",
    "расход": "debi",
}


SUPAP_GOVDE = "\n\n".join([
    "\\chapter{Клапан и насос}",
    "Клапан открывается быстро. Мы проверяем клапан каждый день. Ход "
    "клапана мал. К клапану подводят газ. Седло клапана изношено. Новое "
    "седло клапана ставят на заводе.",
])

SUPAP_CEVAPLARI = {"клапан": "supap", "седло клапана": "vana yuvası"}


class TestAnahtarTerimRaporu:
    """Çelişkisi çözülemeyen anahtar terim varsayılan olarak ELENİR (sözlüğün
    kendi içinde çelişen cevap kitaba yayılmaz) ve ayrıca raporlanır."""

    def _hazirla(self, tmp_path):
        motor = SahteSozlukMotoru(SUPAP_CEVAPLARI)
        return ks.kitap_sozlugu_hazirla(SUPAP_GOVDE, "ru", tmp_path,
                                        cevirmen_saglayici=lambda: motor)

    def test_varsayilan_anahtar_terim_elenir_ve_raporlanir(self, tmp_path,
                                                           caplog):
        with caplog.at_level(logging.INFO, logger="latex_pipeline.kitap_sozlugu"):
            sozluk = self._hazirla(tmp_path).sozluk()
        assert sozluk == {"седло клапана": "vana yuvası"}
        rapor = json.loads((tmp_path / ks.SOZLUK_RAPOR_ADI)
                           .read_text(encoding="utf-8"))
        assert rapor["anahtar_eksik"] == ["клапан"]
        elenen = {e["kaynak"]: e for e in rapor["elenenler"]}
        assert elenen["клапан"]["neden"] == ks.NEDEN_CELISKI
        assert elenen["клапан"]["anahtar"] is True
        metin = "\n".join(r.getMessage() for r in caplog.records)
        assert "sözlüğe giremeyen anahtar terim 1 " in metin
        assert "клапан" in metin

    def test_bayrak_acikken_anahtar_terim_kalir(self, tmp_path, monkeypatch):
        monkeypatch.setattr(ks, "ANAHTAR_TERIM_CELISKIDE_KALIR", True)
        sozluk = self._hazirla(tmp_path).sozluk()
        assert sozluk == {"клапан": "supap"}
        rapor = json.loads((tmp_path / ks.SOZLUK_RAPOR_ADI)
                           .read_text(encoding="utf-8"))
        assert rapor["anahtar_eksik"] == []
        assert [e["kaynak"] for e in rapor["elenenler"]] == ["седло клапана"]

    def test_cozulen_anahtar_terim_eksik_sayilmaz(self, tmp_path):
        motor = SahteSozlukMotoru(ITKI_CEVAPLARI)
        ks.kitap_sozlugu_hazirla(ITKI_GOVDE, "ru", tmp_path,
                                 cevirmen_saglayici=lambda: motor)
        rapor = json.loads((tmp_path / ks.SOZLUK_RAPOR_ADI)
                           .read_text(encoding="utf-8"))
        assert rapor["anahtar_eksik"] == []
        assert rapor["anahtar_terim"] >= 3


class TestAnahtarTerimSecimi:
    ANAHTAR_SECIM_GOVDESI = "\n\n".join([
        "\\chapter{Тяга и расход}",
        "Тяга меняется при запуске. Мы измеряем тягу на стенде. Значение тяги "
        "записывают каждую секунду. Тяга зависит от давления.",
        "Расход топлива постоянен. Величину расхода задаёт насос. От "
        "расхода зависит тяга. Этот расход измеряют датчиком.",
        "Датчик стоит на стенде. Показания датчика записывают. К датчику "
        "подводят провод. Этот датчик точен.",
    ])

    def test_basliktaki_tek_sozcuk_anahtardir(self):
        adaylar = ks.aday_terimler(self.ANAHTAR_SECIM_GOVDESI, "ru")
        anahtar = ks.anahtar_terimler(adaylar, self.ANAHTAR_SECIM_GOVDESI, "ru")
        assert "тяга" in anahtar and "расход" in anahtar

    def test_cok_sozcuklu_aday_anahtar_degildir(self):
        adaylar = ks.aday_terimler(self.ANAHTAR_SECIM_GOVDESI, "ru")
        anahtar = ks.anahtar_terimler(adaylar, self.ANAHTAR_SECIM_GOVDESI, "ru")
        assert all(" " not in t for t in anahtar)

    def test_baslik_yoksa_en_sik_tek_sozcukler(self):
        govde = self.ANAHTAR_SECIM_GOVDESI.split("\n\n", 1)[1]
        adaylar = ks.aday_terimler(govde, "ru")
        anahtar = ks.anahtar_terimler(adaylar, govde, "ru")
        tekler = [a.terim.lower() for a in adaylar if a.sozcuk_sayisi == 1]
        assert anahtar == frozenset(tekler[:ks.ANAHTAR_TERIM_UST_SIRA])


# ===========================================================================
# Uçtan uca: sözlük kurulumu, rapor, günlük (iki sahte motor profili)
# ===========================================================================

class TestUctanUca:
    def _hazirla(self, tmp_path, profil):
        motor = SahteSozlukMotoru(ITKI_CEVAPLARI, profil=profil)
        return ks.kitap_sozlugu_hazirla(ITKI_GOVDE, "ru", tmp_path,
                                        cevirmen_saglayici=lambda: motor)

    @pytest.mark.parametrize("profil", ["hymt", "sohbet"])
    def test_anahtar_terim_sozluge_girer(self, tmp_path, profil):
        sozluk = self._hazirla(tmp_path, profil).sozluk()
        assert sozluk["тяга"] == "itiş"
        assert sozluk["сила тяги"] == "itiş kuvveti"
        assert sozluk["сила"] == "kuvvet"

    @pytest.mark.parametrize("profil", ["hymt", "sohbet"])
    def test_baslik_istemine_terim_girer(self, tmp_path, profil):
        sozluk = self._hazirla(tmp_path, profil)
        for bicim in ("hymt", "chat"):
            blok = sozluk.istem_bloku("Тяга и расход", bicim=bicim)
            assert "тяга" in blok and "itiş" in blok

    def test_sozluk_dosyasinin_bicimi_degismez(self, tmp_path):
        self._hazirla(tmp_path, "hymt")
        satirlar = (tmp_path / ks.SOZLUK_DOSYA_ADI).read_text(
            encoding="utf-8").splitlines()
        veri = [s for s in satirlar if s and not s.startswith("#")]
        assert veri and all(len(s.split("\t")) == 2 for s in veri)
        assert "тяга\titiş" in veri
        # eski okuyucu aynı dosyayı okur
        okunan = {g.kaynak: g.hedef
                  for g in ks.tsv_oku(tmp_path / ks.SOZLUK_DOSYA_ADI)}
        assert okunan["тяга"] == "itiş"

    def test_rapor_turetmeyi_ve_ham_cevabi_yazar(self, tmp_path):
        self._hazirla(tmp_path, "hymt")
        rapor = json.loads((tmp_path / ks.SOZLUK_RAPOR_ADI)
                           .read_text(encoding="utf-8"))
        giris = {g["kaynak"]: g for g in rapor["girisler"]}["тяга"]
        assert giris["hedef"] == "itiş"
        assert giris["ham"] == "çekim kuvveti"
        assert ks.DUZELTME_BILESIKTEN in giris["duzeltmeler"]
        assert "сила тяги" in giris["turetme"]
        assert all(e["kaynak"] != "тяга" for e in rapor["elenenler"])

    def test_turetme_gunluge_yazilir(self, tmp_path, caplog):
        with caplog.at_level(logging.INFO, logger="latex_pipeline.kitap_sozlugu"):
            self._hazirla(tmp_path, "hymt")
        metin = "\n".join(r.getMessage() for r in caplog.records)
        assert "тяга" in metin and "itiş" in metin and "türetildi" in metin
