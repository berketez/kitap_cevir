"""C2 (11 Kasım 2026) — kitap sözlüğü: başlık etkisi ve Kiril özel adlar.

Ölçüm: Rusça kitabın bir başlığı, çekimli sözlük girişi ("…е" -> "…de") ve
Kiril harfli bırakılan özel ad yüzünden bozuk çıktı. Kural: sözlük girişi
sözlük biçimindedir (başlıkta da ek almaya hazır yalın biçim); Kiril yazılı
özel adın Latin harfli yazımı modelden alınıp sözlük girişi olarak verilir.

Bütün metinler SENTETİKTİR (kitap metni kopyalanmadı; adlar uydurmadır).
Model yüklenmez; sahte motorun iki profili (çeviri modeli / sohbet modeli).
"""

from __future__ import annotations

import pytest

from latex_pipeline import kitap_sozlugu as ks
from latex_pipeline.kitap_sozlugu import KitapSozlugu, TerimAdayi
from tests.fakes.c2_sahte_sozluk_motoru import SahteSozlukMotoru


POMPA_RUSCA_KITAP = "\n\n".join([
    r"\chapter{Насос Тарвеля и подача воды}",
    "Насос подаёт воду в напорный трубопровод. Перед пуском насос заполняют водой.",
    "Мощность насоса растёт с подачей. К насосу подводят ток, а насосом управляет оператор.",
    "Длину напорного трубопровода измеряют заранее.",
    "Такой агрегат называют насосом Тарвеля по имени инженера.",
    r"\section{1.1. Формула Вельмонтского}",
    "Подачу находят по формуле Вельмонтского. Формула связывает подачу и напор.",
    "Из формулы видно, что подача растёт. Число Вельмонтского в формуле постоянно.",
    "Эту формулу проверяют на стенде. Формулой пользуются при расчёте.",
    r"\section*{Литература}",
    r"\begin{itemize}" "\n"
    r"\item [1] \textit{Крапивин О. Л.} Насосы и трубы. --- 2019." "\n"
    r"\item [2] \textit{Зимородков П. А.} Гидравлика. --- 2014." "\n"
    r"\end{itemize}",
])


def _adaylar(govde=POMPA_RUSCA_KITAP):
    return {a.terim: a for a in ks.aday_terimler(govde, "ru")}


def _ozel(terim, **kw):
    return TerimAdayi(terim=terim, siklik=2, sozcuk_sayisi=1,
                      ilk_cumle="Число Вельмонтского постоянно.",
                      buyuk_harfli=True, ozel_sozcukler=(terim,),
                      ozel_ad=True, **kw)


# ===========================================================================
# Özel ad adayları
# ===========================================================================

class TestKirilOzelAdAdaylari:
    def test_sifat_soylu_soyadi_yalin_bicimde_aday(self):
        t = _adaylar()
        assert "Вельмонтский" in t, list(t)
        aday = t["Вельмонтский"]
        assert aday.ozel_ad and aday.buyuk_harfli and aday.yalin
        assert aday.siklik == 3                 # gövdede 2, başlıkta 1
        assert dict(aday.yuzeyler) == {"Вельмонтского": 3}

    def test_basliktaki_gecis_sayilir(self):
        # "Тарвеля": gövdede 1, başlıkta 1 -> eşik (2) başlıkla aşılır.
        t = _adaylar()
        ozeller = [a for a in t.values() if a.ozel_ad]
        assert any(a.terim.startswith("Тарвел") for a in ozeller), list(t)

    def test_kaynakca_yazari_ve_cumle_basi_sozcugu_aday_degil(self):
        ozeller = {a.terim for a in _adaylar().values() if a.ozel_ad}
        assert not any(o.startswith(("Крапивин", "Зимородков", "Насос",
                                     "Мощност", "Формул", "Число"))
                       for o in ozeller), ozeller

    def test_ozel_adlar_terim_adaylarini_itmez(self):
        # Özel adlar terim adaylarının ARDINDAN gelir (en_cok sınırı terimler
        # içindir).
        liste = ks.aday_terimler(POMPA_RUSCA_KITAP, "ru")
        ilk_ozel = next(i for i, a in enumerate(liste) if a.ozel_ad)
        assert all(a.ozel_ad for a in liste[ilk_ozel:])
        assert any(a.terim == "насос" for a in liste[:ilk_ozel])

    def test_latin_alfabeli_dilde_ozel_ad_adayi_uretilmez(self):
        govde = "\n\n".join([
            "We use the Wexford number here. The Wexford number is small.",
            "Later Wexford showed the limit. Then Wexford left the field.",
        ])
        assert not any(a.ozel_ad for a in ks.aday_terimler(govde, "en"))


# ===========================================================================
# Özel adın karşılığı: Latin harfli yazım
# ===========================================================================

class TestOzelAdKarsiligi:
    @pytest.mark.parametrize("profil", ["hymt", "sohbet"])
    def test_latin_yazim_sozluge_girer(self, profil):
        motor = SahteSozlukMotoru({"Вельмонтский": "Velmontski"}, profil=profil)
        g = ks.terimleri_cevir([_ozel("Вельмонтский")], motor, "ru")
        assert [(x.kaynak, x.hedef) for x in g] == [
            ("Вельмонтский", "Velmontski")]

    def test_turkce_ek_atilir(self):
        motor = SahteSozlukMotoru({"Вельмонтский": "Velmontski'nin"})
        g = ks.terimleri_cevir([_ozel("Вельмонтский")], motor, "ru")
        assert g[0].hedef == "Velmontski"

    @pytest.mark.parametrize("cevap", [
        "Вельмонтский",          # Kiril kaldı
        "velmontski",            # özel ad küçük harfle
        "bir mühendis adı",      # ad değil açıklama
    ])
    def test_latin_ad_olmayan_cevap_reddedilir(self, cevap):
        motor = SahteSozlukMotoru({"Вельмонтский": cevap})
        assert ks.terimleri_cevir([_ozel("Вельмонтский")], motor, "ru") == []


# ===========================================================================
# Başlık: istem bloğu sözlük biçimini ve Latin yazımı verir
# ===========================================================================

class TestBaslikIstemi:
    def _sozluk(self, profil="hymt"):
        # Model çekimli ve büyük harfli cevap verse de sözlüğe sözlük biçimi
        # yazılır.
        motor = SahteSozlukMotoru({
            "формула": "Formülde", "насос": "Pompalar",
            "Вельмонтский": "Velmontski", "напорный трубопровод": "Basma hattı",
        }, profil=profil)
        adaylar = ks.aday_terimler(POMPA_RUSCA_KITAP, "ru")
        girdiler = ks.terimleri_cevir(adaylar, motor, "ru")
        return KitapSozlugu(girdiler, "ru", istem_acik=True)

    @pytest.mark.parametrize("profil", ["hymt", "sohbet"])
    def test_sozluk_girisleri_sozluk_biciminde(self, profil):
        s = self._sozluk(profil).sozluk()
        assert s["формула"] == "formül"
        assert s["насос"] == "pompa"
        assert s["Вельмонтский"] == "Velmontski"
        assert s["напорный трубопровод"] == "basma hattı"

    def test_baslik_isteminde_yalin_terim_ve_latin_ad(self):
        blok = self._sozluk().istem_bloku("Формула Вельмонтского", bicim="chat")
        assert "формула = formül\n" in blok
        assert "Вельмонтский = Velmontski\n" in blok
        assert "formülde" not in blok.lower()

    def test_hymt2_kart_bicimi_de_ayni_girisleri_verir(self):
        blok = self._sozluk().istem_bloku(
            "Формула Вельмонтского", bicim="hymt", profil="hymt2",
            talimat="Translate the following text into Turkish.")
        assert "формула translates to formül" in blok
        assert "Вельмонтский translates to Velmontski" in blok
