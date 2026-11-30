# -*- coding: utf-8 -*-
"""Taranmış kitap OCR onarımları (10 Kasım 2026; BUG_CORPUS P8, P9, P15, P23).

Kanıt: JRD Kitap 1 (386 sayfa Rusça tarama). Çevrilmemiş çıkarım olduğu gibi
derlenince 12 yerde 32 TeX hatası veriyordu; 6.582 formül indisinden yalnız
64'ü Kiril okunmuştu; 19 denklem numarası formülün dışında kalmıştı.

- P9  : formül dışında kalan denklem numarası -> ``\\tag``
- P23 : derlemeyi kıran OCR matematiği (``matematik_bekci``)
- P8  : Latin/Yunan benzerine dönmüş Kiril indis (``kiril_indis``)
- P15 : matematiğe düşmüş düzyazı kısaltması ve alt şekil harfi

Bütün olgular SENTETİK metinle kurulur (aynı LaTeX yapısı, kitap metni yok).
"""
from __future__ import annotations

import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from latex_pipeline import kiril_indis as ki  # noqa: E402
from latex_pipeline import matematik_bekci as mb  # noqa: E402
from latex_pipeline.config import PipelineConfig  # noqa: E402
from latex_pipeline.converter import MarkdownToLatex  # noqa: E402


def _bos_pdf(tmp_path) -> str:
    """Metin katmanı olmayan tek sayfalık PDF (taranmış kitap yerine)."""
    import fitz  # PyMuPDF
    yol = tmp_path / "source_book.pdf"
    if not yol.exists():
        doc = fitz.open()
        doc.new_page()
        doc.save(str(yol))
        doc.close()
    return str(yol)


def _donustur(md: str, tmp_path, pdf: bool = True) -> str:
    """Markdown -> LaTeX. OCR onarımları yalnız PDF kaynağında çalışır;
    ``pdf=False`` EPUB yolunu (kaynak PDF yok) sınar."""
    config = PipelineConfig(
        input_pdf=_bos_pdf(tmp_path) if pdf else str(tmp_path / "yok.pdf"),
        output_dir=str(tmp_path), document_class="article", translate=False)
    return MarkdownToLatex(config).convert(md)


# ---------------------------------------------------------------------------
# P9: formül dışında kalan denklem numarası
# ---------------------------------------------------------------------------

class TestDenklemNumarasi:
    def test_noktalamali_numara_etikete_alinir(self, tmp_path):
        md = "Buradan\n\n$$a^2 = k R T$$\n, (2.35)\n\nSonraki paragraf.\n"
        out = _donustur(md, tmp_path)
        assert "\\tag{2.35}" in out
        assert "a^2 = k R T," in out
        assert ", (2.35)" not in out

    def test_nokta_denklemin_sonuna_gecer(self, tmp_path):
        out = _donustur("$$k > n > m$$\n. (2.98)\n\nDevam.\n", tmp_path)
        assert "k > n > m." in out and "\\tag{2.98}" in out

    def test_zaten_noktalamali_denkleme_ikinci_noktalama_eklenmez(self, tmp_path):
        out = _donustur("$$x = y,$$\n, (3.4)\n", tmp_path)
        assert "x = y,\n\\tag{3.4}" in out

    def test_yalniz_numaradan_olusan_goruntu_matematigi(self, tmp_path):
        md = "$$dx/dt = u - v,$$\n\n$$(7.8)$$\n\nya da başka biçimde.\n"
        out = _donustur(md, tmp_path)
        assert "\\tag{7.8}" in out
        assert "(7.8)\n\\]" not in out and out.count("(7.8)") == 0 or "\\tag{7.8}" in out
        assert "\\[\n(7.8)" not in out

    def test_satir_ici_matematik_olarak_gelmis_numarali_denklem(self, tmp_path):
        md = "Önce metin.\n\n  $f = 1/[2(a + b)].$  (9.29)\n\nSonra metin.\n"
        out = _donustur(md, tmp_path)
        assert "\\begin{equation*}\nf = 1/[2(a + b)].\n\\tag{9.29}\n\\end{equation*}" in out

    def test_satir_ici_noktalama_denkleme_gecer(self, tmp_path):
        out = _donustur("  $M = N + R T$ . (7.76)\n", tmp_path)
        assert "M = N + R T.\n\\tag{7.76}" in out

    def test_on_sozcuklu_satir_degismez(self, tmp_path):
        # Satırda matematikten önce metin var: numara metinde kalır (kayıp yok).
        out = _donustur("ya da  $pv = RT$ , (2.48)\n", tmp_path)
        assert "(2.48)" in out and "\\tag{2.48}" not in out

    def test_kiril_harf_ekli_numara(self, tmp_path):
        out = _donustur("$$a = b$$\n\n(2.71б)\n", tmp_path)
        assert "\\tag{2.71б}" in out

    def test_etiketli_denklemin_ardindaki_numara_kaybolmaz(self, tmp_path):
        # Eskiden numara satırı tüketilip basılmıyordu (sessiz kayıp).
        out = _donustur("$$a = b \\tag{1.1}$$\n\n(1.2)\n\nMetin.\n", tmp_path)
        assert "\\tag{1.1}" in out and "(1.2)" in out

    def test_islev_uygulamasi_numara_sayilmaz(self, tmp_path):
        out = _donustur("Değer  $f(2)$  olur.\n", tmp_path)
        assert "\\tag" not in out


# ---------------------------------------------------------------------------
# P23: matematik derlenebilirlik bekçisi
# ---------------------------------------------------------------------------

class TestBekciAdimlari:
    def test_kapanmamis_ayrac_kapatilir(self):
        assert mb.bolge_onar(r"I_{\chi") == (r"I_{\chi}", ["ayrac"])

    def test_fazla_kapanis_atilir(self):
        yeni, tur = mb.bolge_onar(r"\frac{a}{b} c \\ = d.}")
        assert yeni == r"\frac{a}{b} c \\ = d." and tur == ["ayrac"]

    def test_kapanis_etiketten_once_eklenir(self):
        yeni, _ = mb.bolge_onar(r"x = \sqrt{a + b \tag{4.2}")
        assert yeni == r"x = \sqrt{a + b} \tag{4.2}"

    def test_aralik_komutu_tekrari_daralir(self):
        yeni, tur = mb.bolge_onar("I=" + r"\!" * 30 + "x")
        assert yeni == r"I=\!x" and tur == ["tekrar"]

    def test_birkac_aralik_komutu_kalir(self):
        assert mb.bolge_onar(r"a\!\!\!b")[1] == []

    def test_buyuk_yunana_yapismis_harf_ayrilir(self):
        yeni, tur = mb.bolge_onar(r"(\Sigma J)_{\PiC}")
        assert yeni == r"(\Sigma J)_{\Pi C}" and tur == ["yunan_bitisik"]

    def test_bos_array_bolgesi_silinir(self):
        yeni, tur = mb.bolge_onar(r"\begin{array}{llllllllllll")
        assert yeni is None and "bos" in tur

    def test_icerikli_kapanmamis_ortam_kapatilir(self):
        yeni, tur = mb.bolge_onar(r"\begin{cases} a & b \\ c & d")
        assert yeni == r"\begin{cases} a & b \\ c & d\end{cases}" and tur == ["ortam"]

    def test_dar_array_tanimi_genisler(self):
        yeni, tur = mb.bolge_onar(r"\begin{array}{c c} & & & x \\ & y, & z\end{array}")
        assert yeni.startswith(r"\begin{array}{c ccc}") and tur == ["ortam"]

    def test_essiz_left_boyut_komutu_atilir(self):
        yeni, tur = mb.bolge_onar(r"A\left[\left(1 + x\right)e - B\left[y\right] = 0")
        assert tur == ["left_right"]
        assert yeni == r"A[\left(1 + x\right)e - B\left[y\right] = 0"

    def test_grup_icinde_essiz_left(self):
        yeni, tur = mb.bolge_onar(
            r"\left[ \sqrt{\left(a\right) \left| \left(b\right)} \right| \right]")
        assert tur == ["left_right"]
        assert yeni.count(r"\left") == yeni.count(r"\right")

    def test_essiz_left_nokta_tumuyle_atilir(self):
        yeni, _ = mb.bolge_onar(r"\left. x + y")
        assert yeni.strip() == "x + y"

    def test_dengeli_left_right_degismez(self):
        tex = r"a = \left. \frac{dx}{dt} \right|_{t=0} + \left(\frac{a}{b}\right)^2"
        assert mb.bolge_onar(tex) == (tex, [])

    def test_cift_alt_simge(self):
        yeni, tur = mb.bolge_onar(r"B_2O_3_{\text{x}}-2B")
        assert yeni == r"B_2O_3{}_{\text{x}}-2B" and tur == ["cift_simge"]

    def test_ic_ice_cift_alt_simge(self):
        yeni, _ = mb.bolge_onar(r"p_{B_2O_3_{\text{x}}}/q")
        assert yeni == r"p_{B_2O_3{}_{\text{x}}}/q"

    def test_cift_ust_simge(self):
        assert mb.bolge_onar("x^2^3")[0] == "x^2{}^3"

    @pytest.mark.parametrize("tex", [
        r"x_a^b + y'_c + \sum_{i=1}^{n} a_i^2",
        r"x^{a}_{b} + {x_1}_2 + a_\text{k}^2",
        r"\int_0^1 x_i^2 dx_1 \sum_{k}^{n}",
        r"T_{k}^{0}{}^{2}",
        r"\frac{a_1}{b_2}_3",
        r"{\rm kg}/{\rm m}^3",
    ])
    def test_gecerli_simgeler_degismez(self, tex):
        assert mb.bolge_onar(tex) == (tex, [])

    def test_gorunur_icerik_hic_degismez(self):
        ornekler = [
            r"I_{\chi", r"\frac{a}{b} c.}", r"B_2O_3_{x}",
            r"\left[ \sqrt{\left(a\right) \left| b} \right| \right]",
            r"m_{{}^{" + r"\!" * 20,
        ]
        for tex in ornekler:
            yeni, _ = mb.bolge_onar(tex)
            assert mb._kayipsiz_mi(tex, yeni), tex


class TestBekciMarkdown:
    def test_bolge_onarilir_ve_rapora_yazilir(self):
        md = "Önce.\n\nBurada  $I_{\\chi$  var.\n\nSonra.\n"
        out, rapor = mb.onar_raporlu(md)
        assert "$I_{\\chi}$" in out
        assert rapor.sayim() == {"ayrac": 1}
        assert rapor.kayitlar[0].satir == 3

    def test_bos_goruntu_matematigi_sinirlayiciyla_silinir(self):
        md = "Önce.\n\n$$\\begin{array}{cccccccc$$\n\nSonra.\n"
        out, rapor = mb.onar_raporlu(md)
        assert "array" not in out and "$" not in out
        assert "Önce." in out and "Sonra." in out
        assert rapor.kayitlar[0].sonra == ""

    def test_bos_satir_ici_matematik_silinir(self):
        out, _ = mb.onar_raporlu("Metin  $_{_{_{_{_{$  devam.\n")
        assert "$" not in out and "Metin" in out and "devam." in out

    def test_saglam_belge_aynen_doner(self):
        md = ("Giriş  $x_i^2 + \\frac{a}{b}$  ve\n\n"
              "$$\\int_0^1 f(x)\\,dx = \\left(\\sum_k a_k\\right)^2$$\n")
        out, rapor = mb.onar_raporlu(md)
        assert out is md and not rapor.kayitlar
        assert rapor.denetlenen == 2

    def test_kod_citi_icine_dokunulmaz(self):
        md = "```\nfiyat = $I_{x\n```\n"
        assert mb.onar_raporlu(md)[0] == md

    def test_donusturucuye_bagli(self, tmp_path):
        out = _donustur("Değer  $p_{B_2O_3_{\\text{x}}}$  olur.\n", tmp_path)
        assert "B_2O_3{}_{\\text{x}}" in out

    def test_epub_yolunda_calismaz(self, tmp_path):
        # Kaynak PDF yok (EPUB): OCR onarımlarının hiçbiri çalışmaz.
        md = KIRIL_GOVDE + "\n\nТогда  $p_{\\kappa}$  и  " + "ab cd " * 12 + "\n"
        out = _donustur(md, tmp_path, pdf=False)
        assert "p_{\\kappa}" in out and out.count("ab cd") == 12
        assert not (tmp_path / ocr_rapor.DOSYA_ADI).exists()

    def test_pdf_yolunda_rapor_yazilir(self, tmp_path):
        md = KIRIL_GOVDE + "\n\nТогда  $p_{\\kappa}$  и  $I_{x$ .\n"
        _donustur(md, tmp_path)
        ozet = ocr_rapor.ozet_oku(str(tmp_path))
        assert ozet.get("indis_onarilan") == 1 and ozet.get("bozuk_matematik") == 1


# ---------------------------------------------------------------------------
# P8: Kiril indis onarımı
# ---------------------------------------------------------------------------

SOZLUK = set(ki.KISALTMALAR)


class TestIndisCoz:
    @pytest.mark.parametrize("ocr, beklenen", [
        (r"\kappa", r"\text{к}"),
        (r"\Phi", r"\text{ф}"),
        (r"\phi", r"\text{ф}"),
        (r"\pi", r"\text{п}"),
        (r"\rm k", r"\text{к}"),
        (r"\rm K", r"\text{к}"),
        (r"\rm H", r"\text{н}"),
        (r"\text{H}", r"\text{н}"),
        (r"\rm n", r"\text{п}"),
        (r"\rm T", r"\text{т}"),
        (r"\rm kp", r"\text{кр}"),
        (r"\kappa p", r"\text{кр}"),
        (r"KP", r"\text{кр}"),
        (r"\text{kp}", r"\text{кр}"),
        (r"\rm BX", r"\text{вх}"),
        (r"\rm bx", r"\text{вх}"),
        (r"\text{BX}", r"\text{вх}"),
        (r"\rm H3", r"\text{из}"),
        (r"\text{H}3", r"\text{из}"),
        (r"\text{M3}", r"\text{из}"),
        (r"\rm np", r"\text{пр}"),
        (r"\rm Tp", r"\text{тр}"),
        (r"ck", r"\text{ск}"),
        (r"\rm cr", r"\text{ст}"),
        (r"ras", r"\text{газ}"),
        (r"\Pi C", r"\text{ПС}"),
        (r"\text{nuc}", r"\text{дис}"),
        (r"\scriptscriptstyle \rm H", r"\text{н}"),
    ])
    def test_benzer_bicim_kirile_doner(self, ocr, beklenen):
        assert ki.indis_coz(ocr, SOZLUK) == beklenen

    @pytest.mark.parametrize("ocr, beklenen", [
        (r"\kappa 0", r"\text{к}0"),
        (r"a\kappa", r"a\text{к}"),
        (r"\kappa p i", r"\text{кр}i"),
        (r"3\pi", r"3\text{п}"),
        (r"\pi i", r"\text{п}i"),
    ])
    def test_karma_indiste_yalniz_kiril_kisim_doner(self, ocr, beklenen):
        assert ki.indis_coz(ocr, SOZLUK) == beklenen

    @pytest.mark.parametrize("ocr, beklenen", [
        (r"\pi,\tau", r"\text{п,т}"),
        (r"\rm BX,o", r"\text{вх,о}"),
        (r"y.\pi", r"\text{у.п}"),
        (r"\kappa, H", r"\text{к,н}"),
    ])
    def test_bilesik_kisaltma(self, ocr, beklenen):
        assert ki.indis_coz(ocr, SOZLUK) == beklenen

    @pytest.mark.parametrize("ocr", [
        "i", "a", "p", "n", "r", "k", "x", "0", "12", "max", r"\max",
        r"\rm max", r"\text{min}", r"\rm opt", r"\rm CO", "co", "cp",
        r"\rm a", r"\rm p", r"\alpha", r"\Sigma", r"\infty", "ij", "xy",
        r"\kappa+1", r"\kappa-1", r"\kappa=0", r"i=1", r"H_2O", r"\text{кр}",
        r"\text{вх.о}",
    ])
    def test_gercek_indise_dokunulmaz(self, ocr):
        assert ki.indis_coz(ocr, SOZLUK) is None

    def test_belirsiz_okunus_cozulmez(self):
        # "rp": гр (группа) da тр (трение) da olabilir.
        assert ki.indis_coz("rp", SOZLUK) is None

    def test_dik_kiril_metin_yazi_tipine_alinir(self):
        # \rm ile Kiril matematik yazı tipinde boş kutu basar.
        assert ki.indis_coz(r"\rm дис", SOZLUK) == r"\text{дис}"
        assert ki.indis_coz(r"\mathrm{внут}", SOZLUK) == r"\text{внут}"

    def test_kitabin_kendi_kisaltmasi_sozluge_girer(self):
        md = "Величины  $a_{\\text{жбк}}$  и  $b_{\\text{жбк}}$  заданы.\n"
        assert "жбк" in ki.kitap_kisaltmalari(md)

    def test_cozulemeyen_rapora_yazilir(self):
        rapor = ki.IndisRaporu()
        assert ki.indis_coz(r"\rm qw", SOZLUK, rapor) is None
        assert rapor.cozulemeyen == {"qw": 1}


KIRIL_GOVDE = (
    "Давление в камере обозначим через величину, зависящую от режима работы "
    "двигателя и условий на входе в сопло. Температура газа на срезе сопла "
    "определяется степенью расширения и свойствами продуктов сгорания. "
    "Расход топлива через форсунки зависит от перепада давления и площади "
    "проходного сечения. Скорость истечения растет с увеличением температуры "
    "в камере и уменьшением молекулярной массы газа. ")


class TestIndisMarkdown:
    def test_kiril_belgede_indis_onarilir(self):
        md = KIRIL_GOVDE + "\n\nТогда  $p_{\\kappa} = p_{\\rm kp} F_{\\rm BX}$  и\n\n" \
            "$$w_{\\kappa p} = a_\\kappa \\sqrt{T_{\\rm H}} \\tag{1.1}$$\n"
        out, rapor = ki.onar_raporlu(md)
        assert rapor.uygulandi
        assert "$p_{\\text{к}} = p_{\\text{кр}} F_{\\text{вх}}$" in out
        assert "w_{\\text{кр}} = a_{\\text{к}} \\sqrt{T_{\\text{н}}} \\tag{1.1}" in out
        assert rapor.toplam == 6

    def test_latin_belgede_hicbir_sey_degismez(self):
        md = ("The pressure in the chamber depends on the operating regime of "
              "the engine and on the inlet conditions of the nozzle. " * 4
              + "\n\nThen  $p_{\\kappa} = p_{\\rm kp}$  holds.\n")
        out, rapor = ki.onar_raporlu(md)
        assert out == md and not rapor.uygulandi and rapor.toplam == 0

    def test_kisa_parcada_karar_verilmez(self):
        md = "Тогда  $p_{\\kappa}$.\n"
        assert ki.onar_raporlu(md)[0] == md

    def test_taban_konumundaki_yunan_kalir(self):
        md = KIRIL_GOVDE + "\n\nПоказатель  $\\kappa = c_p/c_v$  и  $\\pi(\\lambda)$,  $\\Phi(T)$.\n"
        out, _ = ki.onar_raporlu(md)
        assert "$\\kappa = c_p/c_v$" in out and "$\\pi(\\lambda)$" in out
        assert "$\\Phi(T)$" in out

    def test_ust_simgeye_dokunulmaz(self):
        md = KIRIL_GOVDE + "\n\nЗдесь  $x^{\\kappa}$  и  $T^{\\rm H}$.\n"
        out, _ = ki.onar_raporlu(md)
        assert "$x^{\\kappa}$" in out and "$T^{\\rm H}$" in out

    def test_kitap_ici_tutarlilik(self):
        # p_{\text{п}} üç kez çözüldü: aynı tabandaki "p_n" de odur;
        # başka tabandaki "x_n" değildir.
        md = (KIRIL_GOVDE + "\n\n"
              + "Величины  $p_{\\pi}$ ,  $p_{\\pi}$ ,  $p_{\\rm n}$  и  $p_n$ ,  $x_n$ .\n")
        out, rapor = ki.onar_raporlu(md)
        assert out.count("p_{\\text{п}}") == 4
        assert "$x_n$" in out
        assert rapor.tutarlilik == 1

    def test_tutarlilik_esigin_altinda_calismaz(self):
        md = KIRIL_GOVDE + "\n\nВеличины  $p_{\\pi}$  и  $p_n$ .\n"
        out, rapor = ki.onar_raporlu(md)
        assert "$p_n$" in out and rapor.tutarlilik == 0

    def test_harf_sayisi_korunur(self):
        md = KIRIL_GOVDE + "\n\n$$F_{\\kappa p} + m_{\\rm H3} + q_{\\pi,\\tau} = 0$$\n"
        out, _ = ki.onar_raporlu(md)
        assert "F_{\\text{кр}} + m_{\\text{из}} + q_{\\text{п,т}} = 0" in out

    def test_donusturucuye_bagli(self, tmp_path):
        md = KIRIL_GOVDE + "\n\nТогда  $p_{\\kappa}$  задано.\n"
        assert "p_{\\text{к}}" in _donustur(md, tmp_path)

    def test_hata_boru_hattini_durdurmaz(self, monkeypatch):
        def patla(*_a, **_k):
            raise RuntimeError("deneme")
        monkeypatch.setattr(ki, "onar_raporlu", patla)
        out, rapor = ki.onar_raporlu_guvenli("metin $x_{\\kappa}$")
        assert out == "metin $x_{\\kappa}$" and rapor.toplam == 0


# ---------------------------------------------------------------------------
# P15: matematiğe düşmüş düzyazı
# ---------------------------------------------------------------------------

class TestDuzyaziKisaltma:
    GOVDE = KIRIL_GOVDE + ("Состав ПС определяют расчетом. " * 6)

    def test_buyuk_harfli_kisaltma_duz_metne_doner(self):
        md = self.GOVDE + "\n\nДля смеси  $\\Pi C$  вычисляют энтальпию.\n"
        out, rapor = ki.onar_raporlu(md)
        assert "Для смеси  ПС  вычисляют" in out
        assert rapor.duzyazi == {"ПС": 1}

    def test_sarmalli_kisaltma(self):
        md = self.GOVDE + "\n\nПоток в  $\\Gamma\\Gamma$  и в  $K\\mathbb{C}$  разный.\n"
        out, rapor = ki.onar_raporlu(md)
        assert "в  ГГ  и в  КС  разный" in out
        assert rapor.duzyazi == {"ГГ": 1, "КС": 1}

    def test_kisaltma_olmayan_carpim_kalir(self):
        md = self.GOVDE + "\n\nПроизведение  $AB$  и  $\\Pi K$  задано.\n"
        out, _ = ki.onar_raporlu(md)
        assert "$AB$" in out and "$\\Pi K$" in out

    def test_tek_harf_kalir(self):
        md = self.GOVDE + "\n\nВеличина  $\\Pi$  и  $C$  заданы.\n"
        out, _ = ki.onar_raporlu(md)
        assert "$\\Pi$" in out and "$C$" in out

    def test_alt_sekil_harfi(self):
        md = self.GOVDE + ("\n\nКак видно (рис. 9.6,  $\\delta$ ) и (рис. 8.2, "
                           "$\\epsilon$ ), а также рис. 3.1,  $\\partial$ .\n")
        out, rapor = ki.onar_raporlu(md)
        assert "(рис. 9.6,  б )" in out and "(рис. 8.2, в )" in out
        assert "рис. 3.1,  д ." in out
        assert rapor.sekil_harfi == 3

    def test_sekil_gondermesi_disindaki_delta_kalir(self):
        md = self.GOVDE + "\n\nТолщина  $\\delta$  слоя мала.\n"
        assert "$\\delta$" in ki.onar_raporlu(md)[0]


# ---------------------------------------------------------------------------
# P14: harf ekli denklem etiketi
# ---------------------------------------------------------------------------

def _etiketli(*numaralar: str) -> str:
    return "\n\n".join("\\begin{equation*}\na = b\n\\tag{%s}\n\\end{equation*}" % n
                       for n in numaralar)


class TestEtiketHarfi:
    def test_kiril_dizi(self):
        govde = _etiketli("2.70", "2.71a", "2.716", "2.72")
        out, esleme = ki.etiket_harfi_onar(govde, kiril=True)
        assert esleme == {"2.716": "2.71б"}
        assert "\\tag{2.71б}" in out and "\\tag{2.72}" in out

    def test_dizi_surer(self):
        govde = _etiketli("7.25a", "7.256", "7.25B", "7.25r", "7.26")
        out, esleme = ki.etiket_harfi_onar(govde, kiril=True)
        assert esleme == {"7.256": "7.25б", "7.25B": "7.25в", "7.25r": "7.25г"}
        assert out.count("\\tag{7.25") == 4

    def test_latin_belgede_latin_harf(self):
        out, esleme = ki.etiket_harfi_onar(_etiketli("3.4a", "3.46", "3.5"), kiril=False)
        assert esleme == {"3.46": "3.4b"} and "\\tag{3.4b}" in out

    def test_gercek_numara_degismez(self):
        # Önceki etiket harfli değil: 2.716 gerçek bir numara olabilir.
        govde = _etiketli("2.715", "2.716", "2.717")
        assert ki.etiket_harfi_onar(govde, kiril=True) == (govde, {})

    def test_araya_baska_etiket_girerse_degismez(self):
        govde = _etiketli("2.71a", "2.72", "2.716")
        assert ki.etiket_harfi_onar(govde, kiril=True)[1] == {}

    def test_duzyazi_gondermesi_de_duzelir(self):
        govde = _etiketli("6.14a", "6.146") + "\n\nФормула (6.146) и (6.14a) верны.\n"
        out, _ = ki.etiket_harfi_onar(govde, kiril=True)
        assert "Формула (6.14б) и (6.14a) верны." in out

    def test_ayni_numarali_gercek_etiket_varsa_gonderme_kalir(self):
        govde = (_etiketli("7.7a", "7.76") + "\n\nСм. (7.76).\n\n"
                 + _etiketli("7.75", "7.76"))
        out, esleme = ki.etiket_harfi_onar(govde, kiril=True)
        assert esleme == {"7.76": "7.7б"}
        assert "См. (7.76)." in out
        assert out.count("\\tag{7.76}") == 1

    def test_donusturucuye_bagli(self, tmp_path):
        md = KIRIL_GOVDE + "\n\n$$a = b \\tag{2.71a}$$\n\n$$c = d$$\n\n (2.716)\n\nДалее.\n"
        out = _donustur(md, tmp_path)
        assert "\\tag{2.71б}" in out and "2.716" not in out


# ---------------------------------------------------------------------------
# P17 / P19: OCR çöpü ve çift yazım
# ---------------------------------------------------------------------------

from latex_pipeline import ocr_cop as oc  # noqa: E402
from latex_pipeline import ocr_rapor  # noqa: E402


class TestOcrCop:
    def test_sozcuk_dongusu_teke_iner(self):
        md = "Başlık: " + "of the control " * 40 + "son.\n"
        out, rapor = oc.ayikla_raporlu(md)
        assert out == "Başlık: of the control son.\n"
        k = rapor.kayitlar[0]
        assert (k.tur, k.tekrar, k.satir) == ("sozcuk_dongusu", 40, 1)
        assert k.silinen_karakter == len(md) - len(out)

    def test_tek_sozcuk_dongusu(self):
        out, _ = oc.ayikla_raporlu("| San San San San San San San San San San |\n")
        assert out == "| San |\n"

    def test_esigin_altindaki_yineleme_kalir(self):
        md = "ha ha ha ha ha ha ha dedi.\n"          # 7 kez
        assert oc.ayikla_raporlu(md)[0] == md

    def test_tablo_hucreleri_dongu_sayilmaz(self):
        md = "| a | a | a | a | a | a | a | a | a | a |\n"
        assert oc.ayikla_raporlu(md)[0] == md

    def test_rakam_dizisi_dongu_sayilmaz(self):
        md = "Değerler: " + "0,5 " * 12 + "\n"
        assert oc.ayikla_raporlu(md)[0] == md

    def test_matematik_dongusu(self):
        md = "| Lejant | " + "$I_{x}$ " * 30 + "|\n"
        out, rapor = oc.ayikla_raporlu(md)
        assert out.count("$I_{x}$") == 1
        assert rapor.sayim() == {"matematik_dongusu": 1}

    def test_farkli_matematikler_kalir(self):
        md = "Sıra: " + " ".join("$a_{%d}$" % i for i in range(12)) + "\n"
        assert oc.ayikla_raporlu(md)[0] == md

    def test_tek_tuk_yabanci_yazi_silinir(self):
        out, rapor = oc.ayikla_raporlu("| 軍 | 11,5 | 月41 |\n")
        assert out == "|  | 11,5 | 41 |\n"
        assert rapor.sayim() == {"yabanci_yazi": 2}

    def test_yabanci_dildeki_belgeye_dokunulmaz(self):
        md = "これは日本語の文章です。" * 10 + "\n"
        assert oc.ayikla_raporlu(md)[0] == md

    def test_kod_citi_icine_dokunulmaz(self):
        md = "```\n" + "x = x " * 20 + "\n```\n"
        assert oc.ayikla_raporlu(md)[0] == md

    def test_blok_sinirinda_cift_yazim(self):
        kuyruk = "Bu formül momentum denkleminden de elde edilebilir"
        md = ("Önceki cümle burada biter. " + kuyruk + "\n\n"
              + kuyruk + " ve sonraki bölümde kullanılır.\n")
        out, rapor = oc.ayikla_raporlu(md)
        assert out.count(kuyruk) == 1
        assert out.startswith("Önceki cümle burada biter.\n\n" + kuyruk)
        assert rapor.sayim() == {"cift_yazim": 1}

    def test_tamamlanmis_cumle_cift_yazim_sayilmaz(self):
        cumle = "Bu formül momentum denkleminden de elde edilebilir bir sonuçtur."
        md = "Giriş. " + cumle + "\n\n" + cumle + " Devam eder.\n"
        assert oc.ayikla_raporlu(md)[0] == md

    def test_kisa_ortak_parca_cift_yazim_sayilmaz(self):
        md = "Sonuç olarak görülür ki\n\nki bu değer sabittir ve değişmez kalır.\n"
        assert oc.ayikla_raporlu(md)[0] == md

    def test_satir_ici_cift_yazim(self):
        parca = "d harfi hesap yüksekliğine karşılık gelen büyük yükseklik oranını gösterir "
        out, rapor = oc.ayikla_raporlu("Açıklama: " + parca + parca + "son.\n")
        assert out == "Açıklama: " + parca + "son.\n"
        assert rapor.kayitlar[0].tur == "cift_yazim"

    def test_satir_ici_tam_cumle_yinelemesi_kalir(self):
        cumle = "Gemi limandan ayrıldı ve bir daha hiç geri dönmedi o kıyılara. "
        md = "Nakarat: " + cumle + cumle + "\n"
        assert oc.ayikla_raporlu(md)[0] == md

    def test_alinti_ve_tablo_satirinda_cift_yazim_aranmaz(self):
        govde = "Bu uzun alıntı cümlesi iki biçimde art arda yazılmış olabilir ama"
        md = "> " + govde + "\n\n" + govde + " kaynakta böyledir.\n"
        assert oc.ayikla_raporlu(md)[0] == md

    def test_temiz_belge_aynen_doner(self):
        md = "Birinci paragraf.\n\nİkinci paragraf  $x_1$  ile.\n"
        out, rapor = oc.ayikla_raporlu(md)
        assert out is md and not rapor.kayitlar


class TestOcrRapor:
    def test_onarim_yoksa_dosya_yazilmaz_ve_bayat_silinir(self, tmp_path):
        (tmp_path / ocr_rapor.DOSYA_ADI).write_text("{}", encoding="utf-8")
        assert ocr_rapor.yaz(str(tmp_path), cop=oc.CopRaporu()) is None
        assert not (tmp_path / ocr_rapor.DOSYA_ADI).exists()
        assert ocr_rapor.ozet_oku(str(tmp_path)) == {}

    def test_rapor_yazilir_ve_ozet_okunur(self, tmp_path):
        _, cop = oc.ayikla_raporlu("x " + "ab cd " * 20 + "\n")
        _, bekci = mb.onar_raporlu("Değer  $I_{x$  olur.\n")
        _, indis = ki.onar_raporlu(KIRIL_GOVDE + "\n\n$p_{\\kappa}$ и $q_{\\rm qw}$\n")
        yol = ocr_rapor.yaz(str(tmp_path), cop=cop, indis=indis, bekci=bekci,
                            etiket={"2.716": "2.71б"})
        assert yol and Path(yol).name == "ocr_onarim.json"
        ozet = ocr_rapor.ozet_oku(str(tmp_path))
        assert ozet["cop_yer"] == 1 and ozet["bozuk_matematik"] == 1
        assert ozet["indis_onarilan"] == 1 and ozet["indis_cozulemeyen"] == 1
        assert ozet["denklem_etiketi"] == 1
        cumle = ocr_rapor.ozet_cumlesi(ozet)
        assert "1 Kiril formül indisi onarıldı" in cumle and "1 indis çözülemedi" in cumle

    def test_klasor_yoksa_sessizce_gecer(self, tmp_path):
        assert ocr_rapor.yaz(str(tmp_path / "yok"), cop=oc.CopRaporu()) is None
        assert ocr_rapor.yaz(None) is None
        assert ocr_rapor.ozet_cumlesi({}) == ""


# ---------------------------------------------------------------------------
# D1: başlıkta ASCII dışı harfli matematik
# ---------------------------------------------------------------------------

from latex_pipeline.sanitizer import LatexSanitizer, SanitizeReport  # noqa: E402


class TestBaslikMatematigi:
    def _uygula(self, govde: str):
        rapor = SanitizeReport()
        return LatexSanitizer(manual_translation=True)._protect_heading_math(
            govde, rapor), rapor

    def test_kiril_indisli_matematik_sarilir(self):
        govde = "\\section{Gecikme $\\tau_{\\text{п}}$ ve basınç}\n\nMetin $\\tau_{\\text{п}}$.\n"
        out, rapor = self._uygula(govde)
        assert "\\section{Gecikme \\texorpdfstring{$\\tau_{\\text{п}}$}{τп} ve basınç}" in out
        assert "Metin $\\tau_{\\text{п}}$." in out          # gövdeye dokunulmaz
        assert any("texorpdfstring (1x)" in d for d in rapor.details)

    def test_turkce_harfli_text_sarilir(self):
        out, _ = self._uygula("\\subsection{Debi $q_{\\text{çıkış}}$}\n")
        assert "\\texorpdfstring{$q_{\\text{çıkış}}$}{qçıkış}" in out

    def test_ascii_matematik_degismez(self):
        govde = "\\section{Oran $\\frac{a}{b}$ ve $x^2$}\n"
        assert self._uygula(govde)[0] == govde

    def test_kisa_ve_tam_baslik_ikisi_de(self):
        out, _ = self._uygula("\\chapter[Kısa $q_{\\text{ş}}$]{Tam $q_{\\text{ş}}$ başlık}\n")
        assert out.count("\\texorpdfstring{$q_{\\text{ş}}$}{qş}") == 2

    def test_zaten_sarili_yeniden_sarilmaz(self):
        govde = "\\section{Açı \\texorpdfstring{$\\alpha_{\\text{й}}$}{αй}}\n"
        assert self._uygula(govde)[0] == govde

    def test_idempotent(self):
        out, _ = self._uygula("\\section{Süre $\\tau_{\\text{п}}$}\n")
        assert self._uygula(out)[0] == out

    def test_duz_metin_karsiligi(self):
        f = LatexSanitizer._heading_math_plain
        assert f("\\tau_{\\text{п}}") == "τп"
        assert f("\\frac{a}{\\text{б}}") == "a/б"
        assert f("p_{\\text{к}} \\leq 2") == "pк ≤ 2"


# ---------------------------------------------------------------------------
# D4 / D5: QC yanlış alarmları; D2 / D3: şablon
# ---------------------------------------------------------------------------

from latex_pipeline.qc_engine import QCEngine, QCReport  # noqa: E402


def _etiket_sorunlari(kaynak: str, ceviri: str) -> list:
    rapor = QCReport()
    QCEngine()._check_formula_integrity(
        ceviri, kaynak, ceviri.split("\n"), kaynak.split("\n"), rapor)
    return [i.message for i in rapor.issues if "equation tags" in i.message]


class TestQcEtiket:
    def test_harf_eki_alfabesi_fark_sayilmaz(self):
        kaynak = _etiketli("2.70", "2.71a", "2.71б", "2.72")
        ceviri = _etiketli("2.70", "2.71a", "2.71b", "2.72")
        assert _etiket_sorunlari(kaynak, ceviri) == []

    def test_dusen_harfli_etiket_yakalanir(self):
        kaynak = _etiketli("2.70", "2.71a", "2.71б", "2.72")
        ceviri = _etiketli("2.70", "2.71a", "2.72")
        sorun = _etiket_sorunlari(kaynak, ceviri)
        assert len(sorun) == 1 and "Missing" in sorun[0] and "2.71" in sorun[0]

    def test_dusen_duz_etiket_yakalanir(self):
        sorun = _etiket_sorunlari(_etiketli("1.1", "1.2"), _etiketli("1.1"))
        assert len(sorun) == 1 and "1.2" in sorun[0]

    def test_fazla_etiket_yakalanir(self):
        sorun = _etiket_sorunlari(_etiketli("1.1"), _etiketli("1.1", "1.3"))
        assert len(sorun) == 1 and "Extra" in sorun[0] and "1.3" in sorun[0]


class TestQcGoruntuMatematigi:
    def test_cok_satirli_blok_satirlari(self):
        satirlar = ["Metin.", "\\[", "i \\operatorname{tg} \\omega + \\frac{k+1}{2}",
                    "\\]", "Sonra.", "\\begin{equation*}", "a = b", "\\tag{1}",
                    "\\end{equation*}", "\\[ x = y \\]", "\\[", "kapanmayan"]
        assert QCEngine._find_display_math_lines(satirlar) == {2, 3, 4, 6, 7, 8, 9}

    def test_uzun_matematik_satiri_cevrilmemis_sayilmaz(self):
        # İndisteki "a" ve "i" İngilizce sözcük sanılıyordu (sentetik formül):
        # eskiden "Untranslated English paragraph" (CRITICAL).
        uzun = ("i \\sin \\omega \\rho_{a} + \\frac{\\rho_{l}}{g \\rho_{a}} \\sin \\omega \\rho_{a} \\cos \\omega \\rho_{a} "
                "+ \\frac{q+1}{2} N + i \\frac{q+1}{2} N \\frac{\\rho_{l}}{g \\rho_{a}} \\cos \\omega \\rho_{a} "
                "- \\frac{\\rho_{l}}{g \\rho_{a}} \\sin \\omega \\rho_{a} \\cos \\omega \\rho_{a} + i \\rho_{a} +")
        ceviri = "Türkçe bir giriş cümlesi burada yer alır.\n\n\\[\n" + uzun + "\n\\]\n\nSonuç böyledir.\n"
        rapor = QCReport()
        QCEngine()._check_untranslated_blocks(ceviri, ceviri.split("\n"), rapor)
        assert [i for i in rapor.issues if i.check_name == "untranslated"] == []

    def test_duzeltme_olmadan_yanlis_alarm_veriyordu(self, monkeypatch):
        # Aynı girdi, blok satırları atlanmazsa CRITICAL üretir: test girdisi
        # hatayı gerçekten kapsıyor.
        uzun = ("i \\sin \\omega \\rho_{a} + \\frac{\\rho_{l}}{g \\rho_{a}} \\sin \\omega \\rho_{a} \\cos \\omega \\rho_{a} "
                "+ \\frac{q+1}{2} N + i \\frac{q+1}{2} N \\frac{\\rho_{l}}{g \\rho_{a}} \\cos \\omega \\rho_{a} "
                "- \\frac{\\rho_{l}}{g \\rho_{a}} \\sin \\omega \\rho_{a} \\cos \\omega \\rho_{a} + i \\rho_{a} +")
        ceviri = "Türkçe bir giriş cümlesi burada yer alır.\n\n\\[\n" + uzun + "\n\\]\n\nSonuç böyledir.\n"
        monkeypatch.setattr(QCEngine, "_find_display_math_lines",
                            classmethod(lambda cls, satirlar: set()))
        rapor = QCReport()
        QCEngine()._check_untranslated_blocks(ceviri, ceviri.split("\n"), rapor)
        assert [i.severity for i in rapor.issues
                if i.check_name == "untranslated"] == ["critical"]


class TestSablon:
    SABLON = (Path(__file__).resolve().parent.parent / "latex_pipeline"
              / "templates" / "turkish_book.tex").read_text(encoding="utf-8")

    def test_genis_tablo_yan_yatirma_kurali(self):
        assert "\\newcommand{\\kcfitdondur}{1.6}" in self.SABLON
        assert "\\rotatebox{90}{\\usebox{\\kctableyanbox}}" in self.SABLON

    def test_ust_bilgi_tasma_kurali(self):
        assert "\\g@addto@macro\\ps@headings" in self.SABLON
        assert "\\kc@ustolc{\\MakeUppercase{\\@chapapp\\ \\thechapter.\\ #1}}" in self.SABLON
