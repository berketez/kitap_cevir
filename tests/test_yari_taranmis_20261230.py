# -*- coding: utf-8 -*-
"""Yalnız bir bölümü taranmış kitap: taranmış sayfalar ikinci okumayla denetlenir.

Metin katmanlı kitabın araya konmuş taranmış sayfaları (ek, eski baskıdan
alınmış bölüm) eskiden hiç denetlenmiyordu: karar kitap düzeyindeydi. Vision
burada çağrılmaz; okuma sonucu elle kurulur, cümleler uydurmadır."""
from __future__ import annotations

import json
import logging
from pathlib import Path
from types import SimpleNamespace

import fitz
import pytest

from latex_pipeline import kayip_kurtarma as kk
from latex_pipeline import pdf_metin_onarim as pmo
from latex_pipeline import sayfa_gozu
from latex_pipeline.sayfa_gozu import Okuma

SAYFA_USTU = "Chapter two of the harbour ledger and its keepers"
KATMAN = [[
    f"The {ad} warehouse kept its doors closed through the autumn",
    f"because the {ad} merchants refused to pay the lantern tax",
    f"and the {ad} keeper wrote a long complaint to the council",
    f"which was read aloud in the {ad} hall before the first snow.",
] for ad in ("northern", "southern", "eastern", "western", "central", "outer")]
TARAMA = [
    "The harbour master kept a careful ledger of every vessel",
    "that entered the northern basin during the long winter",
    "and he noted the weight of the cargo in a second column.",
    "Nobody remembered why the copper lantern was painted green",
    "before the bridge collapsed into the frozen estuary.",
    "Later editions of the ledger mention three foreign captains",
    "whose signatures were copied by an apprentice clerk",
    "and stored inside a cedar box beneath the staircase.",
]
EKSIK_CUMLELER = TARAMA[3:5]


def _pdf(yol: Path, taranan=(3,), sayfa=6, kapak=False) -> Path:
    """Metin sayfaları ve (sıra numarası *taranan* olan) tam sayfa görüntüler."""
    doc = fitz.open()
    for i in range(sayfa):
        s = doc.new_page()
        if i in taranan or (kapak and i == 0):
            pix = fitz.Pixmap(fitz.csGRAY, fitz.IRect(0, 0, 60, 80))
            pix.clear_with(255)
            s.insert_image(s.rect, pixmap=pix)
            continue
        s.insert_text((72, 40), SAYFA_USTU, fontsize=9)
        for j, m in enumerate(KATMAN[i % len(KATMAN)]):
            s.insert_text((72, 90 + 14 * j), m, fontsize=11)
    doc.save(str(yol))
    return yol


def _goz(metinler, ust=True):
    satir = [[SAYFA_USTU, 1.0, [0.12, 0.04, 0.6, 0.055]]] if ust else []
    return {"aci": 0, "en": 1, "boy": 1, "satir": satir + [
        [m, 1.0, [0.12, round(0.12 + 0.02 * i, 3), 0.88, round(0.136 + 0.02 * i, 3)]]
        for i, m in enumerate(metinler)]}


def _md(tarama=TARAMA):
    p = [" ".join(k) for k in KATMAN]
    p[3] = " ".join(tarama)
    return "\n\n".join(p)


@pytest.fixture
def goz(monkeypatch):
    """Sahte okuyucu: hangi sayfaların istendiğini kaydeder."""
    kayit = {"istenen": [], "sayfa": lambda _s: _goz(TARAMA)}

    def oku(_pdf, sayfalar, _diller, **_k):
        kayit["istenen"].append(list(sayfalar))
        return {s: kayit["sayfa"](s) for s in sayfalar}

    monkeypatch.setattr(sayfa_gozu, "_oku_sayfalar", oku)
    monkeypatch.setattr(sayfa_gozu, "kullanilabilir", lambda: True)
    monkeypatch.setattr(sayfa_gozu, "_OKUNAMAYANLAR", set())
    return kayit


class TestTaranmisSayfalar:
    def test_yalniz_goruntuden_ibaret_sayfa(self, tmp_path):
        assert pmo.taranmis_sayfalar(str(_pdf(tmp_path / "a.pdf", taranan=(2, 4)))) == [2, 4]

    def test_butunu_taranmis_ya_da_metinli_kitapta_bos(self, tmp_path):
        assert pmo.taranmis_sayfalar(str(_pdf(tmp_path / "a.pdf", taranan=()))) == []
        assert pmo.taranmis_sayfalar(str(_pdf(tmp_path / "b.pdf", taranan=range(6)))) == []
        assert pmo.taranmis_sayfalar(None) == []
        (tmp_path / "bozuk.pdf").write_bytes(b"pdf degil")
        assert pmo.taranmis_sayfalar(str(tmp_path / "bozuk.pdf")) == []

    def test_kucuk_gorselli_ve_gizli_metinli_sayfa_taranmis_degil(self, tmp_path):
        with fitz.open(str(_pdf(tmp_path / "a.pdf", taranan=()))) as doc:
            pix = fitz.Pixmap(fitz.csGRAY, fitz.IRect(0, 0, 60, 80))
            pix.clear_with(255)
            doc.new_page().insert_image(fitz.Rect(100, 100, 300, 300), pixmap=pix)
            s = doc.new_page()   # aranabilir tarama: görüntünün üstünde metin var
            s.insert_image(s.rect, pixmap=pix)
            for j, m in enumerate(TARAMA):
                s.insert_text((72, 90 + 14 * j), m, render_mode=3)
            doc.save(str(tmp_path / "b.pdf"))
        assert pmo.taranmis_sayfalar(str(tmp_path / "b.pdf")) == []


class TestOkuma:
    def test_yalniz_taranmis_sayfa_okunur_otekiler_katmandan(self, tmp_path, goz):
        pdf = _pdf(tmp_path / "k.pdf")
        o = sayfa_gozu.kitap_oku(pdf, tmp_path, taranan=[3])
        assert goz["istenen"] == [[3]] and o.taranan == [3] and o.dil == "en"
        assert sorted(o.sayfalar) == list(range(6))
        metinler = [ln[0] for ln in o.sayfalar[1]["satir"]]
        assert metinler == [SAYFA_USTU] + KATMAN[1]
        kutu = o.sayfalar[1]["satir"][1][2]
        assert 0.1 < kutu[0] < kutu[2] <= 1 and 0.09 < kutu[1] < kutu[3] < 0.13
        tekrar = sayfa_gozu.kitap_oku(pdf, tmp_path, taranan=[3])
        assert len(goz["istenen"]) == 1 and tekrar.taranan == [3]
        assert tekrar.sayfalar == o.sayfalar

    def test_yan_yatik_taranmis_sayfa_bulunur(self, tmp_path, goz):
        goz["sayfa"] = lambda _s: {**_goz(TARAMA), "aci": 90}
        assert sayfa_gozu.donuk_sayfalar(_pdf(tmp_path / "k.pdf"), tmp_path) == {3: 90}

    def test_butunu_metin_katmanli_kitap_okunmaz(self, tmp_path, goz):
        assert sayfa_gozu.donuk_sayfalar(_pdf(tmp_path / "k.pdf", taranan=()), tmp_path) == {}
        assert goz["istenen"] == []


class TestDenetim:
    def _onar(self, tmp_path, pdf, md):
        import translate_book as tb
        return tb._pdf_ile_markdown_onar(
            md, SimpleNamespace(input_pdf=str(pdf), output_dir=str(tmp_path),
                                images_dir=tmp_path / "images"), logging.getLogger("t"))

    def test_taranmis_sayfadan_dusen_paragraf_yerine_konur(self, tmp_path, goz):
        eksik = [m for m in TARAMA if m not in EKSIK_CUMLELER]
        yeni = self._onar(tmp_path, _pdf(tmp_path / "source_book.pdf"), _md(eksik))
        assert " ".join(EKSIK_CUMLELER) in " ".join(yeni.split())
        assert SAYFA_USTU not in yeni
        v = json.loads((tmp_path / "sayfa_denetimi.json").read_text(encoding="utf-8"))
        assert (v["sayfa"], v["denetlenen"]) == (1, 1)
        assert v["ozet"]["kurtarilan"] == 1 and v["kurtarilan"][0]["sayfa"] == 4
        assert v["kayip"] == []

    def test_eksiksiz_sayfada_metin_degismez(self, tmp_path, goz):
        assert self._onar(tmp_path, _pdf(tmp_path / "source_book.pdf"), _md()) == _md()
        assert json.loads((tmp_path / "sayfa_denetimi.json").read_text(
            encoding="utf-8"))["kayip"] == []

    def test_kapak_ve_fotograf_denetlenmez(self, tmp_path, goz):
        """Kapak da görüntüden ibarettir; üstündeki yazı kitabın metni değildir."""
        goz["sayfa"] = lambda _s: _goz(["THE HARBOUR LEDGER", "A novel by nobody"], ust=False)
        pdf = _pdf(tmp_path / "source_book.pdf", taranan=(), kapak=True)
        (tmp_path / "sayfa_denetimi.json").write_text("{}", encoding="utf-8")
        assert pmo.taranmis_sayfalar(str(pdf)) == [0]
        assert self._onar(tmp_path, pdf, _md()) == _md()
        assert not (tmp_path / "sayfa_denetimi.json").exists()

    def test_metin_katmanli_sayfa_denetim_disinda(self):
        """Katmanlı sayfadaki eksik burada listelenmez: onu metin katmanına
        bakan adımlar ele alır, iki kez yazılmaz."""
        sayfalar = {i: _goz(k) for i, k in enumerate(KATMAN)}
        sayfalar[3] = _goz(TARAMA)
        md = "\n\n".join([" ".join(KATMAN[0]), " ".join(KATMAN[2]), " ".join(TARAMA),
                          " ".join(KATMAN[4]), " ".join(KATMAN[5])])
        yeni, r = kk.taranmis_denetle(md, Okuma("en", 6, sayfalar, taranan=[3]))
        assert yeni == md and r.kayip == [] and r.kurtarilan == []
        assert (r.sayfa, r.denetlenen) == (1, 1)
