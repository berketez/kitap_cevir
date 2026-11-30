# -*- coding: utf-8 -*-
"""Dalga C, kulvar C5 (11 Kasım 2026): PDF'ten çıkarım düzeltmeleri.

Kanıt: 11 Kasım 2026 gerçek model çıktılarının sayfa sayfa okunması.

- B-19: çıkarımın noktaya çevirdiği ondalık virgül kaynağa geri getirilir
  (PDF metin katmanıyla; Kiril/Latin biçim eşleri bölge doğrulamasını
  bozmaz). Matematikte ``{,}`` yazılır. Kaynakta nokta olan sayıya
  dokunulmaz.
- B-10: PDF'te matematik italiğiyle basılan, düzyazıda tek başına duran
  harf ``$…$`` içine alınır.
- B-9 : tablonun ardında kopuk kalan "Table N.M: …" altyazısı tablonun
  içine alınır.
- B-20: gövdede kalan dipnot tanımı işaretiyle eşlenip ``\\footnote``
  olur; eşlenemeyen yerinde kalır.
- B-15: başlık sayfasındaki alt başlık satırları girintisiz ve tutarlı.

Bütün olgular SENTETİK metinle kurulur (aynı LaTeX yapısı, kitap metni yok).
"""
from __future__ import annotations

import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import fitz  # noqa: E402  PyMuPDF

from latex_pipeline import pdf_metin_onarim as pmo  # noqa: E402
from latex_pipeline.config import PipelineConfig  # noqa: E402
from latex_pipeline.converter import MarkdownToLatex  # noqa: E402

UNICODE_FONT = Path("/System/Library/Fonts/Supplemental/Arial Unicode.ttf")

# Bağlamın belge boyunca benzersiz olması için dolgu satırları (sentetik).
DOLGU_RU = [
    "Тихий фиолетовый залив укрывает медные компасы долгой зимой.",
    "Семь янтарных фонарей ведут терпеливого паромщика через бухту.",
    "Кобальтовый змей кружит над мельницей, пока часы тихо шепчут.",
    "Обсидиановые паромы везут лавандовые карты к забытым городам.",
]


def _gerekli_unicode_font():
    if not UNICODE_FONT.is_file():
        pytest.skip("Arial Unicode yok")


def _metin_pdf(tmp_path: Path, satirlar, dolgu=DOLGU_RU, ad="kaynak.pdf") -> str:
    """Her satır tek bir metin; Arial Unicode ile (Kiril destekli)."""
    doc = fitz.open()
    page = doc.new_page(width=595, height=842)
    page.insert_font(fontname="uni", fontfile=str(UNICODE_FONT))
    y = 72.0
    for satir in list(satirlar) + list(dolgu):
        page.insert_text((56.0, y), satir, fontname="uni", fontsize=11)
        y += 18.0
    yol = tmp_path / ad
    doc.save(str(yol))
    doc.close()
    return str(yol)


# ---------------------------------------------------------------------------
# B-19: ondalık ayırıcıya sadakat
# ---------------------------------------------------------------------------

class TestOndalikAyirici:
    # PDF'te indis Kiril (у, к), Marker'da Latin biçim eşi (y, k): eskiden
    # bölge doğrulaması (harfler) tutmuyor, virgül geri gelmiyordu.
    ONDALIK_PDF_SATIRI = "Зададим величину Iу = 4,7 км/с и получим Vк ≈ 5,2 км/с для стенда."
    ONDALIK_MD = ("Зададим величину  $I_{\\rm y}=4.7$  км/с и получим  "
          "$V_{\\rm k}\\approx 5.2$  км/с для стенда.\n\n"
          + "\n\n".join(DOLGU_RU) + "\n")

    def test_kiril_indisli_bolgede_virgul_geri_gelir(self, tmp_path):
        _gerekli_unicode_font()
        pdf = _metin_pdf(tmp_path, [self.ONDALIK_PDF_SATIRI])
        yeni, rapor = pmo.matematik_tablo_onar_raporlu(self.ONDALIK_MD, pdf)
        assert "$I_{\\rm y}=4{,}7$" in yeni, rapor.atlanan
        assert "$V_{\\rm k}\\approx 5{,}2$" in yeni, rapor.atlanan
        assert rapor.sayim().get("ondalik_virgul") == 2

    def test_kaynakta_nokta_varsa_dokunulmaz(self, tmp_path):
        _gerekli_unicode_font()
        pdf = _metin_pdf(tmp_path, [self.ONDALIK_PDF_SATIRI.replace("4,7", "4.7").replace("5,2", "5.2")])
        yeni, rapor = pmo.matematik_tablo_onar_raporlu(self.ONDALIK_MD, pdf)
        assert yeni == self.ONDALIK_MD
        assert "ondalik_virgul" not in rapor.sayim()

    def test_zaten_virgullu_sayiya_dokunulmaz(self, tmp_path):
        _gerekli_unicode_font()
        pdf = _metin_pdf(tmp_path, [self.ONDALIK_PDF_SATIRI])
        md = self.ONDALIK_MD.replace("4.7", "4,7").replace("5.2", "5,2")
        yeni, _ = pmo.matematik_tablo_onar_raporlu(md, pdf)
        assert yeni == md

    def test_bicim_esi_olmayan_harf_farki_bolgeyi_dogrulamaz(self, tmp_path):
        # PDF'te "Iш", Marker'da "y": biçim eşi değil -> bölge tutmaz,
        # sayıya dokunulmaz (yanlış bölgeye yazma yok).
        _gerekli_unicode_font()
        pdf = _metin_pdf(tmp_path, [self.ONDALIK_PDF_SATIRI.replace("Iу", "Iш").replace("Vк", "Vж")])
        yeni, rapor = pmo.matematik_tablo_onar_raporlu(self.ONDALIK_MD, pdf)
        assert "4.7" in yeni and "5.2" in yeni
        assert rapor.atlanan.get("matematik_bolgesi_tutmadi", 0) >= 1

    def test_donusturucu_ciktisinda_virgul_korunur(self, tmp_path):
        # Uçtan uca: onarılmış Markdown dönüştürücüden geçince "{,}" kalır.
        _gerekli_unicode_font()
        pdf = _metin_pdf(tmp_path, [self.ONDALIK_PDF_SATIRI])
        md = pmo.matematik_tablo_onar(self.ONDALIK_MD, pdf)
        config = PipelineConfig(input_pdf=pdf, output_dir=str(tmp_path),
                                document_class="article", translate=False)
        out = MarkdownToLatex(config).convert(md)
        assert "4{,}7" in out and "5{,}2" in out


# ---------------------------------------------------------------------------
# B-10: düzyazıya düşmüş tek harfli değişken
# ---------------------------------------------------------------------------

# Yazı tipi anahtarı -> BaseFont. Gömülmeyen Type1 yazı tipleri; metin
# katmanında adları aynen görünür (CMMI10 = TeX matematik italiği, CMTI10 =
# TeX metin italiği/vurgu, Times-Italic = Springer düzeninde matematik harfi).
_B10_FONTLAR = {
    "helv": "Helvetica", "CMMI10": "CMMI10", "CMTI10": "CMTI10",
    "CMMIB10": "CMMIB10", "troman": "Times-Roman", "titalic": "Times-Italic",
}
_HELV = fitz.Font("helv")
DOLGU_EN = [
    "A quiet violet harbour shelters brass compasses during the long winters.",
    "Seven amber lamps show the patient boatman the far side of the quiet bay.",
    "A cobalt kite circles the old mill and listens to the wind over the hills.",
    "Black ferries carry lavender maps toward forgotten towns along the coast.",
]


def _parca_pdf(yol: Path, satirlar, dolgu_font="helv") -> str:
    """Her satır (metin, font) parçaları; parçalar yan yana, satırlar alt alta."""
    doc = fitz.open()
    page = doc.new_page(width=595, height=842)
    kaynak = {}
    for k, (anahtar, taban) in enumerate(_B10_FONTLAR.items()):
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


class TestTekHarf:
    def test_matematik_italigindeki_tek_harf_sarilir(self, tmp_path):
        pdf = _parca_pdf(tmp_path / "k.pdf", [
            [("For a fixed weight ", "helv"), ("m", "CMMI10"), (", the lever turns slowly.", "helv")],
            [("When ", "helv"), ("n", "CMMI10"), (" wheels of equal size roll, nothing slips.", "helv")]])
        md = _md_en("For a fixed weight m, the lever turns slowly.",
                    "When n wheels of equal size roll, nothing slips.")
        yeni, rapor = pmo.tek_harf_onar_raporlu(md, pdf)
        assert "For a fixed weight $m$, the lever" in yeni, (rapor.sayim(), rapor.atlanan)
        assert "When $n$ wheels" in yeni
        assert rapor.sayim().get("tek_harf") == 2
        assert pmo._kayipsiz_mi(md, yeni)

    def test_tireli_sozcukte_harf_sarilir(self, tmp_path):
        pdf = _parca_pdf(tmp_path / "k.pdf", [
            [("The ", "helv"), ("k", "CMMI10"), ("-th wheel of the cart is painted red.", "helv")]])
        yeni, _ = pmo.tek_harf_onar_raporlu(_md_en("The k-th wheel of the cart is painted red."), pdf)
        assert "The $k$-th wheel" in yeni

    def test_kalin_matematik_harfi_bm(self, tmp_path):
        pdf = _parca_pdf(tmp_path / "k.pdf", [
            [("The arrow ", "helv"), ("u", "CMMIB10"), (" points toward the old mill.", "helv")]])
        yeni, _ = pmo.tek_harf_onar_raporlu(_md_en("The arrow u points toward the old mill."), pdf)
        assert "The arrow $\\bm{u}$ points" in yeni

    def test_duz_yazi_tipindeki_harf_dokunulmaz(self, tmp_path):
        # Tanımlık "a" düz yazı tipinde: değişken değil.
        pdf = _parca_pdf(tmp_path / "k.pdf", [
            [("We keep a lamp by the door; the weight ", "helv"), ("m", "CMMI10"),
             (" stays.", "helv")]])
        yeni, _ = pmo.tek_harf_onar_raporlu(_md_en("We keep a lamp by the door; the weight m stays."), pdf)
        assert "We keep a lamp" in yeni and "the weight $m$ stays." in yeni

    def test_tex_metin_italigi_vurgu_dokunulmaz(self, tmp_path):
        # TeX belgesinde CMTI vurgudur (matematik CMMI'dadır).
        pdf = _parca_pdf(tmp_path / "k.pdf", [
            [("Plan ", "helv"), ("B", "CMTI10"), (" was chosen; the weight ", "helv"),
             ("m", "CMMI10"), (" stays.", "helv")]])
        yeni, _ = pmo.tek_harf_onar_raporlu(_md_en("Plan B was chosen; the weight m stays."), pdf)
        assert "Plan B was chosen" in yeni and "$m$ stays" in yeni

    def test_ifade_parcasi_harf_dokunulmaz(self, tmp_path):
        # "r/d" ve bitişik "mv": tek harf değil, ifade parçası.
        pdf = _parca_pdf(tmp_path / "k.pdf", [
            [("The ratio ", "helv"), ("r", "CMMI10"), ("/", "helv"), ("d", "CMMI10"),
             (" is fixed by the gears.", "helv")],
            [("The product ", "helv"), ("mv", "CMMI10"), (" is kept by the mill.", "helv")]])
        md = _md_en("The ratio r/d is fixed by the gears.",
                    "The product m v is kept by the mill.")
        yeni, _ = pmo.tek_harf_onar_raporlu(md, pdf)
        assert "The ratio r/d is" in yeni
        assert "The product m v is" in yeni

    def test_markdown_italigi_g1c_karari_korunur(self, tmp_path):
        pdf = _parca_pdf(tmp_path / "k.pdf", [
            [("For a fixed weight ", "helv"), ("m", "CMMI10"), (", the lever turns slowly.", "helv")]])
        md = _md_en("For a fixed weight *m*, the lever turns slowly.")
        yeni, _ = pmo.tek_harf_onar_raporlu(md, pdf)
        assert "weight *m*, the lever" in yeni

    def test_ozellik_kapaliysa_dokunulmaz(self, tmp_path, monkeypatch):
        monkeypatch.setattr(pmo, "TEK_HARF_SARMA", False)
        pdf = _parca_pdf(tmp_path / "k.pdf", [
            [("For a fixed weight ", "helv"), ("m", "CMMI10"), (", the lever turns slowly.", "helv")]])
        md = _md_en("For a fixed weight m, the lever turns slowly.")
        yeni, _ = pmo.tek_harf_onar_raporlu(md, pdf)
        assert yeni == md

    # Springer düzeni: matematik harfi metin italiğiyle (Times-Italic) basılır;
    # aile, Marker'ın doğru tanıdığı satır içi matematikten öğrenilir.
    _OGRETICI = [
        ("Ships rest near ", "troman", "$abcdefghij$", "abcdefghij", " under grey clouds tonight."),
        ("Lamps glow above ", "troman", "$klmnopqrst$", "klmnopqrst", " while bells ring twice."),
        ("Maps fold beside ", "troman", "$uvwxyzabcd$", "uvwxyzabcd", " when rain arrives early."),
    ]

    def _ogretici_pdf_md(self, tmp_path, ek_pdf, ek_md):
        satirlar = [[(a, f), (pdf_mat, "titalic"), (b, f)]
                    for a, f, _, pdf_mat, b in self._OGRETICI]
        satirlar += ek_pdf
        pdf = _parca_pdf(tmp_path / "k.pdf", satirlar, dolgu_font="troman")
        md = _md_en(*[a + "  " + md_mat + "  " + b.lstrip() for a, _, md_mat, _, b in self._OGRETICI],
                    *ek_md)
        return pdf, md

    def test_ogrenilen_italik_ailede_tek_harf_sarilir(self, tmp_path):
        pdf, md = self._ogretici_pdf_md(tmp_path, [
            [("The pressure field ", "troman"), ("p", "titalic"), (" on the wall is known.", "troman")]],
            ["The pressure field p on the wall is known."])
        yeni, rapor = pmo.tek_harf_onar_raporlu(md, pdf)
        assert "The pressure field $p$ on the wall" in yeni, (rapor.sayim(), rapor.atlanan)

    def test_italik_tumcedeki_tanimlik_dokunulmaz(self, tmp_path):
        # Teorem gibi italik tümce: "a" tanımlıktır.
        pdf, md = self._ogretici_pdf_md(tmp_path, [
            [("then there exists a network with one layer", "titalic")]],
            ["then there exists a network with one layer"])
        yeni, _ = pmo.tek_harf_onar_raporlu(md, pdf)
        assert "exists a network" in yeni

    def test_ogretici_matematik_yoksa_metin_italigi_sarilmaz(self, tmp_path):
        pdf = _parca_pdf(tmp_path / "k.pdf", [
            [("The pressure field ", "troman"), ("p", "titalic"), (" on the wall is known.", "troman")]],
            dolgu_font="troman")
        md = _md_en("The pressure field p on the wall is known.")
        yeni, _ = pmo.tek_harf_onar_raporlu(md, pdf)
        assert "The pressure field p on" in yeni

    def test_italik_siralama_etiketi_dokunulmaz(self, tmp_path):
        # "(i) … (ii)" etiketi metin italiğinde: değişken değil.
        pdf, md = self._ogretici_pdf_md(tmp_path, [
            [("It has two parts: (", "troman"), ("i", "titalic"), (") the sail, (", "troman"),
             ("ii", "titalic"), (") the keel and the mast.", "troman")]],
            ["It has two parts: (i) the sail, (ii) the keel and the mast."])
        yeni, rapor = pmo.tek_harf_onar_raporlu(md, pdf)
        assert "(i) the sail" in yeni, rapor.sayim()


# ---------------------------------------------------------------------------
# B-9: tablonun ardında/önünde kopuk kalan altyazı
# ---------------------------------------------------------------------------

def _md_donustur(md: str, tmp_path, pdf: str | None = None) -> str:
    config = PipelineConfig(
        input_pdf=pdf or str(tmp_path / "yok.pdf"), output_dir=str(tmp_path),
        document_class="article", translate=False)
    return MarkdownToLatex(config).convert(md)


_TABLO = ("| Ship | Mast | Sail |\n|------|------|------|\n"
          "| Brig | 2 | 9 |\n| Sloop | 1 | 3 |\n")


class TestTabloAltyazisi:
    def test_ardindaki_altyazi_tablonun_icine_girer(self, tmp_path):
        md = ("Some text about rigging plans.\n\n" + _TABLO
              + "\nTable 3.2: Rig types of small ships\n\n## Next part\n\nMore text.\n")
        out = _md_donustur(md, tmp_path)
        tablo = out[out.index("\\begin{table}"):out.index("\\end{table}")]
        assert "\\caption*{Table 3.2: Rig types of small ships}" in tablo
        # Gövdede ikinci kez geçmez (kayıp da yinelenme de yok).
        assert out.count("Rig types of small ships") == 1

    def test_onundeki_altyazi_ustte_kalir(self, tmp_path):
        md = ("Some text about rigging plans.\n\nTable 1.4: Masts per ship\n\n" + _TABLO
              + "\nMore text after the table.\n")
        out = _md_donustur(md, tmp_path)
        tablo = out[out.index("\\begin{table}"):out.index("\\end{table}")]
        assert tablo.index("\\caption*{Table 1.4: Masts per ship}") < tablo.index("\\begin{tabular}")
        assert out.count("Masts per ship") == 1

    def test_atif_cumlesi_altyazi_sayilmaz(self, tmp_path):
        md = (_TABLO + "\nTable 3.2 shows the rig types used by small ships.\n")
        out = _md_donustur(md, tmp_path)
        assert "\\caption" not in out
        assert "Table 3.2 shows the rig types" in out

    def test_iki_tablonun_arasindaki_altyazi_bir_kez_baglanir(self, tmp_path):
        md = ("Table 1.1: First list\n\n" + _TABLO + "\nTable 1.2: Second list\n\n" + _TABLO
              + "\nClosing words.\n")
        out = _md_donustur(md, tmp_path)
        assert out.count("\\caption*{Table 1.1: First list}") == 1
        assert out.count("\\caption*{Table 1.2: Second list}") == 1
        # İkinci altyazı ikinci tablonun ÜSTÜNDE (belgenin altyazı yönü: önde).
        ikinci = out[out.index("Table 1.2"):]
        assert ikinci.index("Second list") < ikinci.index("\\begin{tabular}")

    def test_pdfte_ustteki_altyazi_marker_sonra_yazsa_da_ustte(self, tmp_path):
        # Marker altyazıyı tablonun ardına yazmış; PDF'te tablonun ÜSTÜNDE.
        doc = fitz.open()
        page = doc.new_page(width=595, height=842)
        page.insert_text((56, 72), "Some text about rigging plans.", fontsize=11)
        page.insert_text((200, 110), "Table 3.2: Rig types of small ships", fontsize=10)
        for k, satir in enumerate(["Ship Mast Sail", "Brig 2 9", "Sloop 1 3"]):
            page.insert_text((200, 140 + 16 * k), satir, fontsize=10)
        page.insert_text((56, 230), "More text after the table follows here.", fontsize=11)
        for k, d in enumerate(DOLGU_EN):   # metin katmanı en az ~200 karakter
            page.insert_text((56, 260 + 16 * k), d, fontsize=11)
        yol = str(tmp_path / "kaynak.pdf")
        doc.save(yol)
        doc.close()
        md = ("Some text about rigging plans.\n\n" + _TABLO
              + "\nTable 3.2: Rig types of small ships\n\nMore text after the table follows here.\n\n"
              + "\n\n".join(DOLGU_EN) + "\n")
        out = _md_donustur(md, tmp_path, pdf=yol)
        tablo = out[out.index("\\begin{table}"):out.index("\\end{table}")]
        assert tablo.index("\\caption*{Table 3.2: Rig types") < tablo.index("\\begin{tabular}")

    def test_rusca_tablo_etiketi(self, tmp_path):
        md = ("Текст перед таблицей.\n\nТаблица 2.1\n\n" + _TABLO + "\nТекст после таблицы.\n")
        out = _md_donustur(md, tmp_path)
        tablo = out[out.index("\\begin{table}"):out.index("\\end{table}")]
        assert "\\caption*{Таблица 2.1}" in tablo

    def test_iki_tablo_arasindaki_altyazi_pdfte_bitisik_olana(self, tmp_path):
        # Belgenin çoğunluk yönü "ardı" (Tablo 5.1 ardında); ortadaki
        # "Table 5.3" Marker'da Tablo A'nın ardında ama PDF'te Tablo B'nin
        # hemen üstünde: B'ye bağlanır, A'ya değil.
        def tablo(ad, satirlar):
            return (f"| {ad} | Mast |\n|------|------|\n"
                    + "".join(f"| {s} | {n} |\n" for s, n in satirlar))
        ta = tablo("Harbour", [("Ostend", 4), ("Calais", 7)])
        tb = tablo("Rigging", [("Lugger", 2), ("Ketch", 2)])
        t0 = tablo("Vessel", [("Barque", 3), ("Schooner", 2)])
        doc = fitz.open()
        page = doc.new_page(width=595, height=842)
        y = 72
        for metin in ["Vessel Mast", "Barque 3", "Schooner 2"]:
            page.insert_text((200, y), metin, fontsize=10)
            y += 14
        page.insert_text((200, y + 4), "Table 5.1: Old sailing vessels", fontsize=10)
        y += 60
        for metin in ["Harbour Mast", "Ostend 4", "Calais 7"]:
            page.insert_text((200, y), metin, fontsize=10)
            y += 14
        y += 40
        page.insert_text((200, y), "Table 5.3: Rigging of coastal boats", fontsize=10)
        y += 18
        for metin in ["Rigging Mast", "Lugger 2", "Ketch 2"]:
            page.insert_text((200, y), metin, fontsize=10)
            y += 14
        for k, d in enumerate(DOLGU_EN):
            page.insert_text((56, 500 + 16 * k), d, fontsize=11)
        yol = str(tmp_path / "kaynak.pdf")
        doc.save(yol)
        doc.close()
        md = (t0 + "\nTable 5.1: Old sailing vessels\n\nSome words.\n\n" + ta
              + "\nTable 5.3: Rigging of coastal boats\n\n" + tb + "\n"
              + "\n\n".join(DOLGU_EN) + "\n")
        out = _md_donustur(md, tmp_path, pdf=yol)
        tablolar = out.split("\\begin{table}")[1:]
        assert "Rigging of coastal boats" not in tablolar[1]
        assert "\\caption*{Table 5.3: Rigging of coastal boats}" in tablolar[2]
        assert tablolar[2].index("Rigging of coastal") < tablolar[2].index("\\begin{tabular}")
        assert out.count("Rigging of coastal boats") == 1


class TestSekilDizisiAltyazisi:
    def test_iki_gorselin_tek_altyazisi_sondaki_gorsele_baglanir(self, tmp_path):
        md = ("Text before the drawings.\n\n![](a.png)\n\n![](b.png)\n\n"
              "Fig. 3.14. Pressure along the nozzle wall\n\nText after the drawings.\n")
        out = _md_donustur(md, tmp_path)
        sekiller = out.split("\\begin{figure}")[1:]
        assert len(sekiller) == 2
        assert "\\caption*{Fig. 3.14. Pressure along the nozzle wall}" in sekiller[1]
        assert out.count("Pressure along the nozzle wall") == 1

    def test_altyazinin_ote_yaninda_gorsel_varsa_dokunulmaz(self, tmp_path):
        # Belirsiz: altyazı bir sonraki görselin de olabilir.
        md = ("Text before.\n\n![](a.png)\n\n![](b.png)\n\nFig. 3.14. Pressure along the wall\n\n"
              "![](c.png)\n\nText after.\n")
        out = _md_donustur(md, tmp_path)
        assert "\\caption*{Fig. 3.14" not in out
        assert out.count("Pressure along the wall") == 1


# ---------------------------------------------------------------------------
# B-20: gövdede kalan dipnot tanımı
# ---------------------------------------------------------------------------

def _pdfli_donustur(md: str, tmp_path) -> str:
    """Dipnot eşlemesi yalnız PDF (Marker) yolunda: metin katmanı olmayan
    tek sayfalık PDF yeter (EPUB dipnot sözleşmesi devreye girmez)."""
    yol = tmp_path / "source_book.pdf"
    if not yol.exists():
        doc = fitz.open()
        doc.new_page()
        doc.save(str(yol))
        doc.close()
    return _md_donustur(md, tmp_path, pdf=str(yol))


class TestDipnotTanimi:
    def test_noktalamadan_sonraki_matematik_ust_simgesi_isaret_olur(self, tmp_path):
        md = ("## Сопло\n\nКанал называют соплом по имени инженера, применившего его в турбинах.  $^1$ \n\n"
              "Дальше идёт обычный текст главы.\n\n"
              " $<sup>^{1}</sup>$ Позже такое сопло стало главным элементом двигателя.\n\n"
              "## Литература\n")
        out = _pdfli_donustur(md, tmp_path)
        assert "турбинах.\\footnote[1]{Позже такое сопло стало главным элементом двигателя.}" in out
        assert "\\textsuperscript{1}" not in out
        assert out.count("Позже такое сопло") == 1

    def test_kacisli_yildiz_isareti_simge_tanimla_eslesir(self, tmp_path):
        md = ("Закон сохранения с учетом знаков работы и теплоты\\* запишется так.\n\n"
              "Дальше идёт обычный текст.\n\n"
              "<sup>\\*</sup> Теплота, сообщаемая телу, считается положительной.\n\n"
              "Следующий абзац.\n")
        out = _pdfli_donustur(md, tmp_path)
        assert "теплоты\\footnote{Теплота, сообщаемая телу, считается положительной.} запишется" in out
        assert out.count("Теплота, сообщаемая телу") == 1

    def test_birim_ussu_isaret_sayilmaz(self, tmp_path):
        # "км $^3$" (noktalama yok) birim üssüdür; tanım eşlenmez, yerinde kalır.
        md = ("Объём бака равен 5 км $^3$ по расчёту.\n\n"
              "<sup>3</sup> Отдельное примечание к другому месту.\n")
        out = _pdfli_donustur(md, tmp_path)
        assert "\\footnote" not in out
        assert "Отдельное примечание к другому месту." in out

    def test_eslenemeyen_tanim_yerinde_kalir(self, tmp_path):
        md = ("Текст без всякого знака сноски в этом абзаце.\n\n"
              "<sup>2</sup> Сноска без знака в тексте остаётся на месте.\n")
        out = _pdfli_donustur(md, tmp_path)
        assert "\\footnote" not in out
        assert "Сноска без знака в тексте остаётся на месте." in out


# ---------------------------------------------------------------------------
# B-15: başlık sayfasındaki alt başlık satırları
# ---------------------------------------------------------------------------

def _kitap_donustur(md: str, tmp_path) -> str:
    config = PipelineConfig(input_pdf=str(tmp_path / "yok.pdf"), output_dir=str(tmp_path),
                            document_class="book", translate=False)
    return MarkdownToLatex(config).convert(md)


_KITAP_BASI = ("## Anna Weber\n\n# **Kleine Mühlen am Fluss**\n\n"
               "Wasserräder, Mahlwerke und Zahnräder\n\n"
               "Ein Lesebuch für die Werkstatt\n\n"
               "# **Inhaltsverzeichnis**\n\n"
               "| Kapitel 1 | Das Wasserrad | 2 |\n|---|---|---|\n| 1.1 | Schaufeln | 2 |\n\n"
               "# Kapitel 1 Das Wasserrad\n\n"
               "Das Wasserrad dreht sich langsam und gleichmäßig im Bach.\n")


class TestBaslikBlogu:
    def test_alt_basliklar_ortali_tek_blok(self, tmp_path):
        # Yazar küçük başlık + kitap adı büyük başlık düzeninde başlık
        # sayfası artık kitap adıyla kurulur; alt başlıklar onun içinde,
        # kitap adının altında, ortalı ve girintisiz (eskiden kitap adı
        # \chapter*, alt başlıklar ardındaki center bloğuydu).
        out = _kitap_donustur(_KITAP_BASI, tmp_path)
        blok = ("  {\\LARGE Wasserräder, Mahlwerke und Zahnräder\\par}\n"
                "  {\\LARGE Ein Lesebuch für die Werkstatt\\par}")
        assert blok in out, out[:600]
        # Başlıktan hemen sonra gelir; metin kaybı yok.
        assert out.index("Kleine Mühlen am Fluss") < out.index("Wasserräder")
        assert out.count("Ein Lesebuch für die Werkstatt") == 1

    def test_noktali_govde_paragrafi_alt_baslik_sayilmaz(self, tmp_path):
        md = ("# **Kleine Mühlen am Fluss**\n\n"
              "Dieses Buch erzählt von alten Mühlen.\n\n"
              "# Kapitel 1 Das Wasserrad\n\nText.\n")
        out = _kitap_donustur(md, tmp_path)
        assert "\\begin{center}" not in out
        assert "Dieses Buch erzählt von alten Mühlen." in out


class TestTekHarfVurguBirlikte:
    def test_tek_harf_vurgu_onarimini_bozmaz(self, tmp_path):
        # Marker italiği ve matematiği düşürmüş: "a given rope a (anchor)".
        # PDF'te "a" CMMI10 (değişken), "anchor" CMTI10 (vurgu). İkisi de
        # geri gelmeli (eskiden "$a$" vurgu bağlamını bozuyordu).
        pdf = _parca_pdf(tmp_path / "source_book.pdf", [
            [("The distance from a given rope ", "helv"), ("a", "CMMI10"),
             (" (", "helv"), ("anchor", "CMTI10"), ("), so ", "helv"), ("b", "CMMI10"),
             (" moves with the tide.", "helv")],
            [("Every anchor of the old boats is heavy and rusty.", "helv")]])
        # "anchor" belgede iki kez geçer: vurgu koşusu bağlamla eşlenmeli; iki
        # yanındaki harf de sarılınca bağlamda matematik olurdu.
        md = _md_en("The distance from a given rope a (anchor), so b moves with the tide.",
                    "Every anchor of the old boats is heavy and rusty.")
        out = _md_donustur(md, tmp_path, pdf=pdf)
        assert "given rope $a$ (\\textit{anchor}), so $b$ moves" in out, out[:400]


class TestTabloAltyazisiBelgeYonu:
    def test_belge_yonu_ustte_ise_alttaki_yakin_tablo_almaz(self, tmp_path):
        # Altyazılar PDF'te tablonun üstünde (belge yönü "önü"). "Table 9.2"
        # önceki tablonun altına, kendi tablosunun başlık satırına olduğundan
        # biraz daha yakın (yarıdan uzak): kendi tablosuna bağlanmalı.
        doc = fitz.open()
        page = doc.new_page(width=595, height=842)
        page.insert_text((200, 100), "Table 9.1: Mills along the river", fontsize=10)
        y = 125
        for metin in ["Village Wheels", "Hollin 4", "Marsk 7"]:
            page.insert_text((200, y), metin, fontsize=10)
            y += 14
        page.insert_text((200, 174), "Table 9.2: Wells in the valley", fontsize=10)
        y = 199
        for metin in ["Hamlet Depth", "Torvi 12", "Ulme 30"]:
            page.insert_text((200, y), metin, fontsize=10)
            y += 14
        for k, d in enumerate(DOLGU_EN):
            page.insert_text((56, 400 + 16 * k), d, fontsize=11)
        yol = str(tmp_path / "kaynak.pdf")
        doc.save(yol)
        doc.close()
        ta = "| Village | Wheels |\n|---|---|\n| Hollin | 4 |\n| Marsk | 7 |\n"
        tb = "| Hamlet | Depth |\n|---|---|\n| Torvi | 12 |\n| Ulme | 30 |\n"
        md = ("Table 9.1: Mills along the river\n\n" + ta + "\nTable 9.2: Wells in the valley\n\n"
              + tb + "\n" + "\n\n".join(DOLGU_EN) + "\n")
        out = _md_donustur(md, tmp_path, pdf=yol)
        tablolar = out.split("\\begin{table}")[1:]
        assert "Mills along the river" in tablolar[0] and "Wells" not in tablolar[0]
        assert "\\caption*{Table 9.2: Wells in the valley}" in tablolar[1]
