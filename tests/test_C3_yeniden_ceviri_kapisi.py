# -*- coding: utf-8 -*-
"""C3 kalem 2 (B-3, 2026-11-11): yeniden çeviri kabul kapısı LaTeX yapısını
sayar.

Olgu (saklı bir yerel model koşusu): AutoFix İngilizce kalan bir tanım
cümlesini yeniden çevirdi; kaynakta üç ``(\\textit{…})`` açıklaması vardı,
kabul edilen çeviride iki. Kapı (``yeniden_ceviri_guvenlik_sorunu``) yalnız
yer tutucu kalıntısına, matematik kaybına, model artığına ve boya
bakıyordu: biçim komutu ve parantez içi açıklama sessizce düştü.

Kural: kaynak parçadaki biçim komutları (``\\textit``/``\\emph``,
``\\textbf``), başvuru/atıf, dipnot, etiket, bağlantı, satır içi matematik
ve parantez içi açıklama adayda en az aynı sayıda bulunmalı; eksikse aday
reddedilir, kaynak korunur (QC onu çevrilmemiş sayar). Fazlası serbest
(model parantez ekleyebilir). Sayıların ve göndermelerin taşındığı
"(see Fig. 1.9)" gibi rakamlı parantez ile ``\\textit{i.e.}`` gibi
kısaltma italiği sayıma girmez (çeviride biçimi meşru olarak değişir).

Bütün cümleler sentetik.
"""
from __future__ import annotations

import pytest

from latex_pipeline.autofix import AutoFixer
from latex_pipeline.qc_engine import QCIssue
from latex_pipeline.retranslator import (latex_yapi_kaybi,
                                         yeniden_ceviri_guvenlik_sorunu)
from tests.fakes.c3_sahte_motor import SahteYapiMotoru

FENER_KAYNAK = (
    "A lantern is the set of points P such that the ratio of their "
    "distance r from a given point F (\\textit{beacon}) to their distance d "
    "from a given wall a (\\textit{baseline}) is a positive constant e "
    "(\\textit{glow}), r/d = e.")
FENER_TAM = (
    "Bir fener, verilen bir F noktasına (\\textit{işaret}) olan uzaklıkları "
    "r ile verilen bir a duvarına (\\textit{taban çizgisi}) olan "
    "uzaklıkları d arasındaki oranın pozitif bir e sabiti "
    "(\\textit{parıltı}) olduğu P noktalarının kümesidir, r/d = e.")
FENER_EKSIK = (
    "Bir fener, verilen bir F noktasına (\\textit{işaret}) olan uzaklıkları "
    "r ile verilen bir a duvarına olan uzaklıkları d arasındaki oranın "
    "pozitif bir e sabiti (\\textit{parıltı}) olduğu P noktalarının "
    "kümesidir, r/d = e.")


class TestKapiBirim:
    def test_eksik_parantez_ici_italik_reddedilir(self):
        sorun = yeniden_ceviri_guvenlik_sorunu(FENER_KAYNAK, FENER_EKSIK)
        assert sorun is not None and "yapı" in sorun

    def test_tam_ceviri_kabul(self):
        assert yeniden_ceviri_guvenlik_sorunu(FENER_KAYNAK, FENER_TAM) is None

    def test_kayip_dokumu(self):
        kayip = latex_yapi_kaybi(FENER_KAYNAK, FENER_EKSIK)
        assert kayip.get("italik") == 1
        assert kayip.get("parantez") == 1
        assert latex_yapi_kaybi(FENER_KAYNAK, FENER_TAM) == {}

    @pytest.mark.parametrize("kaynak,aday,tur", [
        ("The \\textbf{keeper} lit the lamp before the bell rang twice.",
         "Bekçi zil iki kez çalmadan önce lambayı yaktı.", "kalın"),
        ("This was shown in Section~\\ref{sec:lamp} for every tower.",
         "Bu, her kule için gösterildi.", "başvuru"),
        ("The same result was reported earlier \\cite{keeper1888}.",
         "Aynı sonuç daha önce bildirildi.", "atıf"),
        ("The beam turns once a minute.\\footnote{Slower in winter.}",
         "Işın dakikada bir döner.", "dipnot"),
        ("The keeper (old sailor) wrote everything down.",
         "Bekçi her şeyi yazdı.", "parantez"),
        # Açıklamanın içeriği virgüllü ara söz olarak yerinde (genel sözlük
        # kuruluysa parantez eksik sayılmaz); ret nedeni düşen italiktir.
        ("The keeper (\\textit{a retired old sailor}) wrote it all down.",
         "Bekçi, emekli yaşlı bir denizci, her şeyi yazdı.", "italik"),
        ("The ratio $r/d$ is always the same.",
         "Oran her zaman aynıdır.", None),  # matematik kaybı (eski kural)
    ])
    def test_tek_yapi_kaybi_reddedilir(self, kaynak, aday, tur):
        sorun = yeniden_ceviri_guvenlik_sorunu(kaynak, aday)
        assert sorun is not None
        if tur is not None:
            assert tur in sorun

    @pytest.mark.parametrize("kaynak,aday", [
        # \emph -> \textit: italik eşdeğeri
        ("The \\emph{beacon} is bright.", "\\textit{İşaret} parlaktır."),
        # rakamlı parantez (gönderme) yeniden kurulabilir
        ("It follows the wall (see Fig. 1.9) for a while.",
         "Bir süre duvarı izler; Şek. 1.9'da görüldüğü gibi."),
        # kısaltma italiği "yani" olarak çevrilebilir
        ("The point closest to the tower (\\textit{i.e.} the base) is fixed.",
         "Kuleye en yakın nokta (yani taban) sabittir."),
        # tek harfli ya da çoğul eki parantezi sayılmaz
        ("Each lamp(s) and item (a) stays.", "Her lamba ve a maddesi kalır."),
        # uzun ara söz Türkçede virgüllü ara söze dönebilir
        ("All derivatives are taken in a (at least approximately) fixed frame.",
         "Bütün türevler, en azından yaklaşık olarak, sabit bir çerçevede "
         "alınır."),
        # iki harfli karşılık da kalın sayılır ("\textbf{The}" -> "\textbf{Bu}")
        ("\\textbf{The} lamp and the \\textbf{bell} rang.",
         "\\textbf{Bu} lamba ve \\textbf{çan} çaldı."),
        # tek harf/simge italiği matematiğe dönebilir
        ("After \\textit{t} seconds the \\textit{λ} value drops.",
         "$t$ saniye sonra $\\lambda$ değeri düşer."),
        # fazla yapı serbest
        ("The keeper wrote everything down.",
         "Bekçi (yaşlı bir denizci) her şeyi \\textit{yazdı}."),
        # sıra değişebilir
        ("The \\textbf{beam} reaches the \\textit{ship} at night.",
         "Gece \\textit{gemiye} \\textbf{ışın} ulaşır."),
    ])
    def test_mesru_degisim_kabul(self, kaynak, aday):
        assert yeniden_ceviri_guvenlik_sorunu(kaynak, aday) is None

    def test_matematik_icindeki_parantez_sayilmaz(self):
        kaynak = "The value $f(x) = (a+b)$ is the glow of the keeper lamp."
        aday = "$f(x) = (a+b)$ değeri bekçi lambasının parıltısıdır."
        assert yeniden_ceviri_guvenlik_sorunu(kaynak, aday) is None


def _satir_body(ingilizce: str) -> str:
    return ("\\chapter{Fenerler}\n\n"
            "Fener kulesi kıyıdaki en yüksek yapıdır. " + ingilizce + "\n")


@pytest.mark.parametrize("profil", ["hymt", "sohbet"])
class TestAutoFixCumleYolu:
    """AutoFix ``_fix_mixed_language_line``: Türkçe + İngilizce cümleli
    satırda yalnız İngilizce cümle yeniden çevrilir."""

    def _calistir(self, profil: str, davranis: str):
        motor = SahteYapiMotoru({FENER_KAYNAK: FENER_TAM}, profil=profil,
                                davranis=davranis)
        fixer = AutoFixer(translator=motor)
        body = _satir_body(FENER_KAYNAK)
        issue = QCIssue(check_name="mixed_language_line", severity="high",
                        line_num=3, message="mixed", auto_fixable=True,
                        confidence=0.9, fix_suggestion="", context="")
        yeni, fixes = fixer._fix_mixed_language_line(body, [issue], [])
        return body, yeni, fixes

    def test_yapisi_eksik_aday_reddedilir_kaynak_kalir(self, profil):
        body, yeni, fixes = self._calistir(profil, "yapi_dusur")
        assert yeni == body
        assert fixes == []
        assert "(\\textit{beacon})" in yeni

    def test_tam_aday_kabul(self, profil):
        _body, yeni, fixes = self._calistir(profil, "iyi")
        assert len(fixes) == 1
        assert yeni.count("\\textit{") == 3
        assert "(\\textit{taban çizgisi})" in yeni
