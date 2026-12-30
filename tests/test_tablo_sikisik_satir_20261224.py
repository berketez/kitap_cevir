"""OCR'ın tek satıra sıkıştırdığı tablo satırları güvenliyse bölünür.

Sentetik tablolar; ölçüt: marker_onarim.tablo_satirlarini_bol.
"""
from __future__ import annotations

import pytest

from latex_pipeline import marker_onarim as M
from latex_pipeline.config import PipelineConfig
from latex_pipeline.converter import MarkdownToLatex

BAS = "| Z | A | B | C |\n|---|---|---|---|\n"


def _satirlar(satir: str):
    metin, bolunen, kayit = M.tablo_satirlarini_bol(BAS + satir)
    return metin.split("\n")[2:], bolunen, kayit


@pytest.mark.parametrize("satir,beklenen", [
    ("| 0<br>1 | 10<br>11 | 20<br>21 | 30<br>31 |",
     ["| 0 | 10 | 20 | 30 |", "| 1 | 11 | 21 | 31 |"]),
    # ilk hücre tek matematikte "\\" ile bölünmüş, son sütun boş
    ("| $0,1 \\\\ 0,2$ | 10<br>11 | 20<br>21 |  |",
     ["| $0,1$ | 10 | 20 |  |", "| $0,2$ | 11 | 21 |  |"]),
    # ilk sütunda tek etiket: ilk satırda kalır
    ("| Насос | 1,5<br>-2,5 | 3<br>4 | 5—6<br>7/8 |",
     ["| Насос | 1,5 | 3 | 5—6 |", "|  | -2,5 | 4 | 7/8 |"]),
    # satırlara kırılmış etiket tek metindir
    ("| Вода<br>(85% С,<br>15% Н) | 1<br>2<br>3 | 4<br>5<br>6 | 7<br>8<br>9 |",
     ["| Вода<br>(85% С,<br>15% Н) | 1 | 4 | 7 |", "|  | 2 | 5 | 8 |", "|  | 3 | 6 | 9 |"]),
    # her satırın kendi adı var
    ("| Насос<br>Стенд | 1<br>2 | 3<br>4 | 5<br>6 |",
     ["| Насос | 1 | 3 | 5 |", "| Стенд | 2 | 4 | 6 |"]),
])
def test_guvenli_bolme(satir, beklenen):
    sonuc, bolunen, kayit = _satirlar(satir)
    assert sonuc == beklenen and bolunen == 1 and not kayit


@pytest.mark.parametrize("satir", [
    "| 0<br>1 | 10<br>11 | 20<br>21<br>22 | 30<br>31 |",      # sayılar farklı
    "| 0<br>1 | 10<br>11 | 20 | 30<br>31 |",                    # değer eksik
    "| 5 | 10<br>11 | 20<br>21 | 30<br>31 |",                    # sayı etiketi belirsiz
    "| а | " + "<br>".join(["7,1"] * 60) + " | 1 | 2 |",        # OCR döngüsü
])
def test_belirsiz_satira_dokunulmaz_kaydi_tutulur(satir):
    sonuc, bolunen, kayit = _satirlar(satir)
    assert sonuc == [satir] and bolunen == 0
    assert [(k.satir, k.tur) for k in kayit] == [(3, "tabloya_bak")]


@pytest.mark.parametrize("satir", [
    "| Тепло-<br>проводность | Масса<br>воды | 20 | 30 |",       # kırılmış metin
    "| Насос | 11 880 | 46 781 | 10 000 |",                      # binlik boşluk
    "| Насос | 10<br>11 | мало | много |",                        # tek hücre
    "| Насос | 1 | 2 | 3 |",
])
def test_siradan_satir_aynen_kayit_yok(satir):
    sonuc, bolunen, kayit = _satirlar(satir)
    assert sonuc == [satir] and bolunen == 0 and not kayit


def test_baslik_ve_kod_citi_dokunulmaz():
    md = ("| 1<br>2 | 3<br>4 |\n|---|---|\n| 5 | 6 |\n\n"
          "```\n| 0 | 0 |\n| 1<br>2 | 3<br>4 |\n```")
    assert M.tablo_satirlarini_bol(md) == (md, 0, [])


def test_donusturucude_satirlar_ayri(tmp_path):
    pdf = tmp_path / "kitap.pdf"
    pdf.write_bytes(b"%PDF-1.4\n")
    cfg = PipelineConfig(input_pdf=str(pdf), output_dir=str(tmp_path), translate=False)
    c = MarkdownToLatex(cfg)
    tex = c.convert("# Глава\n\nТекст первой главы.\n\n" + BAS
                    + "| 0<br>1 | 10<br>11 | 20<br>21 | 30<br>31 |\n"
                    + "| 2<br>3 | 12<br>13 | 22 | 32<br>33 |\n")
    assert "0 & 10 & 20 & 30 \\\\" in tex and "1 & 11 & 21 & 31 \\\\" in tex
    assert [k.tur for k in c.cop_raporu.supheliler] == ["tabloya_bak"]
