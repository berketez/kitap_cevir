# -*- coding: utf-8 -*-
"""Kayıpsızlık kapısı: içeriği değişen display denklem (yerel model yolu).

Yerel model yolunda matematik yer tutucudan aynen geri yazılır; çevirideki
display denklem kaynaktakinden farklıysa (işaret, indis sırası, kesir) bu
kayıptır. Boru hattının kayıpsız yeniden biçimlemeleri (çevrilen
``\\text{…}``, display sonuna alınan Türkçe ek, satır bölme, eş anlamlı
komut) fark sayılmaz. Elle çeviri kipinde çevirmen bozuk formülü kaynak
PDF'ten onarabildiği için karşılaştırma yapılmaz.

Bütün metinler sentetiktir (``tests/fakes/b2_belge.py`` üstüne).
"""
from __future__ import annotations

import pytest

from latex_pipeline.qc_engine import (LOSS_FORMULA, QCEngine,
                                      _loss_display_canon)
from tests.fakes import b2_belge

EN_METIN = ("The load on the lower beam follows from the span and the two "
            "end reactions, as the next relation shows.")
TR_METIN = ("Alt kirişe binen yük, aşağıdaki bağıntının gösterdiği gibi, "
            "açıklıktan ve iki uç tepkisinden elde edilir.")
DENKLEM = ("\\begin{equation*}\n"
           "L(x) = R_1 - (R_1 - R_2) \\frac{x}{s}, \\tag{4.7}\n"
           "\\end{equation*}")


def _analiz(en_denklem: str, tr_denklem: str, elle: bool = False):
    en, tr = b2_belge.belge(3)
    en_b, tr_b = b2_belge.bloklar(en), b2_belge.bloklar(tr)
    en_b[2:2] = [EN_METIN, en_denklem]
    tr_b[2:2] = [TR_METIN, tr_denklem]
    rep = QCEngine().analyze(b2_belge.birlestir(tr_b), b2_belge.birlestir(en_b),
                             manual_translation=elle)
    return rep, [i for i in rep.losses if i.loss_kind == LOSS_FORMULA]


class TestDegisenDenklem:
    def test_ayni_denklem_kayip_degil(self):
        rep, formul = _analiz(DENKLEM, DENKLEM)
        assert not rep.losses

    @pytest.mark.parametrize("eski, yeni", [
        ("R_1 - (R_1", "R_1 + (R_1"),            # işaret
        ("(R_1 - R_2)", "(R_2 - R_1)"),          # indis sırası
        ("\\frac{x}{s}", "\\frac{s}{x}"),        # kesir
        ("L(x) = R_1", "L(x) = R_3"),            # indis
    ], ids=["isaret", "indis-sirasi", "kesir", "indis"])
    def test_degisen_denklem_kayip(self, eski, yeni):
        assert eski in DENKLEM
        rep, formul = _analiz(DENKLEM, DENKLEM.replace(eski, yeni))
        (kayip,) = formul
        assert kayip.message.startswith("Denklem değişmiş")
        assert "R_1 - (R_1 - R_2)" in kayip.source_excerpt
        assert kayip.source_span != (0, 0) and kayip.target_span != (0, 0)

    def test_elle_kipte_karsilastirma_yok(self):
        # Çevirmen taramadan bozuk gelen formülü kaynak PDF'ten onarabilir.
        rep, formul = _analiz(DENKLEM, DENKLEM.replace("R_1 - (R_1", "R_1 + (R_1"),
                              elle=True)
        assert not formul

    def test_dusen_denklem_sayim_denetiminde_kalir(self):
        # Blok sayısı azalınca "değişmiş" değil "düşmüş" yazılır; iki kez
        # yazılmaz.
        rep, formul = _analiz(DENKLEM, "")
        assert len(formul) == 1
        assert not formul[0].message.startswith("Denklem değişmiş")


class TestKayipsizYenidenBicimleme:
    """Boru hattının çeviri yanında yaptığı, içeriği değiştirmeyen farklar."""

    @pytest.mark.parametrize("en_d, tr_d", [
        # çevrilen metin ve display sonuna alınan Türkçe ek
        ("\\[\nq = a + b \\quad \\text{if } t > 0 \\text{ and } u = \\text{const}.\n\\]",
         "\\[\nq = a + b \\quad \\text{eğer } t > 0 \\text{ ve } u = \\text{sabit}\\text{'dir.}\n\\]"),
        # taşan denklemin satırlara bölünmesi
        ("\\[\nL = R_1 + R_2 + R_3 + R_4 - \\frac{w s}{2}\n\\]",
         "\\[\n\\begin{aligned}\nL &= R_1 + R_2 \\\\\n&\\quad + R_3 + R_4 - \\frac{w s}{2}\n\\end{aligned}\n\\]"),
        # eş anlamlı aksan komutu, boy komutları, sondaki noktalama, numara
        ("\\[\n\\bar{L} = \\left( R_1 - R_2 \\right) \\, \\tfrac{x}{s}, \\tag{4.8}\n\\]",
         "\\[\n\\overline{L} = ( R_1 - R_2 ) \\frac{x}{s} \\tag{4.8}\n\\]"),
    ], ids=["metin-ve-ek", "satir-bolme", "es-anlamli-komut"])
    def test_kayip_degil(self, en_d, tr_d):
        rep, formul = _analiz(en_d, tr_d)
        assert not formul

    def test_kaynak_sanitizerdan_gecince_esitleniyorsa_kayip_degil(self, monkeypatch):
        # Çeviri yanı sanitizer'dan geçmiştir. Sanitizer'ın matematikte yaptığı
        # bir normalleştirme (burada: yıldızın komutla yazılması) kaynağa da
        # uygulanınca iki blok eşitleniyorsa fark boru hattınındır.
        from latex_pipeline import sanitizer as san

        def _sahte(self, text, *args, **kwargs):
            return text.replace("R_1^{*}", "R_1^{\\ast}"), None

        monkeypatch.setattr(san.LatexSanitizer, "sanitize", _sahte)
        en_d = "\\[\nL = R_1^{*} + R_2\n\\]"
        rep, formul = _analiz(en_d, en_d.replace("R_1^{*}", "R_1^{\\ast}"))
        assert not formul
        # Aynı sahte adım gerçek bir değişikliği örtmez.
        rep, formul = _analiz(en_d, en_d.replace("R_1^{*} + R_2", "R_1^{\\ast} - R_2"))
        assert len(formul) == 1

    def test_anahtar(self):
        assert _loss_display_canon("a &= b \\\\ &\\quad + c,") == "a=b+c"
        assert _loss_display_canon("x = 1.5\\,y \\text{ m}.") == "x=1.5y"
        assert _loss_display_canon("x = 1.5 y") != _loss_display_canon("x = 15 y")
        assert _loss_display_canon("a - b") != _loss_display_canon("a + b")
        assert (_loss_display_canon("\\widehat{g}_1 \\cdot \\overline{r}")
                == _loss_display_canon("\\hat{g}_1 \\cdot \\bar{r}"))
