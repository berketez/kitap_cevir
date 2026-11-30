# -*- coding: utf-8 -*-
"""Kayıpsızlık kapısı: tablonun içinden düşen satır ve hücre, düşen kod bloğu
ve kod satırı.

Tablo yalnız ortam sayısıyla sayılınca bir satırın düşmesi ya da bir hücrenin
boşalması görünmüyordu; kod bloğu hiç sayılmıyordu. Burada iki yol da
sınanır: yerel model yolunda tablo iskeleti aynen korunur (her fark kayıp),
elle çeviri kipinde çevirmen bozuk tabloyu yeniden kurabilir (yalnız yeniden
kurmayla açıklanamayan kanıt kayıp).

Bütün metinler sentetiktir (``tests/fakes/b2_belge.py`` üstüne).
"""
from __future__ import annotations

import pytest

from latex_pipeline.kayip_onarim import _atlama_nedeni
from latex_pipeline.qc_engine import (LOSS_CODE, LOSS_TABLE,
                                      RESIDUE_CONTINUED, RESIDUE_PAGE_NUMBER,
                                      RESIDUE_TABLE_HEADER,
                                      QCEngine, _loss_code_blocks,
                                      _loss_tables)
from tests.fakes import b2_belge

IKI_YOL = pytest.mark.parametrize("elle", [False, True],
                                  ids=["yerel", "elle"])

# Veri tablosu: her satır bir kayıt (etiket + iki sayı).
EN_TABLO = (
    "\\begin{table}[H]\n\\centering\n"
    "\\caption*{Table 4.2: Timber stock of the three yards}\n"
    "\\begin{tabular}{l l l}\n\\toprule\n"
    "Yard & Planks & Mean length \\\\\n\\midrule\n"
    "Northern yard & 4120 & 3.75 \\\\\n"
    "Harbour yard & 2985 & 4.10 \\\\\n"
    "Old ropewalk & 1730 & 2.95 \\\\\n"
    "Customs shed & 6405 & 5.20 \\\\\n"
    "\\bottomrule\n\\end{tabular}\n\\end{table}")
TR_TABLO = (
    "\\begin{table}[H]\n\\centering\n"
    "\\caption*{Tablo 4.2: Üç deponun kereste stoku}\n"
    "\\begin{tabular}{l l l}\n\\toprule\n"
    "Depo & Kalas & Ortalama boy \\\\\n\\midrule\n"
    "Kuzey deposu & 4120 & 3,75 \\\\\n"
    "Liman deposu & 2985 & 4,10 \\\\\n"
    "Eski halathane & 1730 & 2,95 \\\\\n"
    "Gümrük sundurması & 6405 & 5,20 \\\\\n"
    "\\bottomrule\n\\end{tabular}\n\\end{table}")

EN_KOD = (
    "\\begin{lstlisting}[language=python]\n"
    "planks = 4120\n"
    "length = 3.75\n"
    "total = planks * length\n"
    "print(total)\n"
    "\\end{lstlisting}")
TR_KOD = EN_KOD


def _belge(en_blok: str, tr_blok: str):
    en, tr = b2_belge.belge(3)
    en_b, tr_b = b2_belge.bloklar(en), b2_belge.bloklar(tr)
    en_b[2:2] = [en_blok]
    tr_b[2:2] = [tr_blok]
    return b2_belge.birlestir(en_b), b2_belge.birlestir(tr_b)


def _analiz(en_blok: str, tr_blok: str, elle: bool):
    en, tr = _belge(en_blok, tr_blok)
    return QCEngine().analyze(tr, en, manual_translation=elle), en, tr


def _kayip(rep, tur: str):
    return [i for i in rep.losses if i.loss_kind == tur]


# -- tablo ---------------------------------------------------------------------

class TestTabloSatiri:
    @IKI_YOL
    def test_tam_ceviri_kayip_degil(self, elle):
        rep, _en, _tr = _analiz(EN_TABLO, TR_TABLO, elle)
        assert not rep.losses

    @IKI_YOL
    def test_dusen_satir_kayip(self, elle):
        bozuk = TR_TABLO.replace("Liman deposu & 2985 & 4,10 \\\\\n", "")
        rep, en, tr = _analiz(EN_TABLO, bozuk, elle)
        (kayip,) = _kayip(rep, LOSS_TABLE)
        assert "satır" in kayip.message
        assert "Harbour yard" in kayip.source_excerpt
        # Yer, hizalamanın kendisinden: kaynak ve çeviri aralığı tabloda.
        assert kayip.source_span != (0, 0) and kayip.target_span != (0, 0)
        assert "Harbour yard" in "\n".join(
            en.split("\n")[kayip.source_span[0] - 1:kayip.source_span[1]])
        assert "Kuzey deposu" in "\n".join(
            tr.split("\n")[kayip.target_span[0] - 1:kayip.target_span[1]])

    @IKI_YOL
    def test_ondaligi_virgullu_kaynakta_dusen_satir_kayip(self, elle):
        # Almanca/Rusça/Fransızca kaynakta ondalık virgüldür: noktalı sayı
        # belirteci yok, satır sayımı yine yakalar.
        en = EN_TABLO.replace("3.75", "3,75").replace("4.10", "4,10") \
                     .replace("2.95", "2,95").replace("5.20", "5,20")
        bozuk = TR_TABLO.replace("Eski halathane & 1730 & 2,95 \\\\\n", "")
        rep, _en, _tr = _analiz(en, bozuk, elle)
        assert len(_kayip(rep, LOSS_TABLE)) == 1

    @IKI_YOL
    def test_bosalan_etiket_hucresi_kayip(self, elle):
        bozuk = TR_TABLO.replace("Liman deposu & 2985", " & 2985")
        rep, _en, _tr = _analiz(EN_TABLO, bozuk, elle)
        (kayip,) = _kayip(rep, LOSS_TABLE)
        assert "hücre" in kayip.message.lower()
        assert "Harbour yard" in kayip.source_excerpt

    @IKI_YOL
    def test_bosalan_sayi_hucresi_kayip(self, elle):
        bozuk = TR_TABLO.replace("& 2,95 \\\\", "&  \\\\")
        rep, _en, _tr = _analiz(EN_TABLO, bozuk, elle)
        assert len(_kayip(rep, LOSS_TABLE)) == 1

    def test_yerel_yolda_sayisiz_satir_da_kayip(self):
        en = EN_TABLO.replace("Old ropewalk & 1730 & 2.95",
                              "Old ropewalk & closed & under repair")
        tr = TR_TABLO.replace("Eski halathane & 1730 & 2,95",
                              "Eski halathane & kapalı & onarımda")
        bozuk = tr.replace("Eski halathane & kapalı & onarımda \\\\\n", "")
        rep, _en, _tr = _analiz(en, bozuk, False)
        assert len(_kayip(rep, LOSS_TABLE)) == 1

    def test_yerel_yolda_eksilen_sutun_kayip(self):
        bozuk = TR_TABLO.replace("Liman deposu & 2985 & 4,10", "Liman deposu & 2985")
        rep, _en, _tr = _analiz(EN_TABLO, bozuk, False)
        assert len(_kayip(rep, LOSS_TABLE)) == 1


class TestTabloYanlisAlarm:
    """Kayıp OLMAYAN biçim farkları."""

    @IKI_YOL
    def test_kacisli_ve_isareti_ayrac_degil(self, elle):
        en = EN_TABLO.replace("Harbour yard", "Rope \\& sail loft")
        tr = TR_TABLO.replace("Liman deposu", "Halat \\& yelken atölyesi")
        rep, _en, _tr = _analiz(en, tr, elle)
        assert not rep.losses

    @IKI_YOL
    def test_hucre_icinde_satir_kirma(self, elle):
        tr = TR_TABLO.replace("Gümrük sundurması",
                              "\\makecell{Gümrük \\\\ sundurması}")
        rep, _en, _tr = _analiz(EN_TABLO, tr, elle)
        assert not rep.losses

    @IKI_YOL
    def test_cizgi_komutlari_ve_satir_araligi(self, elle):
        tr = (TR_TABLO.replace("\\toprule", "\\hline").replace("\\midrule", "\\hline")
              .replace("\\bottomrule", "\\hline")
              .replace("3,75 \\\\\n", "3,75 \\\\[2pt]\n\\hline\n"))
        rep, _en, _tr = _analiz(EN_TABLO, tr, elle)
        assert not rep.losses

    @IKI_YOL
    def test_multicolumn_ve_multirow(self, elle):
        en = EN_TABLO.replace(
            "Yard & Planks & Mean length \\\\",
            "\\multicolumn{3}{c}{Stock on the first day of spring} \\\\\n"
            "Yard & Planks & Mean length \\\\").replace(
            "Northern yard & 4120", "\\multirow{2}{*}{Northern yard} & 4120")
        tr = TR_TABLO.replace(
            "Depo & Kalas & Ortalama boy \\\\",
            "\\multicolumn{3}{c}{İlkbaharın ilk günündeki stok} \\\\\n"
            "Depo & Kalas & Ortalama boy \\\\").replace(
            "Kuzey deposu & 4120", "\\multirow{2}{*}{Kuzey deposu} & 4120")
        rep, _en, _tr = _analiz(en, tr, elle)
        assert not rep.losses

    @IKI_YOL
    def test_yinelenen_baslik_ve_devami_satiri_sayfalama_artigi(self, elle):
        # Sayfa sonunda bölünen tablonun başlığı yinelenmiş, "devamı" satırı
        # eklenmiş; çeviride ikisi de yok: içerik değil, sayfalama artığı.
        en = EN_TABLO.replace(
            "Old ropewalk & 1730",
            "\\multicolumn{3}{l}{Timber stock, continued} \\\\\n"
            "Yard & Planks & Mean length \\\\\n"
            "Old ropewalk & 1730")
        rep, _en, _tr = _analiz(en, TR_TABLO, elle)
        assert not rep.losses
        turler = sorted(r.kind for r in rep.pagination_residue)
        assert turler == sorted([RESIDUE_CONTINUED, RESIDUE_TABLE_HEADER])

    def test_elle_kipte_tasmis_satirin_birlestirilmesi(self):
        # Taramada hücre metni alt satıra taşmış; çevirmen birleştirmiş.
        en = EN_TABLO.replace("Customs shed & 6405 & 5.20 \\\\",
                              "Customs shed and the &  &  \\\\\n"
                              "adjoining pier & 6405 & 5.20 \\\\")
        tr = TR_TABLO.replace("Gümrük sundurması", "Gümrük sundurması ve bitişik iskele")
        rep, _en, _tr = _analiz(en, tr, True)
        assert not rep.losses

    def test_elle_kipte_ust_satira_katilan_hucre_metni(self):
        # İçindekiler görünümlü tablo: başlık iki satıra bölünmüş, sayfa
        # numarası alt satırda. Çevirmen metni üst satırda toplamış.
        en = ("\\begin{tabular}{l l r}\n"
              " & The first survey of the northern & \\\\\n"
              " & harbour wall . & 214 \\\\\n"
              " & Soundings in the outer basin & 219 \\\\\n"
              " & A note on the tide tables of the & \\\\\n"
              " & customs office . & 223 \\\\\n"
              "\\end{tabular}")
        tr = ("\\begin{tabular}{l l r}\n"
              " & Kuzey liman duvarının ilk ölçümü & \\\\\n"
              " & . & 214 \\\\\n"
              " & Dış havuzda iskandil ölçümleri & 219 \\\\\n"
              " & Gümrük dairesinin gelgit çizelgeleri üzerine bir not & \\\\\n"
              " & . & 223 \\\\\n"
              "\\end{tabular}")
        rep, _en, _tr = _analiz(en, tr, True)
        assert not rep.losses

    def test_elle_kipte_onarilan_tabloda_bosalan_artik_hucre(self):
        # Çevirmen taramadan bozuk gelen sayıları kaynak PDF'ten düzeltmiş ve
        # tarama artığı hücreyi boşaltmış: tablo onarılmış, kayıp kanıtı yok.
        en = EN_TABLO.replace("Harbour yard & 2985 & 4.10",
                              "Harbour yard & 29B5 & 4.10").replace(
                              "Customs shed & 6405 & 5.20",
                              "Customs shed & 6405 & vvw")
        tr = TR_TABLO.replace("Gümrük sundurması & 6405 & 5,20",
                              "Gümrük sundurması & 6405 & ")
        rep, _en, _tr = _analiz(en, tr, True)
        assert not rep.losses

    def test_elle_kipte_ikiye_bolunen_tablo(self):
        tr = TR_TABLO.replace(
            "Eski halathane & 1730",
            "\\bottomrule\n\\end{tabular}\n\n"
            "\\begin{tabular}{l l l}\n\\toprule\n"
            "Depo & Kalas & Ortalama boy \\\\\n\\midrule\n"
            "Eski halathane & 1730")
        rep, _en, _tr = _analiz(EN_TABLO, tr, True)
        assert not rep.losses


class TestTabloAyristirma:
    def test_ic_ortam_ve_matematik_ayrac_sayilmaz(self):
        govde = ("\\begin{tabular}{l l}\n\\hline\n"
                 "Case & $\\begin{array}{cc} a & b \\\\ c & d \\end{array}$ \\\\ % not & \n"
                 "Inner & \\begin{tabular}{c} x \\\\ y \\end{tabular} \\\\\n"
                 "Last & $p \\& q$\n"
                 "\\end{tabular}\n")
        (tablo,) = _loss_tables(govde)
        assert [len(h) for _n, h in tablo.rows] == [2, 2, 2]
        assert [n for n, _h in tablo.rows] == [3, 4, 5]

    def test_kod_ortamindaki_tablo_taranmaz(self):
        govde = ("\\begin{verbatim}\n\\begin{tabular}{l}\n a \\\\\n"
                 "\\end{tabular}\n\\end{verbatim}\n")
        assert _loss_tables(govde) == []

    def test_genislik_bagimsiz_degiskeni_govde_degil(self):
        govde = ("\\begin{tabularx}{\\textwidth}{l X}\n"
                 "Key & Value \\\\\nA & B \\\\\n\\end{tabularx}\n")
        (tablo,) = _loss_tables(govde)
        assert [h for _n, h in tablo.rows] == [["Key", "Value"], ["A", "B"]]


# -- kod bloğu -----------------------------------------------------------------

class TestKodBlogu:
    @IKI_YOL
    def test_tam_ceviri_kayip_degil(self, elle):
        rep, _en, _tr = _analiz(EN_KOD, TR_KOD, elle)
        assert not rep.losses

    @IKI_YOL
    def test_silinen_kod_blogu_kayip(self, elle):
        en, tr = _belge(EN_KOD, TR_KOD)
        tr = tr.replace(TR_KOD + "\n\n", "")
        assert "lstlisting" not in tr
        rep = QCEngine().analyze(tr, en, manual_translation=elle)
        (kayip,) = _kayip(rep, LOSS_CODE)
        assert "planks = 4120" in kayip.source_excerpt

    @IKI_YOL
    def test_dusen_kod_satirlari_kayip(self, elle):
        bozuk = TR_KOD.replace("length = 3.75\ntotal = planks * length\n", "")
        rep, _en, _tr = _analiz(EN_KOD, bozuk, elle)
        (kayip,) = _kayip(rep, LOSS_CODE)
        assert "2 satır" in kayip.message
        assert "length = 3.75" in kayip.source_excerpt

    @IKI_YOL
    def test_cevrilen_yorum_satiri_kayip_degil(self, elle):
        en = EN_KOD.replace("planks = 4120\n", "# count the planks\nplanks = 4120\n")
        tr = TR_KOD.replace("planks = 4120\n", "# kalasları say\nplanks = 4120\n")
        rep, _en, _tr = _analiz(en, tr, elle)
        assert not rep.losses

    @IKI_YOL
    def test_yeniden_bolunen_cevrilmis_metin_kayip_degil(self, elle):
        # Kod ortamına dönmüş şema metni çevrilir ve satırları yeniden
        # bölünür: satır sayısı azalsa da kanıt değildir.
        en = ("\\begin{verbatim}\n"
              "signal from the\n   lower gate\n      to the miller\n"
              "reply from the\n   miller to the\n      upper gate\n"
              "\\end{verbatim}")
        tr = ("\\begin{verbatim}\n"
              "alt kapaktan\n   değirmenciye sinyal\n"
              "değirmenciden\n   üst kapağa\n      yanıt\n"
              "\\end{verbatim}")
        rep, _en, _tr = _analiz(en, tr, elle)
        assert not rep.losses

    @IKI_YOL
    def test_bolunen_satir_kayip_degil(self, elle):
        en = EN_KOD.replace("planks = 4120\nlength = 3.75\n",
                            "planks = 4120\\nlength = 3.75\n")
        rep, _en, _tr = _analiz(en, TR_KOD, elle)
        assert not rep.losses

    @IKI_YOL
    def test_koda_sizmis_sayfa_numarasi_sayfalama_artigi(self, elle):
        en = EN_KOD.replace("length = 3.75\n", "length = 3.75\n214\n")
        rep, _en, _tr = _analiz(en, TR_KOD, elle)
        assert not rep.losses
        assert [r.kind for r in rep.pagination_residue] == [RESIDUE_PAGE_NUMBER]

    def test_kod_bloklari_ayristirma(self):
        ((satir, kod),) = _loss_code_blocks("a\n\n" + EN_KOD + "\n")
        assert satir == 3
        assert kod == ["planks = 4120", "length = 3.75",
                       "total = planks * length", "print(total)"]


# -- kayıp onarımı ---------------------------------------------------------------

class TestOnarimaGirmez:
    """Tablo satırı ve kod bloğu kaybı paragraf yeniden çevirisiyle
    onarılmaz (iskelet bozulur / kod uydurulur): onarım turu atlar."""

    @pytest.mark.parametrize("tur", [LOSS_TABLE, LOSS_CODE])
    def test_atlanir(self, tur):
        kaynak = ["planks = 4120", "length = 3.75"]
        ceviri = ["planks = 4120"]
        neden = _atlama_nedeni((1, 2), (1, 1), [tur], kaynak, ceviri)
        assert neden and "yapısal" in neden
