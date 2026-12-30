# -*- coding: utf-8 -*-
"""Kitap sözlüğü: uzun terim / kısa terim çelişkisi, sözlüğe girmeyen sıradan
sözcükler, gezegen adları, isteme girecek terimlerin seçimi ve genel sözlükle
çelişki. Bütün cümleler sentetiktir; çevirmen sahtedir (model yüklenmez)."""

import json

import pytest

from latex_pipeline import kitap_sozlugu as ks
from latex_pipeline.kitap_sozlugu import KitapSozlugu, SozlukGirdisi
from tests.fakes.c2_sahte_sozluk_motoru import SahteSozlukMotoru


def _g(kaynak, hedef, tur=ks.KAYNAK_MODEL):
    return SozlukGirdisi(kaynak, hedef, kaynak_turu=tur)


def _coz(girdiler, dil="en"):
    turetilen = []
    kalan, elenen = ks.sozluk_ici_tutarlilik(girdiler, dil,
                                             turetilenler=turetilen)
    return ({g.kaynak: g.hedef for g in kalan},
            {g.kaynak: neden for g, neden, _a in elenen},
            {g.kaynak: eski for g, eski, _t, _a in turetilen})


# ===========================================================================
# Uzun terim, sözlükteki kısa terimin karşılığını taşır
# ===========================================================================

class TestUzunTerimKisaTerimleCelisir:
    def test_uzun_terim_kisa_terimin_karsiligiyla_kurulur(self):
        # "vector" tek başına giriş değil; öteki girişlerde "vektör".
        girdiler = [_g("angular momentum", "açısal momentum"),
                    _g("velocity vector", "hız vektörü"),
                    _g("position vector", "konum vektörü"),
                    _g("unit vector", "birim vektör"),
                    _g("angular momentum vector", "eylemsizlik vektörü")]
        kalan, elenen, turetilen = _coz(girdiler)
        assert kalan["angular momentum"] == "açısal momentum"
        assert kalan["angular momentum vector"] == "açısal momentum vektörü"
        assert elenen == {}
        assert turetilen == {"angular momentum vector": "eylemsizlik vektörü"}

    def test_kanitsiz_celiskide_ikisi_de_girmez(self):
        # Hangisinin doğru olduğu bilinmiyor: sözlükte olmayan terim, bütün
        # kitaba yayılan yanlış terimden daha az zarar verir.
        girdiler = [_g("heat flux", "ısı akısı"),
                    _g("heat flux density", "termal yoğunluk")]
        kalan, elenen, turetilen = _coz(girdiler)
        assert kalan == {} and turetilen == {}
        assert elenen == {"heat flux": ks.NEDEN_CELISKI,
                          "heat flux density": ks.NEDEN_CELISKI}

    def test_yanlis_kisa_terim_dogru_bilesigi_eleyemez(self):
        # "momentum" iki dilde aynı yazılır: bileşiğin karşılığı kanıtlı.
        girdiler = [_g("angular momentum", "eylemsizlik momenti"),
                    _g("angular momentum vector", "açısal momentum vektörü")]
        kalan, elenen, _t = _coz(girdiler)
        assert kalan == {"angular momentum vector": "açısal momentum vektörü"}
        assert elenen == {"angular momentum": ks.NEDEN_CELISKI}

    def test_dogrulanmis_terim_modelin_yanlisinin_onune_gecer(self):
        """Gerçek koşuda model "angular momentum"a "eylemsizlik momenti" demiş,
        sözlük bunu 25 yere yaymıştı."""
        curated = ks.curated_terimleri()
        assert curated["angular momentum"] == "açısal momentum"
        assert curated["moment of inertia"] == "eylemsizlik momenti"
        girdiler = [ks.SozlukGirdisi("angular momentum", curated["angular momentum"],
                                     kaynak_turu=ks.KAYNAK_CURATED),
                    _g("velocity vector", "hız vektörü"),
                    _g("position vector", "konum vektörü"),
                    _g("unit vector", "birim vektör"),
                    _g("angular momentum vector", "eylemsizlik vektörü")]
        kalan, _e, _t = _coz(girdiler)
        assert kalan["angular momentum"] == "açısal momentum"
        assert kalan["angular momentum vector"] == "açısal momentum vektörü"

    def test_azinlikta_kalan_kisa_terim_dogru_bilesikleri_eleyemez(self):
        girdiler = [_g("specific impulse", "belirli dürtü"),
                    _g("vacuum specific impulse", "vakum belirli dürtü"),
                    _g("specific impulse value", "özgül itki değeri"),
                    _g("sea specific impulse", "deniz özgül itkisi")]
        kalan, _e, _t = _coz(girdiler)
        assert {"specific impulse value", "sea specific impulse"} <= set(kalan)
        assert "specific impulse" not in kalan

    def test_esitlikte_kisa_terim_kalir(self):
        # Bir bileşik uyuyor, biri uymuyor: kısa terimin kendisi de oydur.
        girdiler = [_g("angular momentum", "açısal momentum"),
                    _g("angular momentum equation", "açısal momentum denklemi"),
                    _g("angular momentum vector", "eylemsizlik vektörü")]
        kalan, elenen, _t = _coz(girdiler)
        assert set(kalan) == {"angular momentum", "angular momentum equation"}
        assert elenen == {"angular momentum vector": ks.NEDEN_CELISKI}

    def test_es_anlamli_secimde_kanit_yoksa_ikisi_de_girmez(self):
        # "etki alanı" / "nüfuz alanı": tutarsız seçim, hangisinin yerleşik
        # terim olduğu metinden anlaşılmaz.
        girdiler = [_g("sphere of influence", "etki alanı"),
                    _g("planet's sphere of influence",
                       "gezegenin nüfuz alanı")]
        kalan, elenen, _t = _coz(girdiler)
        assert kalan == {}
        assert set(elenen) == {"sphere of influence", "planet's sphere of influence"}

    def test_iki_bagimsiz_bilesik_kisa_terimi_eler(self):
        # İki uzun terim kendi aralarında aynı okumada anlaşıyor.
        girdiler = [_g("heat flux", "termal geçiş"),
                    _g("heat flux sensor", "ısı akısı algılayıcısı"),
                    _g("heat flux map", "ısı akısı haritası")]
        kalan, elenen, _t = _coz(girdiler)
        assert elenen == {"heat flux": ks.NEDEN_CELISKI}
        assert len(kalan) == 2

    @pytest.mark.parametrize("dil,kisa,uzun", [
        ("de", ("axiales Moment", "eksenel moment"),
         ("axiales Moment Diagramm", "yatay çizelge")),
        ("fr", ("moment cinétique", "açısal momentum"),
         ("moment cinétique total", "bütün eylemsizlik")),
        ("es", ("momento angular", "açısal momentum"),
         ("momento angular total", "bütün eylemsizlik")),
        ("it", ("momento angolare", "açısal momentum"),
         ("momento angolare totale", "bütün eylemsizlik")),
        ("ru", ("угловой момент", "açısal momentum"),
         ("угловой момент ротора", "rotor eylemsizliği")),
    ])
    def test_oteki_kaynak_dillerde_de(self, dil, kisa, uzun):
        kalan, elenen, _t = _coz([_g(*kisa), _g(*uzun)], dil)
        # Yazım kanıtı yalnız Almancada var ("Moment" -> "moment").
        assert kalan == ({kisa[0]: kisa[1]} if dil == "de" else {})
        assert elenen[uzun[0]] == ks.NEDEN_CELISKI

    def test_moment_ve_momentum_ayri_sozcuktur(self):
        # "moment" "momentum"un içinde geçmez; bileşik ad bilerek farklıdır.
        girdiler = [_g("moment", "moment"), _g("momentum", "momentum"),
                    _g("angular momentum", "açısal momentum"),
                    _g("moment of inertia", "eylemsizlik momenti"),
                    _g("bending moment", "eğilme momenti")]
        kalan, elenen, turetilen = _coz(girdiler)
        assert len(kalan) == 5 and elenen == {} and turetilen == {}


# ===========================================================================
# Sıradan tek sözcük başlıkta geçse de sözlüğe girmez
# ===========================================================================

# Kısa ya da çok genel ad ("thrust", "poids", "Schub"). Gerçek modelle ölçüldü:
# model bunları cümle içinde zaten doğru çeviriyor; tek başına sorulunca verdiği
# karşılık çoğu kez yanlış ("body": "vücut"), doğru olduğunda da isteme girince
# ek yanlış yapışıyor ("kütle" + "inden"). Sözlük yalnız ayırt edici terim taşır.
SIRADAN_SOZCUK_GOVDELERI = {
    "en": ("thrust", "\n\n".join([
        "\\section{Thrust}",
        "The thrust rises with the flow. We measure thrust on a stand. "
        "Then the thrust falls. A small thrust is enough.",
        "Loss of thrust is rare. We plot the thrust against time.",
    ])),
    "fr": ("poids", "\n\n".join([
        "\\section{Poids}",
        "Le poids augmente. Nous mesurons le poids au sol. On note "
        "le poids.",
        "On calcule le poids avec soin. Un poids faible suffit.",
    ])),
    "es": ("empuje", "\n\n".join([
        "\\section{Empuje}",
        "El empuje aumenta. Medimos el empuje en el banco. El empuje baja.",
        "Se calcula el empuje con cuidado. Un empuje menor basta.",
    ])),
    "it": ("spinta", "\n\n".join([
        "\\section{Spinta}",
        "La spinta aumenta. Misuriamo la spinta al banco. La spinta cala.",
        "Si calcola la spinta con cura. Una spinta minore basta.",
    ])),
    "de": ("Schub", "\n\n".join([
        "\\section{Schub}",
        "Der Schub steigt. Wir messen den Schub am Stand. Man sieht den Schub.",
        "Man berechnet den Schub genau. Dann sinkt der Schub.",
    ])),
}


class TestSiradanSozcukGirmez:
    @pytest.mark.parametrize("dil", sorted(SIRADAN_SOZCUK_GOVDELERI))
    def test_kisa_genel_ad_baslikta_gecse_de_aday_olmaz(self, dil):
        sozcuk, govde = SIRADAN_SOZCUK_GOVDELERI[dil]
        assert sozcuk not in [a.terim for a in ks.aday_terimler(govde, dil)]

    def test_aday_siniri_kesindir(self):
        # Başlıkta geçen terim de sınırı aşmaz.
        dolgu = " ".join("The copper valve %s. We test the copper valve."
                         % f for f in ("opens", "closes", "leaks"))
        govde = ("\\section{Radiation pressure}\n\n" + dolgu
                 + "\n\nThe radiation pressure is weak. "
                 "We add the radiation pressure.")
        assert len(ks.aday_terimler(govde, "en", en_cok=1)) == 1

    def test_rusca_sifat_disil_ekle_yazilmaz(self):
        # "-ой" dişil çekim ekidir de: kitapta "-ый" yazımı varken eril adın
        # yalın sıfatı odur.
        govde = ("Работа турбинной установки идёт. Рядом с турбинной "
                 "установкой стоит насос. У турбинной установки есть вал. "
                 "Турбинный насос новый. Мы видим турбинный насос. Давление "
                 "турбинного насоса мало. От турбинного насоса идёт труба.")
        terimler = [a.terim for a in ks.aday_terimler(govde, "ru")]
        assert "турбинный насос" in terimler
        assert "турбинной насос" not in terimler


# ===========================================================================
# İsteme girecek terimlerin seçimi
# ===========================================================================

class TestIstemSecimi:
    def test_istem_siniri_asilinca_cok_sozcuklu_terim_once(self):
        # Uzun paragrafta sıradan tek sözcükler, asıl terimleri istemden
        # dışarı itmez; verilen çiftler metindeki sırayla kalır.
        tekler = ["valve", "pump", "seal", "shaft", "wheel", "motor", "gear"]
        girdiler = [_g(t, t + "-tr") for t in tekler]
        girdiler += [_g("duty point", "çalışma noktası")]
        sozluk = KitapSozlugu(girdiler, "en", istem_acik=True)
        metin = "The " + ", the ".join(tekler) + " and the duty point."
        verilen = sozluk.segment_terimleri(metin)
        assert len(verilen) == ks.ISTEM_EN_COK_TERIM
        assert verilen[-1] == ("duty point", "çalışma noktası")
        assert [k for k, _h in verilen[:-1]] == tekler[:len(verilen) - 1]


# ===========================================================================
# Gezegen adları
# ===========================================================================

GEZEGEN_GOVDELERI = {
    "en": ("Mercury", "Mercury is close to the Sun. Venus and Mars follow. "
                      "We observe Mercury at dawn."),
    "de": ("Merkur", "Der Planet Merkur ist klein. Venus und Mars folgen. "
                     "Wir sehen den Merkur selten."),
    "fr": ("Mercure", "La planète Mercure est petite. Vénus et Mars suivent. "
                      "On voit Mercure le matin."),
    "es": ("Mercurio", "El planeta Mercurio es pequeño. Venus y Marte siguen. "
                       "Vemos a Mercurio al alba."),
    "it": ("Mercurio", "Il pianeta Mercurio è piccolo. Venere e Marte "
                       "seguono. Vediamo Mercurio all'alba."),
    "ru": ("Меркурий", "Планета Меркурий мала. За ней идут Венера и Марс. "
                       "Мы видим орбиту Меркурия утром."),
}


class TestGezegenAdlari:
    @pytest.mark.parametrize("dil", sorted(GEZEGEN_GOVDELERI))
    def test_merkur_kesin_giristir(self, dil, tmp_path):
        ad, govde = GEZEGEN_GOVDELERI[dil]
        motor = SahteSozlukMotoru({ad: "Cıva"})
        sozluk = ks.kitap_sozlugu_hazirla(govde * 3, dil, tmp_path,
                                          cevirmen_saglayici=lambda: motor,
                                          curated={})
        assert sozluk.sozluk()[ad] == "Merkür"
        assert ad not in motor.sorulan_terimler()
        assert (ad, "Merkür") in sozluk.segment_terimleri(govde)
        rapor = ks.sozluk_raporu_oku(tmp_path)
        assert {g["kaynak"]: g["kaynak_turu"] for g in rapor["girisler"]}[ad] \
            == ks.KAYNAK_GEZEGEN

    @pytest.mark.parametrize("dil,govde", [
        ("en", "Mercury is a liquid metal. We heat the Mercury sample. "
               "Oxygen and Mercury react."),
        ("fr", "Mercure est un métal liquide. Mars 1920 : essai du Mercure."),
        ("es", "Mercurio es un metal. El Mercurio reacciona con Oxígeno."),
        ("it", "Mercurio è un metallo. Il Mercurio reagisce."),
    ])
    def test_kimya_kitabinda_girmez(self, dil, govde):
        assert ks.gezegen_girisleri(govde, dil) == []

    def test_kucuk_harfli_metal_de_geciyorsa_girmez(self):
        # Sözlük eşleşmesi harf büyüklüğüne bakmaz: aynı kitapta cıva da
        # anlatılıyorsa kesin giriş onu da "Merkür" yapardı.
        govde = ("Mercury, Venus and Mars are planets. "
                 "The gauge is filled with mercury.")
        adlar = {g.kaynak for g in ks.gezegen_girisleri(govde, "en")}
        assert "Mercury" not in adlar and "Venus" in adlar

    def test_oteki_gezegenlerin_turkce_yazimi(self):
        govde = "Jupiter, Saturn, Uranus and Neptune are giants."
        assert {g.kaynak: g.hedef for g in ks.gezegen_girisleri(govde, "en")} \
            == {"Jupiter": "Jüpiter", "Saturn": "Satürn", "Uranus": "Uranüs",
                "Neptune": "Neptün"}

    def test_arac_adlari_gezegen_kaniti_degildir(self):
        govde = ("The Saturn-5 rocket and the Mars-3 and Venus-9 probes flew. "
                 "Mercury is toxic.")
        assert ks.gezegen_girisleri(govde, "en") == []

    def test_iyelik_ekli_ad_eslesir(self):
        govde = "Venus and Mars move. Mercury's orbit is eccentric."
        girdiler = ks.gezegen_girisleri(govde, "en")
        sozluk = KitapSozlugu(girdiler, "en", istem_acik=True)
        assert ("Mercury", "Merkür") in \
            sozluk.segment_terimleri("Mercury's orbit is eccentric.")

    def test_bilesik_gezegen_adiyla_celisemez(self):
        girdiler = [_g("Mercury", "Merkür", ks.KAYNAK_GEZEGEN),
                    _g("Mercury orbit", "cıva yörüngesi"),
                    _g("orbit", "yörünge")]
        kalan, _elenen, _t = _coz(girdiler)
        assert kalan["Mercury"] == "Merkür"
        assert "cıva" not in " ".join(kalan.values())

    def test_kullanici_sozlugu_ezilmez(self, tmp_path):
        ks.tsv_yaz(tmp_path / ks.SOZLUK_DOSYA_ADI,
                   [SozlukGirdisi("Mercury", "Mercury")])
        sozluk = ks.kitap_sozlugu_hazirla(
            GEZEGEN_GOVDELERI["en"][1], "en", tmp_path, curated={})
        assert sozluk.sozluk() == {"Mercury": "Mercury"}


# ===========================================================================
# Kitap sözlüğü genel sözlükten önce gelir
# ===========================================================================

class TestKitapSozluguOncelikli:
    def test_ayni_kokten_tureyen_terim_de_celisir(self):
        # Kitap "token" için "jeton" seçmiş: genel sözlüğün "tokenization" ->
        # "belirteçleme" kuralı da kitabın seçimiyle çelişir.
        s = ks.KarsilikSecimleri(KitapSozlugu([_g("token", "jeton")], "en"))
        assert s.celisir_mi("token", "belirteç")
        assert s.celisir_mi("tokens", "belirteçler")
        assert s.celisir_mi("tokenization", "belirteçleme")
        assert s.celisir_mi("tokenizer", "belirteçleyici")

    def test_uyumlu_turetme_celismez(self):
        s = ks.KarsilikSecimleri(KitapSozlugu(
            [_g("token", "belirteç"), _g("transform", "dönüşüm"),
             _g("orbit", "yörünge")], "en"))
        assert not s.celisir_mi("tokenization", "belirteçleme")
        assert not s.celisir_mi("transformer", "dönüştürücü")
        assert not s.celisir_mi("orbital", "yörüngesel")

    def test_kisa_ortak_bas_turetme_sayilmaz(self):
        s = ks.KarsilikSecimleri(KitapSozlugu(
            [_g("mass", "kütle"), _g("cat", "kedi")], "en"))
        assert not s.celisir_mi("massage", "masaj")
        assert not s.celisir_mi("catalyst", "katalizör")
        assert not s.celisir_mi("thrust", "itki")

    def test_cok_sozcuklu_genel_giris_alt_terimle_celisir(self):
        s = ks.KarsilikSecimleri(KitapSozlugu([_g("thrust", "itme kuvveti")],
                                              "en"))
        assert s.alt_terimi_celisir_mi("Thrust Coefficient", "İtki Katsayısı")
        assert not s.alt_terimi_celisir_mi("Thrust Coefficient",
                                           "İtme Kuvveti Katsayısı")
        assert not s.alt_terimi_celisir_mi("Boundary Conditions",
                                           "Sınır Koşulları")

    def test_kitabin_kendi_girisi_koke_baskindir(self):
        s = ks.KarsilikSecimleri(KitapSozlugu(
            [_g("token", "jeton"), _g("tokenization", "belirteçleme")], "en"))
        assert not s.celisir_mi("tokenization", "belirteçleme")

    def test_genel_sozlukteki_token_ailesi_kendi_icinde_tutarli(self):
        terimler = json.loads(ks.curated_yolu().read_text("utf-8"))["terms"]
        for ad in ("token", "tokens", "tokenization", "tokenizer",
                   "tokenizers"):
            assert terimler[ad]["tr"].startswith("belirteç")
