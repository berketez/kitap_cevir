# -*- coding: utf-8 -*-
"""Tabloya düşen basılı içindekiler: bölüm numarası ondalık sayı değildir
("4.1" → "4,1" olmaz) ve sözcük sözcük sözlük yaması yarım karışım
("Özet ve practical considerations") bırakmaz.

Model yok (sahte model, iki profil); bütün hücreler sentetiktir."""
from __future__ import annotations

import re

import pytest

from latex_pipeline import yerel_tablo as yt
from tests.fakes.c1_sahte import C1_PROFIL_ADLARI, KuralliModel, cevirmen


@pytest.fixture(params=C1_PROFIL_ADLARI)
def kur(request, fake_llm_server, monkeypatch):
    def _kur(kurallar=(), dil="en"):
        model = KuralliModel(kurallar)
        return model, cevirmen(request.param, model, fake_llm_server,
                               monkeypatch, dil)
    return _kur


def _tablo(*satirlar, sutun="l l l", on=""):
    return (on + "The opening paragraph stands here and presents the list.\n\n"
            "\\begin{table}[H]\n\\centering\n\\begin{tabular}{" + sutun + "}\n"
            "\\toprule\n" + " \\\\\n".join(satirlar) + " \\\\\n\\bottomrule\n"
            "\\end{tabular}\n\\end{table}\n")


def _satirlar(*satirlar):
    return [s.split("&") for s in satirlar]


ICINDEKILER = (
    "4 & & Harbour Lights 37", " & 4.1 & Introduction 37",
    " & 4.2 & The cost of the lamp oil 38", " & & 4.2.1 Winter storage 39",
    " & & 4.2.2 Summer storage 41", " & 4.3 & Wind and weather 44",
    "5 & & Harbour Keepers 51", " & 5.1 & Introduction 51")


class TestNumaraHucreleri:
    def test_numara_baslik_sayfa(self):
        assert yt.icindekiler_numaralari(_satirlar(*ICINDEKILER)) == {
            (1, 1), (2, 1), (5, 1), (7, 1)}

    def test_sayfa_kendi_hucresinde(self):
        assert yt.icindekiler_numaralari(_satirlar(
            "Preface & & v", "1.1 & Old lanterns & 3", "1.2 & New lanterns & 9",
            "2.1 & Keepers & 15")) == {(1, 0), (2, 0), (3, 0)}

    @pytest.mark.parametrize("satirlar", [
        # Başlığı olan ölçüm tablosu (0,1 adımlı, sayılar artıyor).
        ("Ratio & Medium & Count", "1.1 & Water & 10", "1.2 & Glass & 20",
         "1.3 & Amber & 30"),
        # Ardışık olmayan değerler.
        ("1.33 & Water & 20", "1.52 & Glass & 35", "2.42 & Diamond & 40"),
        # Sayfa sütunu azalıyor.
        ("1.1 & Water & 90", "1.2 & Glass & 35", "1.3 & Amber & 12"),
        # Artmayan değerler.
        ("1.5 & Water & 20", "1.5 & Glass & 35"),
        # Tek satır kanıt değildir.
        ("1.5 & Water & 20",),
        # Başlık sözcüğü ya da sayfa yok.
        ("1.1 & 2.2 & 3", "1.2 & 2.4 & 4"),
        ("1.1 & Water & 2.5", "1.2 & Glass & 3.5"),
    ])
    def test_veri_tablosu(self, satirlar):
        assert yt.icindekiler_numaralari(_satirlar(*satirlar)) == set()


class TestIcindekilerCevirisi:
    def test_bolum_numarasi_noktali_kalir(self, kur):
        _model, lt = kur()
        out = lt.translate(_tablo(*ICINDEKILER))
        for no in ("4.1", "4.2", "4.3", "5.1", "4.2.1", "4.2.2"):
            assert re.search(r"(?<![\d.,])" + re.escape(no) + r"(?![\d,])", out), out
        assert not re.search(r"\b[45],\d", out), out

    def test_olcum_sutunu_virgule_doner(self, kur):
        _model, lt = kur()
        out = lt.translate(_tablo(
            "Ratio & Medium & Count", " 1.33 & Water & 20 ",
            "1.52 & Glass & 35", "2.42 & Diamond & 40"))
        assert "1,33" in out and "1,52" in out and "2,42" in out, out

    def test_yarim_sozluk_yamasi_yazilmaz(self, kur):
        model, lt = kur([
            (r"Summary and curious observations", lambda t, tr: t.replace(
                "Summary and curious observations", "Özet ve ilginç gözlemler")),
            (r"\(Introduction to\) Lanternmaking crafts", lambda t, tr:
                "Fener yapımı sanatlarına (giriş)")])
        out = lt.translate(_tablo(
            "6.1 & Harbour maps & 80",
            "6.2 & Summary and curious observations & 85",
            "6.3 & (Introduction to) Lanternmaking crafts & 91"))
        assert "Özet ve ilginç gözlemler" in out, out
        assert "Fener yapımı sanatlarına (giriş)" in out, out
        assert "curious" not in out and "crafts" not in out

    def test_model_ceviremezse_kaynak_aynen_kalir(self, kur):
        # Model ya yankılıyor ya da yarım çeviriyor: karışım yazılmaz.
        for cikti in ("Summary and curious observations",
                      "Özet ve curious observations"):
            _model, lt = kur([(r"curious observations", lambda t, tr: cikti)])
            out = lt.translate(_tablo(
                "6.1 & Harbour maps & 80",
                "6.2 & Summary and curious observations & 85"))
            assert "Summary and curious observations" in out, out
            assert "Özet ve curious" not in out
            assert lt.stats.table_cells_kept_source >= 1

    def test_govde_basliginin_cevirisi_kullanilir(self, kur):
        model, lt = kur([
            (r"Winter storage of the oil", lambda t, tr: "Yağın Kışlık Deposu")])
        out = lt.translate(_tablo(
            "6.1 & Harbour maps & 80", "6.2 & Winter storage of the oil & 85",
            "6.3 & 6.3.1 Winter storage of the oil 86",
            on="\\section{Winter storage of the oil}\n\n"))
        assert "6.3.1 Yağın Kışlık Deposu 86" in out, out


class TestKuralSatirindanSonra:
    def test_ilk_sayi_hucresi_de_virgule_doner(self, kur):
        """\\midrule ardındaki ilk hücre komuta yapışıktır; sütun iki ayrı
        ondalık yazımla basılmamalı."""
        _model, lt = kur()
        out = lt.translate(_tablo("Ratio & Count & Width\\\\\n\\midrule\n0.75 & 12 & 1.5",
                                  "0.95 & 14 & 2.5"))
        assert "\\midrule\n0,75 & 12 & 1,5" in out, out
        assert "0,95 & 14 & 2,5" in out and "0.75" not in out


class TestYarimCeviri:
    @pytest.mark.parametrize("kaynak, cikti, dil", [
        ("Summary and practical considerations 85",
         "Özet ve practical considerations 85", "en"),
        ("(Introduction to) Interplanetary trajectories",
         "(Giriş to) Interplanetary trajectories", "en"),
        ("Material und Methode", "Malzeme und Methode", "de"),
        ("Théorie des mesures pratiques", "Kuram des mesures pratiques", "fr"),
        ("Medidas prácticas del aceite", "Medidas prácticas yağ", "es"),
    ])
    def test_yarim(self, kaynak, cikti, dil):
        assert yt.yarim_ceviri(kaynak, cikti, dil)
        assert yt.hucre_durumu(kaynak, cikti, dil) == yt.HUCRE_KAYNAK_DILDE

    @pytest.mark.parametrize("kaynak, cikti, dil", [
        ("Kräfte nach van der Waals", "van der Waals kuvvetleri", "de"),
        ("Théorie des ondes de de Broglie", "de Broglie dalgaları kuramı", "fr"),
        ("Disegni di Leonardo da Vinci", "Leonardo da Vinci çizimleri", "it"),
        ("Ecuación de van der Waals", "van der Waals denklemi", "es"),
    ])
    def test_ad_parcacigi_yarim_ceviri_degildir(self, kaynak, cikti, dil):
        assert not yt.yarim_ceviri(kaynak, cikti, dil)

    @pytest.mark.parametrize("kaynak, cikti", [
        ("Monte Carlo simulation", "Monte Carlo benzetimi"),
        ("The model of the film", "Filmin model yapısı"),
        ("Lagrange Point stability 81", "Lagrange Noktası kararlılığı 81"),
        ("Harbour maps", "Harbour maps"),               # yankı: ayrı ölçüt
        ("$x_a$ over $x_b$ ratio", "$x_a$ / $x_b$ oranı"),
        # Çevirinin yanındaki özgün terim, Latince kalıp, Roma rakamı, etiket.
        ("Certainty effect, 12", "Kesinlik etkisi (certainty effect), 12"),
        ("Ex post preferences", "Ex post tercihler"),
        ("Ex post Northlight outcomes", "Ex post Northlight sonuçları"),
        ("Attributable risk (PAR), 32", "Atfedilebilir risk (PAR), 32"),
        ("Decision analysis (DA), xiii, 4", "Karar analizi (DA), xiii, 4"),
        ("Oil use (litres).\\label{tab:oil-use}",
         "Yağ kullanımı (litre).\\label{tab:oil-use}"),
    ])
    def test_tam(self, kaynak, cikti):
        assert not yt.yarim_ceviri(kaynak, cikti)
