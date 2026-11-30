"""Hedefli yeniden deneme (Phase 5.8): kaynak karşılığı kesin değilse satır
yeniden çevrilmez; komşu satırın kopyası yazılmaz.

Kırmızı kanıt (düzeltmeden önce): çevrilmemiş bir liste maddesinin kaynak
karşılığı yalnız ortak yapı adına (``\\item``) ve satır yakınlığına göre
seçiliyordu. Çeviri gövdesi kaynağa göre bir satır kaymışken en yakın
``\\item`` KOMŞU maddeydi; onun çevirisi çevrilmemiş maddenin üstüne
yazıldı: madde kayboldu, komşusu iki kez çıktı, puan 100, çıkış 0.

Metinler sentetiktir.
"""

from __future__ import annotations

import json
import os
import subprocess
import sys

import pytest

import translate_book as tb
from tests.fakes.b3_sahte_kosu import epub_yaz, istek_metni, markdown
from tests.fakes.fake_llm_server import FakeLLMServer

# Kaynak: bir satır fazla boş satır (çeviride sanitizer tek boş satıra indirir
# -> çeviri gövdesi kaynağa göre bir satır kayar).
_KAYNAK = r"""\chapter{Garden Rules}

Every visitor of the garden should read these rules before entering.


\section{General Rules}

The following rules apply to all visitors without exception:

\begin{itemize}
  \item Visitors must stay on the marked gravel paths at all times.
  \item Dogs are welcome when they are kept on a short leash.
  \item Nobody may pick the flowers growing along the old wall.
  \item Bicycles have to be parked next to the northern gate.
  \item The garden closes one hour before sunset every evening.
\end{itemize}

The keeper may ask any visitor to leave who ignores these rules.
"""

# Model 3. maddeyi çeviremedi (yankı): madde kaynak dilde kaldı.
_CEVIRI = r"""\chapter{Bahçe Kuralları}

Bahçenin her ziyaretçisi içeri girmeden önce bu kuralları okumalıdır.

\section{Genel Kurallar}

Aşağıdaki kurallar istisnasız bütün ziyaretçiler için geçerlidir:

\begin{itemize}
  \item Ziyaretçiler her zaman işaretli çakıl yollarda kalmalıdır.
  \item Köpekler kısa bir tasmayla tutulduklarında hoş karşılanır.
  \item Nobody may pick the flowers growing along the old wall.
  \item Bisikletler kuzey kapısının yanına park edilmelidir.
  \item Bahçe her akşam gün batımından bir saat önce kapanır.
\end{itemize}

Bekçi bu kuralları görmezden gelen her ziyaretçiden ayrılmasını isteyebilir.
"""

# Sahte model: sözlükteki cümleleri çevirir; 3. madde sözlükte YOK (yankı).
_SOZLUK = {
    "Garden Rules": "Bahçe Kuralları",
    "General Rules": "Genel Kurallar",
    "Visitors must stay on the marked gravel paths at all times.":
        "Ziyaretçiler her zaman işaretli çakıl yollarda kalmalıdır.",
    "Dogs are welcome when they are kept on a short leash.":
        "Köpekler kısa bir tasmayla tutulduklarında hoş karşılanır.",
    "Bicycles have to be parked next to the northern gate.":
        "Bisikletler kuzey kapısının yanına park edilmelidir.",
    "The garden closes one hour before sunset every evening.":
        "Bahçe her akşam gün batımından bir saat önce kapanır.",
}
_CEVRILEMEYEN = "Nobody may pick the flowers"
_KOMSU_CEVIRI = "Köpekler kısa bir tasmayla"


def _sahte_yanit(text, body):
    _talimat, metin = istek_metni(body)
    for en, tr in _SOZLUK.items():
        metin = metin.replace(en, tr)
    return metin


class TestKaynakKarsiligi:
    def test_kaynak_dilde_kalan_madde_kendi_kaynagiyla_eslesir(self):
        en = _KAYNAK.split("\n")
        tr = _CEVIRI.split("\n")
        li = next(i for i, s in enumerate(tr) if _CEVRILEMEYEN in s)
        karsilik = tb._segment_retry_kaynak_satiri(tr[li], li, en)
        assert _CEVRILEMEYEN in karsilik

    def test_yalniz_yapisi_ortak_cevrilmis_madde_eslesmez(self):
        # Türkçe madde, içerik çapası (sayı, formül, başvuru) yok: beş \item
        # adaydan hangisi olduğu kesin değil -> boş (yeniden çevrilmez).
        en = _KAYNAK.split("\n")
        tr = _CEVIRI.split("\n")
        li = next(i for i, s in enumerate(tr) if _KOMSU_CEVIRI in s)
        assert tb._segment_retry_kaynak_satiri(tr[li], li, en) == ""

    def test_sayi_capasi_tek_adayi_secer(self):
        en = [r"\begin{itemize}",
              r"  \item The tank holds 42 litres of water.",
              r"  \item The pump delivers 17 litres per minute.",
              r"\end{itemize}"]
        tr_line = r"  \item Depo 42 litre su alır ve 99 kez doldurulur."
        assert "42 litres" in tb._segment_retry_kaynak_satiri(tr_line, 2, en)

    def test_esit_capali_iki_aday_kesin_degil(self):
        en = [r"  \item Close valve 3 before the test.",
              r"  \item Open valve 3 after the test."]
        tr_line = r"  \item Vana 3 kapatılır ve 12 dakika beklenir."
        assert tb._segment_retry_kaynak_satiri(tr_line, 0, en) == ""

    def test_ayni_metinli_adaylar_kesin_sayilir(self):
        # Kaynakta aynı madde iki kez: hangisi seçilse içerik aynı.
        en = [r"  \item Nobody may pick the flowers here.",
              r"  \item Nobody may pick the flowers here."]
        tr_line = r"  \item Nobody may pick the flowers here."
        assert tb._segment_retry_kaynak_satiri(tr_line, 1, en) == en[0]

    def test_yapisal_capa_yoksa_tahmin_yok(self):
        en = ["A plain sentence about the garden.", "Another plain sentence."]
        assert tb._segment_retry_kaynak_satiri("A plain sentence about the garden.", 0, en) == ""


class TestKomsuKopyasi:
    def test_komsu_satirin_aynisi_reddedilir(self):
        tr = _CEVIRI.split("\n")
        en = _KAYNAK.split("\n")
        li = next(i for i, s in enumerate(tr) if _CEVRILEMEYEN in s)
        komsu = next(s for s in tr if _KOMSU_CEVIRI in s)
        kaynak = next(s for s in en if _CEVRILEMEYEN in s)
        assert tb._segment_retry_komsu_kopyasi(komsu, li, tr, kaynak, en)

    def test_kaynakta_da_yinelenen_satir_kopya_sayilmaz(self):
        en = [r"  \item Yes.", r"  \item Yes."]
        tr = [r"  \item Evet.", r"  \item Yes."]
        assert not tb._segment_retry_komsu_kopyasi(r"  \item Evet.", 1, tr, en[1], en)

    def test_yeni_ceviri_kopya_degil(self):
        tr = _CEVIRI.split("\n")
        en = _KAYNAK.split("\n")
        li = next(i for i, s in enumerate(tr) if _CEVRILEMEYEN in s)
        kaynak = next(s for s in en if _CEVRILEMEYEN in s)
        yeni = r"  \item Kimse eski duvar boyunca büyüyen çiçekleri koparamaz."
        assert not tb._segment_retry_komsu_kopyasi(yeni, li, tr, kaynak, en)


@pytest.mark.sahte_sunucu
def test_ceviremeyen_madde_komsusunun_cevirisiyle_ezilmez(tmp_path):
    """Gerçek süreç (--resume ile Phase 5.5'ten başlar) + sahte Ollama."""
    veri = tmp_path / "veri"
    (veri / "config").mkdir(parents=True)
    sunucu = FakeLLMServer("ollama", models=["sahte"], reply=_sahte_yanit, delay_s=0.0)
    try:
        (veri / "config" / "mt_sources.json").write_text(
            json.dumps({"ollama": {"url": sunucu.url}}), encoding="utf-8")
        kitap = epub_yaz(tmp_path / "kaynak" / "kitap.epub")
        cikti = tmp_path / "cikti"
        (cikti / "source").mkdir(parents=True)
        (cikti / "full_book.md").write_text(markdown(12), encoding="utf-8")
        tb.write_extraction_info(cikti, kitap, "epub")
        (cikti / "source" / "body.tex").write_text(_KAYNAK, encoding="utf-8")
        (cikti / "source" / "translated_body.tex").write_text(_CEVIRI, encoding="utf-8")
        env = dict(os.environ, KITAPCEVIR_VERI_KOKU=str(veri), PYTHONUNBUFFERED="1")
        env.pop("KITAPCEVIR_EVENT_LOG", None)
        komut = [sys.executable, str(tb.PROJECT_ROOT / "translate_book.py"), str(kitap),
                 "--name", "bahce", "--output-dir", str(cikti),
                 "--mt-engine", "ollama:sahte", "--kaynak-dil", "en",
                 "--skip-compile", "--no-epub-output", "--resume",
                 "--book-type", "science"]
        p = subprocess.run(komut, cwd=tb.PROJECT_ROOT, env=env,
                           capture_output=True, text=True, timeout=600)
    finally:
        sunucu.stop()
    assert p.returncode in (0, 3), p.stdout[-2000:] + p.stderr[-2000:]
    assert "Phase 5.8" in (cikti / "pipeline.log").read_text(encoding="utf-8")
    son = (cikti / "source" / "translated_body.tex").read_text(encoding="utf-8")
    maddeler = [s.strip() for s in son.splitlines() if s.strip().startswith("\\item")]
    assert len(maddeler) == 5, (p.returncode, maddeler)
    assert sum(_KOMSU_CEVIRI in m for m in maddeler) == 1, maddeler
    # Kayıpsız: 3. madde ya çevrildi ya kaynak dilde duruyor (silinmedi).
    assert any(_CEVRILEMEYEN in m for m in maddeler), maddeler
