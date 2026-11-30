"""A5 oneri.patch (17 Ekim 2026): çekirdek terim bloğunu motora göre kurar.

``BookTranslator._kitap_terimli_talimat`` istem biçimini, HY-MT istem
profilini ve motor kimliğini ``KitapSozlugu.istem_bloku``'na geçirir:
hymt-7b bugünkü Çince biçim (BİREBİR), Hy-MT2 model kartının İngilizce
kalıbı, sohbet modelleri bugünkü blok. Model YÜKLENMEZ; metinler sentetik.
"""

from types import SimpleNamespace
from unittest.mock import MagicMock

from core.translator import BookTranslator
from latex_pipeline.kitap_sozlugu import KitapSozlugu, SozlukGirdisi

S = KitapSozlugu([SozlukGirdisi("Wärmepumpe", "ısı pompası")], "de",
                 istem_acik=True)
METIN = "Die Wärmepumpe arbeitet auch im Winter."
TALIMAT = "Translate from German to Turkish. Output only the translation."
KART_VARSAYILAN = ("Translate the following text into Turkish. Note that you "
                   "should only output the translated result without any "
                   "additional explanation:")
KART_TERIM = ("Translate the following text into Turkish. Note that you must "
              "ONLY output the translated result without any additional "
              "explanation:")


def _bt(**spec):
    return SimpleNamespace(kitap_sozlugu=S,
                           engine=SimpleNamespace(spec=SimpleNamespace(**spec)))


def test_hymt15_bugunku_bicim_birebir():
    out = BookTranslator._kitap_terimli_talimat(
        _bt(format="hymt", prompt_profile="", name="hymt-7b",
            model_id="tencent/HY-MT1.5-7B"), TALIMAT, METIN)
    assert out == "参考下面的翻译：\nWärmepumpe 翻译成 ısı pompası\n\n" + TALIMAT


def test_hymt2_kartin_ingilizce_kalibi():
    out = BookTranslator._kitap_terimli_talimat(
        _bt(format="hymt", prompt_profile="hymt2", name="hymt2-7b",
            model_id="tencent/Hy-MT2-7B"), TALIMAT, METIN)
    assert out == ("Reference the following translations:\n"
                   "Wärmepumpe translates to ısı pompası\n\n" + TALIMAT)


def test_hymt2_kart_kipi_terim_istemi_birebir_kart():
    out = BookTranslator._kitap_terimli_talimat(
        _bt(format="hymt", prompt_profile="hymt2", name="hymt2-7b"),
        KART_VARSAYILAN, METIN)
    assert out == ("Reference the following translations:\n"
                   "Wärmepumpe translates to ısı pompası\n\n" + KART_TERIM)


def test_hymt2_kimlikten_profilsiz():
    out = BookTranslator._kitap_terimli_talimat(
        _bt(format="chat", name="ollama:hy-mt2:7b", model="hy-mt2:7b"),
        TALIMAT, METIN)
    assert out.startswith("Reference the following translations:\n")


def test_sohbet_bicimi_degismez_ve_mock_self():
    out = BookTranslator._kitap_terimli_talimat(
        _bt(format="chat", name="ollama:qwen3:8b"), TALIMAT, METIN)
    assert out == "Use these term translations:\nWärmepumpe = ısı pompası\n" + TALIMAT
    assert BookTranslator._kitap_terimli_talimat(MagicMock(), "T.", METIN) == "T."
