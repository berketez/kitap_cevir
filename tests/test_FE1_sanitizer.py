"""Derleme öncesi temizlik katmanının (sanitizer) sessiz kayıp ve bozulma
düzeltmeleri.

Bütün girdiler SENTETİKTİR (kitap metni kopyalanmaz). Her sınıf bir kuralın
asıl hedefini (Marker / model artığı) hâlâ yakaladığını ve gerçek içeriği
artık silmediğini birlikte sınar.
"""

from __future__ import annotations

import re

from latex_pipeline.sanitizer import LatexSanitizer, SanitizeReport


def _san(manual: bool = True) -> LatexSanitizer:
    return LatexSanitizer(manual_translation=manual)


# ===========================================================================
# Taşan display denklemi bölücü matris / dizi ortamının içine girmez
# ===========================================================================

# Geniş girişli 3x3 matris (girişler genel trigonometrik ifadeler; satıra
# sığmaz). Satır sayısı ve sütun sayısı bölmeden sonra değişmemeli.
_GENIS_GIRIS = (r"\cos\theta\cos\phi - \sin\theta\sin\phi\cos\psi",
                r"-\cos\theta\sin\phi - \sin\theta\cos\phi\cos\psi",
                r"\sin\theta\sin\psi")
_GENIS_MATRIS = (
    r"\begin{bmatrix} " + " & ".join(_GENIS_GIRIS) + r" \\ "
    + " & ".join(_GENIS_GIRIS[::-1]) + r" \\ "
    + r"\sin\phi\sin\psi & \cos\phi\sin\psi & \cos\psi \end{bmatrix}"
)


def _matris_govdeleri(tex: str) -> list[str]:
    return re.findall(r"\\begin\{([bpv]?matrix|array)\}(.*?)\\end\{\1\}",
                      tex, re.S)


def _satir_sutun(govde: str) -> tuple[int, list[int]]:
    satirlar = [s for s in govde.split("\\\\")]
    return len(satirlar), [s.count("&") for s in satirlar]


class TestMatrisIcindenBolunmez:
    def test_genis_matris_satir_sayisi_degismez(self):
        body = ("Metin.\n\n\\[\n\\mathbf{M} = " + _GENIS_MATRIS
                + "\n\\]\n\nSonraki paragraf.\n")
        out = _san()._wrap_overfull_displaymath(body, SanitizeReport())
        once = _matris_govdeleri(body)
        sonra = _matris_govdeleri(out)
        assert len(sonra) == len(once) == 1
        assert _satir_sutun(sonra[0][1]) == _satir_sutun(once[0][1])
        # Bölünemeyen (taşan parça matrisin kendisi) denklem olduğu gibi
        # kalır: tek başına "M" satırı ve sağa yaslı taşan matris yerine.
        assert out == body

    def test_matris_disindaki_islecten_bolme_surer(self):
        terimler = " + ".join(f"a_{{{i}}} b_{{{i}}} c_{{{i}}} d_{{{i}}}"
                              for i in range(1, 15))
        kucuk = r"\begin{pmatrix} x - y \\ y + z \end{pmatrix}"
        body = f"\\[\nF = {terimler} + {kucuk} - {terimler}\n\\]\n"
        out = _san()._wrap_overfull_displaymath(body, SanitizeReport())
        assert "\\begin{multline*}" in out
        sonra = _matris_govdeleri(out)
        assert len(sonra) == 1
        assert _satir_sutun(sonra[0][1]) == (2, [0, 0])

    def test_split_at_operators_ortam_icini_aday_saymaz(self):
        san = _san()
        math = "x = " + _GENIS_MATRIS
        out = san._split_at_operators(math)
        if out is not None:
            for _, govde in _matris_govdeleri(out):
                assert _satir_sutun(govde)[0] == 3

    def test_qquad_ortam_icinde_bolunmez(self):
        san = _san()
        math = (r"\begin{array}{c} a \quad b \\ c \end{array} = u "
                r"\qquad x = 1")
        parts = san._split_top_level(math, san._QQUAD_SEP_RE)
        assert len(parts) == 2
        assert parts[0].startswith(r"\begin{array}{c} a \quad b")

    def test_hizalama_isareti_ortam_icine_girmez(self):
        math = r"\begin{array}{c} a = b \end{array} = c"
        pos = LatexSanitizer._first_toplevel_eq(math)
        assert pos == math.rindex("=")


# ===========================================================================
# Başlığı yalnız bölüm etiketi olan bölüm ("Bölüm 1") silinmez
# ===========================================================================

def _paragraf(n: int) -> str:
    return (f"Sahne {n}: yaşlı bekçi kıyı boyunca yürüdü ve uzaklaşan "
            "gemileri izledi.")


class TestEtiketBolumBasligi:
    def test_yalniz_etiketli_bolumler_kalir(self):
        from latex_pipeline.sanitizer import apply_chapter_label_rules
        body = "".join(f"\\chapter{{Bölüm {b}}}\n\n{_paragraf(b)}\n\n"
                       for b in range(1, 4))
        assert apply_chapter_label_rules(body) == body
        out, _ = _san().sanitize(body)
        assert re.findall(r"\\chapter\{([^}]*)\}", out) == [
            "Bölüm 1", "Bölüm 2", "Bölüm 3"]

    def test_etiket_ardindan_section_gelirse_kalir(self):
        from latex_pipeline.sanitizer import apply_chapter_label_rules
        body = ("\\chapter{Chapter 4}\n\n\\section{Giriş}\n\n"
                + _paragraf(1) + "\n")
        assert apply_chapter_label_rules(body) == body

    def test_marker_bos_etiket_ve_gercek_baslik_tek_baslik(self):
        from latex_pipeline.sanitizer import apply_chapter_label_rules
        body = ("\\chapter{Chapter 2}\n\n\\chapter{Hareketin Çözümlemesi}\n\n"
                + _paragraf(1) + "\n")
        out = apply_chapter_label_rules(body)
        assert "Chapter 2" not in out
        assert "\\chapter{Hareketin Çözümlemesi}" in out

    def test_art_arda_etiketler_ve_gercek_baslik_idempotent(self):
        from latex_pipeline.sanitizer import apply_chapter_label_rules
        body = ("\\chapter{Bölüm 1}\n\\chapter{Bölüm 2}\n\n"
                "\\chapter{Gerçek Başlık}\n\n" + _paragraf(1) + "\n")
        once = apply_chapter_label_rules(body)
        assert "Bölüm 1" not in once and "Bölüm 2" not in once
        assert apply_chapter_label_rules(once) == once

    def test_art_arda_etiketler_govdeyle_bitince_korunur_idempotent(self):
        from latex_pipeline.sanitizer import apply_chapter_label_rules
        body = ("\\chapter{Bölüm 1}\n\n\\chapter{Bölüm 2}\n\n"
                + _paragraf(2) + "\n")
        once = apply_chapter_label_rules(body)
        assert once == body
        assert apply_chapter_label_rules(once) == once

    def test_iki_gecis_ayni_sonuc(self):
        """Yerel model yolu sanitizer'ı iki kez koşar (gövde + tam belge).

        Paragraflar künye sayfası eşiğinden uzun: kısa ilk bölümün başlık
        sayfası sayılması ayrı bir kuraldır."""
        uzun = " ".join(_paragraf(k) for k in range(1, 5))
        body = ("\\chapter{Chapter 1}\n\n\\chapter{Asıl Ad}\n\n"
                + uzun + "\n\n\\chapter{Bölüm 2}\n\n" + uzun + "\n")
        once, _ = _san(manual=False).sanitize(body)
        twice, _ = _san(manual=False).sanitize(once)
        assert twice == once
        assert re.findall(r"\\chapter\*?\{([^}]*)\}", once) == [
            "Asıl Ad", "Bölüm 2"]


# ===========================================================================
# Başlıktaki sayı yalnız bölüm numarası biçimindeyse önek sayılır
# ===========================================================================

class TestBaslikSayisi:
    ICERIK = ["1984 Olayları", "20. Yüzyıl Fiziği", "1. Dünya Savaşı",
              "2. Dünya Savaşı", "12 Öfkeli Adam", "100 Yıl Savaşları",
              "3 Boyutlu Yazıcılar", "24 Saat"]

    def _govde(self, basliklar):
        return "\\chapter{Giriş}\n\nMetin.\n\n" + "\n\n".join(
            f"\\section{{{b}}}\n\nParagraf." for b in basliklar) + "\n"

    def test_icerik_olan_sayi_korunur(self):
        for manual in (True, False):
            out, _ = _san(manual).sanitize(self._govde(self.ICERIK))
            assert re.findall(r"\\section\{([^}]*)\}", out) == self.ICERIK

    def test_ardisik_tek_sayilar_da_korunur(self):
        basliklar = ["1. Kurulum", "2. Ayarlar", "3. Kullanım"]
        out = _san()._strip_section_number_prefix(
            self._govde(basliklar), SanitizeReport())
        assert re.findall(r"\\section\{([^}]*)\}", out) == basliklar

    def test_noktali_ve_paragraf_isaretli_numara_silinir(self):
        body = ("\\section{1.1 Temel Büyüklükler}\n\\subsection{2.3.1 Sınır}\n"
                "\\section{§ 4. Kapak}\n\\section{§ 1.2. Tanımlar}\n"
                "\\subsection{3.2. Noktalı Son}\n")
        out = _san()._strip_section_number_prefix(body, SanitizeReport())
        assert re.findall(r"\\(?:sub)*section\{([^}]*)\}", out) == [
            "Temel Büyüklükler", "Sınır", "Kapak", "Tanımlar", "Noktalı Son"]

    def test_qc_ayni_kurali_kullanir(self):
        from latex_pipeline.sanitizer import SECTION_NUM_PREFIX_RE
        assert SECTION_NUM_PREFIX_RE.search("\\section{1.1 Giriş}")
        assert not SECTION_NUM_PREFIX_RE.search("\\section{1984 Olayları}")
        assert not SECTION_NUM_PREFIX_RE.search("\\section{1. Dünya Savaşı}")


# ===========================================================================
# Yalnız noktalamadan oluşan paragraf silinmez
# ===========================================================================

class TestNoktalamaParagrafi:
    PARAGRAFLAR = ["...", "?", "!", "..........", "?!", "—", ",", "."]

    def _govde(self):
        return "\n\n".join(
            f"— Soru {i} burada soruluyor mu?\n\n{p}"
            for i, p in enumerate(self.PARAGRAFLAR)) + "\n"

    def test_noktalama_paragraflari_kalir(self):
        for manual in (True, False):
            out, _ = _san(manual).sanitize(self._govde())
            kalan = [p.strip() for p in out.split("\n\n")]
            for p in self.PARAGRAFLAR:
                assert p in kalan, (manual, p)

    def test_sizinti_artigi_satir_hala_silinir(self):
        san = _san(manual=False)
        rep = SanitizeReport()
        body = ("Birinci paragraf.\n\nHere is the translation: .\n\n"
                "...\n\nİkinci paragraf.\n")
        out = san._fix_prompt_leaks(body, rep)
        assert "Here is the translation" not in out
        assert "\n.\n" not in out              # sızıntı artığı satır silinir
        assert "...\n" in out                  # kaynaktaki paragraf kalır
        assert any("residue lines removed (1x)" in d for d in rep.details)

    def test_tam_belgede_display_sonrasi_noktalama_denkleme_alinir(self):
        body = ("\\documentclass{book}\n\\begin{document}\n"
                "Hız şöyle yazılır:\n\n\\[\nv = s / t\n\\]\n.\n\n"
                "Sonraki paragraf.\n\\end{document}\n")
        out, rep = _san().sanitize(body)
        govde = out.split("\\begin{document}", 1)[1]
        assert "\n.\n" not in govde
        assert re.search(r"v = s / t\s*\.\s*\\\]", govde)
        assert any("noktalama" in d.lower() for d in rep.details)


# ===========================================================================
# "@" içeren gerçek metin (e-posta, kullanıcı adı, sürüm) korunur
# ===========================================================================

class TestAtIsaretiKorunur:
    def test_eposta_ve_kullanici_adi_kalir(self):
        body = ("Sorular için ad@posta2.example ya da destek@ornek24.example "
                "adresine yazın; @gozlemci2020 ve @kullanici123 hesapları "
                "duyuru yapar. Kurulum: npm install paket@v4 komutu.\n")
        for manual in (True, False):
            out, _ = _san(manual).sanitize(body)
            for parca in ("ad@posta2.example", "destek@ornek24.example",
                          "@gozlemci2020", "@kullanici123", "paket@v4"):
                assert parca in out, (manual, parca)

    def test_url_ve_href_icinde_kalir(self):
        body = ("Bkz. \\url{https://ornek.org/u/ad@lab2} ve "
                "\\href{mailto:ad@posta2.example}{ad@posta2.example}.\n")
        out, _ = _san().sanitize(body)
        assert "ad@lab2" in out
        assert "mailto:ad@posta2.example}{ad@posta2.example}" in out

    def test_model_yer_tutucu_artigi_hala_silinir(self):
        for artik in ("@Bilinmeyen0000", "@Unknown123", "@BILINMEYEN0001",
                      "@Unknown999", "@Person0002"):
            out, rep = _san(manual=False).sanitize(f"Önce {artik} sonra.\n")
            assert artik not in out
            assert "Önce" in out and "sonra." in out
            assert rep.epub_artifacts_cleaned >= 1


# ===========================================================================
# Kod parçasındaki "[…](…)" bağ kalıntısı sayılmaz
# ===========================================================================

class TestKodBagKalintisi:
    def test_satir_ici_kod_aynen_kalir(self):
        body = ("Çağrı \\texttt{isleyici[olay](veri)} ile yapılır; "
                "\\texttt{tablo[i](x, y)} sonuç döndürür; kalıp "
                "\\texttt{[a-z](\\textbackslash{}d+)} harfi yakalar; "
                "\\lstinline|dizi[k](n)| ve \\lstinline{f[0](1)}.\n")
        for manual in (True, False):
            out, _ = _san(manual).sanitize(body)
            for parca in ("\\texttt{isleyici[olay](veri)}",
                          "\\texttt{tablo[i](x, y)}",
                          "\\texttt{[a-z](\\textbackslash{}d+)}",
                          "\\lstinline|dizi[k](n)|", "\\lstinline{f[0](1)}"):
                assert parca in out, (manual, parca)

    def test_duzyazida_adres_olmayan_hedef_kalir(self):
        body = "Dizinin elemanı a[i](x, y) biçiminde çağrılır.\n"
        out, _ = _san().sanitize(body)
        assert "a[i](x, y)" in out

    def test_gercek_bag_kalintisi_hala_temizlenir(self):
        body = ("Ayrıntı için [kaynağa](https://ornek.org/kitap?id=3) bakın; "
                "[7](#sayfa-12-0) ve [önceki bölüm](#bolum-2) da var; "
                "[dosya](ek/tablo.html) ekte.\n")
        out, rep = _san().sanitize(body)
        assert "kaynağa bakın" in out and "https://" not in out
        assert "7 ve önceki bölüm da var" in out
        assert "dosya ekte" in out
        assert rep.markdown_links_cleaned == 4


# ===========================================================================
# Düzyazıdaki ve koddaki açılı ayraçlı metin HTML artığı sayılmaz
# ===========================================================================

class TestHtmlEtiketiMetni:
    def test_duzyazi_ve_kod_aynen_kalir(self):
        body = ("\\texttt{<table>} etiketi \\texttt{<tr>} ve \\texttt{<td>} ile "
                "kullanılır; <form> ögesi bir <input> ve bir <button> taşır. "
                "JSX'te <Kutu tikla=\\{kaydet\\}>Kaydet</Kutu> yazılır. "
                "List<Object> ve Map<Label, Source> türleri yaygındır; "
                "\\lstinline|<p>| ve \\texttt{<label>} kod örneğidir; "
                "\\texttt{\\&amp;} varlığı da öyle.\n")
        for manual in (True, False):
            out, _ = _san(manual).sanitize(body)
            for parca in ("\\texttt{<table>}", "\\texttt{<tr>}", "\\texttt{<td>}",
                          "<form>", "<input>", "<button>",
                          "<Kutu tikla=\\{kaydet\\}>Kaydet</Kutu>",
                          "List<Object>", "Map<Label, Source>",
                          "\\lstinline|<p>|", "\\texttt{<label>}",
                          "\\texttt{\\&amp;}"):
                assert parca in out, (manual, parca)

    def test_model_etiket_yigini_hala_silinir(self):
        yigin = "</colgroup>" * 40
        body = f"Tablo şöyledir:{yigin}\n\nSonraki paragraf.\n"
        out, rep = _san(manual=False).sanitize(body)
        assert "colgroup" not in out
        assert "Tablo şöyledir:" in out and "Sonraki paragraf." in out
        assert rep.html_tags_cleaned >= 40

    def test_hucredeki_liste_isaretlemesi_silinir(self):
        body = "a & <ul><li>203</li><li>204</li></ul> \\\\\n"
        out, _ = _san().sanitize(body)
        assert "<li>" not in out and "<ul>" not in out
        assert "203" in out and "204" in out

    def test_elle_ceviride_esli_etiket_anlatimi_kalir(self):
        body = "Paragraf <p> ile başlar ve </p> ile biter.\n"
        out, _ = _san(manual=True).sanitize(body)
        assert "<p> ile başlar ve </p> ile biter" in out

    def test_ayni_satirda_esli_etiket_silinir(self):
        out, _ = _san(manual=False).sanitize(
            "Metin <span class=\"x\">vurgu</span> sürer.\n")
        assert "<span" not in out and "</span>" not in out
        assert "vurgu" in out


# ===========================================================================
# Kaynakta da duran Çince/Japonca/Korece metin silinmez
# ===========================================================================

_CJK_KAYNAK = ("The term 改善 (kaizen) means steady improvement; the card "
               "看板 (kanban) carries a signal.\n")
_CJK_CEVIRI = ("改善 (kaizen) terimi sürekli iyileştirmedir; 看板 (kanban) "
               "kartı bir işaret taşır.\n")


class TestCjkKaynakta:
    def test_kaynak_verilmezse_silinmez_raporlanir(self):
        out, rep = _san(manual=False).sanitize(_CJK_CEVIRI)
        assert "改善" in out and "看板" in out
        assert any("CJK" in d for d in rep.details)

    def test_kaynakta_duran_korunur_uydurma_silinir(self):
        san = LatexSanitizer(manual_translation=False, source_body=_CJK_KAYNAK)
        out, rep = san.sanitize(_CJK_CEVIRI.replace("taşır.", "taşır 如图de."))
        assert "改善" in out and "看板" in out
        assert "如图" not in out and "taşır de." in out
        assert rep.cjk_cleaned == 1

    def test_elle_ceviride_dokunulmaz(self):
        out, _ = _san(manual=True).sanitize(_CJK_CEVIRI + "如图\n")
        assert "改善" in out and "如图" in out
