# -*- coding: utf-8 -*-
"""C3 kalem 1 (B-4, 2026-11-11): kasıtlı üçüncü dil alıntısı (Latince).

Olgu (saklı bir yerel model çıktısında): kitap İngilizce, iki tarihî yasa
özgün Latincesiyle ``\\textit{…}`` paragrafı olarak alıntılanmış; çeviri
alıntıları aynen bırakmış (doğru). QC bu satırları "Untranslated English
paragraph" saydı: CRITICAL + HIGH bulgular, kaynak dilde kalan pay şişti,
bütünlük tavanı puanı yere indirdi.

Kural: kaynakta birebir (ya da neredeyse aynen) geçen ve kitabın kaynak
dilinde OLMAYAN paragraf kasıtlı yabancı dil alıntısıdır; bulgu değildir,
kaynak dilde kalan paya girmez. Satır düzeyindeki kural (``_is_source_
latin_quote``) vardı; ``\\textit{…}`` gibi yalnız düzyazı komutundan oluşan
satırın "birim" yolu ona bakmıyordu.

Bütün metinler sentetik (``tests/fakes/c3_belge.py``).
"""
from __future__ import annotations

import pytest

from latex_pipeline.qc_engine import QCEngine
from tests.fakes import c3_belge as c


def _analiz(en: str, tr: str):
    eng = QCEngine()
    return eng, eng.analyze(tr, en)


def _bulgular(rep, satir: int, denetimler=("untranslated",
                                           "mixed_language_line")):
    return [i for i in rep.issues
            if i.line_num == satir and i.check_name in denetimler]


@pytest.fixture(scope="module")
def alintili():
    en, tr = c.alintili_belge()
    eng, rep = _analiz(en, tr)
    return en, tr, eng, rep


class TestLatinceAlinti:
    def test_latince_paragraflar_bulgu_degil(self, alintili):
        _en, tr, _eng, rep = alintili
        for satir in c.LATINCE + [c.LATINCE_KISA]:
            n = c.satir_no(tr, satir[:40])
            assert n, satir[:40]
            assert _bulgular(rep, n) == [], (n, satir[:60])

    def test_latince_kaynak_dilde_kalan_paya_girmez(self, alintili):
        en, _tr, _eng, _rep = alintili
        # İngilizce paragraf çevrilmiş belge: kaynak dilde kalan yalnız
        # Latince alıntılar olurdu -> pay 0.
        en2, tr2 = c.alintili_belge(ingilizce_kalsin=False)
        _eng2, rep2 = _analiz(en2, tr2)
        assert rep2.untranslated_share == pytest.approx(0.0, abs=1e-9)
        assert not [i for i in rep2.issues if i.check_name == "untranslated"]

    def test_latince_satirda_hicbir_denetim_bulgu_yazmaz(self, alintili):
        # Muaf satır ``_foreign_quote_lines``'a girer; Check 34 (artikel),
        # öbek denetimi vb. de o satırda bulgu yazmaz.
        _en, tr, eng, rep = alintili
        for satir in c.LATINCE + [c.LATINCE_KISA]:
            n = c.satir_no(tr, satir[:40])
            assert [i for i in rep.issues if i.line_num == n] == [], n
        # Eskiden bayraklanan iki satır (birim yolu) alıntı olarak kayıtlı.
        for satir in (c.LATINCE[2], c.LATINCE_KISA):
            assert c.satir_no(tr, satir[:40]) in eng._foreign_quote_lines

    def test_gercek_cevrilmemis_paragraf_critical_kalir(self, alintili):
        _en, tr, _eng, rep = alintili
        n = c.satir_no(tr, c.INGILIZCE_PARAGRAF[:40])
        bulgu = _bulgular(rep, n, ("untranslated",))
        assert bulgu and bulgu[0].severity == "critical"
        assert rep.untranslated_share > 0.0

    def test_italik_ingilizce_paragraf_muaf_olmaz(self):
        en, tr = c.alintili_belge(italik_ingilizce=True)
        _eng, rep = _analiz(en, tr)
        n = c.satir_no(tr, c.INGILIZCE_ITALIK[:40])
        bulgu = _bulgular(rep, n, ("untranslated",))
        assert bulgu and bulgu[0].severity in ("critical", "high")

    def test_kaynakta_olmayan_latince_muaf_olmaz(self):
        # Çeviride kaynakta HİÇ geçmeyen Latince (model uydurdu ya da yanlış
        # yere taşıdı): muafiyet yok, eski davranış (bulgu) sürer.
        uydurma = (
            "\\textit{Quare autem homines semper ea quae non vident magis "
            "timent quam quae sunt ante oculos, sed haec opinio est vana "
            "atque etiam periculosa, quod ratio ipsa docet.}")
        en, tr = c.alintili_belge(
            latince_cevride=[uydurma, c.LATINCE[1], c.LATINCE[2]])
        _eng, rep = _analiz(en, tr)
        n = c.satir_no(tr, uydurma[:40])
        assert _bulgular(rep, n, ("untranslated",)), n


class TestDipnottaLatince:
    def test_turkce_cumlenin_dipnotundaki_latince_muaf(self):
        en, tr = c.alintili_belge(ingilizce_kalsin=False)
        en_b = en.rstrip("\n").split("\n\n")
        tr_b = tr.rstrip("\n").split("\n\n")
        dip = c.LATINCE[0].replace("\\textit{", "").rstrip("}")
        en_b.insert(1, "The letter ended with a short remark in the old "
                       "language of the schools.\\footnote{" + dip + "}")
        tr_b.insert(1, "Mektup, okulların eski dilinde kısa bir notla "
                       "bitiyordu.\\footnote{" + dip + "}")
        en2 = "\n\n".join(en_b) + "\n"
        tr2 = "\n\n".join(tr_b) + "\n"
        _eng, rep = _analiz(en2, tr2)
        n = c.satir_no(tr2, "Mektup, okulların")
        assert _bulgular(rep, n) == []


class TestEskiYunancaAlinti:
    """Latin dışı alfabeli alıntı (Eski Yunanca) birim yolunda da muaf: kural
    zaten vardı (``_is_source_foreign_quote``), burada kilitlenir."""

    def test_yunanca_italik_paragraf_bulgu_degil(self):
        yunanca = ("\\textit{Ὁ φύλαξ τοῦ πύργου καθ᾽ ἑκάστην ἑσπέραν τὸν "
                   "λύχνον ἧπτε καὶ τὰ περὶ τοῦ ἀνέμου ἔγραφεν ἐν τῷ βιβλίῳ "
                   "πρὸ τῆς νυκτός.}")
        en, tr = c.alintili_belge(ingilizce_kalsin=False)
        en = en.replace(c.LATINCE_KISA, yunanca)
        tr = tr.replace(c.LATINCE_KISA, yunanca)
        _eng, rep = _analiz(en, tr)
        n = c.satir_no(tr, yunanca[:20])
        assert [i for i in rep.issues if i.line_num == n] == []
        assert rep.untranslated_share == pytest.approx(0.0, abs=1e-9)
