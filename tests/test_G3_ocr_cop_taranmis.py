"""OCR çöpü ayıklama yalnız taranmış (OCR'dan geçmiş) PDF kaynağında çalışır.

Metin katmanı olan PDF'te içerik OCR uydurması olamaz: toplamı az olan
yabancı yazılı sözcük ("道", "سلام"), art arda yinelenen gerçek dizi
("H H H …", "CAG CAG …") ve yinelenen matematik aynen kalır. Hiçbir
görüntüsü ya da çizimi olmayan PDF de OCR'dan geçmemiştir. Taranmış
kaynakta ayıklama sürer; orada da PDF'in metninde bulunan parça silinmez.
Silinen her yer rapora (ocr_onarim.json) yazılır.
"""
from __future__ import annotations

import fitz
import pytest

from latex_pipeline import ocr_cop, pdf_metin_onarim
from latex_pipeline.config import PipelineConfig
from latex_pipeline.converter import MarkdownToLatex

CERCEVE = ("# Deneme\n\nGiriş paragrafı burada duruyor ve yeterince uzun bir metin.\n\n"
           "{parca}\n\nKapanış paragrafı burada duruyor.\n")
YABANCI = "Çince 道 sözcüğü yol demektir; Arapça سلام ve İbranice שלום da örnektir."
YAZI_TURA = "Üst üste tura: " + "H " * 10 + "dizisi kadar olasıdır."
GEN = "Bu hastalıkta " + "CAG " * 10 + "yinelemesi uzar."
MATEMATIK = "Sabit dizi " + ", ".join(["$a$"] * 9) + " biçiminde yazılır."
OCR_DONGU = "Lejant: " + "of the control " * 12 + "son."
# Metin katmanı eşiğini (pdf_metin_onarim.EN_AZ_PDF_METNI) aşan düzyazı.
DUZYAZI = ("Bu sayfa gerçek bir metin katmanı taşır ve okunabilir harflerden "
           "oluşur; satırlar düzgün dizilmiştir. ")


def _pdf(path, *, metin: str = "", gorsel: bool = False, satir_sayisi: int = 0):
    with fitz.open() as doc:
        page = doc.new_page(width=595, height=842)
        y = 72
        for _ in range(satir_sayisi):
            page.insert_text((40, y), DUZYAZI, fontsize=8)
            y += 12
        if metin:
            page.insert_text((40, y + 12), metin, fontsize=8)
        if gorsel:
            pix = fitz.Pixmap(fitz.csRGB, fitz.IRect(0, 0, 64, 64), False)
            pix.clear_with(200)
            page.insert_image(fitz.Rect(100, 300, 400, 600), pixmap=pix)
        doc.save(str(path))
    return path


def _donustur(md: str, pdf_path, tmp_path):
    cfg = PipelineConfig(input_pdf=str(pdf_path), output_dir=str(tmp_path),
                         translate=False)
    conv = MarkdownToLatex(cfg)
    return conv.convert(CERCEVE.format(parca=md)), conv.cop_raporu


ORNEKLER = [YABANCI, YAZI_TURA, GEN, MATEMATIK]


@pytest.mark.parametrize("satir", ORNEKLER)
def test_metin_katmanli_pdfte_icerik_aynen(satir, tmp_path):
    pdf = _pdf(tmp_path / "source_book.pdf", satir_sayisi=8)
    assert pdf_metin_onarim.metin_katmani_var(str(pdf))
    tex, rapor = _donustur(satir, pdf, tmp_path)
    assert not rapor.kayitlar
    for parca in ("道", "سلام", "שלום", "H H H H H H H H H H", "CAG CAG CAG CAG CAG"):
        if parca in satir:
            assert parca in tex, parca
    if "$a$" in satir:
        assert tex.count("$a$") == 9


def test_gorselsiz_metinsiz_pdf_taranmis_sayilmaz(tmp_path):
    pdf = _pdf(tmp_path / "source_book.pdf")
    assert not pdf_metin_onarim.taranmis_pdf(str(pdf))
    tex, rapor = _donustur(GEN, pdf, tmp_path)
    assert not rapor.kayitlar and "CAG CAG CAG CAG CAG" in tex


def test_taranmis_pdfte_ayiklama_surer(tmp_path):
    pdf = _pdf(tmp_path / "source_book.pdf", gorsel=True)
    assert pdf_metin_onarim.taranmis_pdf(str(pdf))
    tex, rapor = _donustur(OCR_DONGU + "\n\nTablo hücresi 軍 burada.", pdf, tmp_path)
    turler = rapor.sayim()
    assert turler.get("sozcuk_dongusu") == 1 and turler.get("yabanci_yazi") == 1
    assert tex.count("of the control") == 1 and "軍" not in tex


def test_taranmis_pdfte_pdf_metninde_bulunan_dizi_korunur(tmp_path):
    """Taranmış sayfada da PDF'in (az da olsa) metninde geçen yineleme gerçektir."""
    gercek = "CAG " * 10
    pdf = _pdf(tmp_path / "source_book.pdf", metin=gercek.strip(), gorsel=True)
    assert pdf_metin_onarim.taranmis_pdf(str(pdf))
    tex, rapor = _donustur(GEN + "\n\n" + OCR_DONGU, pdf, tmp_path)
    assert "CAG CAG CAG CAG CAG CAG CAG CAG CAG CAG" in tex
    assert tex.count("of the control") == 1            # PDF'te yok: ayıklanır
    assert rapor.sayim() == {"sozcuk_dongusu": 1}


def test_metin_katmanli_pdfte_sayfa_sinirindaki_cift_yazim_teke_iner(tmp_path):
    """Marker sayfa kırılımında yarım cümleyi metin katmanlı PDF'te de iki kez
    yazar; bu onarım OCR'a özgü değildir, sürer."""
    kuyruk = "Son gözlem şudur ki iki toplamın değerlendirilmesi çok işlem gerektirir"
    md = ("Önceki cümle burada biter. " + kuyruk + "\n\n"
          + kuyruk + " ve bu yüzden hızlı yöntem kullanılır.")
    pdf = _pdf(tmp_path / "source_book.pdf", satir_sayisi=8)
    tex, rapor = _donustur(md, pdf, tmp_path)
    assert tex.count(kuyruk) == 1
    assert rapor.sayim() == {"cift_yazim": 1}


def test_modul_duzeyinde_kaynak_denetcisi():
    md = "Bu hastalıkta " + "CAG " * 10 + "uzar.\n"
    out, rapor = ocr_cop.ayikla_raporlu(md, kaynakta_var=lambda parca: "CAG" in parca)
    assert out == md and not rapor.kayitlar
    out, rapor = ocr_cop.ayikla_raporlu(md)
    assert out.count("CAG") == 1 and rapor.sayim() == {"sozcuk_dongusu": 1}
