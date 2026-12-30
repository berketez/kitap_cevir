# -*- coding: utf-8 -*-
"""Kod kutusunda kaynaktaki kalın/italik yazı.

Gerçek kod bloğu ``lstlisting`` olarak harfiyen basılıyordu; kaynakta kalın
(anahtar sözcük) ya da italik (açıklama) dizilmiş parçalar düz çıkıyordu.
Vurgu yalnız derlenecek belgede, temizleyiciden sonra uygulanır
(``kod_vurgu.derleme_vurgusu``): EXPORT.tex'teki kod değişmez, çevirmen
işaret görmez.

PDF'ler sentetiktir (PyMuPDF, Courier ailesi), kod uydurmadır.
"""
from __future__ import annotations

import re
import shutil
import subprocess

import fitz  # PyMuPDF
import pytest

from latex_pipeline import kod_vurgu as V
from latex_pipeline.config import PipelineConfig
from latex_pipeline.template_engine import TemplateEngine

_FONT = {0: "cour", 1: "coit", 2: "cobo", 3: "cobi"}

# Satır = [(metin, stil)]; stil: 0 düz, 1 italik, 2 kalın, 3 ikisi.
_POMPA = [
    [("import", 2), (" pump_tools ", 0), ("as", 2), (" pt", 0)],
    [("def", 2), (" __init__(self, level):", 0)],
    [("    ", 0), ("# check the tank level first", 1)],
    [("    ", 0), ("if", 2), (" level ", 0), ("in", 2), (" {1, 2}:", 0)],
    [("        ", 0), ("return", 2), (" r'\\d+'  ", 0), ("# text pattern", 1)],
    [("    ", 0), ("for", 2), (" step ", 0), ("in", 2), (" range(level):", 0)],
    [("        pt.open_valve(step)", 0)],
]


def _metin(satirlar):
    return "\n".join("".join(m for m, _ in s) for s in satirlar)


def _pdf(tmp_path, *bloklar, ad="source_book.pdf") -> str:
    doc = fitz.open()
    for n, satirlar in enumerate(bloklar):
        page = doc.new_page(width=1600)      # uzun kod satırı sayfaya sığsın
        page.insert_text((72, 80), f"Chapter {n + 1} explains how the pump station "
                         "is controlled by a small program.", fontname="helv", fontsize=10)
        for k in range(3):      # metin katmanı sayılacak kadar gövde metni
            page.insert_text((72, 600 + 14 * k), f"Paragraph {n}.{k} tells how the "
                             "operators read the level of the tank every morning.",
                             fontname="helv", fontsize=10)
        y = 120
        for satir in satirlar:
            x = 72.0
            for metin, stil in satir:
                page.insert_text((x, y), metin, fontname=_FONT[stil], fontsize=9)
                x += fitz.get_text_length(metin, fontname=_FONT[stil], fontsize=9)
            y += 12
    doc.save(str(tmp_path / ad))
    return str(tmp_path / ad)


def _lst(kod, secenek=""):
    return f"\\begin{{lstlisting}}{secenek}\n{kod}\n\\end{{lstlisting}}"


def _belge(govde):
    return TemplateEngine(PipelineConfig(document_class="book")).wrap_content(govde)


def _uygula(govde, kaynak, pdf):
    out = V.derleme_vurgusu(_belge(govde), kaynak, pdf)
    return out.split("\\begin{document}", 1)[1]


def _bloklar(tex):
    """(seçenek, satırlar): vurgu işaretleri <1>…<0> biçiminde."""
    out = []
    for m in re.finditer(r"\\begin\{lstlisting\}(\[[^\]]*\])?\n(.*?)\n\\end\{lstlisting\}", tex, re.S):
        sec, kod = m.group(1) or "", m.group(2)
        k = re.search(r"commandchars=(.)", sec)
        if k:
            kod = re.sub(re.escape(k.group(1)) + r"(\d)", r"<\1>", kod)
        out.append((sec, kod.split("\n")))
    return out


def _duz(satirlar):
    return [re.sub(r"<\d>", "", s) for s in satirlar]


# ---------------------------------------------------------------------------
# 1. Vurgu
# ---------------------------------------------------------------------------

class TestVurgu:
    def test_anahtar_sozcuk_ve_aciklama(self, tmp_path):
        kod = _metin(_POMPA)
        [(sec, s)] = _bloklar(_uygula(_lst(kod), _lst(kod), _pdf(tmp_path, _POMPA)))
        assert "kckodvurgu" in sec
        assert _duz(s) == kod.split("\n")
        assert s[0] == "<2>import<0> pump_tools <2>as<0> pt"
        assert s[2] == "    <1># check the tank level first<0>"
        assert s[3] == "    <2>if<0> level <2>in<0> {1, 2}:"
        assert s[4] == "        <2>return<0> r'\\d+'  <1># text pattern<0>"
        assert s[6] == "        pt.open_valve(step)"

    def test_kisa_anahtar_sozcuk_uzunuyla_ayni(self, tmp_path):
        """İki harfli "if", "in", "as" de kaynaktaki gibi kalındır."""
        kod = _metin(_POMPA)
        [(_, s)] = _bloklar(_uygula(_lst(kod), _lst(kod), _pdf(tmp_path, _POMPA)))
        tek = "\n".join(s)
        for sozcuk in ("import", "as", "def", "if", "in", "return", "for"):
            assert f"<2>{sozcuk}<0>" in tek, sozcuk

    def test_alt_cizgi_ve_ayrac_sozcukle_birlikte(self, tmp_path):
        satirlar = [[("__main_loop__", 2), ("[0] = ", 0), ("*flow*", 3), (" + rate", 0)],
                    [("plain_name = value[1]", 0)]]
        kod = _metin(satirlar)
        [(_, s)] = _bloklar(_uygula(_lst(kod), _lst(kod), _pdf(tmp_path, satirlar)))
        assert s == ["<2>__main_loop__<0>[0] = <3>*flow*<0> + rate", "plain_name = value[1]"]

    def test_dil_secenegi_ve_baslik_korunur(self, tmp_path):
        kod = _metin(_POMPA)
        [(sec, _)] = _bloklar(_uygula(
            _lst(kod, "[language=Python,caption={Vana}]"), _lst(kod, "[language=Python]"),
            _pdf(tmp_path, _POMPA)))
        assert sec.startswith("[language=Python,caption={Vana},kckodvurgu,commandchars=")

    def test_kodda_gecen_ozel_karakter_secilmez(self, tmp_path):
        satirlar = _POMPA + [[("icon = \ue000", 0)]]
        kod = _metin(satirlar)
        [(sec, s)] = _bloklar(_uygula(_lst(kod), _lst(kod), _pdf(tmp_path, _POMPA)))
        assert "\ue000" not in sec and s[-1] == "icon = \ue000"
        assert s[0].startswith("<2>import<0>")


# ---------------------------------------------------------------------------
# 2. Çeviri: yalnız değişmeyen satır vurgu alır
# ---------------------------------------------------------------------------

class TestCeviri:
    def _cevir(self, tmp_path, *degisim):
        kod = _metin(_POMPA)
        tr = kod
        for a, b in degisim:
            assert a in tr
            tr = tr.replace(a, b)
        [(_, s)] = _bloklar(_uygula(_lst(tr), _lst(kod), _pdf(tmp_path, _POMPA)))
        assert _duz(s) == tr.split("\n")
        return s

    def test_cevrilmis_aciklama_satiri_vurgusuz_otekiler_ayni(self, tmp_path):
        s = self._cevir(tmp_path, ("# check the tank level first", "# önce tank düzeyini ölç"))
        assert s[2] == "    # önce tank düzeyini ölç"
        assert s[1].startswith("<2>def<0>") and s[3] == "    <2>if<0> level <2>in<0> {1, 2}:"

    def test_satir_sonu_aciklamasi_cevrilince_soldaki_kod_vurgulu_kalir(self, tmp_path):
        s = self._cevir(tmp_path, ("# text pattern", "# metin kalıbı"))
        assert s[4] == "        <2>return<0> r'\\d+'  # metin kalıbı"

    def test_satir_eklenir_ya_da_silinirse_yer_kaymaz(self, tmp_path):
        s = self._cevir(tmp_path, ("import pump_tools as pt\n", "# Pompa\n# denetimi\nimport pump_tools as pt\n"),
                        ("    # check the tank level first\n", ""))
        assert s[:3] == ["# Pompa", "# denetimi", "<2>import<0> pump_tools <2>as<0> pt"]
        assert s[4] == "    <2>if<0> level <2>in<0> {1, 2}:"

    def test_degisen_sozcuk_yarim_vurgulanmaz(self, tmp_path):
        s = self._cevir(tmp_path, ("    for step in range(level):", "    forward(step)"))
        assert s[5] == "    forward(step)"


# ---------------------------------------------------------------------------
# 3. Birden çok blok
# ---------------------------------------------------------------------------

_ORTAK = [("x = read_level()", 0)]
_A = [[("while", 2), (" True:", 0)], _ORTAK, [("stop", 2), (" now", 0)]]
_B = [[("until", 0), (" empty:", 0)], _ORTAK, [("stop now", 0)]]


class TestBloklar:
    def test_ayni_satir_kendi_blogunun_vurgusunu_alir(self, tmp_path):
        a, b = _metin(_A), _metin(_B)
        kaynak = _lst(a) + "\n\nText.\n\n" + _lst(b)
        s1, s2 = _bloklar(_uygula(kaynak, kaynak, _pdf(tmp_path, _A, _B)))
        assert s1[1][2] == "<2>stop<0> now"
        assert s2 == ("", b.split("\n"))

    def test_blok_dusunce_baglam_ayirir(self, tmp_path):
        a, b = _metin(_A), _metin(_B)
        [s] = _bloklar(_uygula(_lst(b), _lst(a) + "\n\n" + _lst(b), _pdf(tmp_path, _A, _B)))
        assert s == ("", b.split("\n"))
        [s] = _bloklar(_uygula(_lst(a), _lst(a) + "\n\n" + _lst(b), _pdf(tmp_path, _A, _B)))
        assert s[1][0] == "<2>while<0> True:"

    def test_ayirt_edilemeyen_blok_vurgusuz(self, tmp_path):
        """İki kaynak blok aynı ölçüde uyuyor, vurguları farklı."""
        a, b = _metin(_A), _metin(_B)
        tr = "x = read_level()\nstop now"
        [s] = _bloklar(_uygula(_lst(tr), _lst(a) + "\n\n" + _lst(b), _pdf(tmp_path, _A, _B)))
        assert s == ("", tr.split("\n"))


# ---------------------------------------------------------------------------
# 4. Bugünkü davranışın aynen kaldığı durumlar
# ---------------------------------------------------------------------------

class TestAynen:
    @pytest.mark.parametrize("pdf", [None, "yok.pdf", "kitap.epub"])
    def test_kaynak_pdf_yoksa(self, tmp_path, pdf):
        b = _belge(_lst(_metin(_POMPA)))
        yol = None if pdf is None else str(tmp_path / pdf)
        if pdf == "kitap.epub":
            (tmp_path / pdf).write_bytes(b"PK")
        assert V.derleme_vurgusu(b, _lst(_metin(_POMPA)), yol) == b

    def test_bozuk_pdf(self, tmp_path):
        (tmp_path / "source_book.pdf").write_bytes(b"%PDF-1.4 bozuk")
        b = _belge(_lst(_metin(_POMPA)))
        assert V.derleme_vurgusu(b, _lst(_metin(_POMPA)), str(tmp_path / "source_book.pdf")) == b

    def test_vurgusuz_kaynak_ve_kodsuz_belge(self, tmp_path):
        duz = [[(m, 0) for m, _ in s] for s in _POMPA]
        pdf = _pdf(tmp_path, duz)
        for g in (_lst(_metin(duz)), "Yalnız düz metin."):
            b = _belge(g)
            assert V.derleme_vurgusu(b, _lst(_metin(duz)), pdf) == b
        b = _belge(_lst(_metin(duz)))
        assert V.derleme_vurgusu(b, None, pdf) == b

    def test_sablon_anahtari_tanimiyorsa(self, tmp_path):
        b = "\\documentclass{book}\n\\begin{document}\n" + _lst(_metin(_POMPA)) + "\n\\end{document}"
        assert V.derleme_vurgusu(b, _lst(_metin(_POMPA)), _pdf(tmp_path, _POMPA)) == b

    @pytest.mark.parametrize("ac,kapa", [
        ("\\begin{lstlisting}[commandchars=\\\\\\{\\}]", "\\end{lstlisting}"),
        ("\\begin{lstlisting}[escapeinside=||]", "\\end{lstlisting}"),
        ("\\begin{verbatim}", "\\end{verbatim}"),
    ])
    def test_komut_calistiran_ya_da_baska_ortam_atlanir(self, tmp_path, ac, kapa):
        kod = _metin(_POMPA)
        b = _belge(f"{ac}\n{kod}\n{kapa}")
        assert V.derleme_vurgusu(b, _lst(kod), _pdf(tmp_path, _POMPA)) == b

    def test_temizleyici_ozel_blogu_eskisi_gibi_suzer(self):
        """Vurgu temizleyiciden sonra eklenir; kullanıcının yazdığı
        commandchars'lı blok güvenlik süzgecinden geçmeye devam eder."""
        from latex_pipeline.sanitizer import LatexSanitizer
        g = ("\\begin{lstlisting}[kckodvurgu,commandchars=\ue000\ue001\ue002]\n"
             "\\input{/etc/passwd}\n\\end{lstlisting}")
        out, _ = LatexSanitizer(source_lang="en", target_lang="tr").sanitize(g)
        assert "/etc/passwd" not in out

    def test_donusturucu_kodu_harfiyen_yazar(self, tmp_path):
        from latex_pipeline.converter import MarkdownToLatex
        kod = _metin(_POMPA)
        pdf = _pdf(tmp_path, _POMPA)
        conv = MarkdownToLatex(PipelineConfig(document_class="book",
                                              output_dir=str(tmp_path), input_pdf=pdf))
        govde = conv.convert(f"# Pump\n\nIntro text.\n\n```python\n{kod}\n```\n\nAfter.\n")
        assert _lst(kod, "[language=python]") in govde


# ---------------------------------------------------------------------------
# 5. Derleme
# ---------------------------------------------------------------------------

@pytest.mark.skipif(shutil.which("xelatex") is None, reason="xelatex yok")
def test_derlenir_uzun_satir_kirilir_kod_eksilmez(tmp_path):
    uzun = [[("SELECT ", 2)] + [(f"column_number_{k}, ", 2 if k % 2 else 0) for k in range(14)]]
    satirlar = _POMPA + uzun + [[("\\frac{a}{b} % $x$ & #1 ~ ^", 0), (" done", 3)]]
    kod = _metin(satirlar)
    tex = V.derleme_vurgusu(_belge("\\chapter{Kod}\n\n" + _lst(kod, "[language=Python]")),
                            _lst(kod), _pdf(tmp_path, satirlar))
    (tmp_path / "k.tex").write_text(tex, encoding="utf-8")
    subprocess.run(["xelatex", "-interaction=nonstopmode", "-halt-on-error", "k.tex"],
                   cwd=tmp_path, capture_output=True, timeout=300)
    log = (tmp_path / "k.log").read_text(encoding="utf-8", errors="replace")
    assert not [l for l in log.splitlines() if l.startswith(("! ", "Overfull"))]
    assert "commandchars" not in fitz.open(str(tmp_path / "k.pdf"))[0].get_text()
    kalin, italik, hepsi = "", "", ""
    for b in fitz.open(str(tmp_path / "k.pdf"))[0].get_text("dict")["blocks"]:
        for l in b.get("lines", []):
            for s in l["spans"]:
                if s["size"] < 6 or "STIX" in s["font"]:
                    continue
                hepsi += s["text"]
                st = V.pdf_stili(s["font"])
                kalin += s["text"] + " " if st & V.KALIN else ""
                italik += s["text"] + " " if st & V.ITALIK else ""
    def sik(t):
        return re.sub(r"\s", "", t)
    assert sik(kod) in sik(hepsi)
    for sozcuk in ("import", "def", "if", "in", "return", "for", "SELECT", "column_number_13"):
        assert sozcuk in kalin.split() or sozcuk in kalin, sozcuk
    assert "pump_tools" not in kalin and "column_number_2," not in kalin
    assert "check the tank level first" in " ".join(italik.split())
    assert "done" in italik and "done" in kalin


# ---------------------------------------------------------------------------
# 6. Boru hattı: "PDF'den TeX çıkar" yolunun derleme adımı
# ---------------------------------------------------------------------------

@pytest.mark.skipif(shutil.which("xelatex") is None, reason="xelatex yok")
@pytest.mark.parametrize("pdf_var", [True, False])
def test_boru_hatti_vurguyu_derlemede_isler(tmp_path, pdf_var):
    """run_pipeline (elle çeviri): çevrilen gövde değişmez, vurgu yalnız
    derlenen book_tr.tex'tedir; kaynak PDF yoksa vurgusuz derlenir."""
    import translate_book as tb
    kitap = tmp_path / "kitap"
    (kitap / "source").mkdir(parents=True)
    pdf = _pdf(kitap, _POMPA)
    if not pdf_var:
        (kitap / "source_book.pdf").unlink()
    kod = _metin(_POMPA)
    kaynak = ("\\chapter{Pump}\n\nThe small program below controls the pump station and "
              "closes the valve every night.\n\n" + _lst(kod) + "\n\nThe operators read it.\n")
    ceviri = ("\\chapter{Pompa}\n\nAşağıdaki küçük program pompa istasyonunu denetler ve "
              "vanayı her gece kapatır.\n\n" + _lst(kod) + "\n\nİşletmenler onu okur.\n")
    (kitap / "full_book.md").write_text(
        "# Pump\n\n" + "The small program below controls the pump station.\n\n" * 8,
        encoding="utf-8")
    (kitap / "source" / "body.tex").write_text(kaynak, encoding="utf-8")
    (kitap / "source" / "translated_body.tex").write_text(ceviri, encoding="utf-8")
    kod_cikis = tb.run_pipeline(str(kitap), "kitap", skip_translate=True, skip_compile=False,
                                resume=True, manual_translation=True,
                                pdf_path=pdf if pdf_var else None)
    assert kod_cikis in (0, 3)
    govde = (kitap / "source" / "translated_body.tex").read_text(encoding="utf-8")
    assert _lst(kod) in govde
    belge = (kitap / "source" / "book_tr.tex").read_text(encoding="utf-8")
    [(sec, s)] = _bloklar(belge.split("\\begin{document}", 1)[1])
    assert _duz(s) == kod.split("\n")
    assert (s[0] == "<2>import<0> pump_tools <2>as<0> pt") is pdf_var
    assert bool(sec) is pdf_var
    assert list((kitap / "compiled").glob("*_TR.pdf"))
