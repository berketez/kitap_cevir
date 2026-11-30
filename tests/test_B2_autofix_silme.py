# -*- coding: utf-8 -*-
"""B2 (2026-11-11), kalem 2: AutoFix sessizce içerik silmez.

Eski davranış: Phase 5.5'te ``_fix_stash_placeholder_orphan`` ve
``_fix_placeholder_orphan`` geri konmamış yer tutucuyu (``<<FORMEL_7>>``,
``<<LATEX_12>>``) gövdeden SİLİYORDU; son QC kalıntıyı görmüyor, kayıp
rapordan kayboluyordu. Yeni sözleşme:

* Yer tutucunun yerine geçtiği içerik kaynaktan kanıtlanabiliyorsa (hizalı
  kaynak paragrafında çeviride eksik olan korunan öğe sayısı = yetim sayısı)
  geri yüklenir.
* Kanıtlanamıyorsa yer tutucu YERİNDE KALIR: QC onu kayıp sayar, kapı düşer.
* AutoFix'in sildiği her şey sayılır ve raporlanır (``AutoFixReport``).
"""
from __future__ import annotations

import logging

import pytest

from config.defaults import QC_MIN_SCORE
from latex_pipeline.autofix import AutoFixer, _find_math_spans
from latex_pipeline.qc_engine import LOSS_PLACEHOLDER, QCEngine
from tests.fakes.b2_belge import belge


@pytest.fixture(autouse=True)
def _sessiz_gunluk():
    logging.disable(logging.CRITICAL)
    yield
    logging.disable(logging.NOTSET)


def _fixer(manual: bool = False) -> AutoFixer:
    return AutoFixer(qc_engine=QCEngine(), translator=None,
                     manual_translation=manual)


class TestYerTutucuGeriYukleme:
    def test_tek_yetim_kaynaktan_geri_yuklenir(self):
        en, tr = belge(3)
        bozuk = tr.replace("Burada $h_{2}$ derinlik",
                           "Burada <<FORMEL_7>> derinlik", 1)
        fixer = _fixer()
        fixed, report = fixer.run(bozuk, en)
        assert "<<FORMEL_7>>" not in fixed
        assert "Burada $h_{2}$ derinlik" in fixed
        assert fixed == tr                      # çeviri eksiksiz geri geldi
        assert report.restored_placeholders == 1
        assert report.unrestored_placeholders == []
        assert report.final_score == 100.0

    def test_latex_yetimi_de_geri_yuklenir(self):
        en, tr = belge(2)
        bozuk = tr.replace("$w_{1}$ genişliktir", "<<LATEX_31>> genişliktir", 1)
        fixed, report = _fixer().run(bozuk, en)
        assert fixed == tr
        assert report.restored_placeholders == 1

    def test_iki_yetim_numara_sirasiyla_geri_yuklenir(self):
        """Çeviride sıra değişse de küçük numaralı yer tutucu kaynakta önce
        gelen öğedir (yer tutucular kaynak sırasıyla numaralanır)."""
        en, tr = belge(2)
        bozuk = tr.replace("Burada $h_{1}$ derinlik, $w_{1}$ genişliktir.",
                           "Burada <<LATEX_8>> genişlik, <<LATEX_7>> ise "
                           "derinliktir.", 1)
        fixed, report = _fixer().run(bozuk, en)
        assert "<<LATEX_" not in fixed
        assert "Burada $w_{1}$ genişlik, $h_{1}$ ise derinliktir." in fixed
        assert report.restored_placeholders == 2

    def test_kanitlanamayan_yetim_silinmez_ve_kapi_duser(self):
        """Yetimin yerine geçtiği içerik kaynaktan çıkarılamıyor (hizalı
        paragrafta eksik korunan öğe yok): yer tutucu yerinde kalır."""
        en, tr = belge(3)
        bozuk = tr.replace("Dikkatli bir okur,", "Dikkatli bir okur <<REF_4>>,", 1)
        fixed, report = _fixer().run(bozuk, en)
        assert "<<REF_4>>" in fixed
        assert report.restored_placeholders == 0
        assert [text for _line, text in report.unrestored_placeholders] == [
            "<<REF_4>>"]
        final = QCEngine().analyze(fixed, en)
        assert final.loss_counts().get(LOSS_PLACEHOLDER) == 1
        assert final.score < QC_MIN_SCORE

    def test_sayi_tutmazsa_hicbiri_geri_yuklenmez(self):
        """İki yetim, tek eksik öğe: hangisinin o öğe olduğu bilinemez."""
        en, tr = belge(2)
        bozuk = tr.replace("Burada $h_{1}$ derinlik",
                           "Burada <<LATEX_7>> <<LATEX_9>> derinlik", 1)
        fixed, report = _fixer().run(bozuk, en)
        assert "<<LATEX_7>>" in fixed and "<<LATEX_9>>" in fixed
        assert len(report.unrestored_placeholders) == 2

    def test_cogaltilmis_yer_tutucunun_fazlasi_kalkar(self):
        """Model yer tutucuyu çoğaltmış: formül yerinde, ikinci işaret
        fazlalık. Kaynak paragrafındaki bütün formüller çeviride durduğu
        için işaret içerik değildir; kalkar ve silme dökümüne yazılır."""
        en, tr = belge(2)
        bozuk = tr.replace("Burada $h_{1}$ derinlik",
                           "Burada $h_{1}$ <<FORMEL_7>> derinlik", 1)
        fixed, report = _fixer().run(bozuk, en)
        assert fixed == tr
        assert report.restored_placeholders == 0
        assert report.unrestored_placeholders == []
        assert any("<<FORMEL_7>>" in text
                   for _line, text in report.deleted_segments)

    def test_kaynak_yoksa_silinmez(self):
        fixer = _fixer()
        body = "Metin <<REF_3>> devam ediyor.\n"
        fixed, fixes = fixer._fix_stash_placeholder_orphan(
            body, [], _find_math_spans(body))
        assert fixed == body and fixes == []
        body = "Metin <<LATEX_3>> ve [[UNIT_2]] devam ediyor.\n"
        fixed, fixes = fixer._fix_placeholder_orphan(
            body, [], _find_math_spans(body))
        assert fixed == body and fixes == []

    def test_ozel_ad_isareti_icerigi_korunur(self):
        """``@Ad@@`` işaretinde içerik zaten gövdededir: yalnız işaret
        kalkar (silme değil)."""
        fixer = _fixer()
        body = "Hesabı @Ayşe Usta@@ tuttu.\n"
        fixed, fixes = fixer._fix_placeholder_orphan(body, [], [])
        assert fixed == "Hesabı Ayşe Usta tuttu.\n" and len(fixes) == 1

    def test_tex_yolunda_da_silinmez(self):
        en, tr = belge(2)
        bozuk = tr.replace("Dikkatli bir okur,", "Dikkatli bir okur <<TERM_2>>,", 1)
        fixed, report = _fixer(manual=True).run(bozuk, en)
        assert "<<TERM_2>>" in fixed
        assert len(report.unrestored_placeholders) == 1


class TestSilmeDokumu:
    def test_silinen_parca_sayilir_ve_raporlanir(self):
        """İstem sızıntısı satırı silinir (eklenen içerik); silinen metin
        AutoFix raporunda durur."""
        en, tr = belge(2)
        bozuk = tr.replace("Tepedeki atölye",
                           "Sadece çeviriyi ver\n\nTepedeki atölye", 1)
        fixed, report = _fixer().run(bozuk, en)
        assert "Sadece çeviriyi ver" not in fixed
        # Silinen karakter boşluk hariç sayılır.
        assert report.deleted_chars >= len("Sadeceçeviriyiver")
        assert any("Sadece çeviriyi ver" in text
                   for _line, text in report.deleted_segments)

    def test_silme_yoksa_dokum_bos(self):
        en, tr = belge(2)
        fixed, report = _fixer().run(tr, en)
        assert fixed == tr
        assert report.deleted_segments == [] and report.deleted_chars == 0

    def test_tasinan_satir_silinmis_sayilmaz(self):
        """Çıktıda başka yerde aynen duran paragraf taşınmıştır."""
        once = ("Birinci paragraf burada durur ve yeterince uzundur.\n\n"
                "İkinci paragraf şeklin önünde yer alır ve taşınacaktır.\n\n"
                "\\begin{figure}\nşekil\n\\end{figure}\n\n"
                "Üçüncü paragraf en sonda kalır.\n")
        sonra = ("Birinci paragraf burada durur ve yeterince uzundur.\n\n"
                 "\\begin{figure}\nşekil\n\\end{figure}\n\n"
                 "İkinci paragraf şeklin önünde yer alır ve taşınacaktır.\n\n"
                 "Üçüncü paragraf en sonda kalır.\n")
        parcalar, karakter = AutoFixer._deleted_segments(once, sonra)
        assert parcalar == [] and karakter == 0

    def test_gercekten_silinen_satir_sayilir(self):
        once = ("Birinci paragraf burada durur.\n\n"
                "(c) Parti boyutunu 100, tur sayısını 4000 olarak ayarlayın.\n\n"
                "Üçüncü paragraf en sonda kalır.\n")
        sonra = "Birinci paragraf burada durur.\n\nÜçüncü paragraf en sonda kalır.\n"
        parcalar, karakter = AutoFixer._deleted_segments(once, sonra)
        assert len(parcalar) == 1 and "Parti boyutunu" in parcalar[0][1]
        assert karakter > 40
