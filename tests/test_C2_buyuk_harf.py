"""C2 (11 Kasım 2026) — kitap sözlüğü: büyük/küçük harf (bulgu B-12).

Ölçüm: Almanca kitabın sözlüğünde dokuz karşılığın sekizi büyük harfle
başlıyordu (model terimi satır başında görüp büyük harfle yazıyor, Almancada
ad zaten büyük harfli). Sözlük-önce bu yazımı cümle ortasına taşıdı: cins
ada büyük harf ve kesme işareti. Kural: karşılık Türkçenin sözlük yazımında
olur — cins ad küçük harf; özel ad ve ondan türeyen terim büyük harf.

Bütün metinler SENTETİKTİR (kitap metni kopyalanmadı; adlar uydurmadır).
Model yüklenmez.
"""

from __future__ import annotations

import pytest

from latex_pipeline import kitap_sozlugu as ks
from latex_pipeline.kitap_sozlugu import KitapSozlugu, SozlukGirdisi, TerimAdayi
from tests.fakes.c2_sahte_sozluk_motoru import SahteSozlukMotoru


def _aday(terim, buyuk=False, ozel=(), cumle="Ein Satz.", **kw):
    return TerimAdayi(terim=terim, siklik=3, sozcuk_sayisi=len(terim.split()),
                      ilk_cumle=cumle, buyuk_harfli=buyuk,
                      ozel_sozcukler=tuple(ozel), **kw)


def _yazim(hedef, aday, dil):
    return ks.karsiligi_duzelt(hedef, aday, dil)[0]


# ===========================================================================
# Karşılığın yazımı
# ===========================================================================

class TestKarsilikYazimi:
    @pytest.mark.parametrize("ham,beklenen", [
        ("Sıcaklık", "sıcaklık"),
        ("Isı akısı", "ısı akısı"),          # I -> ı (Türkçe küçük harf)
        ("İtme kuvveti", "itme kuvveti"),    # İ -> i
        ("Direnç", "direnç"),
        ("Yüzey Gerilimi", "yüzey gerilimi"),  # sözcük ortası da
    ])
    def test_almanca_cins_ad_kucuk_harf(self, ham, beklenen):
        # Almancada her ad büyük harflidir: kaynağın büyük harfi özel ad
        # kanıtı değildir.
        assert _yazim(ham, _aday("Schubkraft", buyuk=True), "de") == beklenen

    @pytest.mark.parametrize("terim,ham,beklenen", [
        ("Velmont-Zahl", "Velmont sayısı", "Velmont sayısı"),
        ("Velmont-Zahl", "Velmont Sayısı", "Velmont sayısı"),
        ("Kordan'sche Gesetz", "Kordan yasası", "Kordan yasası"),
        ("Tarvel-Düse", "Tarvel lülesi", "Tarvel lülesi"),
        ("Tarvel-Düse", "Tarvel'in lülesi", "Tarvel'in lülesi"),
    ])
    def test_almanca_tasinan_ozel_ad_buyuk_kalir(self, terim, ham, beklenen):
        # Kaynaktan aynen taşınan sözcük (çevrilmemiş) özel addır.
        assert _yazim(ham, _aday(terim, buyuk=True), "de") == beklenen

    def test_ingilizce_cins_ad_baslik_yazimi_kucultulur(self):
        assert _yazim("İtki Odası", _aday("thrust chamber"), "en") == "itki odası"
        assert _yazim("Konik kesit türü", _aday("type of conic"), "en") == \
            "konik kesit türü"

    def test_ingilizce_ozel_ad_buyuk_kalir(self):
        a = _aday("Varnak belt", ozel=("Varnak",))
        assert _yazim("Varnak kuşağı", a, "en") == "Varnak kuşağı"
        assert _yazim("Varnak Kuşağı", a, "en") == "Varnak kuşağı"
        # çevrilmiş özel ad (Latin eşleşmesi yok): kaynaktaki özel sözcük
        # sayısı kadar büyük harfli sözcük kalır
        assert _yazim("Ay", _aday("Moon", buyuk=True, ozel=("Moon",)), "en") == "Ay"
        assert _yazim("Ay'ın yörüngesi",
                      _aday("Moon's orbit", ozel=("Moon",)), "en") == \
            "Ay'ın yörüngesi"

    def test_rusca_ozel_adin_latin_yazimi_buyuk_kalir(self):
        a = _aday("сопло Велмонта", ozel=("Велмонта",))
        assert _yazim("Velmont lülesi", a, "ru") == "Velmont lülesi"
        assert _yazim("Velmont Lülesi", a, "ru") == "Velmont lülesi"
        # özel sözcüğü olmayan Rusça terim: hepsi küçük
        assert _yazim("Saniyelik debi", _aday("секундный расход"), "ru") == \
            "saniyelik debi"

    def test_kisaltma_ve_simge_korunur(self):
        assert _yazim("GPS alıcısı", _aday("GPS receiver"), "en") == "GPS alıcısı"
        assert _yazim("pH değeri", _aday("pH value"), "en") == "pH değeri"

    def test_duzeltme_adi_bildirilir(self):
        hedef, duzeltmeler = ks.karsiligi_duzelt(
            "Sıcaklık", _aday("Temperatur", buyuk=True), "de")
        assert hedef == "sıcaklık" and ks.DUZELTME_KUCUK_HARF in duzeltmeler
        assert ks.karsiligi_duzelt("sıcaklık", _aday("Temperatur", buyuk=True),
                                   "de") == ("sıcaklık", [])


# ===========================================================================
# Kaynak tarafı: cümle başı büyük harfi özel ad kanıtı değildir
# ===========================================================================

class TestKaynakBuyukHarfKaniti:
    def test_tablo_hucresi_basi_ozel_ad_kaniti_degil(self):
        govde = "\n\n".join([
            "The kerosene burns slowly in the chamber.",
            "We store the kerosene in a tank.",
            r"\begin{tabular}{l l}" "\n"
            r"Kerosene & 3,3 \\" "\n" r"Kerosene & 4,4 \\" "\n"
            r"Kerosene & 3,6 \\" "\n" r"\end{tabular}",
        ])
        adaylar = {a.terim.lower(): a for a in ks.aday_terimler(govde, "en")}
        assert "kerosene" in adaylar, list(adaylar)
        aday = adaylar["kerosene"]
        assert not aday.buyuk_harfli
        assert aday.terim == "kerosene"       # sözlük anahtarı küçük harfle

    def test_madde_ve_dipnot_basi_ozel_ad_kaniti_degil(self):
        govde = "\n\n".join([
            "The turbine drives the impeller.",
            r"\begin{itemize}" "\n"
            r"\item Impeller blades bend the flow," "\n"
            r"\item Impeller wear grows with speed." "\n"
            r"\end{itemize}",
            r"The flow leaves the impeller.\footnote{Impeller is a rotor.}",
        ])
        adaylar = {a.terim.lower(): a for a in ks.aday_terimler(govde, "en")}
        assert "impeller" in adaylar, list(adaylar)
        assert not adaylar["impeller"].buyuk_harfli
        assert adaylar["impeller"].terim == "impeller"

    def test_cumle_icinde_buyuk_harfli_sozcuk_ozel_sayilir(self):
        govde = "\n\n".join([
            "We call it the Varnak belt in this text.",
            "Inside the Varnak belt the dust is thin.",
            "Probes cross the Varnak belt every year.",
        ])
        adaylar = {a.terim: a for a in ks.aday_terimler(govde, "en")}
        assert "Varnak belt" in adaylar, list(adaylar)
        assert adaylar["Varnak belt"].ozel_sozcukler == ("Varnak",)


# ===========================================================================
# Uçtan uca: sözlük ve istem
# ===========================================================================

class TestSozlukteVeIstemde:
    @pytest.mark.parametrize("profil", ["hymt", "sohbet"])
    def test_almanca_sozluk_kucuk_harfle_kurulur(self, profil):
        motor = SahteSozlukMotoru({
            "Druckverlust": "Basınç kaybı",
            "Velmont-Zahl": "Velmont sayısı",
            "Rohrleitung": "Boru hattı",
        }, profil=profil)
        adaylar = [_aday("Druckverlust", buyuk=True),
                   _aday("Velmont-Zahl", buyuk=True),
                   _aday("Rohrleitung", buyuk=True)]
        girdiler = ks.terimleri_cevir(adaylar, motor, "de")
        assert {g.kaynak: g.hedef for g in girdiler} == {
            "Druckverlust": "basınç kaybı",
            "Velmont-Zahl": "Velmont sayısı",
            "Rohrleitung": "boru hattı",
        }

    def test_istem_blogu_cins_adi_kucuk_harfle_verir(self):
        motor = SahteSozlukMotoru({"Druckverlust": "Basınç kaybı"})
        girdiler = ks.terimleri_cevir([_aday("Druckverlust", buyuk=True)],
                                      motor, "de")
        sozluk = KitapSozlugu(girdiler, "de", istem_acik=True)
        blok = sozluk.istem_bloku("Der Druckverlust steigt mit der Länge.",
                                  bicim="chat")
        assert "Druckverlust = basınç kaybı" in blok
        assert "Basınç" not in blok

    def test_verify_terms_cumle_basinda_buyuk_ortada_kucuk(self):
        sozluk = KitapSozlugu([SozlukGirdisi("Druckverlust", "basınç kaybı")],
                              "de")
        metin = ("Bu borularda Druckverlust çok küçüktür ve hesap kolaydır.\n\n"
                 "Druckverlust ise bu durumda uzunlukla birlikte artar.")
        sonuc = sozluk.verify_terms(metin)
        assert "borularda basınç kaybı çok" in sonuc
        assert "\n\nBasınç kaybı ise" in sonuc
