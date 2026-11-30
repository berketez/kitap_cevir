"""A5 (17 Ekim 2026) Kalem 2 — AutoFix bağlam protokolü, altı kaynak dil.

FX3 (5 Ekim) onarımı: AutoFix'in bağlamlı yeniden çevirisi hedefi
``<<<TRANSLATE_START>>> … <<<TRANSLATE_END>>>`` arasına koyar;
``LatexTranslator._safe_translate`` yalnız hedefi modele gönderir, çeviriyi
işaretlerin arasına koyar, bağlam satırlarını modele GÖNDERMEZ ve aynen
döndürür. Eskiden işaret modele gidip kayboluyor, hedef hiç çıkarılamıyordu
("Could not extract target", ~4 dk boşa).

Bu dosya protokolü altı kaynak dilde (en, de, ru, fr, es, it) GERÇEK
``LatexTranslator`` + çekirdek ``BookTranslator`` zinciri ve sahte Ollama
arka ucuyla (tests/fakes) kilitler:
  * modele yalnız hedef gider (bağlam satırı ve işaret gitmez);
  * çıktı hedefin çevirisidir, işaret ve bağlam taşımaz;
  * hedefteki formül çekirdeğin korumasından geçip aynen döner;
  * ``_fix_untranslated`` yalnız kaynak dilde kalan satırı değiştirir.

Model YÜKLENMEZ, gerçek sunucuya bağlanılmaz; cümleler SENTETİK.
"""

from __future__ import annotations

import re
import zlib

import pytest

from latex_pipeline.autofix import AutoFixer, _find_math_spans
from latex_pipeline.config import PipelineConfig
from latex_pipeline.qc_engine import QCIssue
from latex_pipeline.translator import LatexTranslator

# ---------------------------------------------------------------------------
# Sahte model (yalnız test altyapısı): sözcük başına kararlı Türkçe sözcük;
# yer tutucu, sayı ve noktalama aynen kalır.
# ---------------------------------------------------------------------------
_TR_SOZCUK = ("pompa", "su", "kuyu", "depo", "derin", "küçük", "taşır",
              "saat", "metre", "yükseltir", "gün", "her", "akış", "basınç",
              "vana", "gece", "sabah", "düzey", "boru", "hız")
_KORUNAN = re.compile(r"(<<[^<>\n]{1,40}>>|\[\[[^\[\]\n]{1,40}\]\]"
                      r"|@@[^@\n]{1,40}@@|@[^@\s][^@\n]{0,40}@@)")
_SOZCUK = re.compile(r"[^\W\d_]+(?:['’][^\W\d_]+)?")


def _sahte_turkce(metin: str) -> str:
    def sozcuk(m: re.Match) -> str:
        w = m.group(0)
        if m.start() > 0 and m.string[m.start() - 1] == "\\":
            return w                       # LaTeX komut adı
        tr = _TR_SOZCUK[zlib.crc32(w.lower().encode("utf-8")) % len(_TR_SOZCUK)]
        return tr[:1].upper() + tr[1:] if w[:1].isupper() else tr
    return "".join(p if _KORUNAN.fullmatch(p) else _SOZCUK.sub(sozcuk, p)
                   for p in _KORUNAN.split(metin))


@pytest.fixture
def sahte_motor(fake_llm_server, monkeypatch):
    """Sahte Ollama + sohbet biçimli motor; modele giden metinler listesi."""
    import core.mt_engines as cme
    from core.mt_engines.base import EngineSpec
    from core.mt_engines.chat import ChatTemplateEngine

    gelen = []

    def reply(text):
        gelen.append(text)
        return _sahte_turkce(text)

    srv = fake_llm_server("ollama", models=["sahte"], reply=reply)
    spec = EngineSpec(name="ollama:sahte", format="chat", backend="ollama",
                      model="sahte", base_url=srv.url, source="adhoc")
    monkeypatch.setattr(cme, "create_engine",
                        lambda name, *a, **k: ChatTemplateEngine(spec))
    return srv, gelen


def _lt(dil: str) -> LatexTranslator:
    return LatexTranslator(
        pipeline_config=PipelineConfig(translate=True, segment_timeout=30),
        mt_engine="ollama:sahte", source_lang=dil, target_lang="tr",
        project_name="a5-baglam",
        translation_overrides=dict(use_memory=False, glossary_mode="off",
                                   run_qa=False, check_consistency=False))


# Hedef: kaynak dilde kalmış satır; bağlam: çevrilmiş (Türkçe) komşu satırlar.
ONCE = "Depo her sabah doldurulur ve su düzeyi kontrol edilir."
SONRA = "Vana gece kapatılır ve sistem dinlenmeye alınır."
HEDEF = {
    "en": "The pump moves the water from the deep well to the small tank.",
    "de": "Die Pumpe fördert das Wasser aus dem tiefen Brunnen in den kleinen "
          "Tank.",
    "fr": "La pompe transporte l'eau du puits profond vers le petit réservoir.",
    "es": "La bomba lleva el agua del pozo profundo hasta el pequeño depósito.",
    "it": "La pompa porta l'acqua dal pozzo profondo fino al piccolo serbatoio.",
    "ru": "Насос подаёт воду из глубокого колодца в маленький бак.",
}
FORMULLU = {
    "en": "The pump raises the water by $h = 12$ metres in every hour of the "
          "day.",
    "de": "Die Pumpe hebt das Wasser in jeder Stunde um $h = 12$ Meter an.",
    "fr": "La pompe élève l'eau de $h = 12$ mètres à chaque heure de la "
          "journée.",
    "es": "La bomba eleva el agua $h = 12$ metros en cada hora del día.",
    "it": "La pompa solleva l'acqua di $h = 12$ metri in ogni ora del giorno.",
    "ru": "Насос поднимает воду на $h = 12$ метров за каждый час работы.",
}
DILLER = sorted(HEDEF)


def _isaret_yok(metin: str) -> bool:
    return not re.search(r"TRANSLATE|[<>]{2}", metin)


class TestBaglamProtokoluAltiDil:
    @pytest.mark.parametrize("dil", DILLER)
    def test_yalniz_hedef_modele_gider(self, sahte_motor, dil):
        _srv, gelen = sahte_motor
        af = AutoFixer(translator=_lt(dil))
        out = af._retranslate_with_context(HEDEF[dil], ONCE, SONRA)
        assert gelen, "hedef modele gitmeliydi"
        assert all(ONCE not in t and SONRA not in t for t in gelen), gelen
        assert all("TRANSLATE" not in t for t in gelen), gelen
        assert any(HEDEF[dil].split()[1] in t for t in gelen), gelen
        # Çıktı = hedefin TEK BAŞINA çevirisi (aynı zincir, protokolsüz);
        # bağlam ve işaret yok.
        assert out == _lt(dil)._safe_translate(HEDEF[dil]), out
        assert out != HEDEF[dil]
        assert ONCE not in out and SONRA not in out and _isaret_yok(out)

    @pytest.mark.parametrize("dil", DILLER)
    def test_formul_korunur(self, sahte_motor, dil):
        af = AutoFixer(translator=_lt(dil))
        out = af._retranslate_with_context(FORMULLU[dil], ONCE, SONRA)
        assert "$h = 12$" in out, out
        assert _isaret_yok(out) and "FORMULA" not in out.upper()
        assert AutoFixer._accept_retranslation(FORMULLU[dil], out,
                                               source_lang=dil)

    @pytest.mark.parametrize("dil", DILLER)
    def test_fix_untranslated_yalniz_hedef_satiri_degisir(self, sahte_motor,
                                                         dil):
        _srv, gelen = sahte_motor
        govde = "\n".join([ONCE, HEDEF[dil], SONRA])
        sorun = QCIssue(check_name="untranslated", severity="critical",
                        line_num=2, message="", auto_fixable=True,
                        confidence=0.9, fix_suggestion="", context="")
        af = AutoFixer(translator=_lt(dil))
        out, fixes = af._fix_untranslated(govde, [sorun],
                                          _find_math_spans(govde))
        satirlar = out.split("\n")
        assert satirlar[0] == ONCE and satirlar[-1] == SONRA
        assert satirlar[1] == _lt(dil)._safe_translate(HEDEF[dil])
        assert satirlar[1] != HEDEF[dil]
        assert len(fixes) == 1 and fixes[0].method == "re-translate"
        assert all(ONCE not in t and SONRA not in t for t in gelen)

    @pytest.mark.parametrize("dil", DILLER)
    def test_bozuk_cikti_hedefi_ozgun_birakir(self, fake_llm_server,
                                              monkeypatch, dil):
        # Model formül yer tutucusunu çevirmiş ("[[FÓRMULA_0]]" — çekirdek
        # onaramaz): kalıntılı aday reddedilir, satır özgün kalır.
        import core.mt_engines as cme
        from core.mt_engines.base import EngineSpec
        from core.mt_engines.chat import ChatTemplateEngine

        def reply(text):
            return _sahte_turkce(text).replace("[[FORMULA_0]]", "[[FÓRMULA_0]]")

        srv = fake_llm_server("ollama", models=["sahte"], reply=reply)
        spec = EngineSpec(name="ollama:sahte", format="chat", backend="ollama",
                          model="sahte", base_url=srv.url, source="adhoc")
        monkeypatch.setattr(cme, "create_engine",
                            lambda name, *a, **k: ChatTemplateEngine(spec))
        govde = "\n".join([ONCE, FORMULLU[dil], SONRA])
        sorun = QCIssue(check_name="untranslated", severity="critical",
                        line_num=2, message="", auto_fixable=True,
                        confidence=0.9, fix_suggestion="", context="")
        af = AutoFixer(translator=_lt(dil))
        out, fixes = af._fix_untranslated(govde, [sorun],
                                          _find_math_spans(govde))
        assert "FÓRMULA" not in out and "FORMULA" not in out
        assert "$h = 12$" in out
        if fixes:
            # Çekirdek/LaTeX çevirmeni kalıntıyı yakalayıp parçayı özgün
            # bıraktıysa yazılan satır yine formülü taşır.
            assert out.split("\n")[1].count("$h = 12$") == 1
        else:
            assert out == govde
