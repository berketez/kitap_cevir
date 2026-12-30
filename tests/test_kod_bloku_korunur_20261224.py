"""Kitaptaki kod örneği temizleyicinin bütün geçişlerinden bayt bayt aynı
çıkar: kod ortamı (lstlisting, verbatim, minted, Verbatim) ve ``\\verb``
içindeki LaTeX örneği gövde sanılıp onarılmaz."""
from __future__ import annotations

import pytest

from latex_pipeline.sanitizer import LatexSanitizer

_UZUN = " + ".join(r"\frac{a_{%d}}{b_{%d}}" % (i, i) for i in range(1, 30))

ORNEKLER = {
    "uzun display": r"\[ y = " + _UZUN + r" \]",
    "uzun equation*": "\\begin{equation*}\ny = " + _UZUN + "\n\\end{equation*}",
    "qquad ile iki denklem": r"\[ a = " + _UZUN + r" \qquad b = " + _UZUN + r" \]",
    "çok satırlı equation*": "\\begin{equation*}\na = b + c\nd = e + f\n\\end{equation*}",
    "bölünmüş ayraç": "\\begin{align*}\na &= \\left( b \\\\\nc \\right)\n\\end{align*}",
    "parantezli bölüm adı": "\\chapter{Uzun Ad (Ek Bilgi)}\n\\chapter{Bölüm 1}",
    "başlıkta matematik": "\\section{Deneme $\\tau_{\\text{п}}$}",
    "üst çizgi": r"$\bar{x} + \bar{y}$",
    "eğik harf ve alt simge": r"\textit{e}free",
    "html üst simge": "x<sup>2</sup> y<sub>i</sub>",
    "ayrı satırda nokta": "\\[ a = b \\]\n.",
    "substack": r"$\sum_{\substack{i<n \ j<m}}$",
    "dosya komutu": r"\begin{align} \input{baska} \end{align}",
    "yüzde ve tırnak": "x = 5 % 3\nprint(\"a\", 'b')",
    "içindekiler satırı": "\nii CONTENTS\n",
}
ORTAMLAR = [
    ("\\begin{lstlisting}\n", "\n\\end{lstlisting}"),
    ("\\begin{lstlisting}[language=TeX]\n", "\n\\end{lstlisting}"),
    ("\\begin{verbatim}\n", "\n\\end{verbatim}"),
    ("\\begin{verbatim*}\n", "\n\\end{verbatim*}"),
    ("\\begin{minted}{latex}\n", "\n\\end{minted}"),
    ("\\begin{Verbatim}[numbers=left]\n", "\n\\end{Verbatim}"),
]
_ONCE = "\\chapter{Giriş}\n\nBu bölüm bir örnek paragrafla başlar.\n\n"
_SONRA = "\n\nBu da kapanış paragrafı, $x = 1$ ile biter.\n"


def _tam(govde: str) -> str:
    return ("\\documentclass{book}\n\\newcommand\\kcbolumetiket[3]{}\n"
            "\\begin{document}\n\n" + govde + "\n\\end{document}\n")


@pytest.mark.parametrize("manuel", [True, False])
@pytest.mark.parametrize("tam_belge", [True, False])
@pytest.mark.parametrize("ad", ORNEKLER)
def test_kod_ortami_bayt_bayt_ayni(ad, tam_belge, manuel):
    for ac, kapa in ORTAMLAR:
        kod = ac + "# x = 1;\n" + ORNEKLER[ad] + "\nend();" + kapa
        govde = _ONCE + kod + _SONRA
        cikti, _ = LatexSanitizer(manual_translation=manuel).sanitize(
            _tam(govde) if tam_belge else govde)
        assert kod in cikti, (ac.strip(), cikti)


@pytest.mark.parametrize("tam_belge", [True, False])
@pytest.mark.parametrize("ad", [a for a, k in ORNEKLER.items() if "\n" not in k])
def test_verb_bayt_bayt_ayni(ad, tam_belge):
    kod = "\\verb|" + ORNEKLER[ad] + "|"
    govde = _ONCE + "Örnek " + kod + " burada geçer." + _SONRA
    cikti, _ = LatexSanitizer(manual_translation=True).sanitize(
        _tam(govde) if tam_belge else govde)
    assert kod in cikti


def test_kod_disindaki_uzun_formul_yine_bolunur():
    formul = ORNEKLER["uzun display"]
    kod = "\\begin{verbatim}\n" + formul + "\n\\end{verbatim}"
    cikti, _ = LatexSanitizer(manual_translation=True).sanitize(
        _ONCE + kod + "\n\n" + formul + _SONRA)
    assert kod in cikti
    assert cikti.count("\\begin{multline*}") == 1


@pytest.mark.parametrize("tam_belge", [True, False])
def test_verb_icindeki_ortam_adi_ortam_acmaz(tam_belge):
    """Ortam adını anlatan \\verb'ler arasındaki metin kod değildir."""
    govde = (_ONCE + "Örnek \\verb|\\begin{verbatim}| ile açılır, $\\bar{q}$ gibi "
             "bir formül kod sayılmaz, \\verb|\\end{verbatim}| ile kapanır." + _SONRA)
    cikti, _ = LatexSanitizer(manual_translation=True).sanitize(
        _tam(govde) if tam_belge else govde)
    assert govde.strip().replace("\\bar{q}", "\\overline{q}") in cikti


def test_kod_disindaki_onarimlar_surer():
    cikti, _ = LatexSanitizer(manual_translation=True).sanitize(
        _ONCE + "\\verb|\\bar{q}| ve $\\bar{q}$, x<sup>2</sup>." + _SONRA)
    assert "\\verb|\\bar{q}|" in cikti
    assert "$\\overline{q}$" in cikti
    assert "x\\textsuperscript{2}" in cikti


@pytest.mark.parametrize("ortam", ["Verbatim", "lstlisting"])
def test_komut_calistiran_kod_blogu_guvenlik_filtresinden_gecer(ortam):
    """commandchars verilen blok harfiyen basılmaz: \\input orada çalışır."""
    blok = ("\\begin{" + ortam + "}[commandchars=\\\\\\{\\}]\n"
            "\\input{/etc/passwd}\n\\end{" + ortam + "}")
    cikti, rapor = LatexSanitizer(manual_translation=True).sanitize(
        _ONCE + blok + _SONRA)
    assert "\n\\input{/etc/passwd}" not in cikti
    assert rapor.dangerous_filtered == 1
    duz = blok.replace("[commandchars=\\\\\\{\\}]", "")
    cikti, rapor = LatexSanitizer(manual_translation=True).sanitize(
        _ONCE + duz + _SONRA)
    assert duz in cikti and rapor.dangerous_filtered == 0


def test_kod_seceneginin_icindeki_tehlikeli_komut_suzulur():
    """Seçenek değerini TeX yürütür; kodun kendisi harfiyen kalır."""
    kod = "\\input{/etc/passwd}\n\\catcode64=11\n"
    blok = ("\\begin{lstlisting}[basicstyle=\\small\\input{/etc/passwd},caption={Örnek}]\n"
            + kod + "\\end{lstlisting}")
    cikti, rapor = LatexSanitizer(manual_translation=True).sanitize(
        _ONCE + blok + _SONRA)
    assert "[basicstyle=\\small,caption={Örnek}]\n" + kod in cikti
    assert rapor.dangerous_filtered == 1
    temiz = blok.replace("\\input{/etc/passwd},", ",")
    cikti, rapor = LatexSanitizer(manual_translation=True).sanitize(
        _ONCE + temiz + _SONRA)
    assert temiz in cikti and rapor.dangerous_filtered == 0
