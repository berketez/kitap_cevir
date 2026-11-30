# -*- coding: utf-8 -*-
"""C3 (2026-11-11) test yardımcısı: AutoFix/retranslator için sahte motor.

Model yüklemez. AutoFix'in cümle düzeyi yeniden çevirisinin gördüğü
çevirmen arayüzünü taklit eder:

* ``_is_english_sentence(metin)``, ``_apply_glossary(metin)``,
  ``_get_translator().translate_text(metin)`` (AutoFix
  ``_fix_mixed_language_line``),
* ``_safe_translate(metin)`` ve ``source_lang`` (blok yeniden çevirisi ve
  retranslator).

Çeviriler bir sözlükten gelir (kaynak cümle -> Türkçesi); sözlükte olmayan
metin aynen döner. İki profil (ORTAK_KURALLAR Ek 1):

* ``hymt``   — çeviri modeli benzeri: yalnız çeviriyi döndürür.
* ``sohbet`` — genel sohbet modeli benzeri: çeviriyi boş satırlarla sarar
  ve ``\\emph`` yerine ``\\textit`` yazar (biçim eşdeğeri; kabul edilmeli).

``davranis``: ``iyi`` ya da ``yapi_dusur`` (ilk parantez içi açıklamayı,
içindeki biçim komutuyla birlikte siler: gerçek bir yerel model koşusunda
görülen olgu).
"""
from __future__ import annotations

import re
from typing import Dict, List

YAPI_DAVRANISLARI = ("iyi", "yapi_dusur")
# İlk parantez içi açıklama ve önündeki boşluk ("… a (\textit{x}) …").
_ILK_PARANTEZ = re.compile(r"\s*\([^()$]*\)")


class _Motor:
    def __init__(self, ust: "SahteYapiMotoru") -> None:
        self._ust = ust

    def translate_text(self, metin: str) -> str:
        return self._ust._safe_translate(metin)


class SahteYapiMotoru:
    def __init__(self, sozluk: Dict[str, str], profil: str = "hymt",
                 davranis: str = "iyi", source_lang: str = "en") -> None:
        assert profil in ("hymt", "sohbet") and davranis in YAPI_DAVRANISLARI
        self.sozluk = {" ".join(k.split()): v for k, v in sozluk.items()}
        self.profil = profil
        self.davranis = davranis
        self.source_lang = source_lang
        self.cagrilar: List[str] = []

    # AutoFix'in cümle yolu ------------------------------------------------
    def _is_english_sentence(self, metin: str) -> bool:
        from latex_pipeline.retranslator import is_untranslated_line
        return is_untranslated_line(metin, self.source_lang)

    def _apply_glossary(self, metin: str) -> str:
        return metin

    def _get_translator(self) -> _Motor:
        return _Motor(self)

    # Ortak giriş ------------------------------------------------------------
    def _safe_translate(self, metin: str) -> str:
        self.cagrilar.append(metin)
        ceviri = self.sozluk.get(" ".join(metin.split()))
        if ceviri is None:
            return metin
        if self.davranis == "yapi_dusur":
            ceviri = _ILK_PARANTEZ.sub("", ceviri, count=1)
        if self.profil == "sohbet":
            ceviri = "\n" + ceviri.replace("\\emph{", "\\textit{") + "\n"
        return ceviri

    translate = _safe_translate
