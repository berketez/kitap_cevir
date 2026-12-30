# -*- coding: utf-8 -*-
"""Yerel model yolunda iki dizgi kusuru: altyazı etiketinin cümlenin içine
kayması ve sözlük teriminin cümle başında küçük kalması. Model yüklenmez;
cümleler uydurmadır."""
from __future__ import annotations

import pytest

from latex_pipeline.config import PipelineConfig
from latex_pipeline.translator import LatexTranslator
from latex_pipeline.yerel_dizgi import cumle_basi_buyut


class TestCumleBasi:
    KAYNAK = "Wärme ist Energie. Wer die Leitung versteht, kann Schichten bemessen."

    def test_paragraf_ve_ic_cumle_basi_buyur(self):
        assert cumle_basi_buyut(
            "ısı bir enerjidir. ısı iletimini anlayan kişi katmanları ölçebilir.",
            self.KAYNAK) == (
            "Isı bir enerjidir. Isı iletimini anlayan kişi katmanları ölçebilir.", 2)

    def test_turkce_i(self):
        assert cumle_basi_buyut("iletim yavaştır.", "Conduction is slow.") == (
            "İletim yavaştır.", 1)

    @pytest.mark.parametrize("ceviri,kaynak", [
        # denklemden sonra süren parça kaynakta da küçük başlar
        ("burada hız sabittir.", "where the speed is constant."),
        # kaynakta aynen geçen sözcük
        ("pH değeri düşüktür.", "The pH value is low."),
        ("k-means yöntemi hızlıdır.", "Clustering with k-means is fast."),
        # cümle içinden alınmış kısa vurgu parçası (Almancada ad büyük yazılır)
        ("ısı iletimi", "Wärmeleitung"),
        # kısaltmadan ve sıra sayısından sonra küçük harf doğrudur
        ("Koşullar bkz. şekil iki ve yakl. üç katıdır.", "Conditions are given in the figure."),
        ("Sonuç 3. bölümde verildi.", "The result is given in Section 3."),
        # zaten büyük
        ("Isı bir enerjidir. Bu açıktır.", "Heat is energy. This is clear."),
        ("", "Heat is energy."), ("ısı", ""),
    ])
    def test_dokunulmaz(self, ceviri, kaynak):
        assert cumle_basi_buyut(ceviri, kaynak) == (ceviri, 0)

    def test_kaynakta_kucuk_baslayan_cumle_varsa_ic_sinira_dokunulmaz(self):
        kaynak = "The basin was closed. e-mail arrived later. Nobody answered."
        assert cumle_basi_buyut("Havza kapalıydı. ileti sonra geldi.", kaynak)[1] == 0


def _cevirmen(*stash):
    c = LatexTranslator(PipelineConfig(), source_lang="de")
    c._stash_list = list(stash)
    return c


class TestAltyaziEtiketi:
    ETIKET = "\\textbf{Tabelle 1.1:}"
    KAYNAK = "<<LATEX_0>> Richtwerte der Dichte <<LATEX_1>> und der Masse <<LATEX_2>>"

    def test_cumlenin_icine_kayan_etiket_basa_alinir(self):
        c = _cevirmen(self.ETIKET, "$a$", "$b$")
        assert c._caption_label_first(
            self.KAYNAK, "Yoğunluğun <<LATEX_1>> ve <<LATEX_0>> kütlenin <<LATEX_2>> değerleri"
        ) == "<<LATEX_0>> Yoğunluğun <<LATEX_1>> ve kütlenin <<LATEX_2>> değerleri"

    def test_iki_noktasi_disarida_duran_etiket(self):
        c = _cevirmen("Figure 1.2")
        assert c._caption_label_first(
            "<<LATEX_0>>: The harbour map.", "Liman haritası <<LATEX_0>>: ."
        ) == "<<LATEX_0>>: Liman haritası."

    @pytest.mark.parametrize("kaynak,ceviri,stash", [
        # etiket zaten başta
        (KAYNAK, "<<LATEX_0>> Yoğunluğun değerleri", (ETIKET,)),
        # baştaki yer tutucu etiket değil: Türkçe söz dizimi onu taşıyabilir
        ("<<LATEX_0>> versus time", "Zamana karşı <<LATEX_0>>", ("$x$",)),
        ("<<LATEX_0>> in the basin", "Havzadaki <<LATEX_0>>", ("\\textit{Heron}",)),
        # etiket çeviride yok ya da iki kez var: karar öteki bekçilerin
        (KAYNAK, "Yoğunluğun değerleri", (ETIKET,)),
        (KAYNAK, "Yoğunluk <<LATEX_0>> ve <<LATEX_0>> kütle", (ETIKET,)),
        ("Values in <<LATEX_0>>", "<<LATEX_0>> içindeki değerler", (ETIKET,)),
    ])
    def test_dokunulmaz(self, kaynak, ceviri, stash):
        assert _cevirmen(*stash)._caption_label_first(kaynak, ceviri) == ceviri

    def test_ceviri_akisinda(self, monkeypatch):
        """Model etiketi ortaya koysa da belgede etiket başta basılır."""
        c = _cevirmen()
        govde = ("Der Hafen ist sehr alt und liegt im Norden der Stadt.\n\n"
                 "\\begin{table}[H]\n\\centering\n\\caption*{\\textbf{Tabelle 1.1:} "
                 "Richtwerte der alten Lager im Hafen}\n\\end{table}\n")

        def toplu(metinler, **_k):
            return [m.replace("<<LATEX_0>> Richtwerte der alten Lager im Hafen",
                              "Limandaki eski <<LATEX_0>> depoların değerleri") for m in metinler]

        monkeypatch.setattr(c, "_safe_translate_batch", toplu)
        c._stash_list = [self.ETIKET]
        cikti = c._translate_structured(govde.replace(self.ETIKET, "<<LATEX_0>>"))
        assert "\\caption*{<<LATEX_0>> Limandaki eski depoların değerleri}" in cikti
        assert c.stats.caption_labels_moved == 1
