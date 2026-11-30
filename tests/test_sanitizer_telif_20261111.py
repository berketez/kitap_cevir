# -*- coding: utf-8 -*-
"""Sanitizer: telif satırı ve DOI yalnız kesin gereksizse silinir (11 Kasım 2026).

Berke'nin kararı: "Kesin gereksiz olduklarından emin ol, ona göre sil."
Külliyat taraması (113 dosya) ve kanıt:

* Telif deseni "(c)" ile başlayan liste maddesini siliyordu: IGNORECASE ile
  her sözcüğü yayıncı adı sayıyor, dört basamak şartını matematiğin geçici yer
  tutucusu (``__SANSTASH_1411__``) karşılıyordu (160 sayfalık derin öğrenme
  çevirisinde bir paragraf kayboldu).
* Çıplak DOI deseni kaynakçadaki makale DOI'lerini siliyordu (AI/ML kitabında
  313 DOI'den 162'si). Kaynakça içeriktir: artık DOI silinmez, ``\\url{}``
  içine alınır.
* Künye sayfasındaki (ilk bölüm başlığından önceki) telif satırı künyenin
  parçasıdır: kalır. İlk bölümden sonra metne sızmış telif alt bilgisi (AI/ML'de
  dizin tablolarının arasına düşmüş) sayfa artığıdır: silinir ve sayılır.
  İzin/alıntı künyesi ("Reprinted with permission") içeriktir: kalır.
* Creative Commons / Open Access lisans metni lisans gereği korunabilir; kesin
  gereksiz değil: kalır.

Olgular SENTETİKTİR (kitap metni kopyalanmadı).
"""
from __future__ import annotations

import pytest

from latex_pipeline import sanitizer as smod
from latex_pipeline.sanitizer import LatexSanitizer

TELIF = "© The Author(s), under exclusive license to Springer Nature Switzerland AG 2023"


def _temizle(govde: str) -> str:
    cikti, _rapor = LatexSanitizer(manual_translation=True).sanitize(govde)
    return cikti


class TestTelifSatiriDeseni:
    def test_yer_tutucudaki_dort_basamak_yil_sayilmaz(self):
        satir = ("(c) Parti boyutunu 100, en çok yineleme sayısını 4,000 yapın; "
                 "düzenleme katsayısı 10−__SANSTASH_1411__ olsun.")
        assert smod._COPYRIGHT_LINE_RE.search(satir) is None

    @pytest.mark.parametrize("satir", [
        "(c) Grafikte 2019 ile 2023 arasındaki değişim gösterilir.",
        "(c) Smith ve Jones 2021 yılında bu yöntemi önerdi.",
        "(c) Batch size değeri 1024 seçilir.",
        "(C) Ölçülen sıcaklık 1500 K'dir.",
    ])
    def test_liste_maddesi_telif_sayilmaz(self, satir):
        assert smod._COPYRIGHT_LINE_RE.search(satir) is None

    @pytest.mark.parametrize("satir", [
        TELIF,
        "(c) The Author(s) 2024",
        "© Springer Nature Switzerland AG 2022",
        "© Editör(ler) (uygulanabildiği durumda) ve Yazar(lar), Springer Nature 2024",
    ])
    def test_telif_satiri_taninir(self, satir):
        assert smod._COPYRIGHT_LINE_RE.search(satir) is not None


class TestUctanUca:
    def test_cok_matematikli_belgede_c_maddesi_kalir(self):
        # 1.200 satır içi matematik: yer tutucu numaraları dört basamağa çıkar.
        dolgu = "\n\n".join(f"Değer ${i}\\,x_{{{i}}}$ olarak alınır." for i in range(1200))
        madde = ("(c) Parti boyutunu 100, en çok yineleme sayısını 4,000 yapın; "
                 "düzenleme katsayısı $10^{-7}$ olsun.")
        cikti = _temizle("\\chapter{Giriş}\n\n" + dolgu + "\n\n" + madde
                         + "\n\nSon paragraf burada biter.\n")
        assert "Parti boyutunu 100" in cikti
        assert "Son paragraf burada biter." in cikti

    def test_kunye_sayfasindaki_telif_satiri_kalir(self):
        govde = ("Kitap Adı\n\nISBN 978-0-000-00000-0\n\n" + TELIF + "\n\n"
                 "\\chapter{Giriş}\n\nAsıl metin.\n")
        cikti = _temizle(govde)
        assert "under exclusive license" in cikti
        assert "Asıl metin." in cikti

    def test_bolumden_sonra_sizan_telif_alt_bilgisi_silinir(self):
        govde = ("\\chapter{Giriş}\n\nİlk paragraf.\n\n"
                 + TELIF + " A. Yazar, Örnek Kitap, Örnek Seri 345,\n\n"
                 "Devam eden paragraf.\n")
        cikti = _temizle(govde)
        assert "under exclusive license" not in cikti
        assert "İlk paragraf." in cikti and "Devam eden paragraf." in cikti

    def test_izin_kunyesi_silinmez(self):
        govde = ("\\chapter{Giriş}\n\nŞekil açıklaması.\n\n"
                 "© Springer-Verlag Berlin Heidelberg 2019. Reprinted with permission.\n")
        cikti = _temizle(govde)
        assert "Reprinted with permission" in cikti

    def test_kaynakca_doisi_silinmez(self):
        govde = ("\\chapter{Kaynakça}\n\n\\begin{itemize}\n"
                 "\\item Yazar A (2019) Örnek makale. Örnek Dergi 12:1–9\n"
                 "https://doi.org/10.1016/j.ornek.2019.106680\n"
                 "\\item Yazar B (2021) İkinci makale. Dergi 3:4–5\n"
                 "https://doi.org/10.1007/978-3-031-00000-0_1\n"
                 "\\end{itemize}\n")
        cikti = _temizle(govde)
        assert "doi.org/10.1016/j.ornek.2019.106680" in cikti
        assert "doi.org/10.1007/978-3-031-00000-0" in cikti
        # Alt çizgili DOI derlemeyi kırmamalı: \url{} içinde ya da kaçışlı.
        assert "\\url{https://doi.org/10.1007/978-3-031-00000-0_1}" in cikti \
            or "978-3-031-00000-0\\_1" in cikti

    def test_lisans_metni_silinmez(self):
        govde = ("\\chapter{Giriş}\n\nMetin.\n\n"
                 "Open Access This chapter is licensed under the terms of the Creative "
                 "Commons Attribution 4.0 International License.\n\nSon.\n")
        cikti = _temizle(govde)
        assert "Creative Commons Attribution 4.0" in cikti
