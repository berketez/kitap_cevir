# -*- coding: utf-8 -*-
"""Bağımsız gözden geçirmede bulunan karşı örnekler: yeni kurallar temiz
metinde yanlış davranmamalı. Bütün cümleler sentetik; model yüklenmez."""
from __future__ import annotations

import json
import sys

import pytest

from latex_pipeline import kiril_indis, ocr_cop, sayfa_gozu, yerel_tablo as yt
from latex_pipeline.converter import MarkdownToLatex, _stash_code_fences
from latex_pipeline.qc_engine import QCEngine
from latex_pipeline.sanitizer import _is_contents_running_head


class TestYarimCeviri:
    @pytest.mark.parametrize("kaynak,cikti", [
        ("van der Waals forces", "van der Waals kuvvetleri"),
        ("Theory of de Broglie waves", "de Broglie dalgaları kuramı"),
        ("Drawings by Leonardo da Vinci", "Leonardo da Vinci'nin çizimleri"),
        ("Python for loop", "Python for döngüsü"),
        ("Transformer encoder layers", "Transformer encoder katmanları"),
        ("Policy gradient RL algorithms", "Policy gradient RL algoritmaları"),
        ("Comments on The Lantern Keeper", "The Lantern Keeper üzerine yorumlar"),
        ("density in kg", "yoğunluk in kg"),
        ("L antern model averaging, 226",
         "Fener modeli ortalaması (Lantern model averaging), 226"),
        ("Review of Keepers: The Lanterns of the Northern Harbour",
         "Keepers: The Lanterns of the Northern Harbour incelemesi"),
    ])
    def test_dogru_hucre_reddedilmez(self, kaynak, cikti):
        assert not yt.yarim_ceviri(kaynak, cikti)

    @pytest.mark.parametrize("kaynak,cikti", [
        ("Summary and practical considerations 85",
         "Özet ve practical considerations 85"),
        ("(Introduction to) Interplanetary trajectories",
         "(Giriş to) Interplanetary trajectories"),
        ("Elements of Lantern Keeping", "Elements of Fener bakımı"),
        ("Velocity and temperature profiles", "Hız ve temperature profiles"),
        ("Mass flow rate through nozzle", "Kütle debisi through nozzle"),
    ])
    def test_yarim_hucre_yakalanir(self, kaynak, cikti):
        assert yt.yarim_ceviri(kaynak, cikti)


class TestIcindekilerBasligi:
    @pytest.mark.parametrize("baslik", [["Mach", "Gas", "v"], ["Ratio", "Country", "1990"]])
    def test_sutun_basligi_olan_veri_tablosu(self, baslik):
        satirlar = [baslik, ["1.1", "Water", "20"], ["1.2", "Oil", "25"],
                    ["1.3", "Air", "31"]]
        assert yt.icindekiler_numaralari(satirlar) == set()

    def test_numarasiz_ilk_girdi_baslik_degildir(self):
        satirlar = [["Preface", "", "v"], ["1.1", "Water", "20"],
                    ["1.2", "Oil", "25"], ["1.3", "Air", "31"]]
        assert yt.icindekiler_numaralari(satirlar) == {(1, 0), (2, 0), (3, 0)}


class TestIcindekilerUstBilgisi:
    @pytest.mark.parametrize("satir", ["ii CONTENTS", r"\textit{CONTENTS} iii", "xiv Inhalt"])
    def test_ust_bilgi(self, satir):
        assert _is_contents_running_head(satir)

    @pytest.mark.parametrize("satir", ["c - İçindekiler", "d Contents", "İçindekiler"])
    def test_madde_harfi_sayfa_degildir(self, satir):
        assert not _is_contents_running_head(satir)


class TestYaklasikYineleme:
    @pytest.mark.parametrize("metin", [
        "- Reduced daily oil use of the northern harbour lantern in winter\n"
        "- daily oil use of the northern harbour lantern in winter measured at the tank\n",
        "- высокая температура газа в камере сгорания двигателя\n"
        "- температура газа в камере сгорания двигателя постоянна по длине\n",
        "**3.2** The daily oil use of the harbour lantern\n\n"
        "The daily oil use of the harbour lantern depends on the length of the night.\n",
    ])
    def test_ortak_sozlu_ayri_maddeler_silinmez(self, metin):
        yeni, _rapor = ocr_cop.ayikla_raporlu(metin, taranmis=True)
        assert yeni.strip() == metin.strip()


class TestKirilOnarimSinirlari:
    BASLIK = ("## § 1.1. Первый параграф\n\n## § 1.2. Второй параграф\n\n"
              "## § 1.3. Третий параграф\n\n## § 2.1. Четвертый параграф\n\n")

    def _onar(self, metin):
        return kiril_indis.tarama_onar(self.BASLIK + metin)[0][len(self.BASLIK):]

    @pytest.mark.parametrize("metin", [
        "Давление в т. $K$. Затем поток расширяется.",
        "Параметры газа в т. $k$. определяются по таблице.",
        "Подробнее см. § 12 работы [5] и § 21 ГОСТ.",
        r"Реакция $2\mathrm{H}_2 + \mathrm{O}_2 = 2\mathrm{H}_2\mathrm{O}$ идет быстро.",
    ])
    def test_degismez(self, metin):
        assert self._onar(metin) == metin


class TestKodCiti:
    def test_html_citinde_tek_etiket_kalir(self):
        _metin, citler = _stash_code_fences("```html\n<div>\n<pre>\n```\n")
        assert citler == ["```html\n<div>\n<pre>\n```"]

    def test_sizan_etiket_atilir(self):
        _metin, citler = _stash_code_fences("```python\nx = 1\n</pre>\n```\n")
        assert citler == ["```python\nx = 1\n```"]


def test_sekli_duyuran_cumle_yeni_paragrafla_birlesmez():
    from latex_pipeline import marker_onarim
    md = ("Из опытов видно, что зависимость тяги от давления имеет следующий вид\n\n"
          "![](_page_1_Figure_1.png)\n\n"
          "ЖРД находят широкое применение в технике. Тяга ЖРД велика. ЖРД просты.\n")
    assert "вид ЖРД" not in marker_onarim.onar_rapor(md)[0]


class TestMatrisSatiri:
    EN = ("\\section{M}\n\nThe stiffness matrix is given as follows.\n\\[\nK="
          "\\begin{bmatrix}\n1 & 0 & 0 \\\\\n0 & 0 & 0 \\\\\n0 & 0 & 0\n"
          "\\end{bmatrix}\n\\]\nIt is singular in this limit.\n")
    TR = ("\\section{M}\n\nRijitlik matrisi aşağıda verilmiştir.\n\\[\nK="
          "\\begin{bmatrix}\n1 & 0 & 0 \\\\\n0 & 0 & 0%s\n"
          "\\end{bmatrix}\n\\]\nBu limitte tekildir.\n")

    def test_yinelenen_satir_dusunce_elle_bak(self):
        r = QCEngine().analyze(self.TR % "", self.EN, manual_translation=True)
        notlar = [i for i in r.issues if "birbirinin aynı satırlardan 1" in i.message]
        assert len(notlar) == 1 and notlar[0].severity == "low" and not r.losses
        tam = QCEngine().analyze(self.TR % " \\\\\n0 & 0 & 0", self.EN,
                                 manual_translation=True)
        assert not [i for i in tam.issues if "aynı satırlardan" in i.message]

    def test_iletide_yalniz_matris_satirlari_sayilir(self):
        en = self.EN.replace("0 & 0 & 0 \\\\", "2 & 5 & 0 \\\\")
        tr = self.TR % ""
        r = QCEngine().analyze(tr, en, manual_translation=True)
        assert any("kaynaktaki 3 satırın 1 tanesi" in i.message for i in r.issues)


class TestAsiliOkuma:
    def _isci(self, tmp_path):
        kod = tmp_path / "isci.py"
        kod.write_text("import json,sys,time\ng=json.load(open(sys.argv[-1]))\n"
                       "f=open(g['cikti'],'a')\n"
                       "f.write(json.dumps({'basla': g['sayfalar'][0]})+'\\n'); f.flush()\n"
                       "time.sleep(60)\n", encoding="utf-8")
        betik = tmp_path / "isci.sh"
        betik.write_text('#!/bin/sh\nexec "%s" "%s" "$@"\n' % (sys.executable, kod))
        betik.chmod(0o755)
        return str(betik)

    def test_hic_yanit_gelmezse_kitap_birakilir(self, tmp_path, monkeypatch):
        baslatilan = []
        asil = sayfa_gozu.subprocess.Popen
        monkeypatch.setattr(sayfa_gozu.sys, "executable", self._isci(tmp_path))
        monkeypatch.setattr(sayfa_gozu.subprocess, "Popen",
                            lambda *a, **k: (baslatilan.append(1), asil(*a, **k))[1])
        assert sayfa_gozu._oku_sayfalar("x.pdf", range(30), ["en-US"], takilma_sn=1.0) == {}
        assert len(baslatilan) <= 3

    def test_okunamayan_kitap_ayni_kosuda_yeniden_denenmez(self, tmp_path, monkeypatch):
        import fitz
        pdf = tmp_path / "k.pdf"
        d = fitz.open()
        d.new_page()
        d.save(str(pdf))
        cagri = []
        monkeypatch.setattr(sayfa_gozu, "kullanilabilir", lambda: True)
        monkeypatch.setattr(sayfa_gozu, "_OKUNAMAYANLAR", set())
        monkeypatch.setattr(sayfa_gozu, "_oku_sayfalar",
                            lambda *a, **k: (cagri.append(1), {})[1])
        assert sayfa_gozu.kitap_oku(pdf, tmp_path, dil="ru") is None
        assert sayfa_gozu.kitap_oku(pdf, tmp_path, dil="ru") is None
        assert len(cagri) == 1


def test_belge_dizgisinde_sekme_yok():
    assert "\t" not in (MarkdownToLatex._consume_display_math.__doc__ or "")


def test_ozel_ad_baska_sozcugun_icinde_kanit_sayilmaz():
    """"Lanternian" kaynakta geçiyor diye düşen "(Lantern model)" kanıtlanmış
    olmaz: ad iki yanda aynı ölçüyle (sözcük başı) sayılır."""
    en = ("\\section{Flow}\n\nThe flow is Lanternian and the shear stress varies linearly "
          "with the strain rate (Lantern model) for all the cases considered here.\n")
    tr = ("\\section{Akış}\n\nAkış Lanterncidir ve kayma gerilmesi, burada ele alınan bütün "
          "durumlarda şekil değiştirme hızıyla doğrusal olarak değişir.\n")
    r = QCEngine().analyze(tr, en)
    assert any("Lantern model" in (i.context or "") + i.message for i in r.losses)


class TestBolumAraligi:
    @pytest.mark.parametrize("baslik", [
        "Bölüm 1–3: Kuvvetler", "Bölüm 2–4 İçin Sorular", "Bölüm 8 -- 9. Alıştırmalar",
        "Chapter 1 – 3 Review", "Глава 1–2. Обзор"])
    def test_aralik_etiket_sayilmaz(self, baslik):
        from latex_pipeline.sanitizer import _split_label_title
        assert _split_label_title(baslik) is None

    def test_tek_numara_etikettir(self):
        from latex_pipeline.sanitizer import _split_label_title
        assert _split_label_title("Bölüm 4 – Kuvvetler")[1:] == (4, "Kuvvetler")


def test_numarali_listenin_icindekiler_maddesi_silinmez():
    from latex_pipeline import sanitizer
    sinif = next(v for v in vars(sanitizer).values() if isinstance(v, type)
                 and hasattr(v, "_drop_contents_running_heads"))
    govde = ("Kutudan çıkanlar:\n\n1 İçindekiler\n\n2 Kılavuz\n\n3 Garanti belgesi"
             "\n\n\\chapter{Giriş}\nmetin")
    rapor = sanitizer.SanitizeReport()
    assert sinif()._drop_contents_running_heads(govde, rapor) == govde


class TestKucukKalemler:
    """Düzeltme sırasında görülüp bırakılmış küçük kusurlar."""

    @pytest.mark.parametrize("kaynak,beklenen", [
        ("NEWTON'S LAWS OF MOTION", "Newton's Laws Of Motion"),
        ("DON'T PANIC", "Don't Panic"),
        ("THE D'ALEMBERT PARADOX", "The D'Alembert Paradox"),
    ])
    def test_buyuk_harfli_baslikta_kesme_isareti(self, kaynak, beklenen):
        from latex_pipeline.translator import _smart_title_case
        assert _smart_title_case(kaynak) == beklenen

    def test_komut_olarak_yazilan_yunan_harfi_geri_doner(self):
        from latex_pipeline.yerel_dizgi import yunan_harflerini_onar
        out, n, _k = yunan_harflerini_onar(
            "Kinematik viskozite \\nu sıcaklıkla artar.",
            "The kinematic viscosity ν increases with temperature.")
        assert out == "Kinematik viskozite ν sıcaklıkla artar." and n == 1


@pytest.fixture
def hucre_cevirmeni():
    """Tablo yolunun en küçük çevirmeni: modele giden metni kaydeder."""
    from latex_pipeline.translator import LatexTranslator

    class C(LatexTranslator):
        def __init__(self):
            self.gelen = []

        def _source_is_english(self):
            return True

        def _source_code(self):
            return "en"

        def _is_unit_like_cell(self, c):
            return False

        def _toc_cell_from_heading(self, t, whole=False):
            return None

        def _translate_cell_mt(self, cell, trimmed, leading, trailing):
            self.gelen.append(trimmed)
            return leading + "MODEL" + trailing
    return C()


class TestSozcukSozcukHucre:
    @pytest.mark.parametrize("hucre", [
        "Summary of Results", "Introduction to Heat Transfer",
        "Applications of Heat Transfer", "First Law for Control Volume"])
    def test_edatli_baslik_modele_gider(self, hucre_cevirmeni, hucre):
        assert hucre_cevirmeni._translate_cell(" " + hucre + " ") == " MODEL "
        assert hucre_cevirmeni.gelen == [hucre]

    @pytest.mark.parametrize("hucre,beklenen", [
        ("Summary and Conclusions", "Özet ve Sonuçlar"),
        ("First Law of Thermodynamics", "Termodinamiğin Birinci Yasası"),
        ("Introduction 37", "Giriş 37")])
    def test_edatsiz_ya_da_tam_terim_sozlukten(self, hucre_cevirmeni, hucre, beklenen):
        assert hucre_cevirmeni._translate_cell(hucre) == beklenen
        assert hucre_cevirmeni.gelen == []
