# -*- coding: utf-8 -*-
"""Gövde yazı tipi: kod ağırlıklı kitapta düzyazının tipi seçilir, kodunki değil."""
import fitz
import pytest

from latex_pipeline.layout_detector import LayoutDetector

DUZYAZI = "The parser reads one token at a time and never looks back."
KOD = "for (int i = 0; i < count; ++i) { total += values[i]; }"


def _pdf(tmp_path, satirlar):
    """satirlar: (metin, yazı tipi, punto) üçlüleri; her sayfada aynısı."""
    d = fitz.open()
    for _ in range(12):
        sayfa = d.new_page(width=595, height=842)
        y = 72
        for metin, tip, punto in satirlar:
            sayfa.insert_text((72, y), metin, fontname=tip, fontsize=punto)
            y += 14
    yol = tmp_path / "kitap.pdf"
    d.save(str(yol))
    d.close()
    return str(yol)


@pytest.mark.parametrize("dizi", [
    # kod düzyazının iki katı
    [(KOD, "cour", 9)] * 30 + [(DUZYAZI, "tiro", 10)] * 15,
    # düzyazı çok ama puntosu satırdan satıra değişiyor (iki yana yaslama
    # için genişletilmiş tip): tek bir (tip, punto) çifti kodu geçemiyor
    [(KOD, "cour", 10)] * 14
    + [(DUZYAZI, "tiro", 9 + 0.1 * (i % 5)) for i in range(28)],
])
def test_kod_agirlikli_kitapta_duzyazinin_tipi(tmp_path, dizi):
    bilgi = LayoutDetector().detect(_pdf(tmp_path, dizi))
    assert bilgi.dominant_font_name == "Times-Roman"
    assert 9 <= bilgi.dominant_font_size_pt <= 10
    assert bilgi.mapped_font_name == "Times New Roman"


def test_bastan_sona_es_aralikli_kitap_oyle_kalir(tmp_path):
    dizi = ([(DUZYAZI, "cour", 10)] * 38 + [("Chapter one", "helv", 10)] * 3)
    bilgi = LayoutDetector().detect(_pdf(tmp_path, dizi))
    assert bilgi.dominant_font_name == "Courier"
    assert bilgi.mapped_font_name == "Courier New"


def test_kodu_az_kitapta_secim_degismez(tmp_path):
    dizi = [(DUZYAZI, "tiro", 10)] * 35 + [(KOD, "cour", 9)] * 5
    bilgi = LayoutDetector().detect(_pdf(tmp_path, dizi))
    assert (bilgi.dominant_font_name, bilgi.dominant_font_size_pt) == (
        "Times-Roman", 10.0)


def test_adi_taninmayan_es_aralikli_tip_bayrakla_taninir():
    """Yazı tipi adı ipucu vermese de PDF'teki eş aralıklı bayrağı yeter."""
    def span(metin, tip, bayrak):
        return {"font": tip, "size": 10.0, "text": metin, "flags": bayrak}

    class Sayfa:
        def get_text(self, *_a, **_k):
            return {"blocks": [{"type": 0, "lines": [
                {"spans": [span(KOD * 4, "ABCDEF+F17", 8)]},
                {"spans": [span(DUZYAZI, "ABCDEF+F12", 4)]},
                {"spans": [span(DUZYAZI, "ABCDEF+F12", 4)]}]}]}

    assert LayoutDetector()._detect_dominant_font(None, [Sayfa()]) == (
        "F12", 10.0)
