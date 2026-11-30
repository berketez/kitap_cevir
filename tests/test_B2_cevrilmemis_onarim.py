# -*- coding: utf-8 -*-
"""B2 (2026-11-11), kalem 5: çevrilmemiş paragrafın onarım yolu (Phase 5.5
AutoFix + Phase 5.7 retranslator), sahte motorla uçtan uca.

Sözleşme (kayıpsızlık):
* QC kaynak dilde kalan paragrafı bulur; çevirmen varsa yeniden çevrilir.
* Yeniden çeviri doğrulanır: boş, yankı, kaynak dilde kalan, formülü ya da
  sayıyı düşüren, yer tutucu sızdıran, yarıda kesilen, model artığı (ön söz,
  düşünme, kod çiti, not, ret) taşıyan aday REDDEDİLİR.
* Reddedilen paragraf KAYNAK olarak kalır (hiçbir şey silinmez, uydurulmaz)
  ve çevrilmemiş olarak sayılır (QC bulgusu + kaynak dilde kalan pay).
* Kural modelden bağımsızdır: çeviri modeli benzeri ve genel sohbet modeli
  benzeri iki sahte profil aynı sonucu verir.
"""
from __future__ import annotations

import logging
import re

import pytest

from config.defaults import QC_MIN_SCORE
from latex_pipeline.autofix import AutoFixer
from latex_pipeline.qc_engine import QCEngine
from latex_pipeline.retranslator import (
    scan_and_retranslate,
    yeniden_ceviri_guvenlik_sorunu,
)
from tests.fakes.b2_belge import belge, birlestir, bloklar
from tests.fakes.b2_sahte_cevirmen import DAVRANISLAR, SahteCevirmen

# 2. bölümün satır içi formüllü paragrafı (b2_belge blok sırası: 12 + 4).
HEDEF = 12 + 4
ARTIKLAR = ("Here is the", "<think>", "```", "Not: Bu çeviride",
            "I'm sorry", "[[FORM", "<<<TRANSLATE")
PROFILLER = pytest.mark.parametrize("profil", ["hymt", "sohbet"])


@pytest.fixture(autouse=True)
def _sessiz_gunluk():
    logging.disable(logging.CRITICAL)
    yield
    logging.disable(logging.NOTSET)


def _kur(profil: str, davranis: str):
    """(kaynak, yarı çevrilmiş gövde, tam çeviri, sahte çevirmen)."""
    en, tr = belge(3)
    en_parts, tr_parts = bloklar(en), bloklar(tr)
    sozluk = dict(zip(en_parts, tr_parts))
    # Cümle düzeyinde de çevirebilsin (retranslator cümle cümle çalışır).
    for a, b in zip(en_parts, tr_parts):
        ca = re.split(r"(?<=[.!?])\s+", a.strip())
        cb = re.split(r"(?<=[.!?])\s+", b.strip())
        if len(ca) == len(cb) > 1:
            sozluk.update(zip(ca, cb))
    bozuk = list(tr_parts)
    bozuk[HEDEF] = en_parts[HEDEF]          # paragraf kaynak dilde kalmış
    return (en, birlestir(bozuk), tr,
            SahteCevirmen(sozluk, profil=profil, davranis=davranis))


def _boru_hatti(en: str, govde: str, cevirmen: SahteCevirmen):
    """Phase 5.5 (QC + AutoFix) ve Phase 5.7 (retranslator) sırasıyla."""
    qc = QCEngine()
    ilk = qc.analyze(govde, en)
    fixer = AutoFixer(qc_engine=qc, translator=cevirmen)
    govde, rapor = fixer.run(govde, en, initial_report=ilk)
    rt = scan_and_retranslate(govde, translator_fn=cevirmen._safe_translate,
                              source_lang="en")
    if rt.retranslated_lines > 0 or rt.heading_case_fixes > 0:
        govde = rt.output_tex
    return govde, ilk, qc.analyze(govde, en)


class TestOnarimYolu:
    @PROFILLER
    def test_qc_cevrilmemis_paragrafi_bulur(self, profil):
        en, govde, _tr, _c = _kur(profil, "iyi")
        ilk = QCEngine().analyze(govde, en)
        hedef_satir = govde.split("\n").index(bloklar(en)[HEDEF]) + 1
        bulgular = [i for i in ilk.issues if i.check_name == "untranslated"]
        assert any(i.line_num == hedef_satir for i in bulgular)
        assert ilk.untranslated_share > 0 and ilk.score < QC_MIN_SCORE

    @PROFILLER
    def test_iyi_ceviri_onarir_ve_dogrulanir(self, profil):
        en, govde, tr, cevirmen = _kur(profil, "iyi")
        son_govde, _ilk, son = _boru_hatti(en, govde, cevirmen)
        assert cevirmen.cagrilar, "çevirmen hiç çağrılmadı"
        assert bloklar(son_govde)[HEDEF] == bloklar(tr)[HEDEF]
        assert son_govde == tr                      # başka hiçbir şey değişmedi
        assert [i for i in son.issues if i.check_name == "untranslated"] == []
        assert son.losses == [] and son.score == 100.0

    @PROFILLER
    @pytest.mark.parametrize("davranis",
                             [d for d in DAVRANISLAR if d != "iyi"])
    def test_kotu_aday_reddedilir_kaynak_kalir_ve_sayilir(self, profil,
                                                          davranis):
        en, govde, tr, cevirmen = _kur(profil, davranis)
        son_govde, _ilk, son = _boru_hatti(en, govde, cevirmen)
        kaynak_par = bloklar(en)[HEDEF]
        sonuc_par = bloklar(son_govde)[HEDEF]
        # Paragraf ya kaynak olarak aynen durur ya da tam ve doğru çevrilir;
        # üçüncü bir hâl (yarım, artıklı, formülsüz) yoktur.
        assert sonuc_par in (kaynak_par, bloklar(tr)[HEDEF]), sonuc_par
        for artik in ARTIKLAR:
            assert artik not in son_govde
        # Öteki paragraflar ve bütün korunan öğeler yerinde.
        assert [b for k, b in enumerate(bloklar(son_govde)) if k != HEDEF] == [
            b for k, b in enumerate(bloklar(tr)) if k != HEDEF]
        for formul in re.findall(r"\$[^$\n]+\$", kaynak_par):
            assert formul in sonuc_par
        if sonuc_par == kaynak_par:
            # Onarılamadı: kaynak olarak kaldı ve SAYILDI.
            assert [i for i in son.issues if i.check_name == "untranslated"]
            assert son.untranslated_share > 0
            assert son.score < QC_MIN_SCORE
        else:
            assert son.score == 100.0

    def test_cevirmen_yoksa_paragraf_kaynak_kalir(self):
        en, govde, _tr, _c = _kur("hymt", "iyi")
        qc = QCEngine()
        fixed, _rapor = AutoFixer(qc_engine=qc, translator=None).run(govde, en)
        assert fixed == govde
        son = qc.analyze(fixed, en)
        assert son.untranslated_share > 0 and son.score < QC_MIN_SCORE

    def test_tex_yolunda_yeniden_ceviri_yapilmaz(self):
        """Elle çeviride çevirmen otoriterdir: kaynak dilde bırakılan
        paragraf modele verilmez; yalnız raporlanır."""
        en, govde, _tr, cevirmen = _kur("hymt", "iyi")
        qc = QCEngine()
        fixed, _rapor = AutoFixer(qc_engine=qc, translator=cevirmen,
                                  manual_translation=True).run(govde, en)
        assert fixed == govde and cevirmen.cagrilar == []


class TestGuvenlikDenetimi:
    KAYNAK = ("When the gate is half open the pressure on the lower hinge is "
              "given by the product of the depth $h_{2}$ and the width "
              "$w_{2}$ of the channel, as the following relation shows.")
    IYI = ("Kapak yarı açıkken alt menteşeye binen basınç, aşağıdaki "
           "bağıntının gösterdiği gibi, kanalın derinliği $h_{2}$ ile "
           "genişliği $w_{2}$ çarpımıyla verilir.")

    def test_iyi_aday_gecer(self):
        assert yeniden_ceviri_guvenlik_sorunu(self.KAYNAK, self.IYI) is None

    @pytest.mark.parametrize("aday", [
        "Here is the translation:\n" + IYI,
        "<think>terimler</think> " + IYI,
        "```\n" + IYI + "\n```",
        "I'm sorry, but I cannot translate this passage.",
        "Kapak yarı açıkken.",                                   # yarıda kesik
        IYI + " " + " ".join(["Bu nedenle usta her sabah ölçümü yineler ve "
                              "sonucu deftere yazar."] * 8),      # şişmiş
    ])
    def test_model_artigi_ve_uzunluk_sapmasi_reddedilir(self, aday):
        assert yeniden_ceviri_guvenlik_sorunu(self.KAYNAK, aday) is not None

    def test_kaynakta_da_gecen_soz_artik_sayilmaz(self):
        kaynak = "The clerk wrote: Here is the translation of the old deed."
        aday = "Kâtip şunu yazdı: Here is the translation of the old deed."
        assert yeniden_ceviri_guvenlik_sorunu(kaynak, aday) is None
