"""A5 (17 Ekim 2026) Kalem 1 — AutoFix ve retranslator yer tutucu güvenliği.

Kanıt (gerçek koşu, 5 Ekim, hymt3-astro20): retranslator ``<<RT_n>>``
yer tutucusunu iki satırda yitirdi, satır geri alındı (pipeline.log
393–412); AutoFix'in cümle yeniden çevirisi ``[[FORMÜLA_0..2]]`` kalıntısını
gövdeye bastı (FX3 RAPOR §0 ek). Model yer tutucunun ADINI kaynak/hedef dile
çevirebiliyor (FORMÜLA, FÓRMULA, FORMULE, FORMEL, ФОРМУЛА), harf büyüklüğünü,
ayraçlarını («», tek <>, [[ ]]) ve rakamlarını (₀, ０) bozabiliyor.

Sözleşme:
  * kendi yer tutucumuz (retranslator <<RT_n>> / <<RTENV_n>>, başlık yolu
    <<LATEX_n>>, AutoFix <<<TRANSLATE_START/END>>> işareti) bu biçimlerde
    TEK adayla tanınırsa geri yüklenir;
  * tanınamazsa, iki aday varsa ya da sonuçta başka bir yer tutucu kalıntısı
    / kaybolmuş formül varsa yeniden çeviri reddedilir, özgün metin kalır
    (kayıpsız); çıktıya hiçbir yer tutucu yazılmaz.

Model YÜKLENMEZ; çevirmenler sahte, cümleler SENTETİK.
"""

from __future__ import annotations

import re

import pytest

from latex_pipeline import retranslator as rt
from latex_pipeline.autofix import AutoFixer, _find_math_spans
from latex_pipeline.qc_engine import QCIssue

# ---------------------------------------------------------------------------
# Ortak yardımcılar
# ---------------------------------------------------------------------------

SATIR = ("The mass $m_1$ of the first body is much larger than the mass of "
         "the second body.")
BEKLENEN = ("Birinci cismin $m_1$ kütlesi ikinci cismin kütlesinden çok daha "
            "büyüktür.")


def _sahte(bicim: str, beklenen_girdi: str = "<<RT_0>>"):
    """Girdide kanonik yer tutucuyu görüp onu *bicim* hâlinde döndüren
    sahte çevirmen (model yer tutucunun adını/ayracını bozmuş)."""
    def fn(text: str) -> str:
        assert beklenen_girdi in text, text
        return ("Birinci cismin " + bicim + " kütlesi ikinci cismin "
                "kütlesinden çok daha büyüktür.")
    return fn


# Kalıntı aranırken ortak ölçüt: retranslator.yer_tutucu_kalintilari.
def _kalinti(metin: str, kaynak: str = ""):
    return rt.yer_tutucu_kalintilari(metin, kaynak)


# ===========================================================================
# 1a. Retranslator <<RT_n>>: bozuk biçim tanınır, geri yüklenir
# ===========================================================================

BOZUK_RT_BICIMLERI = [
    "<<RT_0>>",          # kanonik
    "<< RT_0 >>",        # boşluklu
    "<<rt_0>>",          # küçük harf
    "<<Rt_0>>",          # karışık harf
    "«RT_0»",            # açılı tırnak
    "‹‹RT_0››",          # tek açılı tırnak çifti
    "<RT_0>",            # tek ayraç
    "<<RT_0>",           # kapanış ayracı eksik
    "[[RT_0]]",          # köşeli ayraç
    "<<РТ_0>>",          # Kiril harfleriyle (Rusça çeviri)
    "<<RT-0>>",          # tire
    "<<RT 0>>",          # boşluk
    "<<RT0>>",           # ayraçsız ad+rakam
    "<<RT_₀>>",          # alt simge rakam
    "<<RT_０>>",         # tam genişlik rakam
    "RT_0",              # ayraçsız
    "<<<RT_0>>>",        # üçlü ayraç
]


class TestRetranslatorRtGeriYukleme:
    @pytest.mark.parametrize("bicim", BOZUK_RT_BICIMLERI)
    def test_bozuk_bicim_geri_yuklenir(self, bicim):
        out = rt._retranslate_line(SATIR, _sahte(bicim))
        assert out == BEKLENEN, (bicim, out)
        assert not _kalinti(out, SATIR)

    def test_cok_yer_tutuculu_satir_indis_karismaz(self):
        # 12 yer tutucu: RT_1 eşleşmesi RT_10/RT_11'e kaymamalı.
        parcalar = [f"$x_{{{i}}}$" for i in range(12)]
        satir = ("The values " + ", ".join(parcalar)
                 + " are measured in every run of the long experiment.")

        def fn(text):
            ids = re.findall(r"<<RT_(\d+)>>", text)
            assert len(ids) == 12
            # model adları küçük harfe çevirmiş, sırayı korumuş
            return ("Değerler " + ", ".join(f"<<rt_{i}>>" for i in ids)
                    + " uzun deneyin her koşusunda ölçülür.")
        out = rt._retranslate_line(satir, fn)
        assert out == ("Değerler " + ", ".join(parcalar)
                       + " uzun deneyin her koşusunda ölçülür.")

    def test_ikinci_kopya_satiri_geri_aldirir(self):
        # Model yer tutucuyu iki kez yazdı: hangisinin doğru olduğu
        # bilinemez; eski kod ilkini doldurup ikincisini <<RT_0>> olarak
        # çıktıya basıyordu.
        def fn(text):
            return ("Birinci cismin <<RT_0>> kütlesi ikinci cismin <<RT_0>> "
                    "kütlesinden çok daha büyüktür.")
        out = rt._retranslate_line(SATIR, fn)
        assert out == SATIR
        assert "RT_" not in out

    def test_iki_bozuk_aday_satiri_geri_aldirir(self):
        def fn(text):
            return ("Birinci cismin «RT_0» kütlesi ikinci cismin <rt_0> "
                    "kütlesinden çok daha büyüktür.")
        assert rt._retranslate_line(SATIR, fn) == SATIR

    def test_kayip_yer_tutucu_satiri_geri_aldirir(self):
        def fn(text):
            return "Birinci cismin kütlesi ikinci cismin kütlesinden büyüktür."
        assert rt._retranslate_line(SATIR, fn) == SATIR

    def test_baska_ad_kendi_yer_tutucumuz_sayilmaz(self):
        # "PART_0" içinde "RT_0" aranmaz (sözcük sınırı).
        def fn(text):
            return ("Birinci cismin PART_0 kütlesi ikinci cismin kütlesinden "
                    "çok daha büyüktür.")
        assert rt._retranslate_line(SATIR, fn) == SATIR


# ===========================================================================
# 1b. Retranslator: başka sistemin kalıntısı çıktıya yazılmaz
# ===========================================================================

DUZ_SATIR = ("The total energy of the closed system is conserved during the "
             "whole motion of the particles.")

YABANCI_KALINTILAR = [
    "[[FORMULA_0]]", "[[FORMÜLA_0]]", "[[FÓRMULA_1]]", "[[FORMULE_0]]",
    "[[FORMEL_2]]", "[[ФОРМУЛА_0]]", "[[formula_0]]", "[[Formül 3]]",
    "[[UNIT_0]]", "[[BİRİM_1]]", "[[EINHEIT_0]]", "[[ЕДИНИЦА_0]]",
    "<<LATEX_3>>", "<<CMD_0>>", "<< latex_3 >>", "«LATEX₁₂₇ >>",
    "<|extra_0|>", "<|eos|>", "\uE100RTSTASH_4\uE100",
    "<<<TRANSLATE_END>>>", "<<<ÜBERSETZUNG_ENDE>>>", "<<<TRADUCTION_FIN>>>",
    "<<<ПЕРЕВОД_КОНЕЦ>>>", "<<<ÇEVİRİ_SONU>>>",
]


class TestRetranslatorYabanciKalinti:
    @pytest.mark.parametrize("kalinti", YABANCI_KALINTILAR)
    def test_kalinti_satiri_geri_aldirir(self, kalinti):
        def fn(text):
            return ("Parçacıkların bütün hareketi boyunca kapalı sistemin "
                    "toplam enerjisi " + kalinti + " korunur.")
        out = rt._retranslate_line(DUZ_SATIR, fn)
        assert out == DUZ_SATIR, (kalinti, out)

    def test_kaynakta_olan_belirtec_kalinti_sayilmaz(self):
        # Kaynakta meşru olarak geçen biçim (ör. bir kod kitabında anlatılan
        # "<<LATEX_3>>" dizgisi) kalıntı değildir.
        assert not _kalinti("Dizge <<LATEX_3>> korunur.",
                            "The string <<LATEX_3>> is kept.")
        assert _kalinti("Dizge <<LATEX_3>> <<LATEX_3>> korunur.",
                        "The string <<LATEX_3>> is kept.")

    def test_dogal_metin_kalinti_sayilmaz(self):
        for metin in ("Formül 2'de görüldüğü gibi enerji korunur.",
                      "Formula 1 yarışları 2020'de iptal edildi.",
                      "Değer $x_{12}$ ile $a<b_2>c$ arasındadır.",
                      "Kod \\texttt{rt\\_2} değişkenini kullanır.",
                      "e-posta: ad@example.com ve 3 < 5 > 2."):
            assert not _kalinti(metin), metin


# ===========================================================================
# 1c. Retranslator: ortam yer tutucusu ve başlık yer tutucusu
# ===========================================================================

class TestRetranslatorOrtamVeBaslik:
    def test_ortam_yer_tutucusu_bozuk_bicimde_geri_yuklenir(self):
        satir = ("\\begin{center} The table below lists every value measured "
                 "during the experiment.")

        def fn(text):
            assert "<<RTENV_0>>" in text
            return ("<<rtenv_0>> Aşağıdaki tablo deney sırasında ölçülen her "
                    "değeri listeler.")
        out = rt._retranslate_line(satir, fn)
        assert out == ("\\begin{center} Aşağıdaki tablo deney sırasında "
                       "ölçülen her değeri listeler.")

    def test_baslik_yer_tutucusu_bozuk_bicimde_geri_yuklenir(self):
        satir = "\\section{The mass $m$ of the body}"

        def fn(text):
            assert "<<LATEX_0>>" in text, text
            return "Cismin «LATEX_0» kütlesi"
        out = rt._retranslate_heading_line(satir, fn)
        assert out == "\\section{Cismin $m$ kütlesi}"

    def test_baslik_yabanci_kalinti_reddedilir(self):
        satir = "\\section{Energy of the closed system}"

        def fn(text):
            return "Kapalı sistemin [[FÓRMULA_0]] enerjisi"
        assert rt._retranslate_heading_line(satir, fn) == satir


# ===========================================================================
# 1d. AutoFix kabul kapısı: kalıntı ya da formül kaybı reddedilir
# ===========================================================================

class TestAutofixKabulKapisi:
    @pytest.mark.parametrize("ad", ["FORMULA", "FORMÜLA", "FÓRMULA", "FORMULE",
                                    "FORMEL", "ФОРМУЛА", "formula", "Formül"])
    def test_cevrilmis_formul_adi_reddedilir(self, ad):
        orj = "The force acts on the body during the whole motion."
        aday = f"Kuvvet bütün hareket boyunca [[{ad}_0]] cisme etki eder."
        assert not AutoFixer._accept_retranslation(orj, aday)

    def test_formul_kaybi_reddedilir(self):
        orj = ("The mass $m_1$ is large and the mass $m_2$ is small in this "
               "simple model.")
        aday = "Bu basit modelde $m_1$ kütlesi büyük, öteki kütle küçüktür."
        assert not AutoFixer._accept_retranslation(orj, aday)

    def test_formul_korunursa_kabul(self):
        orj = ("The mass $m_1$ is large and the mass $m_2$ is small in this "
               "simple model.")
        aday = ("Bu basit modelde $m_1$ kütlesi büyük, $m_2$ kütlesi "
                "küçüktür.")
        assert AutoFixer._accept_retranslation(orj, aday)

    def test_formul_ici_bosluk_farki_kayip_sayilmaz(self):
        orj = "The sum $a + b$ is constant for every pair of the particles."
        aday = "Toplam $a+b$ parçacıkların her çifti için sabittir."
        assert AutoFixer._accept_retranslation(orj, aday)

    def test_baslikta_da_kapi_isler(self):
        assert not AutoFixer._accept_retranslation(
            "Energy Conservation", "Enerji [[ФОРМУЛА_0]] korunumu",
            is_heading=True)


# ===========================================================================
# 1e. AutoFix cümle yeniden çevirisi (_fix_mixed_language_line)
# ===========================================================================

def _issue(check, line):
    return QCIssue(check_name=check, severity="warning", line_num=line,
                   message="", auto_fixable=True, confidence=0.9,
                   fix_suggestion="", context="")


class _KarisikCevirmen:
    """_fix_mixed_language_line'ın kullandığı arayüz (sahte)."""

    def __init__(self, cikti):
        from latex_pipeline.translator import LatexTranslator
        self._SENTENCE_SPLIT_RE = LatexTranslator._SENTENCE_SPLIT_RE
        self.cikti = cikti
        self.cagri = []

    def _is_english_sentence(self, s):
        return bool(re.search(r"\b(the|is|of|and)\b", s))

    def _get_translator(self):
        dis = self

        class _Motor:
            def translate_text(self, s):
                dis.cagri.append(s)
                return dis.cikti

        return _Motor()

    def _apply_glossary(self, t):
        return t


class TestAutofixCumleYenidenCevirisi:
    KARISIK_SATIR = ("Bu deneyde sıcaklık her saat ölçüldü. The mass $m_1$ of the "
             "first body is much larger than the second one.")

    def test_formul_kalintisi_govdeye_yazilmaz(self):
        cev = _KarisikCevirmen("Birinci cismin [[FORMÜLA_0]] kütlesi ikinciden "
                               "çok daha büyüktür.")
        af = AutoFixer(translator=cev)
        out, fixes = af._fix_mixed_language_line(
            self.KARISIK_SATIR, [_issue("mixed_language_line", 1)],
            _find_math_spans(self.KARISIK_SATIR))
        assert cev.cagri, "cümle çevirmene gitmeliydi"
        assert out == self.KARISIK_SATIR
        assert not fixes
        assert not _kalinti(out, self.KARISIK_SATIR)

    def test_formul_kaybi_govdeye_yazilmaz(self):
        cev = _KarisikCevirmen("Birinci cismin kütlesi ikinciden çok daha "
                               "büyüktür.")
        af = AutoFixer(translator=cev)
        out, _ = af._fix_mixed_language_line(
            self.KARISIK_SATIR, [_issue("mixed_language_line", 1)],
            _find_math_spans(self.KARISIK_SATIR))
        assert out == self.KARISIK_SATIR

    def test_saglam_ceviri_yazilir(self):
        cev = _KarisikCevirmen("Birinci cismin $m_1$ kütlesi ikinciden çok "
                               "daha büyüktür.")
        af = AutoFixer(translator=cev)
        out, fixes = af._fix_mixed_language_line(
            self.KARISIK_SATIR, [_issue("mixed_language_line", 1)],
            _find_math_spans(self.KARISIK_SATIR))
        assert "Birinci cismin $m_1$ kütlesi" in out and fixes


# ===========================================================================
# 1f. AutoFix bağlam işareti: 6 dilde + Türkçe çevrilmiş işaret tanınır
# ===========================================================================

class _IsaretliCevirmen:
    """_safe_translate'i OLMAYAN çevirmen: işaretler modele gider ve model
    onları çevirir (yalnız .translate)."""

    def __init__(self, bas, son):
        self.bas, self.son = bas, son

    def translate(self, text):
        assert "<<<TRANSLATE_START>>>" in text
        return ("Depo her sabah doldurulur.\n" + self.bas
                + "Pompa suyu kuyudan depoya taşır." + self.son
                + "\nVana gece kapatılır.")


CEVRILMIS_ISARETLER = [
    ("<<<TRANSLATE_START>>>", "<<<TRANSLATE_END>>>"),
    ("<<<translate_start>>>", "<<<translate_end>>>"),
    ("<<<ÇEVİRİ_BAŞLANGICI>>>", "<<<ÇEVİRİ_SONU>>>"),           # tr
    ("<<<ÇEVİR_BAŞLA>>>", "<<<ÇEVİR_BİTİR>>>"),                 # tr
    ("<<<ÜBERSETZUNG_START>>>", "<<<ÜBERSETZUNG_ENDE>>>"),       # de
    ("<<<ÜBERSETZEN_ANFANG>>>", "<<<ÜBERSETZEN_ENDE>>>"),        # de
    ("<<<TRADUCTION_DÉBUT>>>", "<<<TRADUCTION_FIN>>>"),          # fr
    ("<<<TRADUCIR_INICIO>>>", "<<<TRADUCIR_FIN>>>"),             # es
    ("<<<TRADUZIONE_INIZIO>>>", "<<<TRADUZIONE_FINE>>>"),        # it
    ("<<<ПЕРЕВОД_НАЧАЛО>>>", "<<<ПЕРЕВОД_КОНЕЦ>>>"),             # ru
    ("<<<DÉBUT_TRADUCTION>>>", "<<<FIN_TRADUCTION>>>"),          # ters sıra
    ("«TRANSLATE_START»", "«TRANSLATE_END»"),                    # ayraç bozuk
]


class TestAutofixBaglamIsareti:
    @pytest.mark.parametrize("bas,son", CEVRILMIS_ISARETLER)
    def test_cevrilmis_isaret_tanınir(self, bas, son):
        af = AutoFixer(translator=_IsaretliCevirmen(bas, son))
        out = af._retranslate_with_context(
            "The pump moves the water from the well to the tank.",
            "The tank is filled every morning.", "The valve is closed at night.")
        assert out == "Pompa suyu kuyudan depoya taşır.", (bas, out)

    def test_isaret_kaybi_ve_satir_sayisi_esitse_orta_satir(self):
        class _Kayip:
            def translate(self, text):
                return ("Depo her sabah doldurulur.\nPompa suyu kuyudan "
                        "depoya taşır.\nVana gece kapatılır.")
        af = AutoFixer(translator=_Kayip())
        out = af._retranslate_with_context(
            "The pump moves the water from the well to the tank.",
            "The tank is filled every morning.", "The valve is closed at night.")
        assert out == "Pompa suyu kuyudan depoya taşır."

    def test_isaret_kaybi_satir_sayisi_degistiyse_ozgun_kalir(self):
        # Model bağlamı hedefle birleştirdi (4 satır): orta dilim bağlamı
        # hedefe katar ya da hedefi keser — yeniden çeviri reddedilir.
        class _Kayip:
            def translate(self, text):
                return ("Depo her sabah doldurulur.\nPompa suyu kuyudan\n"
                        "depoya taşır.\nVana gece kapatılır.")
        af = AutoFixer(translator=_Kayip())
        orj = "The pump moves the water from the well to the tank."
        out = af._retranslate_with_context(
            orj, "The tank is filled every morning.",
            "The valve is closed at night.")
        assert out == orj

    def test_cikti_isaret_kalintisi_tasimaz(self):
        # Fazladan bir (çevrilmiş) işaret hedefin içinde kaldıysa temizlenir.
        class _Fazla:
            def translate(self, text):
                return ("Önce.\n<<<TRANSLATE_START>>>Pompa suyu <<<ÜBERSETZUNG_ENDE>>>"
                        "kuyudan taşır.<<<TRANSLATE_END>>>\nSonra.")
        af = AutoFixer(translator=_Fazla())
        out = af._retranslate_with_context(
            "The pump moves the water from the well.", "Before.", "After.")
        assert out == "Pompa suyu kuyudan taşır."
        assert not _kalinti(out)
