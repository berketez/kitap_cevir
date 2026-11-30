"""Dipnot / vurgu / bağlantı metnindeki atıf belirteci düşerse atıf sessizce
kaybolmamalı.

Olgu: ``\\footnote{…}``, uzun ``\\textbf{…}`` / ``\\textit{…}`` ve ``\\href``
görünen metnindeki atıf ("Section 4.2", "Table 7.1") modele ``<<REF_n>>``
belirteciyle gider; geri yazım ``str.replace`` olduğu için belirteci düşüren
çeviri hatasız kabul ediliyordu: atıf çıktıda yoktu, sayaç ve uyarı yoktu.

Kural: ``<<REF_n>>`` ailesi yer tutucu bekçisinin kapsamındadır. Belirteç
düşen (ya da kopyalanan) çeviri kabul edilmez: kurtarma zinciri yeniden dener;
tutmazsa parça özgün dilinde bırakılır ve sayılır (atıf yine yerinde durur).

Bütün cümleler SENTETİKTİR. Model yok (sahte model, iki profil).
"""
from __future__ import annotations

import re

import pytest

from latex_pipeline.translator import LatexTranslator
from tests.fakes.c1_sahte import C1_PROFIL_ADLARI, KuralliModel, cevirmen

ATIF_GOVDESI = (
    "The wave is damped\\footnote{The estimate is derived in Section 4.2 and "
    "the measured values are collected in Table 7.1 of the appendix.} in "
    "every medium.\n\n"
    "The rule matters. \\textbf{The argument in Chapter 3 relies on the "
    "balance of the two forces.} It is used below.\n\n"
    "Further material is at \\href{http://example.org/m}{the page that "
    "accompanies Figure 2.5 of this text}.\n"
)
ATIFLAR = ["4.2", "7.1", "3", "2.5"]
REF = re.compile(r"<<REF_\d+>>")
ATIF = re.compile(r"(?:Bölüm|Tablo|Şekil|Section|Table|Figure|Chapter)"
                  r"[\s~\u00a0]*(\d+(?:\.\d+)?)")


@pytest.fixture(params=C1_PROFIL_ADLARI)
def kur(request, fake_llm_server, monkeypatch):
    def _kur(kurallar=(), dil="en"):
        model = KuralliModel(kurallar)
        return model, cevirmen(request.param, model, fake_llm_server,
                               monkeypatch, dil)
    return _kur


def _hep_dusur(metin, tr):
    return REF.sub("", tr, count=1)


class TestBekci:
    def test_ref_kaybi_yer_tutucu_kaybi_sayilir(self):
        lost, extra = LatexTranslator._placeholder_mismatch(
            LatexTranslator, "Kanıt geçiyor ve değerler eklerde.",
            "The proof is in <<REF_0>> and values in <<REF_1>>.")
        assert sum(lost.values()) == 2 and not extra

    def test_ref_kopyasi_fazlalik_sayilir(self):
        lost, extra = LatexTranslator._placeholder_mismatch(
            LatexTranslator, "Kanıt <<REF_0>> ve <<REF_0>> içinde.",
            "The proof is in <<REF_0>>.")
        assert not lost and sum(extra.values()) == 1

    def test_ref_tam_ise_sorun_yok(self):
        lost, extra = LatexTranslator._placeholder_mismatch(
            LatexTranslator, "Kanıt <<REF_0>> içinde.", "The proof is in <<REF_0>>.")
        assert not lost and not extra


class TestUctanUca:
    def test_ref_hep_duserse_atif_kalir_ve_sayilir(self, kur):
        model, lt = kur([(r"<<REF_\d+>>", _hep_dusur)])
        out = lt.translate(ATIF_GOVDESI)
        bulunan = ATIF.findall(out)
        assert all(n in bulunan for n in ATIFLAR), (bulunan, out)
        assert lt.stats.kept_source_segments >= 1
        assert lt.stats.placeholders_lost >= 1
        assert not REF.search(out)
        # Özgün dilde kalan dipnot kaynakla BİREBİR (içine Türkçe atıf
        # etiketi yazılmaz).
        kaynak_dipnot = re.search(r"\\footnote\{[^}]*\}", ATIF_GOVDESI).group(0)
        assert kaynak_dipnot in out, out

    def test_ref_ilk_denemede_duserse_kurtarma_cevirir(self, kur):
        gorulen = set()

        def _ilk_dusur(metin, tr):
            anahtar = " ".join(REF.sub("", metin).split())[:40]
            if anahtar in gorulen:
                return tr
            gorulen.add(anahtar)
            return REF.sub("", tr, count=1)

        model, lt = kur([(r"<<REF_\d+>>", _ilk_dusur)])
        out = lt.translate(ATIF_GOVDESI)
        bulunan = ATIF.findall(out)
        assert all(n in bulunan for n in ATIFLAR), (bulunan, out)
        assert lt.stats.placeholders_lost >= 1
        # Kurtarma tuttu: dipnot Türkçe (kaynak sözcüğü kalmadı).
        dipnot = re.search(r"\\footnote\{[^}]*\}", out).group(0)
        assert "estimate" not in dipnot, dipnot
        assert re.search(r"Bölüm[\s\u00a0~]4\.2", dipnot), dipnot

    def test_ref_korunursa_tek_istek_ve_turkce_atif(self, kur):
        model, lt = kur()
        out = lt.translate(ATIF_GOVDESI)
        assert re.search(r"Bölüm[\s\u00a0~]4\.2", out), out
        assert re.search(r"Tablo[\s\u00a0~]7\.1", out), out
        assert lt.stats.kept_source_segments == 0
        assert lt.stats.placeholders_lost == 0
