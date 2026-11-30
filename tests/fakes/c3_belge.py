# -*- coding: utf-8 -*-
"""C3 (2026-11-11) test yardımcısı: QC, AutoFix ve retranslator olguları.

B2'nin hizalı sentetik belge çiftinin (``tests.fakes.b2_belge``) üstüne
dalga C olgularını ekler:

* kasıtlı üçüncü dil alıntısı (Latince, ``\\textit{…}`` paragraf; kaynakta
  ve çeviride aynen),
* çevrilmemiş kaynak dil paragrafı (gerçek bulgu: CRITICAL kalmalı),
* çevrilmemiş tablo (kaynak dilde bırakılmış hücreler).

Bütün cümleler bu dosya için yazılmıştır (kitap metni değildir). Latince
cümleler dil bilgisi örneği olarak uydurulmuştur; yalnız Latince işlev
kelimelerinin sayımı önemlidir.
"""
from __future__ import annotations

from typing import List, Optional, Tuple

from tests.fakes import b2_belge

# Uydurma Latince cümleler (her birinde ≥ 3 Latince kanıt kelimesi:
# quod, quae, sed, autem, etiam, semper, esse, est, sunt …).
LATINCE: List[str] = [
    "\\textit{Omnia quae sub caelo moventur semper ad locum suum redeunt, "
    "sed quod semel motum est idem iter servat, nisi quatenus causa aliena "
    "obstat; atque haec regula etiam in minimis rebus vera esse dicitur.}",
    "\\textit{Itaque mensura temporis est spatium quod a radio describitur, "
    "et quae arcus aequales sunt, eadem quoque tempora aequalia habent; "
    "quare ex his omnibus sequitur ordo perpetuus motuum.}",
    "\\textit{Sed res est manifesta, quod ratio quae inter tempora "
    "circuitionum est, sit eadem semper quae inter distantias ipsorum "
    "orbium, id est quantitas certa et immutabilis.}",
]

# Kısa Latince satır (HIGH eşiği aralığında: 100–199 karakter).
LATINCE_KISA = ("\\textit{Lex secunda - Mutatio motus semper est proportionalis "
                "vi quae imprimitur, et fit secundum lineam quam vis sequitur.}")

# Çevrilmemiş İngilizce paragraf (≥ 200 karakter; satır içi matematik ve
# \textit ile; gerçek bulgu olarak CRITICAL kalmalı).
INGILIZCE_PARAGRAF = (
    "If the path of the lantern is a closed loop, the nearest point $r_N$ "
    "and the farthest point $r_F$ (\\textit{i.e.} the closest and the most "
    "distant positions from the tower) are found where the angle between "
    "the beam and the wall becomes zero, which happens twice in every "
    "turn of the lantern.")

# Aynı İngilizce paragrafın \textit ile sarılmış hâli (Latince muafiyeti
# İngilizceye sızmamalı).
INGILIZCE_ITALIK = (
    "\\textit{The keeper of the tower wrote that every lantern must be "
    "cleaned before the evening bell, because a dirty glass hides the beam "
    "from the ships that are still far away on the open water at night.}")

# İngilizce bağlam cümleleri (Latince alıntının çevresindeki düzyazı).
_GIRIS = (
    "The first rule was written down in a letter that the old astronomer "
    "sent to his friend, and he copied the sentence in its original "
    "language:",
    "İlk kural, yaşlı gökbilimcinin arkadaşına gönderdiği bir mektupta "
    "yazıya geçirildi; gökbilimci cümleyi özgün dilinde aktardı:",
)
_BAGLAC = ("and", "ve")
_SONUC = (
    "The third statement was printed in a later book about the harmony "
    "of the world.",
    "Üçüncü önerme, dünyanın uyumu üzerine daha sonra basılan bir kitapta "
    "yer aldı.",
)


def alintili_belge(bolum: int = 3, ingilizce_kalsin: bool = True,
                   italik_ingilizce: bool = False,
                   latince_cevride: Optional[List[str]] = None
                   ) -> Tuple[str, str]:
    """(kaynak, çeviri): B2 belgesi + birinci bölümün başında Latince
    alıntılar ve (istenirse) çevrilmemiş İngilizce paragraf.

    ``latince_cevride`` verilirse çeviride kaynaktaki Latince yerine bu
    satırlar durur (kaynakta olmayan Latince: muafiyet almamalı).
    """
    en, tr = b2_belge.belge(bolum)
    en_b = b2_belge.bloklar(en)
    tr_b = b2_belge.bloklar(tr)
    lat_tr = latince_cevride if latince_cevride is not None else LATINCE
    ek_en: List[str] = [_GIRIS[0], LATINCE[0], _BAGLAC[0], LATINCE[1],
                        _SONUC[0], LATINCE[2], LATINCE_KISA]
    ek_tr: List[str] = [_GIRIS[1], lat_tr[0], _BAGLAC[1], lat_tr[1],
                        _SONUC[1], lat_tr[2], LATINCE_KISA]
    ek_en.append(INGILIZCE_PARAGRAF)
    ek_tr.append(INGILIZCE_PARAGRAF if ingilizce_kalsin else (
        "Fenerin yolu kapalı bir döngüyse, en yakın nokta $r_N$ ve en uzak "
        "nokta $r_F$ (\\textit{yani} kuleye en yakın ve en uzak konumlar), "
        "ışın ile duvar arasındaki açının sıfır olduğu yerde bulunur; bu, "
        "fenerin her dönüşünde iki kez olur."))
    if italik_ingilizce:
        ek_en.append(INGILIZCE_ITALIK)
        ek_tr.append(INGILIZCE_ITALIK)
    # Birinci bölümün ilk paragrafından sonra (bölüm başlığı + paragraf).
    en_b[2:2] = ek_en
    tr_b[2:2] = ek_tr
    return b2_belge.birlestir(en_b), b2_belge.birlestir(tr_b)


def satir_no(govde: str, parca: str) -> int:
    """*parca*'nın geçtiği ilk satırın 1 tabanlı numarası (yoksa 0)."""
    for i, satir in enumerate(govde.split("\n"), 1):
        if parca in satir:
            return i
    return 0
