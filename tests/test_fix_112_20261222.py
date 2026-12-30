r"""1.1.2 (22 Aralık 2026): TeX kaynağından kurulan bir makalede bulunan hatalar.

1. '\\[6pt]' satır aralığı '\[' display açılışı sanılıyordu (taşan denklem
   bölücü 9 TeX hatası üretti; aynı ham desen temizleyicinin korumasında,
   autofix'te, sözlükte ve QC'de de vardı).
2. '\mainmatter' izlemeyen '\tableofcontents' sessizce siliniyordu
   (testleri: test_sanitizer_toc_preserve.py).
3. QC kusursuz çeviriye 6/100 veriyordu: 34 bulgunun hepsi yanlış alarmdı.

QC testleri ÇİFT YÖNLÜDÜR: yanlış alarm susar, aynı kuralın aradığı gerçek
hata yakalanmaya devam eder. Bütün metinler sentetiktir.
"""

from __future__ import annotations

import importlib
import re

import pytest

from latex_pipeline.patterns import DISPLAY_CLOSE_PATTERN, DISPLAY_OPEN_PATTERN
from latex_pipeline.qc_engine import QCEngine
from latex_pipeline.sanitizer import (
    LatexSanitizer,
    SanitizeReport,
    uzun_belirtec_kirilimi,
)

TABLO = ("\\begin{tabular}{ll}\nAd & Pay \\\\[2pt]\nBir & 5 \\\\\n"
         "\\end{tabular}\n")
DISPLAY = "\\[\nE = mc^2\n\\]\n"
# Satıra sığmayan (bölünmesi gereken) denklem.
GENIS = " + ".join(f"a_{{{i}}} b_{{{i}}} c_{{{i}}} d_{{{i}}}" for i in range(1, 25))


def _b22(body: str) -> str:
    return LatexSanitizer(manual_translation=True)._wrap_overfull_displaymath(
        body, SanitizeReport())


def _bulgular(tr: str, en: str, ad: str, parca: str = "", manuel: bool = True):
    rapor = QCEngine().analyze(tr, en, manual_translation=manuel)
    return [i for i in rapor.issues
            if i.check_name == ad and parca.lower() in i.message.lower()]


# ===========================================================================
# 1) '\\[6pt]' display açılışı değildir
# ===========================================================================

class TestDisplayAyraci:
    @pytest.mark.parametrize("metin, beklenen", [
        (r"\[ x \]", [r"\[ x \]"]),
        (r"a \\[6pt] b \[ y \]", [r"\[ y \]"]),        # satır aralığı
        (r"a \\\[ x \]", [r"\[ x \]"]),                # satır sonu + açılış
        (r"a \\\\[6pt] b \[ y \]", [r"\[ y \]"]),      # iki satır sonu
        (r"a \\\\\[ x \]", [r"\[ x \]"]),
        (r"\[ a \\[2pt] b \]", [r"\[ a \\[2pt] b \]"]),
        (r"\[ a \\] b \]", [r"\[ a \\] b \]"]),        # '\\]' kapanış değil
    ])
    def test_ters_bolu_sayisi(self, metin, beklenen):
        rx = re.compile(DISPLAY_OPEN_PATTERN + ".*?" + DISPLAY_CLOSE_PATTERN,
                        re.DOTALL)
        assert [m.group(0) for m in rx.finditer(metin)] == beklenen

    @pytest.mark.parametrize("modul", [
        "sanitizer", "autofix", "glossary", "qc_engine", "epub_output",
        "retranslator", "yerel_display",
    ])
    def test_hicbir_desen_araligi_acilis_saymaz(self, modul):
        """Modüldeki hiçbir derlenmiş desen '\\\\[6pt]'nin ORTASINDAN ('\\[')
        başlayıp gerçek display'in kapanışına uzanmaz (ham desen geri
        gelirse yakalanır)."""
        m = importlib.import_module(f"latex_pipeline.{modul}")
        metin = "a \\\\[6pt] b\n\nDüzyazı.\n\n\\[ x \\]\n"
        kotu = metin.index("\\[")            # '\\\\[' içindeki ikinci bölü
        assert metin[kotu - 1] == "\\"
        siniflar = [v for v in vars(m).values() if isinstance(v, type)]
        for kap in [m, *siniflar]:
            for ad, deger in list(vars(kap).items()):
                if isinstance(deger, re.Pattern) and deger.flags & re.DOTALL:
                    for e in deger.finditer(metin):
                        assert not (e.start() == kotu and "Düzyazı" in e.group(0)), ad


class TestTasanDenklemBolucu:
    GOVDE = ("\\begin{equation}\n\\tau =\n\\begin{cases}\n"
             "1, & x < g, \\\\[6pt]\n1 + \\dfrac{x}{2}, & x > g.\n"
             "\\end{cases}\n\\end{equation}\n\n"
             "Kararlı durumda $N=210$ ve $a=10^{-9}$ alın; bu değerlerle "
             "çözümün başlangıç koşulundan bağımsız kaldığını gösterin.\n\n")

    def test_araya_giren_duzyazi_bolunmez(self):
        body = self.GOVDE + "\\[\nE = mc^2\n\\]\n"
        assert _b22(body) == body

    def test_ayni_belgedeki_genis_denklem_yine_bolunur(self):
        body = self.GOVDE + "\\[\nF = " + GENIS + "\n\\]\n"
        out = _b22(body)
        assert out.startswith(self.GOVDE)
        assert out.count("\\begin{multline*}") == out.count("\\end{multline*}") == 1

    def test_satir_sonuna_bitisik_acilis_bolunur(self):
        out = _b22("Metin \\\\\\[ F = " + GENIS + " \\]\n")
        assert "\\\\\\begin{multline*}" in out

    def test_atif_kacisi_acilis_sayilmaz(self):
        body = ("Bkz. \\href{#page-9-0}{\\[ 63}] kaynağı; burada $a=1$ ve "
                "$b=2$ alınır.\n\n\\[\nF = " + GENIS + "\n\\]\n")
        out = _b22(body)
        assert out.startswith("Bkz. \\href{#page-9-0}{\\[ 63}] kaynağı; burada "
                              "$a=1$ ve $b=2$ alınır.")

    def test_tam_temizlikte_aralik_korunur(self):
        out, _ = LatexSanitizer(manual_translation=True).sanitize(
            self.GOVDE + "\\[\nF = " + GENIS + "\n\\]\n")
        assert "\\\\[6pt]" in out
        assert "$N=210$ ve $a=10^{-9}$ alın" in out


class TestKardesOkuyucular:
    """Aynı ham desen öteki modüllerde tablo ile sonraki display arasındaki
    düzyazıyı 'matematik' sayıyordu."""

    GOVDE = TABLO + "\nVerim 40% oranında arttı ve bu cümle okunmalı.\n\n" + DISPLAY

    def test_temizleyici_yuzdeyi_kacislar(self):
        # Kaçışsız '%' LaTeX'te yorumdur: cümlenin kalanı PDF'ten silinirdi.
        out, _ = LatexSanitizer(manual_translation=True).sanitize(self.GOVDE)
        assert "40\\% oranında arttı ve bu cümle okunmalı." in out

    def test_uzun_belirtec_kirilir(self):
        uzun = "\\texttt{abcdefgh\\_ijklmnop\\_qrstuvwx\\_yzabcdefgh}"
        out = uzun_belirtec_kirilimi(
            "\\begin{document}\n" + TABLO + "\n" + uzun + "\n\n" + DISPLAY)
        assert "\\allowbreak" in out

    def test_autofix_duzyaziyi_matematik_saymaz(self):
        from latex_pipeline import autofix
        pos = self.GOVDE.index("okunmalı")
        assert not autofix._is_inside_math(pos, autofix._find_math_spans(self.GOVDE))
        satir = self.GOVDE[:pos].count("\n")
        assert satir not in autofix._restore_blocked_lines(self.GOVDE.split("\n"))

    def test_sozluk_duzyaziyi_ortmez(self):
        from latex_pipeline import glossary
        ortulu, _stash = glossary._protect_math_zones(self.GOVDE)
        assert "okunmalı" in ortulu
        assert "mc^2" not in ortulu

    def test_epub_duzyaziyi_formul_saymaz(self):
        from latex_pipeline import epub_output
        assert [m.group(0) for m in epub_output._MATH_SPAN_RE.finditer(
            "a \\\\[2pt] düzyazı \\[ x \\]")] == ["\\[ x \\]"]

    def test_qc_sayimlari(self):
        en = TABLO + "\nHere $a$ and $b$ and $c$ hold.\n\n" + DISPLAY
        tr = (TABLO.replace("\\\\[2pt]", "\\\\")
              + "\nBurada $a$, $b$ ve $c$ geçerlidir.\n\n" + DISPLAY)
        qc = QCEngine()
        assert qc._count_inline_math(en) == qc._count_inline_math(tr) == 3
        assert (qc._count_display_blocks(en)["display"]
                == qc._count_display_blocks(tr)["display"] == 1)
        for ad in ("inline_math_loss", "formula_integrity", "equation_count"):
            assert _bulgular(tr, en, ad) == []

    def test_qc_araliktan_sonra_dusen_formulu_gorur(self):
        en = TABLO + "\n" + "Here $a$ and $b$ and $c$ and $d$ hold.\n\n" + DISPLAY
        tr = TABLO + "\nBurada dört nicelik geçerlidir.\n\n" + DISPLAY
        assert _bulgular(tr, en, "inline_math_loss")


# ===========================================================================
# 3) QC yanlış alarmları
# ===========================================================================

class TestMakroAnahtariHucresi:
    ANAHTARLAR = ("wave-equation", "heat-kernel", "random-walk", "spin-chain")

    def _tablo(self, hucreler, baslik="Problem & Sonuç"):
        return ("\\begin{tabular}{ll}\n" + baslik + " \\\\\n"
                + "".join(f"{h} & 1 \\\\\n" for h in hucreler)
                + "\\end{tabular}\n")

    KAYNAK = ("\nWe study the wave equation, the heat kernel, the random walk "
              "and the spin chain in this short text about simple models.\n\n")
    CEVIRI = ("\nBu kısa metinde basit modeller üzerinden dalga denklemini, ısı "
              "çekirdeğini, rastgele yürüyüşü ve spin zincirini inceliyoruz.\n\n")

    def test_anahtar_cevrilmemis_metin_degil(self):
        t = [f"\\problemname{{{a}}}" for a in self.ANAHTARLAR]
        en = self.KAYNAK + self._tablo(t, "Problem & Result")
        tr = self.CEVIRI + self._tablo(t)
        assert _bulgular(tr, en, "untranslated") == []

    def test_metin_hucresi_yakalanmaya_devam_eder(self):
        t = [a.replace("-", " ") for a in self.ANAHTARLAR]
        en = self.KAYNAK + self._tablo(t, "Problem & Result")
        tr = self.CEVIRI + self._tablo(t)
        assert _bulgular(tr, en, "untranslated", "table")

    def test_bicim_komutundaki_tireli_metin_denetlenir(self):
        from latex_pipeline.qc_engine import _TABLE_KEY_ARG_RE
        assert not _TABLE_KEY_ARG_RE.search(r"\textbf{wave-equation}")
        assert not _TABLE_KEY_ARG_RE.search(r"\makecell{heat-kernel}")
        assert not _TABLE_KEY_ARG_RE.search(r"\multicolumn{2}{c}{spin-chain}")
        assert _TABLE_KEY_ARG_RE.search(r"\gls{pde:heat}")


class TestAdrestekiSayilar:
    EN = ("The setup follows https://doi.org/10.1017/abc.2024.706. See Section "
          "2.4 for details of the method and for the values used here.\n")

    def test_url_icine_alinan_doi_oksuz_degil(self):
        tr = ("Kurulum \\url{https://doi.org/10.1017/abc.2024.706} adresindeki "
              "çalışmayı izler. Yöntem ve değerler için Bölüm 2.4'e bakın.\n")
        assert _bulgular(tr, self.EN, "hallucination", "Orphan") == []

    def test_dusen_adres_raporlanir(self):
        tr = ("Kurulum bir makaleyi izler. Yöntemin ayrıntıları ve kullanılan "
              "değerler için Bölüm 2.4'e bakın.\n")
        assert {i.message.split("'")[1]
                for i in _bulgular(tr, self.EN, "hallucination", "Orphan")
                } == {"10.1017", "2024.706"}

    def test_adresteki_sayi_kayip_atfi_ortmez(self):
        en = ("The data are at https://example.org/v2.4/data. Section 2.4 gives "
              "the details of the method and of the values used here.\n")
        tr = ("Veriler \\url{https://example.org/v2.4/data} adresindedir. Yöntemin "
              "ayrıntıları ve kullanılan değerler ilgili bölümdedir.\n")
        assert _bulgular(tr, en, "number_hallucination", "'2.4'")


class TestMetinParantezi:
    # İki formül kaynakta ayrı satırlarda (gerçek vakadaki gibi): "kaynakta da
    # yan yana" muafiyeti devreye girmez.
    EN = "Compare ordinary growth, $\\theta=1$,\nwith the case $\\theta=2$ here.\n"

    def test_aciklama_parantezi_kopuk_formul_degil(self):
        tr = "Olağan büyümeyi ($\\theta=1$) $\\theta=2$ durumuyla karşılaştırın.\n"
        assert _bulgular(tr, self.EN, "broken_inline_math", "Fragmented") == []

    def test_acilan_parantez_de_metnindir(self):
        tr = "Kütle $m$ ($M$ ile gösterilir) burada $\\theta=2$ ile birlikte verilir.\n"
        assert _bulgular(tr, self.EN, "broken_inline_math", "Fragmented") == []

    @pytest.mark.parametrize("kopuk", [
        "$x^{N}$ ) $_{T}$", "$f$ ) $g$", "$f$ ( $g$",       # ayracın eşi yok
        "$\\prod$($\\theta$)", "$u^{*}$ ($\\Theta$)",         # işlev değeri
        "($a$)$b$", "$f$ ($x$) $y$",                        # çarpım, işlev
    ])
    def test_formulun_kendi_ayraci_kopuk_formuldur(self, kopuk):
        tr = f"Burada {kopuk} ifadesi kullanılır ve sonuç buradan elde edilir.\n"
        assert _bulgular(tr, self.EN, "broken_inline_math", "Fragmented")


class TestListeVeAralikAtiflari:
    EN = ("Figure 1 shows the setup. A short report containing results 1, 2 and 3 "
          "is required. Results 1 to 5 must be given in the table as well.\n")

    def test_sonuc_numaralari_uydurma_degil(self):
        tr = ("Şekil 1 kurulumu gösterir. 1., 2. ve 3. sonuçları içeren kısa bir "
              "rapor istenir. 4. sonuç ve 5. sonuç da tabloda verilmelidir.\n")
        assert _bulgular(tr, self.EN, "number_hallucination", "NOT in EN") == []

    def test_kaynakta_olmayan_numara_uydurmadir(self):
        tr = ("Şekil 1 kurulumu gösterir. 1., 2. ve 3. sonuçları içeren kısa bir "
              "rapor istenir. 7. sonuç da tabloda verilmelidir.\n")
        assert _bulgular(tr, self.EN, "number_hallucination", "'7'")

    def test_noktali_sekil_listesi(self):
        en = "The trend is visible in Figures 1.2 and 1.3 and in Tables 2.1--2.4.\n"
        tr = ("Eğilim Şekil 1.2 ve Şekil 1.3 ile Tablo 2.1, Tablo 2.2, Tablo 2.3 ve "
              "Tablo 2.4 üzerinde görülür.\n")
        assert _bulgular(tr, en, "hallucination_pattern", "Uydurulmus") == []
        bozuk = tr.replace("Şekil 1.3", "Şekil 1.9")
        assert _bulgular(bozuk, en, "hallucination_pattern", "'1.9'")

    def test_aralik_siniri(self):
        from latex_pipeline.qc_engine import (_XREF_LIST_SRC_RE,
                                              _xref_listed_numbers)
        assert _xref_listed_numbers("Abb. 2–4; рис. 7 и 8", _XREF_LIST_SRC_RE) == {
            "2", "3", "4", "7", "8"}
        # "Table 3 to 1900": aralık değil, yalnız yazan iki sayı.
        assert _xref_listed_numbers("Table 3 to 1900", _XREF_LIST_SRC_RE) == {
            "3", "1900"}


class TestTekrarlayanFraz:
    def test_satir_ici_matris_satirlari_duzyazi_degil(self):
        satir = " & ".join(["1"] * 14)
        blok = f"$R_2 = \\begin{{pmatrix}}\n{satir}\n\\end{{pmatrix}}$"
        en = f"\\textbf{{Ranks of B:}} {blok} for the second quiver of the pair.\n"
        tr = f"\\textbf{{B'nin rankları:}} {blok} çiftin ikinci çizgesi içindir.\n"
        assert _bulgular(tr, en, "hallucination_pattern", "Tekrarlayan fraz") == []

    EN = ("expand in $\\omega_a$ at fixed $\\omega_b,\\omega_c$ and take the "
          "coefficient of $\\omega_a^1$; expand that in $\\omega_b$ at fixed "
          "$\\omega_c$ and take the coefficient of $\\omega_b^1$; then expand in "
          "$\\omega_c$ and take the coefficient of $\\omega_c^1$ in the end.\n")

    def test_kaynaktaki_yinelenen_talimat(self):
        tr = ("sabit $\\omega_b,\\omega_c$ için $\\omega_a$ değişkenine göre açın ve "
              "$\\omega_a^1$ katsayısını alın; bunu sabit $\\omega_c$ için "
              "$\\omega_b$ değişkenine göre açın ve $\\omega_b^1$ katsayısını alın; "
              "ardından $\\omega_c$ değişkenine göre açın ve $\\omega_c^1$ "
              "katsayısını alın.\n")
        assert _bulgular(tr, self.EN, "hallucination_pattern", "Tekrarlayan fraz") == []

    def test_modelin_dongusu_yakalanir(self):
        en = ("expand in $\\omega_a$ at fixed $\\omega_b,\\omega_c$ and keep the "
              "leading term $\\omega_a^1$ of the series in the small parameter.\n")
        tr = ("$\\omega_a$ için bu seri küçük parametrede açılır, "
              "$\\omega_b,\\omega_c$ için bu seri küçük parametrede açılır ve "
              "$\\omega_a^1$ için bu seri küçük parametrede açılır, sonra durulur.\n")
        assert _bulgular(tr, en, "hallucination_pattern", "Tekrarlayan fraz")


class TestSecenekListeleri:
    AYAR = ("\\tcbset{\n  colback=boxyellow,\n  colframe=boxborder,\n  enhanced,\n"
            "  segmentation engine=standard,\n"
            "  borderline={0.6pt}{0pt}{tcbcolframe},\n  sharp corners,\n"
            "  before skip=0pt,after skip=0pt,\n  valign=top\n}\n")
    IZGARA = ("\\begin{tcbraster}[\n  raster columns=2,\n"
              "  raster before skip=0pt,\n  raster after skip=0pt,\n%s"
              "  enhanced\n]\n\\begin{tcolorbox}\n%s\n\\end{tcolorbox}\n"
              "\\end{tcbraster}\n")
    # Kaynağın düzyazısı kısa öbeğin dilini belirler.
    EN_METIN = ("\nThe raster before the text and the raster after the text are "
                "both set in the preamble of the document by the author.\n\n")
    TR_METIN = ("\nMetinden önceki ve sonraki ızgara, belgenin önsözünde yazar "
                "tarafından ayarlanır ve sonradan değiştirilmez.\n\n")

    def _sekil(self, ic, altyazi):
        return ("\\begin{figure}\n\\centering\n" + ic
                + f"\\caption{{{altyazi}}}\n\\end{{figure}}\n")

    def test_ayar_komutu_float_metni_degil(self):
        en = self.EN_METIN + self._sekil(self.AYAR, "A sample box.")
        tr = self.TR_METIN + self._sekil(self.AYAR, "Örnek bir kutu.")
        assert _bulgular(tr, en, "caption_structure") == []

    def test_float_icine_giren_paragraf_yakalanir(self):
        en = self.EN_METIN + self._sekil(self.AYAR, "A sample box.")
        tr = self.TR_METIN + self._sekil(
            "Bu paragraf aslında gövdeye aittir ama yanlışlıkla buraya girdi.\n"
            + self.AYAR, "Örnek bir kutu.")
        assert _bulgular(tr, en, "caption_structure", "düz metin")

    def test_secenek_satirlari_kaynak_dilde_obek_degil(self):
        en = self.EN_METIN + self.IZGARA % ("", "The first question of the set.")
        tr = self.TR_METIN + self.IZGARA % ("", "Kümenin ilk sorusu budur.")
        assert _bulgular(tr, en, "mixed_language_line") == []

    def test_kutu_metninde_kalan_obek_yakalanir(self):
        en = self.EN_METIN + self.IZGARA % ("", "The raster before the text is set.")
        tr = self.TR_METIN + self.IZGARA % (
            "", "Burada raster before the text için bir değer verilir.")
        assert _bulgular(tr, en, "mixed_language_line")

    def test_metin_tasiyan_secenek_atlanmaz(self):
        satirlar = (self.IZGARA % ("  title={The raster before the text},\n", "x")
                    ).split("\n")
        atlanan = QCEngine._option_lines(satirlar)
        assert satirlar.index("  title={The raster before the text},") + 1 not in atlanan
        assert satirlar.index("  raster before skip=0pt,") + 1 in atlanan

    def test_cok_satirli_teorem_basligi_secenek_degil(self):
        satirlar = ["\\begin{theorem}[", "the main result,", "]", "Metin.",
                    "\\end{theorem}"]
        assert QCEngine._option_lines(satirlar) == set()


class TestArtikelVeAd:
    EN = ("At the moment the bulk A-type charges are defined below. Answer with "
          "``accidental within the ansatz'' or with an example of the model.\n")

    @pytest.mark.parametrize("tr", [
        "Hesap sürüyor; şu an için ajanların aynı zevke sahip olduğu görünmüyor.\n",
        "Hesap sürüyor; şu an elektron yoğunluğu her noktada aynı görünüyor.\n",
        "Hacme ait A tipi yükleri aşağıdaki biçimde tanımlayın ve hesaplayın.\n",
        "Cevap ``accidental within the ansatz'' (ansatz içinde rastlantısal) olabilir.\n",
    ])
    def test_turkce_an_buyuk_a_ve_tirnakli_terim(self, tr):
        assert _bulgular(tr, self.EN, "turkish_naturalness", "artikel") == []
        assert _bulgular(tr, self.EN, "mixed_language_line") == []

    @pytest.mark.parametrize("tr, obek", [
        ("Bu bölümde the model kullanılarak çözüm elde edilir ve yazılır.\n", "the model"),
        ("Burada bu an example çözülür ve sonucu aşağıda ayrıca verilir.\n", "an example"),
        ("Çözüm bulunur. A sample kullanılarak elde edilen sonuç aşağıdadır.\n", "A sample"),
    ])
    def test_gercek_artikel_yakalanir(self, tr, obek):
        assert _bulgular(tr, self.EN, "turkish_naturalness", obek)

    def test_uzun_tirnakli_cumle_terim_sayilmaz(self):
        en = "He said ``we have seen the model fail in every single test we ran'' then.\n"
        tr = ("Yazar ``we have seen the model fail in every single test we ran'' "
              "demiş ve şöyle sürdürmüştür.\n")
        assert (_bulgular(tr, en, "turkish_naturalness", "the model")
                or _bulgular(tr, en, "untranslated")
                or _bulgular(tr, en, "mixed_language_line"))


class TestBirinciSahis:
    DOLGU_EN = "The system is prepared in its ground state and then evolves.\n\n" * 40
    DOLGU_TR = "Sistem taban durumunda hazırlanır ve sonra zamanla evrilir.\n\n" * 40

    def test_kaynaktaki_birinci_sahis_sadakattir(self):
        en = self.DOLGU_EN + "That is, I want you to compute the pair of values.\n"
        tr = self.DOLGU_TR + "Yani sizden bu değer çiftini hesaplamanızı istiyorum.\n"
        assert _bulgular(tr, en, "first_person_academic") == []

    def test_kaynakta_yoksa_yakalanir(self):
        en = self.DOLGU_EN + "The pair of values is then computed in the last step.\n"
        tr = self.DOLGU_TR + "Son adımda bu değer çiftini hesaplamanızı istiyorum.\n"
        assert _bulgular(tr, en, "first_person_academic")

    def test_her_ifade_bir_bulguyu_dusurur(self):
        en = self.DOLGU_EN + "That is, I want you to compute the pair of values.\n"
        tr = (self.DOLGU_TR + "Yani sizden bu çifti hesaplamanızı istiyorum ve "
              "sonucun doğru olduğunu düşünüyorum.\n")
        assert _bulgular(tr, en, "first_person_academic", "1 occurrence")

    @pytest.mark.parametrize("cumle, sayi", [
        ("Part I will describe the method.", 0),
        ("Grades on the R and I tracks.", 0),
        ("I haven't done that.", 1),
        ("What would happen if I replace one of them?", 1),
    ])
    def test_ingilizce_zamir(self, cumle, sayi):
        qc = QCEngine()
        qc._src_ctx = qc._source_context(self.DOLGU_EN + cumle)
        assert len(qc._source_first_person_lines([cumle])) == sayi


class TestKucukAlarmlar:
    def test_birim_adi_unsuz_kumesi_degil(self):
        en = "Take 1 bohr = 0.529 Angstrom and solve the equations for the atom.\n"
        tr = "1 bohr = 0,529 angstrom alın ve atom için denklemleri çözün lütfen.\n"
        assert _bulgular(tr, en, "hallucination_pattern", "unsuz") == []
        bozuk = tr.replace("denklemleri", "dnklmlxri")
        assert _bulgular(bozuk, en, "hallucination_pattern", "unsuz")

    def test_metin_tabanli_alt_simge(self):
        dolgu = "Ara satır.\n" * 60      # satır penceresi (±5) kaysın
        en = "Consider the AdS$_{d+1}$ bulk of the model.\n" + dolgu
        tr = dolgu + "Modelin AdS$_{d+1}$ hacmini ele alın ve çözümü yazın.\n"
        assert _bulgular(tr, en, "broken_inline_math", "Standalone") == []
        kopuk = tr.replace("AdS$_{d+1}$", "x$_{d+1}$")
        assert _bulgular(kopuk, en, "broken_inline_math", "Standalone")

    def test_yabanci_umlaut_turkce_harf_kodu_degil(self):
        en = "See the paper by K\\\"ackell and by Schr\\\"oder on this topic.\n"
        assert _bulgular("Bu konuda K\\\"ackell makalesine bakın ve okuyun.\n", en,
                         "broken_latex_syntax", "Turkish char") == []
        assert _bulgular("Bu konuda g\\\"ozlem yapın ve sonucu yazın.\n", en,
                         "broken_latex_syntax", "Turkish char")
