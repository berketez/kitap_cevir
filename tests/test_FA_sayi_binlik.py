"""Sayı bekçisi Türkçe binlik yazımını kayıp saymamalı.

Olgu: kaynakta ayırıcısız sayı ("a period of 26000 years"); model Türkçe
yazımla "26.000" ya da "26 000" yazıyor. Bekçi kaynakta "26000" dizisini
arıyor, çeviride "26" ve "000" buluyor, kayıp diyor; doğru çeviri atılıp
cümle kaynak dilde kalıyordu (her denemede aynı sonuç, parça başına 10 istek).

Kural: binlik ayırıcı (nokta, boşluk, bölünemez / ince boşluk, ``\\,``, ``~``)
biçim farkıdır; rakam dizisi aynıysa sayı kayıp değildir. Bekçi metni
DEĞİŞTİRMEZ (ondalık / binlik yazımı kaynağa sadık kalır), yalnız
karşılaştırmada hoşgörülüdür. Rakam dizisi değişen yazım ("2600", "135"
yerine "13.5" gibi) kayıp olmayı sürdürür.

Bütün cümleler SENTETİKTİR. Model yok (sahte model, iki profil).
"""
from __future__ import annotations

import pytest

from latex_pipeline.translator import missing_numbers
from tests.fakes.c1_sahte import C1_PROFIL_ADLARI, KuralliModel, cevirmen

SAYI_KAYNAGI = ("The comet returns with a period of 26000 years. "
                "Its tail is about 150000 units long in this model.")


def _ceviri(a, b):
    return (f"Kuyruklu yıldız {a} yıllık bir dönemle geri döner. "
            f"Bu modelde kuyruğu yaklaşık {b} birim uzunluğundadır.")


@pytest.fixture(params=C1_PROFIL_ADLARI)
def kur(request, fake_llm_server, monkeypatch):
    def _kur(kurallar=(), dil="en"):
        model = KuralliModel(kurallar)
        return model, cevirmen(request.param, model, fake_llm_server,
                               monkeypatch, dil)
    return _kur


class TestKarsilastirma:
    @pytest.mark.parametrize("a,b", [
        ("26.000", "150.000"), ("26 000", "150 000"),
        ("26 000", "150 000"), ("26\\,000", "150\\,000"),
        ("26~000", "150~000"), ("26000", "150000"),
    ])
    def test_binlik_yazimi_kayip_degil(self, a, b):
        assert missing_numbers(SAYI_KAYNAGI, _ceviri(a, b)) == set()

    @pytest.mark.parametrize("a,b,kayip", [
        ("2600", "150000", {"26000"}),          # sıfır düştü
        ("26.00", "150.000", {"26000"}),        # grup üç hane değil
        ("26.000", "15.000", {"150000"}),       # rakam dizisi farklı
        ("26.0001", "150.000", {"26000"}),      # grup sınırı tutmuyor
    ])
    def test_gercek_kayip_yakalanir(self, a, b, kayip):
        assert missing_numbers(SAYI_KAYNAGI, _ceviri(a, b)) == kayip

    def test_ondalik_birlesmesi_kayip(self):
        # "13.5" -> "135": rakam dizisi aynı ama ayırıcı binlik değil.
        assert missing_numbers("The ratio is 13.5 here.", "Oran burada 135.") == {"13"}

    def test_virgul_binlik_sayilmaz(self):
        # Türkçede virgül ondalıktır: "26,000" 26 okunur; kabul edilmez.
        assert missing_numbers("It takes 26000 years.", "26,000 yıl sürer.") == {"26000"}


class TestUctanUca:
    @pytest.mark.parametrize("a,b", [("26.000", "150.000"), ("26 000", "150 000")])
    def test_binlik_yazimli_ceviri_basilir(self, kur, a, b):
        tr = _ceviri(a, b)
        model, lt = kur([(r"26000", lambda t, _tr: tr)])
        out = lt.translate(SAYI_KAYNAGI + "\n")
        assert " ".join(out.split()) == " ".join(tr.split()), out
        assert lt.stats.kept_source_segments == 0
        assert lt.stats.number_reverts == 0
        assert len([t for t in model.gelen if "26000" in t]) == 1   # tek istek

    def test_sifir_dusurse_kaynak_korunur(self, kur):
        tr = _ceviri("2600", "150.000")
        model, lt = kur([(r"26000", lambda t, _tr: tr)])
        out = lt.translate(SAYI_KAYNAGI + "\n")
        assert "2600 " not in out, out
        assert lt.stats.number_reverts >= 1
