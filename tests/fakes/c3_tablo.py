# -*- coding: utf-8 -*-
"""C3 (2026-11-11) test yardımcısı: çevrilmemiş tablo olguları (QC).

Kısa bir Rusça kaynak gövde ve Türkçe çevirisi; tablo çevrilmiş ya da
kaynak dilde bırakılmış olarak üretilir. Bütün cümleler ve hücreler bu dosya
için yazılmıştır (kitap metni değildir).
"""
from __future__ import annotations

from typing import List, Tuple

_RU_PARA: List[str] = [
    "Маяк на северном берегу был построен очень давно, и его свет виден "
    "далеко в море. Смотритель каждый вечер зажигал лампу и записывал в "
    "журнал погоду и направление ветра.",
    "Для работы лампы использовались разные виды топлива. В таблице ниже "
    "приведены основные свойства этих видов топлива и время их горения в "
    "обычную ночь.",
    "Позже на маяке установили электрическую лампу, и потребность в топливе "
    "исчезла. Однако старые записи смотрителя сохранились до наших дней, и "
    "их можно прочитать в городском архиве.",
]
_TR_PARA: List[str] = [
    "Kuzey kıyısındaki deniz feneri çok uzun zaman önce inşa edilmişti ve "
    "ışığı denizde çok uzaktan görülüyordu. Bekçi her akşam lambayı yakar, "
    "havayı ve rüzgârın yönünü deftere yazardı.",
    "Lambanın çalışması için farklı yakıt türleri kullanıldı. Aşağıdaki "
    "tabloda bu yakıt türlerinin temel özellikleri ve sıradan bir gecedeki "
    "yanma süreleri verilmiştir.",
    "Daha sonra fenere elektrikli bir lamba takıldı ve yakıt ihtiyacı ortadan "
    "kalktı. Ancak bekçinin eski kayıtları günümüze kadar korundu ve şehir "
    "arşivinde okunabilir.",
]

RU_TABLO_SATIRLARI: List[str] = [
    "Вид топлива & Время горения, ч & Яркость пламени \\\\",
    "\\midrule",
    "Китовый жир & 12 & 3,5 \\\\",
    "Оливковое масло & 10 & 2,8 \\\\",
    "Керосин + воздух & 14 & 4,1 \\\\",
    "Смесь масел & 9 & \\\\",
]
TR_TABLO_SATIRLARI: List[str] = [
    "Yakıt türü & Yanma süresi, sa & Alev parlaklığı \\\\",
    "\\midrule",
    "Balina yağı & 12 & 3,5 \\\\",
    "Zeytinyağı & 10 & 2,8 \\\\",
    "Gazyağı + hava & 14 & 4,1 \\\\",
    "Yağ karışımı & 9 & \\\\",
]
# Yalnız sayı, simge, birim ve kısaltma taşıyan tablo (çeviride aynen kalır).
RU_SAYI_TABLOSU: List[str] = [
    "$t$, ч & $v$, км/с & НДМГ \\\\",
    "\\midrule",
    "1 & 3,3 & 2,6 \\\\",
    "2 & 4,4 & 6,0 \\\\",
]


def tablo(satirlar: List[str]) -> str:
    return ("\\begin{table}[H]\n\\centering\n\\begin{tabular}{l l l}\n"
            "\\toprule\n" + "\n".join(satirlar)
            + "\n\\bottomrule\n\\end{tabular}\n\\end{table}")


def rusca_belge(tablo_tr: List[str] = None, tablo_ru: List[str] = None
                ) -> Tuple[str, str]:
    """(kaynak, çeviri). ``tablo_tr`` çevirideki tablo satırları (varsayılan
    çevrilmiş tablo); ``tablo_ru`` kaynaktaki (varsayılan Rusça tablo)."""
    tablo_ru = RU_TABLO_SATIRLARI if tablo_ru is None else tablo_ru
    tablo_tr = TR_TABLO_SATIRLARI if tablo_tr is None else tablo_tr
    en = ["\\chapter{Маяк и его топливо}", _RU_PARA[0], _RU_PARA[1],
          tablo(tablo_ru), _RU_PARA[2]]
    tr = ["\\chapter{Deniz feneri ve yakıtı}", _TR_PARA[0], _TR_PARA[1],
          tablo(tablo_tr), _TR_PARA[2]]
    return "\n\n".join(en) + "\n", "\n\n".join(tr) + "\n"
