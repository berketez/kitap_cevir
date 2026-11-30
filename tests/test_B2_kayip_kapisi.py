# -*- coding: utf-8 -*-
"""B2 (2026-11-11), kalem 1: ölçeklenmeyen kayıpsızlık kapısı.

Gerçek içerik kaybı (ya da eklenen içerik) kitap uzunluğundan bağımsız
olarak QC puanını eşiğin altına indirir; her kayıp konumuyla raporlanır;
sayfalama artıkları ayrı sayılır ve kapıyı düşürmez; temiz çeviri yanlış
alarm almaz. Belgeler sentetiktir (``tests/fakes/b2_belge.py``).
"""
from __future__ import annotations

import contextlib
import io
import logging

import pytest

from config.defaults import QC_LOSS_GATE_MARGIN, QC_MIN_SCORE
from latex_pipeline.qc_engine import (
    LOSS_ADDED,
    LOSS_CAPTION,
    LOSS_FIGURE,
    LOSS_FOOTNOTE,
    LOSS_FORMULA,
    LOSS_HEADING,
    LOSS_LIST_ITEM,
    LOSS_PARAGRAPH,
    LOSS_PLACEHOLDER,
    LOSS_TABLE,
    RESIDUE_CHAPTER_LABEL,
    RESIDUE_CONTINUED,
    RESIDUE_PAGE_NUMBER,
    RESIDUE_RUNNING_HEADER,
    QCEngine,
    QCReport,
    parse_qc_report_losses,
    parse_qc_report_summary,
)
from tests.fakes.b2_belge import belge, birlestir, bloklar

# Bölüm başına blok sırası (b2_belge._bolum): 0 bölüm başlığı, 1 sayılı
# paragraf, 2 alt başlık, 3 dipnotlu paragraf, 4 satır içi formüllü paragraf,
# 5 display formül, 6 parçalı (cases) formül, 7 sayılı paragraf, 8 şekil,
# 9 liste, 10 tablo, 11 düzyazı paragraf.
BLOK = 12
UZUN = 8   # bölüm: ~1800 kaynak sözcüğü, uzunluk ölçeği ~0,38


@pytest.fixture(autouse=True)
def _sessiz_gunluk():
    logging.disable(logging.CRITICAL)
    yield
    logging.disable(logging.NOTSET)


def _analiz(tr: str, en: str, manual: bool) -> QCReport:
    return QCEngine().analyze(tr, en, manual_translation=manual)


def _degistir(tr: str, indeks: int, yeni):
    """*indeks*'teki çeviri bloğunu değiştir (``None``: sil)."""
    parts = bloklar(tr)
    if yeni is None:
        del parts[indeks]
    else:
        parts[indeks] = yeni
    return birlestir(parts)


YOLLAR = pytest.mark.parametrize("manual", [True, False],
                                 ids=["tex_yolu", "yerel_model"])


# ---------------------------------------------------------------------------
# Temiz çeviri: yanlış alarm yok
# ---------------------------------------------------------------------------

class TestTemizCeviri:
    @YOLLAR
    @pytest.mark.parametrize("bolum", [1, 3, UZUN])
    def test_kayip_yok_puan_tam(self, manual, bolum):
        en, tr = belge(bolum)
        rep = _analiz(tr, en, manual)
        assert rep.losses == [] and not rep.loss_gate_failed
        assert rep.loss_ceiling is None
        assert rep.score == 100.0, [(i.check_name, i.message) for i in rep.issues]

    @YOLLAR
    def test_metin_formulun_obur_yanina_tasinmis(self, manual):
        """Türkçe söz dizimi "burada ..." açıklamasını formülün önüne
        alabilir; içerik yerindedir, kayıp değildir."""
        en, tr = belge(3)
        en_parts, tr_parts = bloklar(en), bloklar(tr)
        k = BLOK + 5   # 2. bölümün display formülü
        en_parts.insert(k + 1, "where $c_{9}$ is the constant of the lower "
                               "gate and $m_{9}$ its mass.")
        tr_parts[k - 1] += (" Burada $c_{9}$ alt kapağın sabiti, $m_{9}$ ise "
                            "kütlesidir.")
        rep = _analiz(birlestir(tr_parts), birlestir(en_parts), manual)
        assert rep.losses == [], [i.message for i in rep.losses]

    def test_kucuk_sayi_yaziyla_cevrilmis(self):
        """"Chapter 10" -> "Onuncu bölüm": iki basamaklı sayı belirteç
        sayılmaz (kanıt yalnız üç ve daha çok basamaklı sayı, ondalık)."""
        en, tr = belge(3)
        en += ("\nChapter 10 goes further than chapter 11 and chapter 12 by "
               "asking how the 14 millers shared the 16 ponds of the upper "
               "valley among themselves.\n")
        tr += ("\nOnuncu bölüm, on dört değirmencinin yukarı vadideki on altı "
               "göleti aralarında nasıl paylaştığını sorarak on birinci ve on "
               "ikinci bölümden daha ileri gider.\n")
        rep = _analiz(tr, en, True)
        assert rep.losses == []

    def test_yan_yana_iki_satir_ici_formul_display_sayilmaz(self):
        """"$a$$b$" yan yana iki satır içi formüldür; çift dolar display
        açılışı sanılırsa sonraki bloklar yutulur (107 sayfalık referansta
        ölçülen sahte formül kaybı)."""
        en, tr = belge(2)
        tr = tr.replace("derinlik, $w_{1}$", "derinlik$z$$w_{1}$", 1)
        rep = _analiz(tr, en, True)
        assert LOSS_FORMULA not in rep.loss_counts()

    def test_cevirmen_notu_sayilmaz(self):
        en, tr = belge(2)
        tr = tr.replace("değiştirdiğini fark eder.",
                        "değiştirdiğini fark eder\\footnote{Çevirmen notu: "
                        "yatak, ırmağın aktığı oyuktur.}.", 1)
        rep = _analiz(tr, en, True)
        assert rep.losses == []

    def test_uzaga_tasinmis_paragraf_kayip_degil(self):
        """Sayıları çevirinin başka bir paragrafında bir arada duran
        paragraf yer değiştirmiştir."""
        en, tr = belge(UZUN)
        parts = bloklar(tr)
        tasinan = parts.pop(BLOK * 2 + 7)     # 3. bölümün sayılı paragrafı
        parts.append(tasinan)                 # belgenin sonuna
        rep = _analiz(birlestir(parts), en, True)
        assert LOSS_PARAGRAPH not in rep.loss_counts(), [
            i.message for i in rep.losses]


# ---------------------------------------------------------------------------
# Kapı: tek kayıp, belge ne kadar uzun olursa olsun eşiği geçirmez
# ---------------------------------------------------------------------------

class TestKapi:
    @YOLLAR
    @pytest.mark.parametrize("bolum", [1, UZUN])
    def test_tek_kayip_esigin_altinda(self, manual, bolum):
        en, tr = belge(bolum)
        tr = _degistir(tr, 8, None)   # 1. bölümün şekli
        rep = _analiz(tr, en, manual)
        assert rep.loss_gate_failed
        assert rep.score < QC_MIN_SCORE
        assert rep.score <= QC_MIN_SCORE - QC_LOSS_GATE_MARGIN

    def test_yer_tutucu_tek_basina_gecemez(self):
        """Eski davranış: uzun belgede tek HIGH yer tutucu 100 - 8 = 92 ile
        geçiyordu."""
        en, tr = belge(UZUN)
        tr = tr.replace("$h_{3}$ derinlik", "[[FORMÜL_3]] derinlik", 1)
        rep = _analiz(tr, en, True)
        kinds = rep.loss_counts()
        assert kinds.get(LOSS_PLACEHOLDER) == 1
        assert rep.loss_ceiling == QC_MIN_SCORE - QC_LOSS_GATE_MARGIN
        assert rep.score == QC_MIN_SCORE - QC_LOSS_GATE_MARGIN

    def test_kayip_olceklenmez(self):
        """Kayıp bulgusunun düşümü uzunlukla küçülmez."""
        en, tr = belge(UZUN)
        temiz = _analiz(tr, en, True)
        assert temiz.length_scale < 0.5
        rep = _analiz(_degistir(tr, 8, None), en, True)
        # şekil + altyazı: iki CRITICAL kayıp, tam düşüm (2 x 15)
        assert rep.loss_counts() == {LOSS_FIGURE: 1, LOSS_CAPTION: 1}
        assert rep.score <= 100.0 - 30.0

    def test_esik_degisirse_tavan_onu_izler(self):
        en, tr = belge(UZUN)
        tr = tr.replace("$h_{3}$ derinlik", "[[FORMÜL_3]] derinlik", 1)
        rep = QCEngine(min_score=80.0).analyze(tr, en, manual_translation=True)
        assert rep.loss_gate_failed and rep.score < 80.0

    def test_kaynak_yoksa_yer_tutucu_yine_kapida(self):
        _en, tr = belge(1)
        tr = tr.replace("$h_{1}$ derinlik", "<<LATEX_4>> derinlik", 1)
        rep = QCEngine().analyze(tr, "")
        assert rep.loss_counts() == {LOSS_PLACEHOLDER: 1}
        assert rep.score < QC_MIN_SCORE


# ---------------------------------------------------------------------------
# Kayıp türleri (konumlarıyla)
# ---------------------------------------------------------------------------

class TestKayipTurleri:
    @YOLLAR
    def test_sekil_dusmus(self, manual):
        en, tr = belge(UZUN)
        rep = _analiz(_degistir(tr, BLOK * 3 + 8, None), en, manual)
        (loss,) = [i for i in rep.losses if i.loss_kind == LOSS_FIGURE]
        assert "_page_4_Figure_1.png" in loss.message
        assert "_page_4_Figure_1.png" in loss.source_excerpt
        assert loss.source_line > 0 and loss.line_num > 1
        assert loss.chapter == "Değirmen Defteri, Kısım 4"

    @YOLLAR
    def test_tablo_dusmus(self, manual):
        en, tr = belge(UZUN)
        rep = _analiz(_degistir(tr, BLOK * 2 + 10, None), en, manual)
        (loss,) = [i for i in rep.losses if i.loss_kind == LOSS_TABLE]
        assert loss.chapter == "Değirmen Defteri, Kısım 3"
        assert "tabular" in loss.source_excerpt

    @YOLLAR
    def test_dipnot_dusmus(self, manual):
        en, tr = belge(UZUN)
        tr = tr.replace("\\footnote{5. yılın taş tahtası kilise sandığında "
                        "saklanır.}", "", 1)
        rep = _analiz(tr, en, manual)
        (loss,) = [i for i in rep.losses if i.loss_kind == LOSS_FOOTNOTE]
        assert "slate of year 5" in loss.source_excerpt
        assert loss.chapter == "Değirmen Defteri, Kısım 5"

    @YOLLAR
    def test_altyazi_dusmus(self, manual):
        en, tr = belge(UZUN)
        tr = tr.replace("  \\caption{Savak kapağının alt kıyıdan görünüşü, "
                        "6. yıl}\n", "", 1)
        rep = _analiz(tr, en, manual)
        (loss,) = [i for i in rep.losses if i.loss_kind == LOSS_CAPTION]
        assert "year 6" in loss.source_excerpt

    @YOLLAR
    def test_liste_maddesi_dusmus(self, manual):
        en, tr = belge(UZUN)
        tr = tr.replace("  \\item Alt gölet sonbaharda 320 fıçı su tutar.\n",
                        "", 1)
        rep = _analiz(tr, en, manual)
        (loss,) = [i for i in rep.losses if i.loss_kind == LOSS_LIST_ITEM]
        assert loss.chapter == "Değirmen Defteri, Kısım 2"

    def test_baslik_dusmus_yerel_model(self):
        en, tr = belge(UZUN)
        rep = _analiz(_degistir(tr, BLOK * 4 + 2, None), en, False)
        (loss,) = [i for i in rep.losses if i.loss_kind == LOSS_HEADING]
        assert "Morning Measurements 5" in loss.source_excerpt

    @YOLLAR
    def test_formul_sayiya_donmus(self, manual):
        """"\\[ q = 26 \\]": iç ortam yer tutucu numarasına çökmüş."""
        en, tr = belge(UZUN)
        rep = _analiz(_degistir(tr, BLOK * 2 + 6, "\\[\nq_{3} = 26\n\\]"),
                      en, manual)
        (loss,) = [i for i in rep.losses if i.loss_kind == LOSS_FORMULA]
        assert "sayıya dönmüş" in loss.message
        assert "\\begin{cases}" in loss.source_excerpt
        assert loss.chapter == "Değirmen Defteri, Kısım 3"

    def test_iki_parcasi_sayiya_donmus_formul(self):
        en, tr = belge(2)
        blok = ("\\[\n\\begin{bmatrix} a & b \\\\ c & d \\end{bmatrix} \\quad "
                "\\text{and} \\quad \\begin{bmatrix} e & f \\\\ g & h "
                "\\end{bmatrix}\n\\]")
        rep = _analiz(tr + "\n\\[\n46 \\quad \\text{and} \\quad 47\n\\]\n",
                      en + "\n" + blok + "\n", True)
        assert rep.loss_counts() == {LOSS_FORMULA: 1}

    def test_kaynakta_da_sayi_olan_formul_cokme_degil(self):
        en, tr = belge(2)
        rep = _analiz(tr + "\n\\[\nn = 27\n\\]\n",
                      en + "\n\\[\nn = 28\n\\]\n", True)
        assert LOSS_FORMULA not in rep.loss_counts()

    @YOLLAR
    def test_formul_dusmus(self, manual):
        en, tr = belge(UZUN)
        rep = _analiz(_degistir(tr, BLOK * 5 + 5, None), en, manual)
        (loss,) = [i for i in rep.losses if i.loss_kind == LOSS_FORMULA]
        assert "P_{6}" in loss.source_excerpt

    @YOLLAR
    def test_formul_duz_metne_donmus(self, manual):
        en, tr = belge(UZUN)
        rep = _analiz(_degistir(tr, BLOK * 5 + 5, "basınç şöyle verilir"),
                      en, manual)
        assert rep.loss_counts().get(LOSS_FORMULA) == 1

    def test_iki_formul_tek_blokta_birlesmis_kayip_degil(self):
        en, tr = belge(3)
        parts = bloklar(tr)
        k = BLOK + 5
        a = parts[k].split("\n")[1]
        b = parts[k + 1].split("\n")[1]
        parts[k:k + 2] = ["\\begin{align*}\n" + a + " \\\\\n" + b
                          + "\n\\end{align*}"]
        rep = _analiz(birlestir(parts), en, True)
        assert rep.losses == [], [i.message for i in rep.losses]

    @YOLLAR
    def test_sayili_paragraf_dusmus(self, manual):
        en, tr = belge(UZUN)
        rep = _analiz(_degistir(tr, BLOK * 3 + 7, None), en, manual)
        par = [i for i in rep.losses if i.loss_kind == LOSS_PARAGRAPH]
        assert len(par) == 1
        assert "surveyors returned in 1828" in par[0].source_excerpt
        assert par[0].chapter == "Değirmen Defteri, Kısım 4"

    def test_duzyazi_paragraf_dusmus_yerel_model(self):
        """Sayısı olmayan paragraf: uzunluk kanıtı (yerel model yolu)."""
        en, tr = belge(UZUN)
        rep = _analiz(_degistir(tr, BLOK * 3 + 11, None), en, False)
        par = [i for i in rep.losses if i.loss_kind == LOSS_PARAGRAPH]
        assert len(par) == 1 and "first orchard" in par[0].source_excerpt

    def test_paragraf_yarida_kesilmis_yerel_model(self):
        """Model erken durmuş: paragrafın yalnız ilk cümlesi çevrilmiş."""
        en, tr = belge(UZUN)
        k = BLOK * 2 + 11
        en_parts, tr_parts = bloklar(en), bloklar(tr)
        en_parts[k] += (" The oldest of them adds that the first miller came "
                        "from the coast with nothing but a sack of seed and "
                        "a borrowed mule.")
        tam = tr_parts[k] + (" İçlerinden en yaşlısı, ilk değirmencinin "
                             "kıyıdan yalnızca bir çuval tohum ve ödünç bir "
                             "katırla geldiğini ekler.")
        # Tam çeviri temiz; yarıda kesilen kapıyı düşürür.
        tr_parts[k] = tam
        assert _analiz(birlestir(tr_parts), birlestir(en_parts),
                       False).losses == []
        ilk = tam.split(". ")[0] + "."
        # (a) yalnız ilk cümle kalmış: 29a'nın doğrulanmış bulgusu kapıda.
        tr_parts[k] = ilk
        rep = _analiz(birlestir(tr_parts), birlestir(en_parts), False)
        par = [i for i in rep.losses if i.loss_kind == LOSS_PARAGRAPH]
        assert len(par) == 1 and "first orchard" in par[0].source_excerpt
        assert par[0].line_num > 1 and par[0].source_line > 1
        # (b) yarıya yakını kalmış (oran 0,3'ün üstünde: 29a görmez);
        # uzunluk kanıtı yakalar.
        tr_parts[k] = ilk + (" Yaşlılar, köprü yapıldığında ağaçların zaten "
                             "yaşlı olduğunu söyler.")
        rep = _analiz(birlestir(tr_parts), birlestir(en_parts), False)
        par = [i for i in rep.losses if i.loss_kind == LOSS_PARAGRAPH]
        assert len(par) == 1 and "yarıda kesilmiş" in par[0].message

    def test_satir_ici_formul_silinmis_yerel_model(self):
        """Yer tutucu silinirse gövdede iz kalmaz; formül kaynağa göre
        eksiktir."""
        en, tr = belge(UZUN)
        tr = tr.replace("Burada $h_{4}$ derinlik", "Burada derinlik", 1)
        rep = _analiz(tr, en, False)
        (loss,) = [i for i in rep.losses if i.loss_kind == LOSS_FORMULA]
        assert "$h_{4}$" in loss.message

    def test_satir_ici_formul_tex_yolunda_kapiya_girmez(self):
        """TeX yolunda çevirmen satır içi formülü onarır/yeniden yazar."""
        en, tr = belge(UZUN)
        tr = tr.replace("Burada $h_{4}$ derinlik", "Burada $h_4$ derinlik", 1)
        rep = _analiz(tr, en, True)
        assert rep.losses == []


# ---------------------------------------------------------------------------
# Eklenen içerik (Ek 1: tak-çıkar; kural modelden bağımsız)
# ---------------------------------------------------------------------------

class TestEklenenIcerik:
    @pytest.mark.parametrize("ek", [
        "Here is the Turkish translation of the passage:",
        "İşte metnin Türkçe çevirisi:",
        "Çeviri:",
        "<think>Önce cümlenin öznesini bulmalıyım.</think>",
        "<|im_start|>assistant",
        "```latex",
        "I'm sorry, but I cannot translate this part of the text.",
        "Bir yapay zekâ olarak bu bölümü çeviremem.",
    ])
    def test_model_ciktisi_artigi(self, ek):
        en, tr = belge(UZUN)
        parts = bloklar(tr)
        parts[BLOK * 2 + 1] = ek + "\n" + parts[BLOK * 2 + 1]
        rep = _analiz(birlestir(parts), en, False)
        assert rep.loss_counts().get(LOSS_ADDED, 0) >= 1
        assert rep.score < QC_MIN_SCORE

    def test_kaynakta_da_gecen_soz_artik_degil(self):
        """Yapay zekâ üzerine bir kitap bu sözleri gerçekten içerebilir."""
        en, tr = belge(3)
        en += "\nThe clerk wrote: Here is the translation of the old deed.\n"
        tr += ("\nKâtip şunu yazdı: Here is the translation of the old "
               "deed.\n")
        rep = _analiz(tr, en, True)
        assert LOSS_ADDED not in rep.loss_counts()

    def test_aciklama_notu_eklenmis(self):
        en, tr = belge(UZUN)
        parts = bloklar(tr)
        parts.insert(BLOK * 2 + 2,
                     "Not: Bu paragrafta geçen ölçü birimleri eski yerel "
                     "birimlerdir ve bugünkü karşılıkları bilinmemektedir.")
        rep = _analiz(birlestir(parts), en, False)
        assert rep.loss_counts().get(LOSS_ADDED, 0) >= 1

    def test_kaynaktaki_notun_cevirisi_artik_degil(self):
        en, tr = belge(3)
        en += "\nNote: the ledger of the third year is missing.\n"
        tr += "\nNot: üçüncü yılın defteri kayıptır.\n"
        rep = _analiz(tr, en, False)
        assert LOSS_ADDED not in rep.loss_counts()

    def test_yineleme_dongusu(self):
        en, tr = belge(UZUN)
        dongu = " ".join(["değirmenci akışı her sabah yeniden ölçer"] * 4)
        parts = bloklar(tr)
        parts[BLOK + 11] += " " + dongu
        rep = _analiz(birlestir(parts), en, False)
        assert rep.loss_counts().get(LOSS_ADDED, 0) >= 1

    def test_uydurulmus_uzun_ek_yerel_model(self):
        en, tr = belge(UZUN)
        parts = bloklar(tr)
        parts[BLOK * 3 + 11] += (
            " Ayrıca köyün yaşlıları her bahar ırmağın kıyısında toplanır, "
            "eski değirmencilerin adlarını tek tek sayar ve genç çıraklara "
            "taşkın yıllarının öykülerini anlatır; bu toplantılar gün "
            "batımına kadar sürer ve herkes evine ancak karanlık çökünce "
            "döner. Kimi yıllar komşu vadilerden gelen konuklar da bu "
            "toplantılara katılır ve kendi değirmenlerinin öykülerini "
            "anlatır.")
        rep = _analiz(birlestir(parts), en, False)
        assert rep.loss_counts().get(LOSS_ADDED, 0) >= 1


# ---------------------------------------------------------------------------
# Sayfalama artıkları: ayrı sayılır, kapıyı düşürmez
# ---------------------------------------------------------------------------

class TestSayfalamaArtigi:
    def _kaynak_ekle(self, en: str, indeks: int, blok: str) -> str:
        parts = bloklar(en)
        parts.insert(indeks, blok)
        return birlestir(parts)

    @YOLLAR
    def test_sayfa_numarasi_ve_ust_bilgi(self, manual):
        en, tr = belge(UZUN)
        en = self._kaynak_ekle(en, BLOK * 2 + 5, "47")
        en = self._kaynak_ekle(en, BLOK * 4 + 4,
                               "112 4 The Mill Ledger, Part 4")
        rep = _analiz(tr, en, manual)
        assert rep.losses == [] and rep.score == 100.0
        kinds = rep.residue_counts()
        assert kinds.get(RESIDUE_PAGE_NUMBER) == 1
        assert kinds.get(RESIDUE_RUNNING_HEADER) == 1

    @YOLLAR
    def test_bolum_etiketi(self, manual):
        """"\\chapter{Chapter 2}" + asıl başlık: etiket düşer, numarayı
        LaTeX basar."""
        en, tr = belge(3)
        en = self._kaynak_ekle(en, BLOK, "\\chapter{Chapter 2}")
        rep = _analiz(tr, en, manual)
        assert LOSS_HEADING not in rep.loss_counts()
        assert rep.residue_counts().get(RESIDUE_CHAPTER_LABEL) == 1

    def test_devam_eden_tablo_birlestirilmis(self):
        en, tr = belge(3)
        devam = ("Table 2 (continued)\n\n\\begin{table}[H]\n\\centering\n"
                 "\\begin{tabular}{l l l}\n\\toprule\n"
                 "Season & Barrels & Days \\\\\n\\midrule\n"
                 "Winter & 215 & 71 \\\\\n\\bottomrule\n\\end{tabular}\n"
                 "\\end{table}")
        en = self._kaynak_ekle(en, BLOK + 11, devam)
        tr = tr.replace("Sonbahar & 320 & 82 \\\\\n",
                        "Sonbahar & 320 & 82 \\\\\nKış & 215 & 71 \\\\\n", 1)
        rep = _analiz(tr, en, True)
        assert LOSS_TABLE not in rep.loss_counts()
        assert sum(rep.residue_counts().get(k, 0) for k in (
            RESIDUE_CONTINUED, "yinelenen tablo başlığı")) >= 1

    def test_bolunmus_maddenin_yarim_kopyasi_kayip_degil(self):
        """Sayfa sonunda bölünen madde kaynakta iki kez durur (yarım + tam);
        çevirmen birleştirir."""
        en, tr = belge(3)
        en = en.replace(
            "\\begin{itemize}\n  \\item The upper pond holds 520 barrels",
            "\\begin{itemize}\n  \\item The upper pond holds 520\n"
            "\\end{itemize}\n\n\\begin{itemize}\n"
            "  \\item The upper pond holds 520 barrels", 1)
        rep = _analiz(tr, en, True)
        assert LOSS_LIST_ITEM not in rep.loss_counts()

    def test_baslik_duz_metne_cevrilmis_tex_yolunda_kayip_degil(self):
        en, tr = belge(3)
        tr = tr.replace("\\section{Sabah Ölçümleri 2}", "Sabah ölçümleri 2:", 1)
        rep = _analiz(tr, en, True)
        assert LOSS_HEADING not in rep.loss_counts()


# ---------------------------------------------------------------------------
# Rapor: qc_report.txt'te ayrı başlık + okuyucu
# ---------------------------------------------------------------------------

class TestRapor:
    def _metin(self, rep: QCReport) -> str:
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            rep.print_summary()
        return buf.getvalue()

    def test_kayip_bolumu_konumlu(self):
        en, tr = belge(UZUN)
        en = birlestir(bloklar(en)[:30] + ["53"] + bloklar(en)[30:])
        tr = _degistir(tr, BLOK * 3 + 8, None)
        rep = _analiz(tr, en, True)
        text = self._metin(rep)
        assert QCReport.LOSS_SECTION_HEAD in text
        assert "KAPI GEÇMEDİ" in text
        assert "[şekil] Bölüm: Değirmen Defteri, Kısım 4" in text
        assert "kaynak satır" in text and "çeviri satır" in text
        assert "Kaynak: \\includegraphics" in text
        assert "Sayfalama artığı: 1 (kapıyı düşürmez" in text
        parsed = parse_qc_report_losses(text)
        assert parsed["loss_count"] == len(rep.losses) == 2
        assert parsed["residue_count"] == 1
        assert parsed["items"][0]["kind"] in ("şekil", "altyazı")
        # Eski okuyucu ve "Score:" satırı bozulmadı.
        summary = parse_qc_report_summary(text)
        assert summary["score"] == pytest.approx(rep.score, abs=0.5)
        assert "information_loss" in [t["check"] for t in summary["top"]]

    def test_temiz_raporda_bolum_yok(self):
        en, tr = belge(1)
        text = self._metin(_analiz(tr, en, True))
        assert QCReport.LOSS_SECTION_HEAD not in text
        assert "Kayıpsızlık: kayıp bulunmadı" in text
        assert parse_qc_report_losses(text) == {
            "loss_count": 0, "residue_count": 0, "items": []}

    def test_okuyucu_rapor_degilse_none(self):
        assert parse_qc_report_losses("rastgele metin") is None


class TestKapaliKalma:
    def test_denetim_cokerse_kapi_duser(self, monkeypatch):
        """Kayıpsızlık denetimi iç hatayla tamamlanamazsa "kayıp yok"
        denemez: hata bulgu olur ve kapı düşer."""
        en, tr = belge(2)

        def _patla(self, ctx, report):
            raise RuntimeError("sentetik iç hata")

        monkeypatch.setattr(QCEngine, "_loss_figures", _patla)
        rep = _analiz(tr, en, True)
        assert rep.loss_gate_failed and rep.score < QC_MIN_SCORE
        assert any("tamamlanamadı" in i.message for i in rep.losses)
