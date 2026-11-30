# -*- coding: utf-8 -*-
"""PDF'ten çıkarım ve başlık sayfası (16 Kasım 2026).

- Tek harfli değişken: kaynak PDF'te matematik harfi sözcüğe boşluksuz
  yapışık basılmışsa ("are$M$" dizgi hatası: "areM"), Markdown'da ayrı
  duran harf yine matematiğe alınır. Yazı tipi değişimi (metin harfi ->
  matematik italiği) sözcük sınırıdır; işleç adları ("sin x"), tek harfli
  komşu ("d t") ve rakam komşu ("2 m") ifade parçası sayılır, dokunulmaz.

Bütün olgular SENTETİK metinle kurulur (aynı LaTeX yapısı, kitap metni yok).
"""
from __future__ import annotations

import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import fitz  # noqa: E402  PyMuPDF

from latex_pipeline import pdf_metin_onarim as pmo  # noqa: E402


# ---------------------------------------------------------------------------
# Tek harfli değişken: PDF'te sözcüğe yapışık matematik harfi
# ---------------------------------------------------------------------------

# Yazı tipi anahtarı -> BaseFont (gömülmeyen Type1; metin katmanında adı
# aynen görünür: CMMI10 = TeX matematik italiği, CMR10 = TeX düz metin).
_FONTLAR = {"helv": "Helvetica", "CMMI10": "CMMI10", "CMR10": "CMR10"}
_HELV = fitz.Font("helv")
DOLGU_EN = [
    "A quiet violet harbour shelters brass compasses during the long winters.",
    "Seven amber lamps show the patient boatman the far side of the quiet bay.",
    "A cobalt kite circles the old mill and listens to the wind over the hills.",
    "Black ferries carry lavender maps toward forgotten towns along the coast.",
]


def _parca_pdf(yol: Path, satirlar, dolgu_font="helv") -> str:
    """Her satır (metin, font) parçaları; parçalar boşluksuz yan yana
    (parçanın kendi boşluğu dışında), satırlar alt alta."""
    doc = fitz.open()
    page = doc.new_page(width=595, height=842)
    kaynak = {}
    for k, (anahtar, taban) in enumerate(_FONTLAR.items()):
        fx = doc.get_new_xref()
        doc.update_object(fx, f"<</Type/Font/Subtype/Type1/BaseFont/{taban}"
                              f"/Encoding/WinAnsiEncoding>>")
        kaynak[anahtar] = (f"F{k}", fx)
    H = page.rect.height
    akis = []

    def yaz(x, y, metin, font):
        dizgi = metin.replace("\\", "\\\\").replace("(", "\\(").replace(")", "\\)")
        akis.append(f"BT /{kaynak[font][0]} 11 Tf 1 0 0 1 {x:.2f} {H - y:.2f} Tm "
                    f"({dizgi}) Tj ET")

    y = 90.0
    for satir in list(satirlar) + [[(d, dolgu_font)] for d in DOLGU_EN]:
        x = 56.0
        for metin, font in satir:
            yaz(x, y, metin, font)
            x += _HELV.text_length(metin, fontsize=11.0)
        y += 18.0
    sozluk = " ".join(f"/{ad} {fx} 0 R" for ad, fx in kaynak.values())
    doc.xref_set_key(page.xref, "Resources", f"<</Font <<{sozluk}>>>>")
    cx = doc.get_new_xref()
    doc.update_object(cx, "<<>>")
    doc.update_stream(cx, "\n".join(akis).encode("latin-1"))
    doc.xref_set_key(page.xref, "Contents", f"{cx} 0 R")
    doc.save(str(yol))
    doc.close()
    return str(yol)


def _md_en(*satirlar: str) -> str:
    return "\n\n".join(list(satirlar) + DOLGU_EN) + "\n"


class TestYapisikMatematikHarfi:
    def test_sozcuge_yapisik_buyuk_harf_sarilir(self, tmp_path):
        # Kaynak dizgi hatası: "are$M$" -> PDF'te "areM" (boşluk yok); Marker
        # "are M" yazar. M matematik italiğinde, sol komşu düz metin sözcüğü.
        pdf = _parca_pdf(tmp_path / "k.pdf", [
            [("two weights, the sizes of which are", "helv"), ("M", "CMMI10"),
             (" and ", "helv"), ("m", "CMMI10"), (", respectively, pull the rope.", "helv")]])
        md = _md_en("two weights, the sizes of which are M and m, respectively, pull the rope.")
        yeni, rapor = pmo.tek_harf_onar_raporlu(md, pdf)
        assert "which are $M$ and $m$, respectively" in yeni, (rapor.sayim(), rapor.atlanan)
        assert rapor.sayim().get("tek_harf") == 2
        assert pmo._kayipsiz_mi(md, yeni)

    def test_sagdan_yapisik_harf_sarilir(self, tmp_path):
        # "$M$is" -> PDF'te "Mis"; Markdown "M is".
        pdf = _parca_pdf(tmp_path / "k.pdf", [
            [("The heavier weight ", "helv"), ("M", "CMMI10"),
             ("is fixed to the old beam.", "helv")]])
        md = _md_en("The heavier weight M is fixed to the old beam.")
        yeni, rapor = pmo.tek_harf_onar_raporlu(md, pdf)
        assert "The heavier weight $M$ is fixed" in yeni, (rapor.sayim(), rapor.atlanan)

    def test_islec_adina_yapisik_harf_dokunulmaz(self, tmp_path):
        # "\sin x" PDF'te "sinx" (ince boşluk eşiğin altında): ifade parçası.
        pdf = _parca_pdf(tmp_path / "k.pdf", [
            [("The value of sin", "helv"), ("x", "CMMI10"), (" stays small near the pier.", "helv")]])
        md = _md_en("The value of sin x stays small near the pier.")
        yeni, _ = pmo.tek_harf_onar_raporlu(md, pdf)
        assert "The value of sin x stays" in yeni

    def test_tek_harfli_komsuya_yapisik_harf_dokunulmaz(self, tmp_path):
        # "\mathrm{d}t" -> "dt": diferansiyel, ifade parçası.
        pdf = _parca_pdf(tmp_path / "k.pdf", [
            [("We integrate over d", "helv"), ("t", "CMMI10"), (" along the old canal.", "helv")]])
        md = _md_en("We integrate over d t along the old canal.")
        yeni, _ = pmo.tek_harf_onar_raporlu(md, pdf)
        assert "over d t along" in yeni

    def test_rakama_yapisik_harf_dokunulmaz(self, tmp_path):
        # "2m" çarpım: rakam komşu, ifade parçası.
        pdf = _parca_pdf(tmp_path / "k.pdf", [
            [("The total load is 2", "helv"), ("m", "CMMI10"), (" on each wheel.", "helv")]])
        md = _md_en("The total load is 2 m on each wheel.")
        yeni, _ = pmo.tek_harf_onar_raporlu(md, pdf)
        assert "load is 2 m on" in yeni


# ---------------------------------------------------------------------------
# Başlık sayfası: kitap adı, alt başlık, yazar
# ---------------------------------------------------------------------------

from latex_pipeline.config import PipelineConfig  # noqa: E402
from latex_pipeline.converter import MarkdownToLatex  # noqa: E402


def _kitap_donustur(md: str, tmp_path) -> str:
    config = PipelineConfig(input_pdf=str(tmp_path / "yok.pdf"), output_dir=str(tmp_path),
                            document_class="book", translate=False)
    return MarkdownToLatex(config).convert(md)


def _baslik_sayfasi(out: str) -> str:
    bas = out.index("\\begin{titlepage}")
    return out[bas:out.index("\\end{titlepage}", bas)]


# Marker'ın başlık sayfası düzeni: yazar küçük başlık, kitap adı büyük
# başlık, iki alt başlık satırı, İçindekiler (sentetik).
_YAZAR_ONCE = ("## Anna Weber\n\n# **Kleine Mühlen am Fluss**\n\n"
               "Wasserräder, Mahlwerke und Zahnräder\n\n"
               "Ein Lesebuch für die Werkstatt\n\n"
               "# **Inhaltsverzeichnis**\n\n"
               "| Kapitel 1 | Das Wasserrad | 2 |\n|---|---|---|\n| 1.1 | Schaufeln | 2 |\n\n"
               "# Kapitel 1 Das Wasserrad\n\n"
               "Das Wasserrad dreht sich langsam und gleichmäßig im Bach.\n")


class TestBaslikSayfasi:
    def test_kitap_adi_buyuk_yazar_kucuk(self, tmp_path):
        out = _kitap_donustur(_YAZAR_ONCE, tmp_path)
        tp = _baslik_sayfasi(out)
        assert "{\\Huge\\bfseries Kleine Mühlen am Fluss\\par}" in tp, tp
        assert "{\\Large Anna Weber\\par}" in tp, tp
        assert "Huge\\bfseries Anna Weber" not in out
        # Yazar kitap adından sonra (küçük) basılır.
        assert tp.index("Kleine Mühlen") < tp.index("Anna Weber")

    def test_alt_basliklar_baslik_sayfasinda(self, tmp_path):
        out = _kitap_donustur(_YAZAR_ONCE, tmp_path)
        tp = _baslik_sayfasi(out)
        assert "{\\LARGE Wasserräder, Mahlwerke und Zahnräder\\par}" in tp, tp
        assert "{\\LARGE Ein Lesebuch für die Werkstatt\\par}" in tp, tp
        assert tp.index("Kleine Mühlen") < tp.index("Wasserräder") < tp.index("Anna Weber")

    def test_kitap_adi_govdede_yinelenmez_metin_kaybolmaz(self, tmp_path):
        out = _kitap_donustur(_YAZAR_ONCE, tmp_path)
        assert "\\chapter*{Kleine Mühlen am Fluss}" not in out
        for metin in ("Anna Weber", "Kleine Mühlen am Fluss",
                      "Wasserräder, Mahlwerke und Zahnräder",
                      "Ein Lesebuch für die Werkstatt",
                      "Das Wasserrad dreht sich langsam"):
            assert out.count(metin) >= 1, metin
        assert out.count("Ein Lesebuch für die Werkstatt") == 1
        # Ana madde yine numaralı bölümle başlar.
        assert "\\chapter{Das Wasserrad}" in out

    def test_yazar_duz_satirsa_eski_duzen(self, tmp_path):
        # Yazar düz satır, kitap adı ilk başlık: kitap adı büyük, yazar küçük.
        md = ("Anna Weber\n\n# Kleine Mühlen am Fluss\n\n"
              "## Vorwort\n\nDieses Buch erzählt von alten Mühlen.\n")
        tp = _baslik_sayfasi(_kitap_donustur(md, tmp_path))
        assert "{\\Huge\\bfseries Kleine Mühlen am Fluss\\par}" in tp
        assert "{\\Large Anna Weber\\par}" in tp
        assert "\\LARGE" not in tp

    def test_alt_baslik_baslikla_bitmiyorsa_govdede_kalir(self, tmp_path):
        # Kısa satırların ardından uzun gövde paragrafı: alt başlık değil.
        md = ("## Anna Weber\n\n# Kleine Mühlen am Fluss\n\n"
              "Wasserräder und Zahnräder\n\n"
              "Dieses Buch erzählt von alten Mühlen am Fluss und von den Menschen, "
              "die sie bauten.\n\n# Kapitel 1 Das Wasserrad\n\nText im Kapitel.\n")
        out = _kitap_donustur(md, tmp_path)
        tp = _baslik_sayfasi(out)
        assert "Wasserräder und Zahnräder" not in tp
        assert "Wasserräder und Zahnräder" in out

    def test_bolum_etiketi_once_ise_baslik_sayfasi_kurulmaz(self, tmp_path):
        # "## Chapter 1" + "# Başlık": bölümdür, kitap adı değil.
        md = ("## Chapter 1\n\n# Rivers and Mills\n\n"
              "In this chapter we look at old mills along the river.\n\n"
              "## 1.1 Water Wheels\n\nWheels turn slowly.\n")
        out = _kitap_donustur(md, tmp_path)
        assert "\\begin{titlepage}" not in out

    def test_etiketli_kunye_satiri_alt_baslik_sayilmaz(self, tmp_path):
        md = ("#### Old Mill Institute\n\n# River Mechanics\n\n"
              "Author: Anna Weber Department of Mills\n\n# Contents\n\nText.\n")
        out = _kitap_donustur(md, tmp_path)
        tp = _baslik_sayfasi(out)
        assert "{\\Huge\\bfseries River Mechanics\\par}" in tp, tp
        assert "{\\Large Old Mill Institute\\par}" in tp
        assert "Author: Anna Weber" not in tp and "Author: Anna Weber" in out


# ---------------------------------------------------------------------------
# "Yerel model ile çevir": başlık sayfasında kitap adı ve alt başlık çevrilir
# ---------------------------------------------------------------------------

from tests.fakes.c1_sahte import C1_PROFIL_ADLARI, KuralliModel, cevirmen  # noqa: E402


def _govde(ad="Kleine Mühlen am Fluss", alt="Wasserräder und Zahnräder",
           yazar="Anna Weber"):
    return ("\\begin{titlepage}\n  \\centering\n  \\vspace*{3cm}\n"
            f"  {{\\Huge\\bfseries {ad}\\par}}\n  \\vspace{{1cm}}\n"
            f"  {{\\LARGE {alt}\\par}}\n  \\vspace{{1.5cm}}\n"
            f"  {{\\Large {yazar}\\par}}\n  \\vfill\n\\end{{titlepage}}\n\n"
            "\\tableofcontents\n\n\\mainmatter\n\n\\chapter{Das Wasserrad}\n\n"
            "Das Wasserrad dreht sich langsam und gleichmäßig im Bach.\n")


@pytest.fixture(params=C1_PROFIL_ADLARI)
def kur(request, fake_llm_server, monkeypatch):
    def _kur(kurallar=(), dil="de"):
        model = KuralliModel(kurallar)
        return model, cevirmen(request.param, model, fake_llm_server,
                               monkeypatch, dil)
    return _kur


_KURALLAR = [
    (r"^Kleine Mühlen am Fluss$", lambda m, tr: "Nehir Kıyısındaki Küçük Değirmenler"),
    (r"^Wasserräder und Zahnräder$", lambda m, tr: "Su çarkları ve dişliler"),
    (r"^Mühlen & Räder$", lambda m, tr: "Değirmenler & Çarklar"),
]


class TestBaslikSayfasiCevirisi:
    def test_kitap_adi_ve_alt_baslik_cevrilir_yazar_kalir(self, kur):
        model, lt = kur(_KURALLAR)
        out = lt.translate(_govde())
        assert "{\\Huge\\bfseries Nehir Kıyısındaki Küçük Değirmenler\\par}" in out, out[:500]
        assert "{\\LARGE Su çarkları ve dişliler\\par}" in out, out[:500]
        assert "{\\Large Anna Weber\\par}" in out
        assert not any("Anna Weber" in g for g in model.gelen)
        assert any(g.strip() == "Kleine Mühlen am Fluss" for g in model.gelen)

    def test_kacisli_simge_acilir_ve_geri_kacislanir(self, kur):
        model, lt = kur(_KURALLAR)
        out = lt.translate(_govde(ad="Mühlen \\& Räder"))
        assert any(g.strip() == "Mühlen & Räder" for g in model.gelen), model.gelen
        assert "{\\Huge\\bfseries Değirmenler \\& Çarklar\\par}" in out, out[:500]

    def test_eski_bicim_ve_latexli_satir_modele_gitmez(self, kur):
        # Önceki çıkarımdan devam: eski biçimli blok aynen kalır; matematikli
        # kitap adı çevrilmez (ayraç yapısı korunur).
        model, lt = kur(_KURALLAR)
        eski = ("\\begin{titlepage}\n  \\centering\n  {\\Huge\\bfseries Anna Weber}\\par\n"
                "  {\\LARGE Die Zahl $\\pi$ im Alltag\\par}\n\\end{titlepage}\n\n"
                "\\chapter{Das Wasserrad}\n\nDas Wasserrad dreht sich langsam im Bach.\n")
        out = lt.translate(eski)
        assert "{\\Huge\\bfseries Anna Weber}\\par" in out
        assert "{\\LARGE Die Zahl $\\pi$ im Alltag\\par}" in out
        assert not any("Anna Weber" in g or "Alltag" in g for g in model.gelen)


class TestBaslikSayfasiEpub:
    def test_epub_kitap_adi_yeni_bicimden_okunur(self):
        from latex_pipeline import epub_output as eo
        tex = ("\\begin{titlepage}\n  {\\Huge\\bfseries Küçük Değirmenler\\par}\n"
               "  {\\LARGE Su çarkları\\par}\n  {\\Large Anna Weber\\par}\n\\end{titlepage}\n")
        assert eo._translated_book_title(tex) == "Küçük Değirmenler"


class TestKacisYardimcilari:
    def test_duz_metin_ve_kacis(self):
        from latex_pipeline import translator as T
        assert T._titlepage_plain("Mühlen \\& Räder 100\\%") == "Mühlen & Räder 100%"
        assert T._titlepage_plain("Die Zahl $\\pi$") is None
        assert T._titlepage_plain("\\textit{Mühlen}") is None
        assert T._titlepage_escape("A & B_1 {x} 5% #2 ~ ^ \\") == (
            "A \\& B\\_1 \\{x\\} 5\\% \\#2 \\textasciitilde{} \\textasciicircum{} "
            "\\textbackslash{}")


# ---------------------------------------------------------------------------
# Başlıkta Türkçe büyük İ: modelin doğru Türkçe yazımı yankı sayılmaz
# ---------------------------------------------------------------------------

from tests.fakes.c1_sahte import hymt_cevirmeni  # noqa: E402


class TestBaslikNoktaliBuyukI:
    # Kaynak (Almanca) başlık ile Türkçe karşılığı yalnız noktalı büyük İ ile
    # ayrılıyor ("Impuls" -> "İmpuls"). Yankı anahtarı İ'yi I gibi
    # küçülttüğü için çeviri yankı sayılıp atılıyor, başlık kaynak yazımla
    # ("Impuls") kalıyordu.
    _KURAL = [(r"^Impuls$", lambda m, tr: "İmpuls"),
              (r"^Integral$", lambda m, tr: "İntegral"),
              (r"^Input$", lambda m, tr: "İnput")]

    def test_kaynak_dil_almanca_turkce_yazim_kabul(self):
        lt = hymt_cevirmeni(KuralliModel(self._KURAL), "de")
        assert lt._translate_heading_text("Impuls") == "İmpuls"
        assert lt._translate_heading_text("Integral") == "İntegral"

    def test_ingilizce_kaynakta_yanki_kapisi_degismez(self):
        # İngilizce kaynakta "Input" -> "İnput" Türkçe değil, yankıdır:
        # kaynak kalır (sonraki yeniden çeviri yakalayabilir).
        lt = hymt_cevirmeni(KuralliModel(self._KURAL), "en")
        assert lt._translate_heading_text("Input") == "Input"

    def test_tam_yanki_yine_yanki(self):
        lt = hymt_cevirmeni(KuralliModel([(r"^Impuls$", lambda m, tr: "Impuls")]), "de")
        assert lt._translate_heading_text("Impuls") == "Impuls"
