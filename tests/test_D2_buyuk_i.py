# -*- coding: utf-8 -*-
"""Sözlük katmanında Türkçe büyük/küçük harf: i ↔ İ, ı ↔ I.

Python'un ``str.upper()`` / ``capitalize()`` / ``lower()`` işlevleri Türkçe
kuralı bilmez ("impuls" -> "Impuls", "Isı" -> "isı", "İtki" -> "i̇tki").
Sözlük karşılığı Türkçedir; büyütme ve küçültme Türkçe kuralla yapılır.
Kaynak dildeki metne (Almanca, Rusça, İngilizce …) Türkçe kural uygulanmaz.

Ayrıca: model, sözlükteki "i…" ile başlayan karşılığı başlıkta ya da cümle
başında "I…" yazarsa çeviri sonrası sözlük geçişi bunu "İ…" yapar.
"""
from __future__ import annotations

import pytest

from core.glossary import GlossaryManager
from latex_pipeline import glossary as lg
from latex_pipeline import kitap_sozlugu as ks
from latex_pipeline.kitap_sozlugu import KitapSozlugu, SozlukGirdisi

#: "i" + birleşen nokta: ``"İ".lower()`` sonucunda çıkan bozuk harf çifti.
BIRLESEN_NOKTA = "̇"


# ---------------------------------------------------------------------------
# Yardımcılar: Türkçe büyütme / küçültme
# ---------------------------------------------------------------------------

class TestTurkceHarfYardimcilari:
    @pytest.mark.parametrize("girdi, beklenen", [
        ("iyon", "İyon"), ("ısı", "Isı"), ("akı", "Akı"), ("", ""),
    ])
    def test_tr_bas_buyuk(self, girdi, beklenen):
        assert ks._tr_bas_buyuk(girdi) == beklenen

    @pytest.mark.parametrize("girdi, beklenen", [
        ("Isı", "ısı"), ("İyon", "iyon"), ("Akı", "akı"), ("", ""),
    ])
    def test_tr_bas_kucuk(self, girdi, beklenen):
        assert ks._tr_bas_kucuk(girdi) == beklenen
        assert BIRLESEN_NOKTA not in ks._tr_bas_kucuk(girdi)


class TestSozlukYazimindaBuyukI:
    """Model karşılığı satır başı gibi büyük harfle verir; sözlük yazımına
    inerken "I" Türkçe kuralla "ı" olur. Model "İ" yerine "I" yazdıysa
    (sonraki ünlü ince) baş harf "i"dir."""

    @staticmethod
    def _aday(terim: str) -> ks.TerimAdayi:
        return ks.TerimAdayi(terim=terim, siklik=3, sozcuk_sayisi=1,
                             ilk_cumle="Bir cümle.")

    @pytest.mark.parametrize("ham, beklenen", [
        ("Isı akısı", "ısı akısı"),            # kalın ünlü: gerçekten "ı"
        ("Işınım", "ışınım"),
        ("Ilık bölge", "ılık bölge"),
        ("Itki kuvveti", "itki kuvveti"),      # ince ünlü: "İ" yerine "I"
        ("Iletim katsayısı", "iletim katsayısı"),
        ("Indüksiyon", "indüksiyon"),
        ("İtki kuvveti", "itki kuvveti"),      # doğru yazılmış "İ"
        ("Akı yoğunluğu", "akı yoğunluğu"),
    ])
    def test_bas_harf(self, ham, beklenen):
        sonuc = ks.turkce_sozluk_yazimi(ham, self._aday("поток"), "ru")
        assert sonuc == beklenen
        assert BIRLESEN_NOKTA not in sonuc

    def test_unlusuz_kisaltma_degismez(self):
        assert ks._tr_sozcuk_bas_kucuk("I") == "ı"
        assert ks._tr_sozcuk_bas_kucuk("") == ""


# ---------------------------------------------------------------------------
# latex_pipeline.glossary._match_case (yerine konan metin Türkçedir)
# ---------------------------------------------------------------------------

class TestLatexSozlukHarfDurumu:
    def test_bas_harf_buyuk_i_noktali(self):
        assert lg._match_case("Ion", "iyon") == "İyon"

    def test_bas_harf_buyuk_i_noktasiz(self):
        assert lg._match_case("Heat", "ısı") == "Isı"

    def test_tumu_buyuk(self):
        assert lg._match_case("ION CURRENT", "iyon akımı") == "İYON AKIMI"

    def test_kucuk_eslesmede_buyuk_i_noktasiz_kuculur(self):
        # "Isı"[0].lower() -> "i": "isı" olurdu.
        assert lg._match_case("heat", "Isı") == "ısı"

    def test_kucuk_eslesmede_buyuk_i_noktali_kuculur(self):
        sonuc = lg._match_case("thrust", "İtki")
        assert sonuc == "itki"
        assert BIRLESEN_NOKTA not in sonuc

    def test_i_icermeyen_karsilik_degismez(self):
        assert lg._match_case("Orbit", "yörünge") == "Yörünge"
        assert lg._match_case("ORBIT", "yörünge") == "YÖRÜNGE"
        assert lg._match_case("orbit", "Yörünge") == "yörünge"

    def test_cevrilmeden_kalan_terime_turkce_kural_uygulanmaz(self):
        # Karşılık kaynak sözcüğün kendisi: metin kaynak dildedir.
        assert lg._match_case("Image", "image") == "Image"
        assert lg._match_case("IMAGE", "image") == "IMAGE"
        assert lg._match_case("image", "Image") == "image"

    def test_bos(self):
        assert lg._match_case("", "iyon") == "iyon"
        assert lg._match_case("Ion", "") == ""


# ---------------------------------------------------------------------------
# core.glossary.GlossaryManager._match_case
# ---------------------------------------------------------------------------

class TestCekirdekSozlukHarfDurumu:
    @staticmethod
    def _e(ozgun: str, yerine: str) -> str:
        return GlossaryManager._match_case(None, ozgun, yerine)

    def test_bas_harf_buyuk_i_noktali(self):
        assert self._e("Ion", "iyon") == "İyon"

    def test_bas_harf_buyuk_i_noktasiz(self):
        assert self._e("Heat", "ısı") == "Isı"

    def test_tumu_buyuk(self):
        assert self._e("ION", "iyon akımı") == "İYON AKIMI"

    def test_kucuk(self):
        assert self._e("heat", "Isı") == "ısı"
        sonuc = self._e("thrust", "İtki")
        assert sonuc == "itki" and BIRLESEN_NOKTA not in sonuc

    def test_bas_harf_buyuk_gerisi_kucuk(self):
        # capitalize anlamı korunur: ilk harf büyük, gerisi küçük (Türkçe).
        sonuc = self._e("Heat conduction", "Isı İletimi")
        assert sonuc == "Isı iletimi"
        assert BIRLESEN_NOKTA not in sonuc

    def test_cevrilmeden_kalan_terime_turkce_kural_uygulanmaz(self):
        assert self._e("Image", "image") == "Image"
        assert self._e("IMAGE", "image") == "IMAGE"
        assert self._e("image", "Image") == "image"

    def test_bos(self):
        assert self._e("", "iyon") == "iyon"
        assert self._e("Ion", "") == ""


# ---------------------------------------------------------------------------
# Çeviri sonrası geçiş: sözlük karşılığının büyük harfi (I -> İ)
# ---------------------------------------------------------------------------

def _ru_sozluk() -> KitapSozlugu:
    return KitapSozlugu([
        SozlukGirdisi("ионный ток", "iyon akımı"),
        SozlukGirdisi("индукция", "indüksiyon"),
        SozlukGirdisi("теплота", "ısı"),
    ], "ru")


class TestGeciseBuyukIYazimi:
    def test_baslikta_buyuk_i_noktalanir(self):
        s = _ru_sozluk()
        metin = "\\section{Kararlı Iyon Akımı}\n\nBu bölümde iyon akımı ele alınır."
        cikti = s.verify_terms(metin)
        assert cikti.startswith("\\section{Kararlı İyon Akımı}")
        assert cikti.endswith("Bu bölümde iyon akımı ele alınır.")
        assert s.son_verify_buyuk_harf == 1

    def test_numarali_ve_yildizli_baslik(self):
        s = _ru_sozluk()
        assert s.verify_terms("\\subsection*{2.4. Indüksiyon}") == \
            "\\subsection*{2.4. İndüksiyon}"

    def test_altyazi(self):
        s = _ru_sozluk()
        assert s.verify_terms("\\caption{Iyon akımı ve gerilim.}") == \
            "\\caption{İyon akımı ve gerilim.}"

    def test_tumu_buyuk_baslik(self):
        s = _ru_sozluk()
        assert s.verify_terms("\\chapter{IYON AKIMI VE INDÜKSIYON}") == \
            "\\chapter{İYON AKIMI VE İNDÜKSİYON}"

    def test_cumle_basinda_noktalanir(self):
        s = _ru_sozluk()
        cikti = s.verify_terms(
            "Bu kesimde alan değişir. Indüksiyon bu yüzden artar.")
        assert cikti == "Bu kesimde alan değişir. İndüksiyon bu yüzden artar."
        assert s.son_verify_buyuk_harf == 1

    def test_cumle_ortasinda_dokunulmaz(self):
        # Cümle ortasında büyük harfli sözcük özel ad ya da yabancı sözcük
        # olabilir: sözlük kanıtı yetmez.
        s = _ru_sozluk()
        metin = "Bu kesimde Indüksiyon adlı cihaz kullanılır."
        assert s.verify_terms(metin) == metin
        assert s.son_verify_buyuk_harf == 0

    def test_noktasiz_i_ile_baslayan_karsilik_bozulmaz(self):
        s = _ru_sozluk()
        metin = "\\section{Isı ve Iyon Akımı}\n\nIsı burada artar."
        assert s.verify_terms(metin) == \
            "\\section{Isı ve İyon Akımı}\n\nIsı burada artar."

    def test_sozlukte_olmayan_sozcuge_dokunulmaz(self):
        s = _ru_sozluk()
        metin = "\\section{Irmak ve Ilık Akış}"
        assert s.verify_terms(metin) == metin

    def test_baslikta_matematik_ve_komut_korunur(self):
        s = _ru_sozluk()
        metin = "\\section{Iyon Akımı $I_{Iyon}$ ve \\textit{Indüksiyon}}"
        assert s.verify_terms(metin) == \
            "\\section{İyon Akımı $I_{Iyon}$ ve \\textit{İndüksiyon}}"

    def test_kaynak_dilde_ayni_yazilan_sozcuge_dokunulmaz(self):
        # Almancada ad büyük harfle yazılır: başlıkta kalan "Impuls" kaynak
        # sözcük olabilir; Türkçe kural kaynak dile uygulanmaz.
        s = KitapSozlugu([SozlukGirdisi("Impuls", "impuls")], "de")
        metin = "\\section{Der Impuls}"
        assert s.verify_terms(metin) == metin
        assert s.son_verify_buyuk_harf == 0

    def test_kaynak_terim_baslikta_degismez(self):
        # Büyük harf onarımı kaynak dildeki sözcüğü büyütmez / küçültmez.
        s = KitapSozlugu([SozlukGirdisi("ion current", "iyon akımı")], "en")
        metin = "\\section{Ion Current}"
        assert s.verify_terms(metin) == metin

    def test_degisiklik_yoksa_metin_aynen_doner(self):
        s = _ru_sozluk()
        metin = "\\section{İyon Akımı}\n\nİndüksiyon burada artar."
        assert s.verify_terms(metin) == metin
        assert s.son_verify_buyuk_harf == 0

    def test_i_icermeyen_sozlukte_gecis_etkisiz(self):
        s = KitapSozlugu([SozlukGirdisi("сопло", "lüle")], "ru")
        metin = "\\section{Iyon Akımı}"
        assert s.verify_terms(metin) == metin


class TestTutarlilikDenetimindeBuyukI:
    """Karşılığın "İ" yerine "I" ile büyütülmüş yazımı başka karşılık
    değildir: terim tutarlılığı denetimi onu "farklı karşılık" saymaz."""

    IYON_KAYNAK_GOVDESI = (
        "\\section{Ионный ток}\n\nИонный ток растёт в плазме.\n\n"
        "Здесь ионный ток мал.")

    def test_baslikta_buyuk_i_farkli_karsilik_sayilmaz(self):
        s = KitapSozlugu([SozlukGirdisi("ионный ток", "iyon akımı")], "ru")
        ceviri = ("\\section{Iyon Akımı}\n\nİyon akımı plazmada artar.\n\n"
                  "Burada iyon akımı küçüktür.")
        assert ks.tutarlilik_bulgulari(s, self.IYON_KAYNAK_GOVDESI, ceviri) == []

    def test_gercekten_farkli_karsilik_bulgu_olur(self):
        s = KitapSozlugu([SozlukGirdisi("ионный ток", "iyon akımı")], "ru")
        ceviri = ("\\section{Yüklü Parçacık Akışı}\n\nİyon akımı plazmada "
                  "artar.\n\nBurada iyon akımı küçüktür.")
        bulgular = ks.tutarlilik_bulgulari(s, self.IYON_KAYNAK_GOVDESI, ceviri)
        assert [(b.kaynak, b.uyumlu, b.farkli) for b in bulgular] == [
            ("ионный ток", 2, 1)]


class TestKaynakDileTurkceKuralUygulanmaz:
    def test_kaynak_terimin_buyuk_harfli_bicimi_python_kuraliyla(self):
        # Geçişin aradığı "baş harfi büyük" biçim kaynak dildedir:
        # "increment" -> "Increment" (Türkçe kuralla "İncrement" olurdu ve
        # cümle başındaki İngilizce sözcük bulunamazdı).
        s = KitapSozlugu([SozlukGirdisi("increment", "artım")], "en")
        assert s.verify_terms("Increment burada küçük bir değerdir.") == \
            "Artım burada küçük bir değerdir."

    def test_aday_cikariminda_kaynak_sozcuk_turkce_kucultulmez(self):
        # İngilizce kaynakta "I" ile başlayan sözcük "ı" ile küçülmez
        # (cümle başındaki "Internal ionization" -> "internal ionization").
        govde = ("The ionization grows quickly here. We measure the "
                 "ionization again. Later the ionization stops. Ionization "
                 "is strong in this region. Internal ionization is weak, "
                 "and the internal ionization is slow.")
        terimler = [a.terim for a in ks.aday_terimler(govde, "en")]
        assert "ionization" in terimler
        assert "internal ionization" in terimler
        assert all("ı" not in t and "İ" not in t for t in terimler)
