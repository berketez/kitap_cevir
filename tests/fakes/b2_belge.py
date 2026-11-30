# -*- coding: utf-8 -*-
"""B2 (2026-11-11) test yardımcısı: sentetik kaynak/çeviri belge çifti.

Kayıpsızlık kapısı testleri için hizalı bir İngilizce kaynak gövde ile
Türkçe çevirisini üretir. Bütün cümleler bu dosya için yazılmıştır (kitap
metni değildir). Belge her LaTeX yapısından içerir: bölüm ve alt başlıklar,
display ve satır içi matematik, şekil + altyazı, tablo, dipnot, liste.

``belge(bolum=3)`` -> ``(kaynak, ceviri)``; ``bolum`` büyüdükçe belge uzar
(3 bölüm ≈ 900 kaynak sözcüğü: QC uzunluk ölçeği devrededir).
"""
from __future__ import annotations

from typing import List, Tuple

# (kaynak, çeviri) cümle çiftleri; {k} bölüm numarasıyla dolar. Sayılar iki
# yanda aynıdır (dil bağımsız belirteç).
_PARAGRAFLAR: List[Tuple[str, str]] = [
    ("The workshop on the hill opened in {y1} and trained {n1} apprentices "
     "during its first decade. Each apprentice kept a ledger of {n2} pages, "
     "and the oldest ledger still shows a balance of {d1} florins.",
     "Tepedeki atölye {y1} yılında açıldı ve ilk on yılında {n1} çırak "
     "yetiştirdi. Her çırak {n2} sayfalık bir defter tuttu; en eski defter "
     "hâlâ {d1} florinlik bir bakiye gösteriyor."),
    ("A careful reader will notice that the river changes its course twice "
     "before it reaches the mill. The miller measures the flow every "
     "morning, writes the value on a slate, and compares it with the value "
     "from the day before.",
     "Dikkatli bir okur, ırmağın değirmene varmadan önce iki kez yatak "
     "değiştirdiğini fark eder. Değirmenci akışı her sabah ölçer, değeri "
     "bir taş tahtaya yazar ve bir önceki günün değeriyle karşılaştırır."),
    ("When the gate is half open the pressure on the lower hinge is given "
     "by the product of the depth and the width of the channel, as the "
     "following relation shows.",
     "Kapak yarı açıkken alt menteşeye binen basınç, aşağıdaki bağıntının "
     "gösterdiği gibi, kanalın derinliği ile genişliğinin çarpımıyla "
     "verilir."),
    ("The surveyors returned in {y2} with {n3} maps and a list of {n4} "
     "villages. They reported that the northern road was {d2} leagues "
     "shorter than the southern one, although it crossed three ridges.",
     "Haritacılar {y2} yılında {n3} harita ve {n4} köylük bir listeyle "
     "döndüler. Kuzey yolunun, üç sırt aşmasına karşın, güney yolundan "
     "{d2} fersah kısa olduğunu bildirdiler."),
    ("Nobody in the valley remembers who planted the first orchard. The "
     "elders say that the trees were already old when the bridge was built, "
     "and that the bridge was built long before the church.",
     "Vadide ilk meyve bahçesini kimin diktiğini hatırlayan yok. Yaşlılar, "
     "köprü yapıldığında ağaçların zaten yaşlı olduğunu, köprünün de "
     "kiliseden çok önce yapıldığını söyler."),
]


def _bolum(k: int) -> Tuple[List[str], List[str]]:
    """Bir bölümün kaynak ve çeviri blokları (boş satırla ayrılacak)."""
    sayilar = dict(
        y1=1700 + 11 * k, y2=1800 + 7 * k, n1=120 + 13 * k, n2=240 + 9 * k,
        n3=310 + 17 * k, n4=450 + 19 * k,
        d1=f"{36 + k}.{25 + k}", d2=f"{12 + k}.{75 - k}",
    )
    tr_sayilar = dict(sayilar)
    tr_sayilar["d1"] = sayilar["d1"].replace(".", ",")
    tr_sayilar["d2"] = sayilar["d2"].replace(".", ",")
    en: List[str] = []
    tr: List[str] = []

    def ekle(a: str, b: str) -> None:
        en.append(a)
        tr.append(b)

    ekle(f"\\chapter{{The Mill Ledger, Part {k}}}",
         f"\\chapter{{Değirmen Defteri, Kısım {k}}}")
    p = _PARAGRAFLAR
    ekle(p[0][0].format(**sayilar), p[0][1].format(**tr_sayilar))
    ekle(f"\\section{{Morning Measurements {k}}}",
         f"\\section{{Sabah Ölçümleri {k}}}")
    ekle(p[1][0] + f"\\footnote{{The slate of year {k} is kept in the "
         "parish chest.}",
         p[1][1] + f"\\footnote{{{k}. yılın taş tahtası kilise sandığında "
         "saklanır.}")
    ekle(p[2][0] + f" Here $h_{{{k}}}$ is the depth and $w_{{{k}}}$ the width.",
         p[2][1] + f" Burada $h_{{{k}}}$ derinlik, $w_{{{k}}}$ genişliktir.")
    denklem = (f"\\[\nP_{{{k}}} = \\rho g h_{{{k}}} w_{{{k}}} + "
               f"\\frac{{1}}{{2}} \\rho v_{{{k}}}^{{2}}\n\\]")
    ekle(denklem, denklem)
    parcali = (f"\\[\nq_{{{k}}} = \\begin{{cases}} a_{{{k}}} + b & "
               f"\\text{{if }} t > 0 \\\\ 0 & \\text{{otherwise}} "
               f"\\end{{cases}}\n\\]")
    ekle(parcali, parcali)
    ekle(p[3][0].format(**sayilar), p[3][1].format(**tr_sayilar))
    ekle("\\begin{figure}[H]\n  \\centering\n"
         f"  \\includegraphics[width=0.8\\textwidth]{{_page_{k}_Figure_1.png}}\n"
         f"  \\caption{{The sluice gate seen from the lower bank, year {k}}}\n"
         "\\end{figure}",
         "\\begin{figure}[H]\n  \\centering\n"
         f"  \\includegraphics[width=0.8\\textwidth]{{_page_{k}_Figure_1.png}}\n"
         f"  \\caption{{Savak kapağının alt kıyıdan görünüşü, {k}. yıl}}\n"
         "\\end{figure}")
    ekle("\\begin{itemize}\n"
         f"  \\item The upper pond holds {500 + 10 * k} barrels in spring.\n"
         f"  \\item The lower pond holds {300 + 10 * k} barrels in autumn.\n"
         "  \\item The mill race is cleaned after every flood.\n"
         "\\end{itemize}",
         "\\begin{itemize}\n"
         f"  \\item Üst gölet ilkbaharda {500 + 10 * k} fıçı su tutar.\n"
         f"  \\item Alt gölet sonbaharda {300 + 10 * k} fıçı su tutar.\n"
         "  \\item Değirmen arkı her taşkından sonra temizlenir.\n"
         "\\end{itemize}")
    ekle("\\begin{table}[H]\n\\centering\n\\begin{tabular}{l l l}\n\\toprule\n"
         "Season & Barrels & Days \\\\\n\\midrule\n"
         f"Spring & {500 + 10 * k} & {90 + k} \\\\\n"
         f"Autumn & {300 + 10 * k} & {80 + k} \\\\\n"
         "\\bottomrule\n\\end{tabular}\n\\end{table}",
         "\\begin{table}[H]\n\\centering\n\\begin{tabular}{l l l}\n\\toprule\n"
         "Mevsim & Fıçı & Gün \\\\\n\\midrule\n"
         f"İlkbahar & {500 + 10 * k} & {90 + k} \\\\\n"
         f"Sonbahar & {300 + 10 * k} & {80 + k} \\\\\n"
         "\\bottomrule\n\\end{tabular}\n\\end{table}")
    ekle(p[4][0], p[4][1])
    return en, tr


def belge(bolum: int = 3) -> Tuple[str, str]:
    """``bolum`` bölümlük hizalı (kaynak, çeviri) gövde çifti."""
    en_all: List[str] = []
    tr_all: List[str] = []
    for k in range(1, bolum + 1):
        en, tr = _bolum(k)
        en_all.extend(en)
        tr_all.extend(tr)
    return "\n\n".join(en_all) + "\n", "\n\n".join(tr_all) + "\n"


def bloklar(govde: str) -> List[str]:
    """Gövdeyi boş satırla ayrılan bloklara böl (testlerde kayıp eklemek
    için; ``"\\n\\n".join(bloklar) + "\\n"`` gövdeyi geri verir)."""
    return govde.rstrip("\n").split("\n\n")


def birlestir(blok_listesi: List[str]) -> str:
    return "\n\n".join(blok_listesi) + "\n"
