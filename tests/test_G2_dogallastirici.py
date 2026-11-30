"""Çekirdeğin kural tabanlı doğallaştırıcısı doğru çeviriden içerik silmez.

Kaynağa bakmadan sözcük silen kurallar kapatıldı ya da daraltıldı:
* "bir şekilde " silme kuralı kaldırıldı ("herhangi bir şekilde etkilemez"
  -> "herhangi etkilemez"; "kapalı bir şekilde gösterilen alan" (şekil =
  figür) -> "kapalı gösterilen alan").
* Ardışık yineleme temizliği yalnız harflerden oluşan sözcüklere uygulanır;
  rakam ve simge dizileri ("0 0 0 1 1 1", "* * *") korunur. Silinen her
  sözcük sayılır ve günlüğe yazılır.
* Cümle başındaki "Bu"/"O"yu silen kalıplar kaldırıldı (özne/gösterme
  sözcüğü kaybı).
Girdiler sentetiktir.
"""

from __future__ import annotations

import logging

from core.naturalizer import TurkishNaturalizer


def _nat():
    return TurkishNaturalizer(aggressive=False)


def test_herhangi_bir_sekilde_korunur():
    metin = "Bu ayar deneyin çıktısını herhangi bir şekilde değiştirmez."
    assert _nat().naturalize(metin) == metin


def test_sekil_anlaminda_bir_sekilde_korunur():
    metin = "Çizimde kapalı bir şekilde gösterilen bölge her zaman sınırlıdır."
    assert _nat().naturalize(metin) == metin


def test_rakam_ve_simge_dizisi_korunur():
    for metin in ("Alınan bit dizisi 1 1 1 0 0 0 biçimindedir.",
                  "Bölüm sonu * * * ile gösterilir ve yeni kısım başlar."):
        assert _nat().naturalize(metin) == metin


def test_harfli_soz_yinelemesi_temizlenir_ve_sayilir(caplog):
    nat = _nat()
    with caplog.at_level(logging.INFO, logger="core.naturalizer"):
        out = nat.naturalize("Deney deney deney deney yeniden yapıldı.")
    assert out.lower().count("deney") == 2
    assert nat.silinen_sozcuk == 2
    assert "deney" in caplog.text.lower()


def test_ikileme_korunur():
    metin = "Su kaba yavaş yavaş dolduruldu ve taşmadı."
    assert _nat().naturalize(metin) == metin


def test_cumle_basindaki_bu_ve_o_silinmez():
    for metin in ("Bu sonuç yalnızca bir yaklaşım dır.",
                  "O yalnızca bir varsayım dır."):
        out = _nat().naturalize(metin)
        assert out.split()[0] in ("Bu", "O"), out
