# -*- coding: utf-8 -*-
"""C2 (11 Kasım 2026) test yardımcısı: kitap sözlüğü kurulumunun sahte motoru.

``latex_pipeline.kitap_sozlugu.terimleri_cevir`` çevirmenden yalnız
``translate_batch_raw(metinler, max_length)`` ister. Bu sınıf o çağrıyı bir
tablodan cevaplar; model yüklenmez, sunucuya gidilmez. Test altyapısıdır,
kullanıcıya gösterilen veri değildir.

İstek iki biçimde gelir: bağlamlı (``cümle + boş satır + terim``) ve yalnız
terim. Cevap tablosu terimden ham model cevabına gider (``{"Wärmestrom":
"Isı akısı"}``); tabloda olmayan terim için sahte motor kaynağı aynen
döndürür (çeviremeyen modelin yankısı). ``cumleler`` bağlam cümlesinin sahte
çevirisini, ``yalniz`` yalnız terim sorulduğunda verilecek ayrı cevabı taşır
(modelin terimi bağlamda başka, tek başına başka çevirdiği durum).

İki davranış profili (ORTAK_KURALLAR: çözüm modele bağlı olamaz):

* ``hymt``   — çeviri modeli benzeri: bağlamlı istekte ``cümle çevirisi``,
  boş satır, ``karşılık`` döndürür; karşılığı tablodaki gibi bırakır.
* ``sohbet`` — genel sohbet modeli benzeri: karşılığın ilk harfini büyütür,
  tırnak içine alır ve sonuna nokta koyar (sohbet modellerinin tipik süsü).
"""
from __future__ import annotations

from typing import Dict, List, Optional

SOZLUK_MOTORU_PROFILLERI = ("hymt", "sohbet")

#: Bağlam cümlesinin sahte çevirisi (tabloda özel çeviri yoksa).
VARSAYILAN_CUMLE = "Bu satır sahte motorun bağlam çevirisidir."


class SahteSozlukMotoru:
    """Tablodan cevap veren sahte çevirmen (ördek tipi)."""

    def __init__(self, tablo: Dict[str, str], profil: str = "hymt",
                 cumleler: Optional[Dict[str, str]] = None,
                 yalniz: Optional[Dict[str, str]] = None) -> None:
        assert profil in SOZLUK_MOTORU_PROFILLERI, profil
        self.tablo = dict(tablo)
        self._kucuk = {k.lower(): v for k, v in tablo.items()}
        self.profil = profil
        #: Bağlam cümlesi -> sahte çevirisi (yoksa VARSAYILAN_CUMLE).
        self.cumleler = dict(cumleler or {})
        #: Yalnız terim sorulduğunda verilecek cevap (yoksa ``tablo``'daki).
        self.yalniz = dict(yalniz or {})
        #: Her çağrının metin listesi (sırayla).
        self.cagrilar: List[List[str]] = []

    # -- yardımcılar ---------------------------------------------------------
    def sorulan_terimler(self) -> List[str]:
        """Modele sorulan terimler (bağlamlı ve yalnız; sırayla, tekrarlı)."""
        return [m.rsplit("\n\n", 1)[-1].strip()
                for cagri in self.cagrilar for m in cagri]

    def _karsilik(self, terim: str, yalniz: bool = False) -> str:
        ham = self.yalniz.get(terim) if yalniz else None
        if ham is None:
            ham = self.tablo.get(terim)
        if ham is None:
            ham = self._kucuk.get(terim.lower())
        if ham is None:
            return terim                       # çeviremedi: yankı
        if self.profil == "sohbet" and ham:
            ham = '"' + ham[:1].upper() + ham[1:] + '".'
        return ham

    # -- çevirmen sözleşmesi ------------------------------------------------
    def translate_batch_raw(self, texts, max_length: int = 512) -> List[str]:
        self.cagrilar.append(list(texts))
        out: List[str] = []
        for metin in texts:
            parcalar = [p.strip() for p in metin.split("\n\n") if p.strip()]
            if len(parcalar) >= 2:
                cumle, terim = "\n\n".join(parcalar[:-1]), parcalar[-1]
                cumle_tr = self.cumleler.get(cumle, VARSAYILAN_CUMLE)
                out.append(cumle_tr + "\n\n" + self._karsilik(terim))
            else:
                out.append(self._karsilik(metin.strip(), yalniz=True))
        return out
