# -*- coding: utf-8 -*-
"""A4 (17 Ekim 2026): Marker matematiği onarımı ve doğrulaması.

Kanıt (YEREL_MODEL_BETA_CIKIS_RAPORU.md, kusur envanteri #8, #9, #10):
- 5 Ekim Marker çıktısı: "\\b" kaybı -> ``\\sum_{egin{subarray}{c} … \\end{subarray}}``;
- satır ayırıcı ``\\\\`` yerine tek ters bölü + boşluk (array, subarray,
  substack, bmatrix);
- metne düşmüş satır içi matematik (şapka, düz değişkenli ifade);
- matematik okuma hatası şüphesi (fazladan rakam, yeri değişmiş üs).

Bütün olgular SENTETİK cümlelerle kurulur (aynı LaTeX yapısı, kitap metni yok).
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from latex_pipeline import matematik_onarim as mo  # noqa: E402


# ---------------------------------------------------------------------------
# Kalem 1: kaçışı yenmiş \begin
# ---------------------------------------------------------------------------

class TestKacisYiyenBegin:
    def test_egin_eslesen_end_ile_onarilir(self):
        md = ("Toplam şöyle yazılır:\n\n"
              "$$S = \\sum_{egin{subarray}{c} k=0 \\\\ k \\neq m \\end{subarray}}^{M} a_k$$\n")
        out, rapor = mo.onar_raporlu(md)
        assert "\\sum_{\\begin{subarray}{c} k=0 \\\\ k \\neq m \\end{subarray}}" in out
        assert rapor.sayim().get("kacis_begin") == 1

    def test_kontrol_karakteri_kalintisi_onarilir(self):
        md = "$$T = \\sum_{\x08egin{array}{c} p=1 \\\\ p \\neq q \\end{array}} b_p$$\n"
        out, _ = mo.onar_raporlu(md)
        assert "\x08" not in out
        assert "\\sum_{\\begin{array}{c} p=1 \\\\ p \\neq q \\end{array}}" in out

    def test_eslesen_end_yoksa_dokunulmaz(self):
        md = "$$x = egin{array}{c} a \\\\ b$$\n"
        out, rapor = mo.onar_raporlu(md)
        assert out == md
        assert not rapor.degisiklikler

    def test_matematik_disinda_dokunulmaz(self):
        md = "Düz metinde egin{tablo} ve \\end{tablo} geçse bile dokunulmaz.\n"
        assert mo.onar(md) == md

    def test_kod_blogunda_dokunulmaz(self):
        md = "```\n$$egin{array}{c} a \\end{array}$$\n```\n"
        assert mo.onar(md) == md

    def test_sozcuk_icindeki_egin_dokunulmaz(self):
        # "begin" ya da "\begin" zaten sağlam: önünde harf/ters bölü var.
        md = "$$\\begin{array}{c} a \\\\ b \\end{array}$$ ve $\\text{begin}$\n"
        assert mo.onar(md) == md


# ---------------------------------------------------------------------------
# Kalem 2: tek ters bölüye inmiş satır ayırıcı
# ---------------------------------------------------------------------------

class TestSatirAyirici:
    def test_bes_ekim_bicimi_birlikte_onarilir(self):
        # Kalem 1 + Kalem 2 aynı denklemde (5 Ekim çıktısının yapısı).
        md = "$$\\vec{G}_k = -\\sum_{egin{subarray}{c} u=1 \\ u \\neq k \\end{subarray}}^{L} c_u$$\n"
        out, rapor = mo.onar_raporlu(md)
        assert "\\sum_{\\begin{subarray}{c} u=1 \\\\ u \\neq k \\end{subarray}}^{L}" in out
        assert rapor.sayim() == {"kacis_begin": 1, "satir_ayirici": 1}

    def test_toplam_alt_sinirinda_array_onarilir(self):
        md = "$$Q = -\\sum_{\\begin{array}{c} r=2 \\ r \\neq s \\end{array}}^{N} w_r$$\n"
        out = mo.onar(md)
        assert "\\begin{array}{c} r=2 \\\\ r \\neq s \\end{array}" in out

    def test_substack_onarilir(self):
        md = "$$P = \\sum_{\\substack{p=1\\ p \\neq q}}^K h_p$$\n"
        out = mo.onar(md)
        assert "\\substack{p=1\\\\ p \\neq q}" in out

    def test_satir_ici_substack_onarilir(self):
        md = "Ortalama $\\bar{y} = \\sum_{\\substack{i=1 \\ (a_i, \\, b_i) \\in D}} y_i$ olur.\n"
        out = mo.onar(md)
        assert "\\substack{i=1 \\\\ (a_i, \\, b_i) \\in D}" in out

    def test_bmatrix_tutarli_sutunlarla_onarilir(self):
        md = "$$A = \\begin{bmatrix} 2 & 0 & 1 \\ 0 & 3 & 0 \\ 1 & 0 & 4 \\end{bmatrix}$$\n"
        out, rapor = mo.onar_raporlu(md)
        assert "\\begin{bmatrix} 2 & 0 & 1 \\\\ 0 & 3 & 0 \\\\ 1 & 0 & 4 \\end{bmatrix}" in out
        assert rapor.sayim() == {"satir_ayirici": 2}

    def test_cases_onarilir(self):
        md = "$$f(x) = \\begin{cases} 1 & x > 0 \\ 0 & x \\le 0 \\end{cases}$$\n"
        out = mo.onar(md)
        assert "\\begin{cases} 1 & x > 0 \\\\ 0 & x \\le 0 \\end{cases}" in out

    def test_array_sutun_tanimiyla_onarilir(self):
        md = "$$\\begin{array}{cc} a & b \\ c & d \\end{array}$$\n"
        assert "\\begin{array}{cc} a & b \\\\ c & d \\end{array}" in mo.onar(md)

    # --- Yanlış pozitif korumaları ---

    def test_split_icindeki_gercek_bosluk_dokunulmaz(self):
        md = ("$$\\begin{split} a < b \\ \\Rightarrow \\ c = d \\\\ "
              "e > f \\ \\Rightarrow \\ g = h \\end{split}$$\n")
        assert mo.onar(md) == md

    def test_karisik_ayiricida_dokunulmaz(self):
        md = "$$\\begin{pmatrix} 1 & 2 \\\\ 3 & 4 \\ 5 & 6 \\end{pmatrix}$$\n"
        out, rapor = mo.onar_raporlu(md)
        assert out == md
        assert rapor.atlanan.get("ayirici_karisik") == 1

    def test_hucre_icindeki_bosluk_tutarsizsa_dokunulmaz(self):
        md = "$$\\begin{bmatrix} a\\ b & c \\ d & e \\end{bmatrix}$$\n"
        out, rapor = mo.onar_raporlu(md)
        assert out == md
        assert rapor.atlanan.get("ayirici_sutun_tutarsiz") == 1

    def test_cases_kosul_metnindeki_bosluk_dokunulmaz(self):
        md = "$$g = \\begin{cases} 1 & \\text{eğer}\\ x > 0 \\end{cases}$$\n"
        assert mo.onar(md) == md

    def test_sinir_konumunda_olmayan_tek_sutun_dokunulmaz(self):
        md = "| Değer | $\\begin{array}{l} \\textbf{Kütle oranı} \\ [\\text{kg}] \\end{array}$ |\n"
        out, rapor = mo.onar_raporlu(md)
        assert out == md
        assert rapor.atlanan.get("ayirici_tek_sutun_sinir_degil") == 1

    def test_bagintisiz_parcali_substack_dokunulmaz(self):
        md = "$$\\max_{\\substack{x \\in X\\ \\text{koşulu}}} f(x)$$\n"
        out, rapor = mo.onar_raporlu(md)
        assert out == md
        assert rapor.atlanan.get("ayirici_baginti_yok") == 1

    def test_array_sutun_sayisi_uymazsa_dokunulmaz(self):
        md = "$$\\begin{array}{ccc} a & b \\ c & d \\end{array}$$\n"
        assert mo.onar(md) == md

    def test_ortam_disindaki_bosluk_dokunulmaz(self):
        md = "$$M_1 = \\begin{bmatrix} 1 & 0 \\\\ 0 & 1 \\end{bmatrix} \\ M_2 = 0$$\n"
        assert mo.onar(md) == md

    def test_dogru_girdi_bozulmaz(self):
        md = ("$$S = \\sum_{\\begin{subarray}{c} k=0 \\\\ k \\neq m \\end{subarray}}^{M} a_k$$\n\n"
              "$$\\begin{bmatrix} 1 & 2 \\\\ 3 & 4 \\end{bmatrix}$$\n")
        out, rapor = mo.onar_raporlu(md)
        assert out == md
        assert not rapor.degisiklikler

    def test_gorunur_icerik_ayni_kalir(self):
        md = ("Giriş cümlesi.\n\n"
              "$$A = \\begin{bmatrix} 2 & 0 \\ 0 & 3 \\end{bmatrix}$$\n\n"
              "Son cümle $\\sum_{\\substack{j=1\\ j \\ne k}} z_j$ burada.\n")
        out = mo.onar(md)
        # Yalnız ters bölü eklendi: ters bölüler atılınca metin birebir aynı.
        assert out.replace("\\", "") == md.replace("\\", "")
        assert len(out) - len(md) == 2


# ---------------------------------------------------------------------------
# Dönüştürücü bağlaması
# ---------------------------------------------------------------------------

class TestDonusturucuBaglama:
    def test_convert_onarimi_uygular(self):
        from latex_pipeline.config import PipelineConfig
        from latex_pipeline.converter import MarkdownToLatex
        md = ("# Bölüm\n\nToplam şöyledir:\n\n"
              "$$S = \\sum_{egin{subarray}{c} k=0 \\ k \\neq m \\end{subarray}}^{M} a_k$$\n\n"
              "ve böylece sonuç elde edilir.\n")
        c = MarkdownToLatex(PipelineConfig(document_class="article"))
        tex = c.convert(md)
        assert "\\begin{subarray}{c} k=0 \\\\ k \\neq m \\end{subarray}" in tex
        assert "egin{subarray}" not in tex.replace("\\begin{subarray}", "")
        assert c.matematik_raporu.sayim() == {"kacis_begin": 1, "satir_ayirici": 1}


# ---------------------------------------------------------------------------
# Kalem 4: matematik doğrulama algılayıcısı (sentetik PDF)
# ---------------------------------------------------------------------------

import fitz  # noqa: E402

_GIRIS = ["Bu bölümde basit bir sarkacın hareketi incelenir ve yaklaşık",
          "çözüm adım adım kurulur; aşağıdaki bağıntı temel denklemdir:"]
_SONUC = ["Burada sabitler deneyle bulunur ve sonuç tablo halinde verilir.",
          "Sonraki kısımda sönümlü durum ayrıca ele alınacaktır kesinlikle."]


def _denklemli_pdf(yol: Path, ogeler) -> Path:
    """Gövde metni + konumlu denklem karakterleri (x, taban_y, metin, punto)."""
    doc = fitz.open()
    s = doc.new_page(width=595, height=842)
    y = 72.0
    for cumle in _GIRIS:
        s.insert_text((72, y), cumle, fontsize=10.9, fontname="helv")
        y += 14
    for x, yy, metin, punto in ogeler:
        s.insert_text((x, yy), metin, fontsize=punto, fontname="helv")
    y = 260.0
    for cumle in _SONUC:
        s.insert_text((72, y), cumle, fontsize=10.9, fontname="helv")
        y += 14
    doc.save(str(yol))
    return yol


def _md(denklem: str) -> str:
    return (" ".join(_GIRIS) + "\n\n$$" + denklem + "$$\n\n" + " ".join(_SONUC) + "\n")


# "k = a³/b" düzeni: pay a, payda b, üs 3 payın sağında, yukarıda.
_KESIR_PAYDA_US = [(250, 200, "k", 10.9), (262, 200, "=", 10.9),
                   (276, 193, "a", 10.9), (283, 190, "3", 8.0),
                   (276, 210, "b", 10.9)]
# Sayısal değer: "g = 9.81 m s-2 7"
_SAYI = [(250, 200, "g = 9.81 m s", 10.9), (318, 196, "-2", 8.0)]


class TestMatematikDogrulama:
    def test_ayni_icerik_supheli_uretmez(self, tmp_path):
        pdf = _denklemli_pdf(tmp_path / "source_book.pdf", _SAYI)
        md = _md("g = 9.81 \\text{ m s}^{-2}")
        out, rapor = mo.dogrula_raporlu(md, str(pdf))
        assert out == md
        assert rapor.denetlenen == 1 and rapor.tutan == 1
        assert not rapor.supheliler

    def test_fazladan_rakam_supheli_metin_degismez(self, tmp_path):
        pdf = _denklemli_pdf(tmp_path / "source_book.pdf", _SAYI)
        md = _md("g = 9.81 \\text{ m s}^{-2}2")
        out, rapor = mo.dogrula_raporlu(md, str(pdf))
        assert out == md   # kayıpsızlık: şüpheli yalnız raporlanır
        assert [s.tur for s in rapor.supheliler] == ["rakam_farki"]
        s = rapor.supheliler[0]
        assert s.sayfa == 1 and "fazla '2'" in s.ayrinti and "9.81" in s.pdf

    def test_eksik_rakam_supheli(self, tmp_path):
        pdf = _denklemli_pdf(tmp_path / "source_book.pdf", _SAYI)
        md = _md("g = 9.8 \\text{ m s}^{-2}")
        _, rapor = mo.dogrula_raporlu(md, str(pdf))
        assert [s.tur for s in rapor.supheliler] == ["rakam_farki"]
        assert "PDF'te fazla '1'" in rapor.supheliler[0].ayrinti

    def test_bire_bir_rakam_ikamesi_onarilir(self, tmp_path):
        pdf = _denklemli_pdf(tmp_path / "source_book.pdf", _SAYI)
        md = _md("g = 9.87 \\text{ m s}^{-2}")
        out, rapor = mo.dogrula_raporlu(md, str(pdf))
        assert "g = 9.81 \\text{ m s}^{-2}" in out
        assert [(d.tur, d.once, d.sonra) for d in rapor.onarimlar] == [
            ("denklem_rakam", "7", "1")]
        assert not rapor.supheliler

    def test_yeri_degismis_us_supheli(self, tmp_path):
        pdf = _denklemli_pdf(tmp_path / "source_book.pdf", _KESIR_PAYDA_US)
        md = _md("k = \\frac{a}{b^3}")
        out, rapor = mo.dogrula_raporlu(md, str(pdf))
        assert out == md
        assert [s.tur for s in rapor.supheliler] == ["us_yeri_farkli"]
        assert "tabanı 'b'" in rapor.supheliler[0].ayrinti
        assert "PDF'te 'a'" in rapor.supheliler[0].ayrinti

    def test_dogru_us_supheli_uretmez(self, tmp_path):
        pdf = _denklemli_pdf(tmp_path / "source_book.pdf", _KESIR_PAYDA_US)
        md = _md("k = \\frac{a^3}{b}")
        _, rapor = mo.dogrula_raporlu(md, str(pdf))
        assert not rapor.supheliler
        assert rapor.tutan == 1

    def test_pdf_yoksa_aynen(self, tmp_path):
        md = _md("g = 9.81")
        out, rapor = mo.dogrula_raporlu(md, str(tmp_path / "yok.pdf"))
        assert out == md and not rapor.pdf_var

    def test_supheli_dosyasi_yazilir(self, tmp_path):
        pdf = _denklemli_pdf(tmp_path / "source_book.pdf", _SAYI)
        _, rapor = mo.dogrula_raporlu(_md("g = 9.81 \\text{ m s}^{-2}2"), str(pdf))
        yol = mo.supheli_yaz(rapor, tmp_path)
        veri = json.loads(Path(yol).read_text(encoding="utf-8"))
        assert Path(yol).name == "matematik_supheli.json"
        assert veri["denetlenen"] == 1
        assert veri["supheliler"][0]["tur"] == "rakam_farki"
        assert veri["supheliler"][0]["sayfa"] == 1
        assert mo.supheli_yaz(rapor, tmp_path / "yok") is None

    def test_atomlar_kok_ve_toplam_isaretini_harf_saymaz(self):
        atomlar = [a.ch for a in mo._latex_atomlari(
            "\\sqrt{\\frac{x}{y}} + \\sum_{i=1}^{n} \\begin{array}{cc} p & q \\end{array}")]
        assert atomlar == ["x", "y", "i", "1", "n", "p", "q"]

    def test_ic_ice_ussun_tabani_korunur(self):
        atomlar = mo._latex_atomlari("e^{-t^2}")
        iki = [a for a in atomlar if a.ch == "2"][0]
        assert atomlar[iki.taban].ch == "t"


class TestDogrulamaBaglama:
    def test_convert_supheli_dosyasini_kitap_klasorune_yazar(self, tmp_path):
        from latex_pipeline.config import PipelineConfig
        from latex_pipeline.converter import MarkdownToLatex
        pdf = _denklemli_pdf(tmp_path / "source_book.pdf", _SAYI)
        c = MarkdownToLatex(PipelineConfig(input_pdf=str(pdf), output_dir=str(tmp_path),
                                           document_class="article"))
        c.convert(_md("g = 9.81 \\text{ m s}^{-2}2"))
        veri = json.loads((tmp_path / "matematik_supheli.json").read_text(encoding="utf-8"))
        assert [s["tur"] for s in veri["supheliler"]] == ["rakam_farki"]
        assert c.matematik_dogrulama.sayim() == {"rakam_farki": 1}

    def test_convert_baska_klasore_yazmaz(self, tmp_path):
        from latex_pipeline.config import PipelineConfig
        from latex_pipeline.converter import MarkdownToLatex
        kitap = tmp_path / "kitap"
        kitap.mkdir()
        baska = tmp_path / "baska"
        baska.mkdir()
        pdf = _denklemli_pdf(kitap / "source_book.pdf", _SAYI)
        c = MarkdownToLatex(PipelineConfig(input_pdf=str(pdf), output_dir=str(baska),
                                           document_class="article"))
        c.convert(_md("g = 9.81 \\text{ m s}^{-2}2"))
        assert not (baska / "matematik_supheli.json").exists()
        assert not (kitap / "matematik_supheli.json").exists()


# ---------------------------------------------------------------------------
# Kalem 3: metne düşmüş satır içi matematik (şapka, düz değişkenli ifade)
# ---------------------------------------------------------------------------

from latex_pipeline import pdf_metin_onarim as pmo  # noqa: E402

# PDF içerik akışı WinAnsi (latin-1) kodlanır: dolgu ve satırlar ASCII
# İngilizce (kendi cümlelerimiz; kitap metni değil).
_DOLDURMA = [
    "A blue lantern watches the boats in the harbour during long winter nights.",
    "Seven amber lamps show the patient boatman the far side of the quiet bay.",
    "A cobalt kite circles the old mill and listens to the wind over the hills.",
    "Black ferries carry lavender maps toward forgotten towns along the coast.",
]
# Yazı tipi anahtarı -> (BaseFont, kodlama). "CMMI10"/"CMSY10" gömülmeyen
# Type1 yazı tipleridir; metin katmanında adları aynen görünür. CMSY10'da
# "-" (0x2D) glifi "minus" (U+2212) olarak eşlenir; "helv"de 0x88 = "ˆ".
_FONTLAR = {
    "helv": ("Helvetica", "/WinAnsiEncoding"),
    "CMMI10": ("CMMI10", "/WinAnsiEncoding"),
    "CMMIB10": ("CMMIB10", "/WinAnsiEncoding"),
    "CMSY10": ("CMSY10", "<</Type/Encoding/BaseEncoding/WinAnsiEncoding"
                         "/Differences[45/minus]>>"),
}
_HELV = fitz.Font("helv")
_SAPKA_GERI = 5.0   # şapka, önceki harfin başlangıcına yakın (harfin üstünde)


def _dizgi(metin: str) -> str:
    out = []
    for ch in metin:
        if ch == "ˆ":
            out.append("\\210")
        elif ch in "\\()":
            out.append("\\" + ch)
        else:
            out.append(ch)
    return "".join(out)


def _satir_pdf(yol: Path, parcalar) -> str:
    """Tek satır: (metin, font) parçaları yan yana; font "alt" = 8 pt alt
    simge (Helvetica), "sapka" = önceki harfin üstüne şapka (U+02C6)."""
    doc = fitz.open()
    page = doc.new_page(width=595, height=842)
    kaynak = {}
    for k, (anahtar, (taban, kodlama)) in enumerate(_FONTLAR.items()):
        fx = doc.get_new_xref()
        doc.update_object(fx, f"<</Type/Font/Subtype/Type1/BaseFont/{taban}/Encoding{kodlama}>>"
                          if kodlama.startswith("<<") else
                          f"<</Type/Font/Subtype/Type1/BaseFont/{taban}/Encoding{kodlama}>>")
        kaynak[anahtar] = (f"F{k}", fx)
    H = page.rect.height
    akis = []

    def yaz(x, y, metin, font, boy=11.0):
        akis.append(f"BT /{kaynak[font][0]} {boy} Tf 1 0 0 1 {x:.2f} {H - y:.2f} Tm "
                    f"({_dizgi(metin)}) Tj ET")

    x, y = 56.0, 100.0
    for metin, font in parcalar:
        if font == "alt":
            yaz(x, y + 2.5, metin, "helv", boy=8.0)
            x += 4.5 * len(metin)
            continue
        if font == "sapka":
            yaz(x - _SAPKA_GERI, y - 1.0, "ˆ", "helv")
            continue
        yaz(x, y, metin, font)
        # Gömülmeyen TeX yazı tiplerinde MuPDF Helvetica'ya yakın glif
        # genişliği kullanıyor: hepsi Helvetica ölçüsüyle ilerler (üst üste
        # binen ya da büyük boşluklu parça MuPDF'te yeni satır açar).
        x += _HELV.text_length(metin, fontsize=11.0)
    yy = y + 30
    for d in _DOLDURMA:
        yaz(56.0, yy, d, "helv")
        yy += 16
    sozluk = " ".join(f"/{ad} {fx} 0 R" for ad, fx in kaynak.values())
    doc.xref_set_key(page.xref, "Resources", f"<</Font <<{sozluk}>>>>")
    cx = doc.get_new_xref()
    doc.update_object(cx, "<<>>")
    doc.update_stream(cx, "\n".join(akis).encode("latin-1"))
    doc.xref_set_key(page.xref, "Contents", f"{cx} 0 R")
    doc.save(str(yol))
    doc.close()
    return str(yol)


def _md3(satir: str) -> str:
    return satir + "\n\n" + "\n\n".join(_DOLDURMA) + "\n"


class TestSapka:
    def test_onceki_sapka_ve_alt_simge_tek_matematik(self, tmp_path):
        pdf = _satir_pdf(tmp_path / "k.pdf", [
            ("The unit vectors ", "helv"), ("p", "CMMI10"), ("", "sapka"), ("1", "alt"),
            (" and ", "helv"), ("q", "CMMI10"), ("", "sapka"), ("2", "alt"),
            (" span the plane of the motion.", "helv")])
        md = _md3("The unit vectors ˆp<sub>1</sub> and ˆq<sub>2</sub> span the plane of the motion.")
        yeni, rapor = pmo.onar_raporlu(md, pdf)
        assert "The unit vectors $\\hat{p}_{1}$ and $\\hat{q}_{2}$ span" in yeni, (
            rapor.sayim(), rapor.atlanan)
        assert rapor.sayim().get("sapka") == 2

    def test_sonraki_sapka_kalin_harf(self, tmp_path):
        pdf = _satir_pdf(tmp_path / "k.pdf", [
            ("The unit vector ", "helv"), ("e", "CMMIB10"), ("", "sapka"), ("A", "alt"),
            (" points to the first vertex of the triangle.", "helv")])
        md = _md3("The unit vector eˆ<sub>A</sub> points to the first vertex of the triangle.")
        yeni, rapor = pmo.onar_raporlu(md, pdf)
        assert "vector $\\hat{\\bm{e}}_{A}$ points" in yeni, (rapor.sayim(), rapor.atlanan)

    def test_pdfte_sapka_yoksa_dokunulmaz(self, tmp_path):
        pdf = _satir_pdf(tmp_path / "k.pdf", [
            ("The unit vectors ", "helv"), ("p", "CMMI10"),
            (" span the plane of the motion.", "helv")])
        md = _md3("The unit vectors ˆp span the plane of the motion.")
        yeni, rapor = pmo.onar_raporlu(md, pdf)
        assert "ˆp span" in yeni
        assert rapor.atlanan.get("sapka_pdfte_yok") == 1

    def test_metin_yazi_tipinde_dokunulmaz(self, tmp_path):
        pdf = _satir_pdf(tmp_path / "k.pdf", [
            ("In old spelling the ", "helv"), ("a", "helv"), ("", "sapka"),
            (" sound was long.", "helv")])
        md = _md3("In old spelling the ˆa sound was long.")
        yeni, rapor = pmo.onar_raporlu(md, pdf)
        assert "ˆa sound" in yeni
        assert rapor.atlanan.get("sapka_matematik_yazi_tipi_degil") == 1


class TestDuzIfade:
    def test_eksi_ile_ifade_matematige_alinir(self, tmp_path):
        pdf = _satir_pdf(tmp_path / "k.pdf", [
            ("The other ", "helv"), ("n", "CMMI10"), (" ", "helv"), ("-", "CMSY10"),
            ("1", "helv"), (" bodies interact only through gravity.", "helv")])
        md = _md3("The other n-1 bodies interact only through gravity.")
        yeni, rapor = pmo.onar_raporlu(md, pdf)
        assert "The other $n-1$ bodies" in yeni, (rapor.sayim(), rapor.atlanan)
        assert rapor.sayim().get("duz_ifade") == 1

    def test_virgullu_liste(self, tmp_path):
        pdf = _satir_pdf(tmp_path / "k.pdf", [
            ("For each ", "helv"), ("k", "CMMI10"), (" = ", "helv"), ("1", "helv"),
            (",", "CMMI10"), (" 2", "helv"), (", ..., ", "CMMI10"), ("m", "CMMI10"),
            (" the mass is measured separately.", "helv")])
        md = _md3("For each k =1,2,...,m the mass is measured separately.")
        yeni, rapor = pmo.onar_raporlu(md, pdf)
        assert "For each $k =1,2,...,m$ the" in yeni, (rapor.sayim(), rapor.atlanan)

    def test_ondalik_sayi_kesilmez(self, tmp_path):
        pdf = _satir_pdf(tmp_path / "k.pdf", [
            ("The threshold ", "helv"), ("p", "CMMI10"), (" < ", "helv"),
            ("0.001", "helv"), (" was chosen for the test.", "helv")])
        md = _md3("The threshold p < 0.001 was chosen for the test.")
        yeni, _ = pmo.onar_raporlu(md, pdf)
        assert "The threshold $p < 0.001$ was" in yeni

    def test_harf_kosusu(self, tmp_path):
        pdf = _satir_pdf(tmp_path / "k.pdf", [
            ("The shaded area ", "helv"), ("FV P", "CMMI10"),
            (" is computed in this way.", "helv")])
        md = _md3("The shaded area FV P is computed in this way.")
        yeni, rapor = pmo.onar_raporlu(md, pdf)
        assert "The shaded area $FV P$ is" in yeni, (rapor.sayim(), rapor.atlanan)

    def test_metin_tiresi_dokunulmaz(self, tmp_path):
        # PDF'te kısa çizgi (metin tiresi), matematik eksisi değil.
        pdf = _satir_pdf(tmp_path / "k.pdf", [
            ("The other ", "helv"), ("n", "CMMI10"), ("-1", "helv"),
            (" bodies interact only through gravity.", "helv")])
        md = _md3("The other n-1 bodies interact only through gravity.")
        yeni, _ = pmo.onar_raporlu(md, pdf)
        assert "The other n-1 bodies" in yeni

    def test_metin_yazi_tipindeki_harf_dokunulmaz(self, tmp_path):
        pdf = _satir_pdf(tmp_path / "k.pdf", [
            ("The circular ", "helv"), ("A = 4", "helv"), (" entered into force.", "helv")])
        md = _md3("The circular A = 4 entered into force.")
        yeni, _ = pmo.onar_raporlu(md, pdf)
        assert "The circular A = 4 entered" in yeni

    def test_sozcuk_parcasi_aday_olmaz(self, tmp_path):
        pdf = _satir_pdf(tmp_path / "k.pdf", [
            ("In the ", "helv"), ("n", "CMMI10"), ("-th", "helv"),
            (" step the system reaches balance.", "helv")])
        md = _md3("In the n-th step the system reaches balance.")
        yeni, _ = pmo.onar_raporlu(md, pdf)
        assert "In the n-th step" in yeni


class TestDuzIfadeVirgul:
    def test_metin_virgulu_ifadeyi_boler(self, tmp_path):
        pdf = _satir_pdf(tmp_path / "k.pdf", [
            ("The far planet (", "helv"), ("e", "CMMI10"), (" = 0.249, ", "helv"),
            ("i", "CMMI10"), (" = 17.14 deg) moves slowly.", "helv")])
        md = _md3("The far planet (e = 0.249, i = 17.14 deg) moves slowly.")
        yeni, rapor = pmo.onar_raporlu(md, pdf)
        assert "($e = 0.249$, $i = 17.14$ deg)" in yeni, (rapor.sayim(), rapor.atlanan)

    def test_metin_kipindeki_binlik_sayi_dokunulmaz(self, tmp_path):
        pdf = _satir_pdf(tmp_path / "k.pdf", [
            ("The orbit has radius ", "helv"), ("R", "CMMI10"), (" = 384,400 km today.", "helv")])
        md = _md3("The orbit has radius R = 384,400 km today.")
        yeni, rapor = pmo.onar_raporlu(md, pdf)
        assert "radius R = 384,400 km" in yeni
        assert rapor.atlanan.get("ifade_pdfte_matematik_degil") == 1

    def test_matematik_virgulu_sayi_icinde_korunur(self, tmp_path):
        pdf = _satir_pdf(tmp_path / "k.pdf", [
            ("The sample holds ", "helv"), ("N", "CMMI10"), (" = 12", "helv"),
            (",", "CMMI10"), ("500 grains in total.", "helv")])
        md = _md3("The sample holds N = 12,500 grains in total.")
        yeni, rapor = pmo.onar_raporlu(md, pdf)
        assert "holds $N = 12{,}500$ grains" in yeni, (rapor.sayim(), rapor.atlanan)
