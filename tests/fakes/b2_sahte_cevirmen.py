# -*- coding: utf-8 -*-
"""B2 (2026-11-11) test yardımcısı: sahte çevirmen (model yok).

Phase 5.5 (AutoFix) ve Phase 5.7'nin (retranslator) gördüğü çevirmen
arayüzünü taklit eder: ``_safe_translate(metin) -> str`` ve ``source_lang``.
Çeviriler bir sözlükten gelir (kaynak paragraf/cümle -> Türkçesi); sözlükte
olmayan metin aynen döner (model çeviremedi).

İki davranış profili (ORTAK_KURALLAR Ek 1: çözüm modele bağlı olamaz):

* ``hymt``  — çeviri modeli benzeri: yalnız çeviriyi döndürür, bağlam
  işaretlerini korur.
* ``sohbet`` — genel sohbet modeli benzeri: bağlam işaretlerini düşürür.

``davranis`` ile tipik sapmalar seçilir (iki profilde de):
``iyi``, ``yanki`` (kaynağı aynen döndürür), ``bos``, ``hata`` (istisna),
``formul_dusur`` (ilk satır içi formülü siler), ``yer_tutucu`` (formül
yerine çevrilmiş yer tutucu adı), ``yarim`` (yalnız ilk cümle),
``on_soz``, ``dusunme``, ``kod_citi``, ``not``, ``ret``.
"""
from __future__ import annotations

import re
from typing import Dict, List

BASLA = "<<<TRANSLATE_START>>>"
BITIR = "<<<TRANSLATE_END>>>"
DAVRANISLAR = ("iyi", "yanki", "bos", "hata", "formul_dusur", "yer_tutucu",
               "yarim", "on_soz", "dusunme", "kod_citi", "not", "ret")
_SATIR_ICI = re.compile(r"\$[^$\n]+\$|<<[A-Z]+_\d+>>")
# Çevirmenin aynen taşıdığı belirteçler: satır içi matematik ve yer tutucu.
_YUVA = re.compile(r"\$[^$\n]+\$|<<[A-Z]+_\d+>>")


class SahteCevirmen:
    def __init__(self, sozluk: Dict[str, str], profil: str = "hymt",
                 davranis: str = "iyi", source_lang: str = "en") -> None:
        assert profil in ("hymt", "sohbet") and davranis in DAVRANISLAR
        # Sözlük paragraf ve cümle düzeyinde aranır (boşluklar teke iner);
        # çeviriler şablondur (matematik yerinde yuva).
        self.sozluk = {self._anahtar(k): v for k, v in sozluk.items()}
        self.profil = profil
        self.davranis = davranis
        self.source_lang = source_lang
        self.cagrilar: List[str] = []

    @staticmethod
    def _anahtar(metin: str) -> str:
        """Sözlük anahtarı: boşluklar teke iner; satır içi matematik ve yer
        tutucular (çağıran onları ``<<RT_0>>`` gibi belirteçlere almış
        olabilir) tek bir yuva işaretine çevrilir."""
        return " ".join(_YUVA.sub("§", metin).split())

    def _bul(self, metin: str):
        """Şablon çevirisi: yuvalar girdideki belirteçlerle sırayla dolar
        (gerçek model de korunan belirteci aynen taşır)."""
        sablon = self.sozluk.get(self._anahtar(metin))
        if sablon is None:
            return None
        belirtecler = iter(_YUVA.findall(metin))
        return _YUVA.sub(lambda m: next(belirtecler, m.group(0)), sablon)

    def _cevir(self, metin: str) -> str:
        """Sözlükten çeviri: bütün metin, yoksa satır satır, yoksa cümle
        cümle; bulunamayan parça aynen kalır."""
        tam = self._bul(metin)
        if tam is not None:
            return tam
        satirlar = []
        for satir in metin.split("\n"):
            karsilik = self._bul(satir)
            if karsilik is None:
                cumleler = re.split(r"(?<=[.!?])\s+", satir.strip())
                karsilik = " ".join(
                    self._bul(c) or c for c in cumleler)
            satirlar.append(karsilik)
        return "\n".join(satirlar)

    def _sapma(self, kaynak: str, ceviri: str) -> str:
        d = self.davranis
        if d == "iyi":
            return ceviri
        if d == "yanki":
            return kaynak
        if d == "bos":
            return ""
        if d == "hata":
            raise RuntimeError("sahte motor: bağlantı koptu")
        if d == "formul_dusur":
            return _SATIR_ICI.sub("", ceviri, count=1)
        if d == "yer_tutucu":
            return _SATIR_ICI.sub("[[FORMÜLA_0]]", ceviri, count=1)
        if d == "yarim":
            return re.split(r"(?<=[.!?])\s+", ceviri.strip())[0]
        if d == "on_soz":
            return "Here is the Turkish translation:\n" + ceviri
        if d == "dusunme":
            return ("<think>Önce terimleri belirlemeliyim.</think>\n"
                    + ceviri)
        if d == "kod_citi":
            return "```latex\n" + ceviri + "\n```"
        if d == "not":
            return (ceviri + "\nNot: Bu çeviride ölçü birimleri özgün "
                    "biçimiyle bırakılmıştır.")
        if d == "ret":
            return "I'm sorry, but I cannot translate this passage."
        raise AssertionError(d)

    def _safe_translate(self, metin: str) -> str:
        self.cagrilar.append(metin)
        if BASLA in metin and BITIR in metin:
            on, kalan = metin.split(BASLA, 1)
            hedef, son = kalan.split(BITIR, 1)
            cikti = self._sapma(hedef, self._cevir(hedef))
            if self.profil == "hymt":
                return (self._cevir(on) + BASLA + cikti + BITIR
                        + self._cevir(son))
            # Sohbet modeli işaretleri düşürür, yalnız hedefi döndürür.
            return cikti
        return self._sapma(metin, self._cevir(metin))

    translate = _safe_translate
