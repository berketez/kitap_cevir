#!/usr/bin/env python3
"""``packaging/tex/isitma.tex``'i güncel şablondan üretir.

Isıtma belgesi iki işe yarar: kurulum sihirbazı Hafif TeX'in (tectonic) paket
önbelleğini onu derleyerek doldurur, kurulu bir TeX dağıtımının şablonu
derleyip derleyemediğini de onunla sınar. Önbelleğe yalnız bu belgenin
istediği dosyalar girer: şablona paket eklenip belge eski kalırsa, Hafif TeX
kuran kullanıcının ilk kitabı internet yokken derlenmez. Bu yüzden önsöz
şablonun kendisinden alınır; gövde, kitaplarda geçen yapıların her birini en az
bir kez kullanır.

    ./venv/bin/python packaging/surum/isitma_uret.py            # yazar
    ./venv/bin/python packaging/surum/isitma_uret.py --denetle  # güncel mi?

Belgenin güncelliğini ``tests/test_isitma_belgesi_20261230.py`` denetler.
"""
from __future__ import annotations

import argparse
import sys
from pathlib import Path

DEPO = Path(__file__).resolve().parents[2]
BELGE = DEPO / "packaging" / "tex" / "isitma.tex"

BASLIK = """\
%% isitma.tex — kurulumda Hafif TeX'in paket önbelleğini dolduran belge.
%% ÜRETİLMİŞ DOSYA: elle düzenlemeyin; packaging/surum/isitma_uret.py yazar
%% (önsöz: latex_pipeline/templates/turkish_book.tex).
"""

# Dönüştürücünün ve çevirmenin yazdığı yapılar. Kapak sayfası (pdfpages) ve
# yan sayfa (pdflscape) paketleri belgeye gerektiğinde eklenir; burada ikisi de
# yüklenir ki önbellekte bulunsun.
EK_ONSOZ = r"""\usepackage{pdfpages}
\usepackage{pdflscape}
"""

GOVDE = r"""
\begin{titlepage}
\centering{\Huge\bfseries Isıtma belgesi\par}\vspace{1cm}{\Large\itshape Kurulum\par}
\end{titlepage}
\frontmatter
\tableofcontents
\mainmatter
\part{Yapılar}
\chapter{Metin}
\section{Türkçe karakterler}\label{bolum}
Çalışma, ğ, ı, İ, ö, ş, ü; Ç, Ğ, Ö, Ş, Ü. \textit{Eğik}, \textbf{kalın},
\textbf{\textit{kalın eğik}}, \textsc{Küçük Büyük Harf}, \textsl{yatık},
\texttt{eşaralıklı}, \texttt{\textbf{kalın kod}}, \texttt{\textit{eğik kod}},
\textsf{düz}, \textsf{\textbf{düz kalın}}, \textsf{\textit{düz eğik}}.
\uline{Altı çizili}, \sout{üstü çizili}, \textsuperscript{üst}, \textsubscript{alt}.
{\tiny En küçük} {\scriptsize daha küçük} {\footnotesize küçük} {\large büyük}
{\LARGE daha büyük} {\Huge en büyük}. Dipnot\footnote{Dipnotta \textbf{kalın} ve $x^2$.}.
Yunanca Αθήνα ωμέγα, Kiril Привет \textbf{Кирилл} \textit{Курсив}, im ✓ ★ ✅ ❌ → ≤ ∞ ′.
\begin{otherlanguage}{english}The quick brown fox jumps over the lazy dog.\end{otherlanguage}
\subsection{Alt bölüm $E=mc^2$}
Bkz. bölüm~\ref{bolum}, sayfa~\pageref{bolum}, \hyperref[bolum]{bağ}, kaynak~\cite{kaynak},
\url{https://example.org/a_b?c=d}, \href{https://example.org}{adres}.
\subsubsection{Daha alt}
\paragraph{Paragraf başlığı} Metin. \subparagraph{Alt paragraf} Metin.
\begin{itemize}\item Madde \begin{itemize}\item İç madde \begin{itemize}\item En iç
\end{itemize}\end{itemize}\end{itemize}
\begin{enumerate}[start=3]\item Üç \begin{enumerate}\item a \begin{enumerate}\item i
\end{enumerate}\end{enumerate}\end{enumerate}
\begin{description}\item[Terim] Açıklama\end{description}
\begin{quote}\textit{Alıntı.}\end{quote}
\begin{quotation}Uzun alıntı.\end{quotation}
\begin{verse}Dize\\ dize\end{verse}
\begin{center}Orta\end{center}
\chapter{Matematik, tablo, kod}
\section{Matematik}
\begin{equation}\label{denklem} \int_0^\infty e^{-x^2}\,dx = \frac{\sqrt{\pi}}{2},
\qquad \boldsymbol{\alpha}\beta\Gamma \in \mathbb{R}, \mathcal{L}, \mathfrak{g}, \mathscr{H},
\mathbf{x}, \mathsf{T}, \mathtt{n}, \mathrm{d}, \bm{v} \tag{1.1} \end{equation}
\begin{align} a &= b + \sum_{i=1}^{n} \binom{n}{i} \\ c &\le d \implies \vec{e} \otimes \hat{f} \end{align}
\begin{gather*} \underbrace{x+y}_{z} \quad \overline{ab} \quad \xrightarrow{k} \end{gather*}
\begin{multline*} a+b+c \\ +d+e+f \end{multline*}
\[ \begin{cases} 1 & x>0 \\ 0 & \text{değilse} \end{cases}
\quad \begin{pmatrix} a & b \\ c & d \end{pmatrix}
\quad \begin{bmatrix} 1 \\ 2 \end{bmatrix} \quad \begin{vmatrix} 1 & 2 \\ 3 & 4 \end{vmatrix}
\quad \left\{\begin{aligned} x &= 1 \\ y &= 2 \end{aligned}\right.
\quad \begin{array}{c|c} p & q \\ \hline r & s \end{array} \]
\section{Tablo ve şekil}
\begin{table}[H]\centering
\begin{tabular}{l|r|p{3cm}}\toprule Ad & Değer & Not \\ \midrule Bir & 1 & \multicolumn{1}{c}{orta} \\
\cmidrule(lr){1-2} İki & 2 & Uzun hücre metni \\ \hline \bottomrule\end{tabular}
\caption{Deneme tablosu}\label{tablo}
\end{table}
\begin{longtable}{ll}\caption{Uzun tablo}\\ \toprule A & B \\ \midrule \endhead 1 & 2 \\ \bottomrule\end{longtable}
\begin{figure}[H]\centering
\begin{subfigure}{0.4\textwidth}\centering\rule{2cm}{1cm}\caption{Sol}\end{subfigure}
\begin{subfigure}{0.4\textwidth}\centering\rotatebox{90}{\rule{1cm}{1cm}}\caption{Sağ}\end{subfigure}
\caption[Kısa]{Deneme şekli}
\end{figure}
\resizebox{0.5\textwidth}{!}{Sığdırılan metin} \fbox{çerçeve} \colorbox{yellow}{renkli zemin}
\begin{landscape}Yan sayfa\end{landscape}
\section{Kod ve kutu}
\begin{lstlisting}[language=Python,caption={Örnek kod},label=kod,numbers=left]
def topla(a, b=2):   # açıklama
    return "uzun bir metin " + str(a + b) + " satırı kıracak kadar uzun bir metin " + "son"
\end{lstlisting}
\begin{lstlisting}[kckodvurgu,commandchars=!<>]
!2def!0 f(x): !1# eğik!0 !3iki!0
\end{lstlisting}
\begin{Verbatim}[fontsize=\small,frame=single]
ham metin
\end{Verbatim}
\begin{kckutu}Kutu metni.\end{kckutu}
\begin{kckutu}[zemin=D6DFF7,cizgi=608DC7]
Renkli kutu metni.
\end{kckutu}
\begin{thebibliography}{9}
\bibitem{kaynak} Yazar, \textit{Eser}, 2026.
\end{thebibliography}
\appendix
\chapter{Ek}
Ek metni.
"""


def uret() -> str:
    """Belgenin tam metni (güncel şablon + gövde)."""
    if str(DEPO) not in sys.path:
        sys.path.insert(0, str(DEPO))
    from latex_pipeline.config import PipelineConfig
    from latex_pipeline.template_engine import TemplateEngine
    belge = TemplateEngine(PipelineConfig(document_class="book")).wrap_content(
        GOVDE, extra_preamble=EK_ONSOZ)
    return BASLIK + belge.rstrip("\n") + "\n"


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--denetle", action="store_true", help="yazmadan karşılaştır")
    a = ap.parse_args()
    yeni = uret()
    ayni = BELGE.is_file() and BELGE.read_text(encoding="utf-8") == yeni
    if a.denetle:
        print("güncel" if ayni else "ESKİ: isitma_uret.py çalıştırılmalı")
        return 0 if ayni else 1
    if not ayni:
        BELGE.write_text(yeni, encoding="utf-8")
    print(f"{BELGE.relative_to(DEPO)}: {'aynı' if ayni else 'yazıldı'}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
