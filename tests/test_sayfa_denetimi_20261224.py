# -*- coding: utf-8 -*-
"""Taranmış kitapta ikinci okuma: yan yatık sayfa, kayıp denetimi, rapor.

Vision burada çağrılmaz; okuma sonucu elle kurulmuş nesnelerdir (cümleler
uydurmadır). Son sınıftaki tek test gerçek Vision ister, yoksa atlanır."""
from __future__ import annotations

import json
import logging
import sys
from pathlib import Path
from types import SimpleNamespace

import fitz
import pytest

from latex_pipeline import kayip_kurtarma as kk
from latex_pipeline import ocr_rapor, sayfa_gozu
from latex_pipeline.sayfa_gozu import Okuma

SATIR_BOYU = 0.02


def _satirlar(metinler, y0=0.1, x0=0.1, x1=0.9, guven=1.0):
    """Alt alta tam genişlikte satırlar: [metin, güven, kutu]."""
    return [[m, guven, [x0, round(y0 + i * SATIR_BOYU, 4), x1,
                        round(y0 + i * SATIR_BOYU + 0.016, 4)]]
            for i, m in enumerate(metinler)]


def _okuma(*sayfalar, acilar=()):
    return Okuma("en", len(sayfalar), {
        i: {"aci": dict(acilar).get(i, 0), "satir": s} for i, s in enumerate(sayfalar)})


GOVDE_1 = [
    "The harbour master kept a careful ledger of every vessel",
    "that entered the northern basin during the long winter",
    "and he noted the weight of the cargo in a second column.",
]
KAYIP = [
    "Nobody remembered why the copper lantern was painted green",
    "before the bridge collapsed into the frozen estuary.",
]
GOVDE_2 = [
    "Later editions of the ledger mention three foreign captains",
    "whose signatures were copied by an apprentice clerk",
    "and stored inside a cedar box beneath the staircase.",
]


def _md(*paragraflar):
    return "\n\n".join(" ".join(p) if isinstance(p, list) else p for p in paragraflar)


class TestDuzyaziKurtarma:
    def test_kayip_paragraf_yerine_konur(self):
        md = _md(GOVDE_1, GOVDE_2)
        yeni, r = kk.taranmis_denetle(md, _okuma(_satirlar(GOVDE_1 + KAYIP + GOVDE_2)))
        assert yeni == _md(GOVDE_1, KAYIP, GOVDE_2)
        assert [(k["sayfa"], k["tur"]) for k in r.kurtarilan] == [(1, "duzyazi")]
        assert r.kayip == []

    def test_eksiksiz_metinde_hicbir_sey_degismez(self):
        md = _md(GOVDE_1, KAYIP, GOVDE_2)
        yeni, r = kk.taranmis_denetle(md, _okuma(_satirlar(GOVDE_1 + KAYIP + GOVDE_2)))
        assert yeni == md and not r.kayip and not r.kurtarilan

    def test_harf_hatasi_kayip_sayilmaz(self):
        md = _md(GOVDE_1, KAYIP, GOVDE_2)
        bozuk = [m.replace("copper", "coppor").replace("frozen", "frozon") for m in KAYIP]
        yeni, r = kk.taranmis_denetle(md, _okuma(_satirlar(GOVDE_1 + bozuk + GOVDE_2)))
        assert yeni == md and not r.kayip and not r.kurtarilan

    def test_gorsel_cikmis_paragrafin_metni_gorselin_ardina(self):
        gorsel = "![](_page_0_Figure_3.jpeg)"
        md = _md(GOVDE_1, gorsel, GOVDE_2)
        yeni, r = kk.taranmis_denetle(md, _okuma(_satirlar(GOVDE_1 + KAYIP + GOVDE_2)))
        assert yeni == _md(GOVDE_1, gorsel, KAYIP, GOVDE_2)
        assert len(r.kurtarilan) == 1

    def test_formullu_cumle_metne_konmaz_listelenir(self):
        formullu = ["where the lantern brightness b = 3a + 2 measures copper"]
        md = _md(GOVDE_1, GOVDE_2)
        yeni, r = kk.taranmis_denetle(md, _okuma(_satirlar(GOVDE_1 + formullu + GOVDE_2)))
        assert yeni == md and not r.kurtarilan
        assert [k["tur"] for k in r.kayip] == ["duzyazi"]

    def test_yinelenen_ust_bilgi_kayip_degildir(self):
        sayfalar = [_satirlar(["Chronicles of the Northern Harbour Office"] + g, y0=0.05)
                    for g in (GOVDE_1, KAYIP, GOVDE_2)]
        md = _md(GOVDE_1, KAYIP, GOVDE_2)
        yeni, r = kk.taranmis_denetle(md, _okuma(*sayfalar))
        assert yeni == md and not r.kayip and not r.kurtarilan

    def test_kenardaki_satir_iki_sayfada_yineleniyorsa_ust_bilgidir(self):
        ust = "12 Chronicles of the early northern harbour"
        sayfalar = [_satirlar([ust.replace("12", no)], y0=0.05) + _satirlar(g)
                    for no, g in (("12", GOVDE_1), ("14", GOVDE_2))]
        md = _md(GOVDE_1, GOVDE_2)
        yeni, r = kk.taranmis_denetle(md, _okuma(*sayfalar))
        assert yeni == md and not r.kayip and not r.kurtarilan

    def test_harita_etiketleri_metne_konmaz(self):
        s = _satirlar(GOVDE_1) + _satirlar(["Lutetia BELGIEN Limes GALLIEN Massilia"], y0=0.4) \
            + _satirlar(GOVDE_2, y0=0.6)
        md = _md(GOVDE_1, GOVDE_2)
        yeni, r = kk.taranmis_denetle(md, _okuma(s))
        assert yeni == md and not r.kayip and not r.kurtarilan

    def test_dar_kayip_satir_metne_konmaz_listelenir(self):
        s = _satirlar(GOVDE_1) + _satirlar(["the copper lantern was painted"], y0=0.4, x1=0.3) \
            + _satirlar(GOVDE_2, y0=0.6)
        md = _md(GOVDE_1, GOVDE_2)
        yeni, r = kk.taranmis_denetle(md, _okuma(s))
        assert yeni == md and [k["tur"] for k in r.kayip] == ["duzyazi"]

    def test_sekil_ici_etiketler_kayip_degildir(self):
        etiketler = [["fuel inlet", 1.0, [0.2, 0.5, 0.3, 0.515]],
                     ["cooling jacket", 1.0, [0.6, 0.55, 0.75, 0.565]],
                     ["0,9", 1.0, [0.1, 0.6, 0.13, 0.615]]]
        md = _md(GOVDE_1, GOVDE_2)
        _y, r = kk.taranmis_denetle(md, _okuma(_satirlar(GOVDE_1 + GOVDE_2) + etiketler))
        assert not r.kayip and not r.kurtarilan

    def test_benzer_cumlelerden_dusen_bulunur(self):
        a = ["Therefore the condition matches purely longitudinal vibrations",
             "of the chamber and the pipes that surround the furnace."]
        b = ["Therefore the condition matches purely circumferential vibrations",
             "of the chamber and the pipes that surround the furnace."]
        md = _md(GOVDE_1, a, GOVDE_2)
        yeni, r = kk.taranmis_denetle(md, _okuma(_satirlar(GOVDE_1 + a + GOVDE_2 + b + KAYIP)))
        bulunan = " ".join(str(k["metin"]) for k in r.kayip + r.kurtarilan)
        assert "circumferential" in bulunan
        assert "longitudinal" not in bulunan


class TestDusenSozcuk:
    def test_dusen_sozcuk_yerine_konur(self):
        md = _md(GOVDE_1, GOVDE_2).replace("careful ledger", "ledger")
        yeni, r = kk.taranmis_denetle(md, _okuma(_satirlar(GOVDE_1 + GOVDE_2)))
        assert yeni == _md(GOVDE_1, GOVDE_2)
        assert [k["eksik"] for k in r.kurtarilan] == ["careful"]

    def test_satir_sonu_tireli_yari_bitisik_yazilir(self):
        govde = [GOVDE_1[0], "that entered the northern basin during the thunder-",
                 "storm and noted the weight of the cargo in a column."]
        tam = " ".join(govde).replace("thunder- storm", "thunderstorm")
        md = _md(tam.replace("thunderstorm", "storm"), GOVDE_2)
        yeni, r = kk.taranmis_denetle(md, _okuma(_satirlar(govde + GOVDE_2)))
        assert yeni == _md(tam, GOVDE_2)
        assert len(r.kurtarilan) == 1

    def test_yer_degistirmis_sozcuk_eklenmez(self):
        md = _md(GOVDE_1, GOVDE_2).replace("a careful ledger of every vessel",
                                           "a ledger of every careful vessel")
        yeni, r = kk.taranmis_denetle(md, _okuma(_satirlar(GOVDE_1 + GOVDE_2)))
        assert yeni == md and not r.kurtarilan

    def test_tablo_satirina_sozcuk_eklenmez(self):
        tablo = "| " + " ".join(GOVDE_1).replace("careful ", "") + " | 12 |"
        md = _md(tablo, GOVDE_2)
        yeni, _r = kk.taranmis_denetle(md, _okuma(_satirlar(GOVDE_1 + GOVDE_2)))
        assert yeni == md


def _numara(metin, y):
    return [metin, 1.0, [0.84, y, 0.91, y + 0.016]]


class TestDenklemNumarasi:
    def _denetle(self, md):
        satirlar = (_satirlar(GOVDE_1) + [_numara("(9.86)", 0.3), _numara("(9.87)", 0.4),
                                          _numara("(9.88)", 0.5)]
                    + _satirlar(GOVDE_2, y0=0.6))
        return kk.taranmis_denetle(md, _okuma(satirlar))[1]

    def test_dusen_numara_listelenir(self):
        md = _md(GOVDE_1, r"$$a = b \tag{9.86}$$", r"$$c = d. \qquad (9.88)$$", GOVDE_2)
        r = self._denetle(md)
        assert [(k["tur"], k["metin"]) for k in r.kayip] == [("denklem_no", "(9.87)")]

    def test_etiketli_ve_duz_numaralar_kayip_degil(self):
        md = _md(GOVDE_1, r"$$a = b \tag{9.86}$$", "$$c = d$$\n (9.87)",
                 r"$$e = f. \qquad (9.88)$$", GOVDE_2)
        assert self._denetle(md).kayip == []

    def test_siraya_uymayan_numara_ikinci_okumanin_hatasidir(self):
        satirlar = _satirlar(GOVDE_1) + [_numara("(9.86)", 0.3), _numara("(9.37)", 0.4),
                                         _numara("(9.88)", 0.5)]
        md = _md(GOVDE_1, r"$$a = b \tag{9.86}$$", r"$$c = d \tag{9.87}$$",
                 r"$$e = f \tag{9.88}$$")
        assert kk.taranmis_denetle(md, _okuma(satirlar))[1].kayip == []


class TestAltyazi:
    ALT = "Figure 8.35. Arrangement of the brass valves on the furnace lid"

    def test_dusen_altyazi_listelenir_metne_konmaz(self):
        md = _md(GOVDE_1, GOVDE_2)
        s = _satirlar(GOVDE_1) + _satirlar([self.ALT], y0=0.4) + _satirlar(GOVDE_2, y0=0.6)
        yeni, r = kk.taranmis_denetle(md, _okuma(s))
        assert yeni == md
        assert [(k["tur"], k["metin"]) for k in r.kayip] == [("altyazi", self.ALT)]

    @pytest.mark.parametrize("satir", [
        "Figure 8.35. Arrangement of the brass valves on the furnace lid",
        "Figurc 8 35 Arrangement of the brass valves on the furnace lid",
        "**Fig. 8.35.** Arrangement of the brass valves on the furnace lid",
        "Figure 8.85. Arrangement of the brass valves on the furnace lid",
    ])
    def test_etiketi_ya_da_numarasi_bozuk_altyazi_kayip_degil(self, satir):
        md = _md(GOVDE_1, satir, GOVDE_2)
        s = _satirlar(GOVDE_1) + _satirlar([self.ALT], y0=0.4) + _satirlar(GOVDE_2, y0=0.6)
        assert kk.taranmis_denetle(md, _okuma(s))[1].kayip == []


SAYILAR = [["1.10", "2.35", "7.41", "9.02"], ["1.20", "2.61", "7.77", "9.38"],
         ["1.30", "2.94", "8.05", "9.66"], ["1.40", "3.18", "8.36", "9.91"]]


def _tablo_satirlari(tablo=SAYILAR, y0=0.3):
    return [[h, 1.0, [0.1 + 0.2 * c, y0 + 0.03 * r, 0.16 + 0.2 * c, y0 + 0.03 * r + 0.016]]
            for r, sira in enumerate(tablo) for c, h in enumerate(sira)]


def _md_tablo(tablo):
    s = ["| " + " | ".join(r) + " |" for r in tablo]
    return "\n".join([s[0], "|" + "---|" * len(tablo[0])] + s[1:])


class TestTablo:
    def _denetle(self, *orta):
        s = _satirlar(GOVDE_1) + _tablo_satirlari() + _satirlar(GOVDE_2, y0=0.6)
        return kk.taranmis_denetle(_md(GOVDE_1, *orta, GOVDE_2), _okuma(s))[1].kayip

    def test_saglam_ve_devrik_tablo_kayip_degil(self):
        assert self._denetle(_md_tablo(SAYILAR)) == []
        assert self._denetle(_md_tablo([list(k) for k in zip(*SAYILAR)])) == []

    def test_dusen_tablo_listelenir(self):
        (k,) = self._denetle()
        assert k["tur"] == "tablo" and k["sayi"] == 16 and k["eksik_sayi"] == 16

    def test_hucreleri_karisan_tablo_listelenir(self):
        duz = [h for r in SAYILAR for h in r]
        karisik = [duz[(i * 7) % 16] for i in range(16)]
        kayit = self._denetle(_md_tablo([karisik[i:i + 4] for i in range(0, 16, 4)]))
        assert [k["tur"] for k in kayit] == ["tablo"] and kayit[0]["eksik_sayi"] == 0


class TestYon:
    def test_yukari_okunan_yazi_90(self):
        s = [("Table of gases and temperatures", 1.0, None, (0.0, 0.3))] * 4
        assert sayfa_gozu.okuma_acisi(s) == 90
        assert sayfa_gozu.okuma_acisi([(m, g, k, (0.0, -0.3)) for m, g, k, _y in s]) == 270

    def test_satir_sayisi_degil_harf_sayisi_oylar(self):
        dik = [("12", 1.0, None, (0.1, 0.0))] * 20
        yan = [("Characteristics of the liquid mixtures used", 1.0, None, (0.0, 0.4))] * 3
        assert sayfa_gozu.okuma_acisi(dik + yan) == 90

    def test_kismen_dik_sayfa_donmez(self):
        duz = [("The ordinary paragraph continues below the table", 1.0, None, (0.7, 0.0))] * 4
        yan = [("Characteristics of the liquid mixtures used", 1.0, None, (0.0, 0.4))] * 4
        assert sayfa_gozu.okuma_acisi(duz + yan) == 0
        assert sayfa_gozu.okuma_acisi([]) == 0

    def _pdf(self, yol: Path) -> Path:
        doc = fitz.open()
        for aci in (0, 90, 0):
            sayfa = doc.new_page()
            for i in range(20):
                metin = "Characteristics of the liquid mixtures, row %d" % i
                nokta = (72 + 14 * i, 700) if aci else (72, 72 + 14 * i)
                sayfa.insert_text(nokta, metin, rotate=aci)
        doc.save(str(yol))
        return yol

    def test_metin_katmanli_pdfte_satir_dogrultusu(self, tmp_path):
        pdf = self._pdf(tmp_path / "k.pdf")
        acilar = sayfa_gozu.donuk_sayfalar(pdf, tmp_path)
        assert acilar == {1: 90}
        assert not (tmp_path / sayfa_gozu.ONBELLEK_ADI).exists()
        # Çevrilen kopyada sayfa düz okunur; özgün dosya değişmez.
        once = pdf.read_bytes()
        with sayfa_gozu.dondurulmus_kopya(pdf, acilar) as kopya:
            assert kopya is not None and kopya != pdf
            assert sayfa_gozu._katman_donukleri(kopya) == {}
            with fitz.open(str(kopya)) as d:
                assert [s.rotation for s in d] == [0, 90, 0]
            # /Rotate ile zaten dik görünen sayfa bir daha çevrilmez.
            assert sayfa_gozu.donuk_sayfalar(kopya, tmp_path) == {}
        assert not kopya.exists() and pdf.read_bytes() == once

    def test_donecek_sayfa_yoksa_kopya_yok(self, tmp_path):
        with sayfa_gozu.dondurulmus_kopya(tmp_path / "yok.pdf", {}) as k:
            assert k is None
        with sayfa_gozu.dondurulmus_kopya(tmp_path / "yok.pdf", {0: 90}) as k:
            assert k is None


def _taranmis_pdf(yol: Path, sayfa=2) -> Path:
    doc = fitz.open()
    for _ in range(sayfa):
        pix = fitz.Pixmap(fitz.csGRAY, fitz.IRect(0, 0, 60, 80))
        pix.clear_with(255)
        doc.new_page().insert_image(fitz.Rect(50, 50, 500, 700), pixmap=pix)
    doc.save(str(yol))
    return yol


class TestOkumaSureci:
    def test_onbellek_kaynak_degismedikce_yeniden_okumaz(self, tmp_path, monkeypatch):
        pdf = _taranmis_pdf(tmp_path / "k.pdf")
        cagri = []

        def sahte(_pdf, sayfalar, diller, **_k):
            cagri.append(list(diller))
            return {s: {"aci": 0, "en": 1, "boy": 1, "satir": []} for s in sayfalar}

        monkeypatch.setattr(sayfa_gozu, "_oku_sayfalar", sahte)
        monkeypatch.setattr(sayfa_gozu, "kullanilabilir", lambda: True)
        ilk = sayfa_gozu.kitap_oku(pdf, tmp_path, dil="ru")
        assert ilk is not None and sorted(ilk.sayfalar) == [0, 1] and cagri == [["ru-RU"]]
        assert sayfa_gozu.kitap_oku(pdf, tmp_path, dil="ru").sayfalar == ilk.sayfalar
        assert len(cagri) == 1
        _taranmis_pdf(pdf, sayfa=3)
        assert len(sayfa_gozu.kitap_oku(pdf, tmp_path, dil="ru").sayfalar) == 3
        assert len(cagri) == 2

    def test_vision_yoksa_none(self, tmp_path, monkeypatch):
        pdf = _taranmis_pdf(tmp_path / "k.pdf")
        monkeypatch.setenv(sayfa_gozu.KAPAT_DEGISKENI, "0")
        assert sayfa_gozu.kitap_oku(pdf, tmp_path) is None
        assert sayfa_gozu.donuk_sayfalar(pdf, tmp_path) == {}

    def _isci(self, tmp_path, govde: str) -> str:
        """Alt sürecin yerine geçen betik; ``sys.executable`` olarak verilir."""
        betik = tmp_path / "isci.sh"
        kod = tmp_path / "isci.py"
        kod.write_text("import json,os,sys,time,signal\n"
                       "g=json.load(open(sys.argv[-1]))\n"
                       "f=open(g['cikti'],'a')\n" + govde, encoding="utf-8")
        betik.write_text('#!/bin/sh\nexec "%s" "%s" "$@"\n' % (sys.executable, kod))
        betik.chmod(0o755)
        return str(betik)

    ISCI_GOVDESI = ("for s in g['sayfalar']:\n"
             "    f.write(json.dumps({'basla': s})+'\\n'); f.flush()\n"
             "    if s == 1: %s\n"
             "    f.write(json.dumps({'s': s, 'aci': 0, 'satir': []})+'\\n'); f.flush()\n")

    def test_coken_sayfa_atlanir_oteki_sayfalar_okunur(self, tmp_path, monkeypatch):
        monkeypatch.setattr(sayfa_gozu.sys, "executable", self._isci(
            tmp_path, self.ISCI_GOVDESI % "os.kill(os.getpid(), signal.SIGSEGV)"))
        out = sayfa_gozu._oku_sayfalar("x.pdf", range(4), ["en-US"])
        assert sorted(out) == [0, 2, 3]

    def test_asili_kalan_sayfa_atlanir(self, tmp_path, monkeypatch):
        monkeypatch.setattr(sayfa_gozu.sys, "executable", self._isci(
            tmp_path, self.ISCI_GOVDESI % "time.sleep(60)"))
        out = sayfa_gozu._oku_sayfalar("x.pdf", range(3), ["en-US"], takilma_sn=2.0)
        assert sorted(out) == [0, 2]

    def test_dil_desteklenmiyorsa_bos(self, tmp_path, monkeypatch):
        monkeypatch.setattr(sayfa_gozu.sys, "executable",
                            self._isci(tmp_path, "sys.exit(3)\n"))
        assert sayfa_gozu._oku_sayfalar("x.pdf", range(3), ["xx"]) == {}


class TestBaglanti:
    def _config(self, tmp_path, pdf):
        return SimpleNamespace(input_pdf=str(pdf), output_dir=str(tmp_path),
                               images_dir=tmp_path / "images")

    def test_taranmis_kitapta_denetim_dosyasi_yazilir(self, tmp_path, monkeypatch):
        import translate_book as tb
        pdf = _taranmis_pdf(tmp_path / "source_book.pdf")
        tb.write_extraction_info(tmp_path, pdf, "pdf", rotated_pages=[1])
        monkeypatch.setattr(sayfa_gozu, "kitap_oku", lambda *_a, **_k: _okuma(
            _satirlar(GOVDE_1 + KAYIP + GOVDE_2), _satirlar(["Figure 2.1. A quiet harbour map"])))
        md = _md(GOVDE_1, GOVDE_2)
        yeni = tb._pdf_ile_markdown_onar(md, self._config(tmp_path, pdf),
                                         logging.getLogger("t"))
        assert yeni == _md(GOVDE_1, KAYIP, GOVDE_2)
        v = json.loads((tmp_path / "sayfa_denetimi.json").read_text(encoding="utf-8"))
        assert v["surum"] == 1 and v["yontem"] == "macOS Vision"
        assert (v["sayfa"], v["denetlenen"], v["dondurulen"]) == (2, 2, [2])
        assert v["ozet"] == {"kayip": 1, "kayip_sayfa": 1, "kurtarilan": 1,
                             "dondurulen_sayfa": 1}
        assert v["kayip"][0]["tur"] == "altyazi" and v["kayip"][0]["sayfa"] == 2
        ozet = ocr_rapor.sayfa_denetimi_oku(str(tmp_path))
        cumle = ocr_rapor.sayfa_denetimi_cumlesi(ozet)
        assert "2/2 sayfa denetlendi" in cumle and "1 sayfada 1 eksik" in cumle

    def test_okuma_yapilamazsa_bayat_dosya_kalmaz(self, tmp_path, monkeypatch):
        import translate_book as tb
        pdf = _taranmis_pdf(tmp_path / "source_book.pdf")
        (tmp_path / "sayfa_denetimi.json").write_text("{}", encoding="utf-8")
        monkeypatch.setattr(sayfa_gozu, "kitap_oku", lambda *_a, **_k: None)
        md = _md(GOVDE_1, GOVDE_2)
        assert tb._pdf_ile_markdown_onar(md, self._config(tmp_path, pdf),
                                         logging.getLogger("t")) == md
        assert not (tmp_path / "sayfa_denetimi.json").exists()
        assert ocr_rapor.sayfa_denetimi_oku(str(tmp_path)) == {}
        assert ocr_rapor.sayfa_denetimi_cumlesi({}) == ""

    def test_metin_katmanli_pdf_ikinci_kez_okunmaz(self, tmp_path, monkeypatch):
        import translate_book as tb
        doc = fitz.open()
        for i in range(3):
            s = doc.new_page()
            for j, m in enumerate((GOVDE_1 + KAYIP + GOVDE_2) * 4):
                s.insert_text((72, 72 + 14 * j), m, fontsize=9)
        pdf = tmp_path / "source_book.pdf"
        doc.save(str(pdf))

        def olmamali(*_a, **_k):
            raise AssertionError("metin katmanlı PDF'te ikinci okuma yapılmamalı")

        monkeypatch.setattr(sayfa_gozu, "kitap_oku", olmamali)
        assert sayfa_gozu.donuk_sayfalar(pdf, tmp_path) == {}
        tb._pdf_ile_markdown_onar(_md(GOVDE_1), self._config(tmp_path, pdf),
                                  logging.getLogger("t"))
        assert not (tmp_path / "sayfa_denetimi.json").exists()

    def test_marker_dondurulmus_kopyayi_gorsel_ozgun_dosyayi_alir(self, tmp_path, monkeypatch):
        from latex_pipeline.config import PipelineConfig
        from latex_pipeline.extractor import MarkerExtractor
        pdf = _taranmis_pdf(tmp_path / "k.pdf")
        ext = MarkerExtractor(PipelineConfig(input_pdf=str(pdf), output_dir=str(tmp_path / "o")))
        gorulen = {}

        def marker(yol, _s):
            gorulen["marker"] = yol
            return "metin", {}, {}

        def gorsel(yol, *_a):
            gorulen["gorsel"] = yol
            return {}

        monkeypatch.setattr(ext, "_run_marker", marker)
        monkeypatch.setattr(ext, "_extract_images_pymupdf", gorsel)
        ext.extract(pdf, page_range=[0])
        assert gorulen == {"marker": pdf, "gorsel": pdf}
        ext.marker_pdf = tmp_path / "dik.pdf"
        ext.extract(pdf, page_range=[0])
        assert gorulen == {"marker": tmp_path / "dik.pdf", "gorsel": pdf}


@pytest.mark.skipif(not sayfa_gozu.kullanilabilir(), reason="macOS Vision yok")
def test_gercek_vision_yan_yatik_sayfayi_dik_okur(tmp_path):
    doc = fitz.open()
    sayfa = doc.new_page()
    for i, m in enumerate(GOVDE_1 + KAYIP):
        sayfa.insert_text((100 + 30 * i, 700), m, fontsize=16, rotate=90)
    pdf = tmp_path / "k.pdf"
    doc.save(str(pdf))
    out = sayfa_gozu._oku_sayfalar(str(pdf), [0], ["en-US"])
    if not out:
        pytest.skip("Vision bu oturumda çalışmıyor")
    assert out[0]["aci"] == 90
    assert "copper lantern" in " ".join(s[0] for s in out[0]["satir"])
