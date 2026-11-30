"""Yerel model yolu: "yanlış çeviri" onarımı doğru Türkçeyi kaynağa bakmadan
değiştirmez.

Sabit "yanlış karşılık" tabloları ("simge" -> "belirteç", "çarpım işareti"
-> "iç çarpım", "eylem fonksiyonu" -> "aktivasyon fonksiyonu") yalnız
belirli bir kaynak terimin (token, inner product, activation function)
yanlış karşılığıdır; aynı Türkçe ifade başka bir kaynak terimin (symbol,
multiplication sign, action function) DOĞRU karşılığıdır. Onarım ancak
hizalanan kaynak satır çevresinde o kaynak terim geçiyorsa çalışır;
kaynağa bakamıyorsa çalışmaz. Girdiler sentetiktir.
"""

from __future__ import annotations

from pathlib import Path

from latex_pipeline.autofix import AutoFixer, _find_math_spans
from latex_pipeline.qc_engine import QCEngine, QCIssue

_GLOSSARY = str(Path(__file__).resolve().parent.parent / "glossary")

EN_DOGRU = "\n".join([
    "\\section{Notation}",
    "Here every symbol stands for a measurable quantity, and each symbol is "
    "introduced before use.",
    "The multiplication sign $\\times$ marks the cross product in this text.",
    "The action function $W(q)$ generates the canonical transformation.",
    "The upper frequency limit of the amplifier is ten kilohertz.",
])
TR_DOGRU = "\n".join([
    "\\section{Gösterim}",
    "Burada her simge ölçülebilir bir niceliği gösterir ve her simge "
    "kullanılmadan önce tanıtılır.",
    "Bu metinde çarpım işareti $\\times$ vektörel çarpımı belirtir.",
    "Eylem fonksiyonu $W(q)$ kanonik dönüşümü üretir.",
    "Yükselticinin üst frekans sınırı on kilohertzdir.",
])


def _issue(found: str, correct: str, en: str = "", line: int = 1) -> QCIssue:
    msg = f"Yanlis ceviri: '{found}' bulundu, dogrusu '{correct}'"
    if en:
        msg += f" (EN: '{en}')"
    return QCIssue("wrong_translation", "critical", line, msg, True, 0.95,
                   f"Replace '{found}' with '{correct}'", "")


def _fixer(source):
    fx = AutoFixer(qc_engine=QCEngine(glossary_dir=None))
    fx._source_body = source
    return fx


def test_tam_dongude_dogru_terimler_degismez():
    qc = QCEngine(glossary_dir=_GLOSSARY, book_type="science")
    rapor = qc.analyze(TR_DOGRU, EN_DOGRU, manual_translation=False)
    fixer = AutoFixer(qc_engine=qc, translator=None)
    out, _ = fixer.run(TR_DOGRU, EN_DOGRU, initial_report=rapor)
    for ifade in ("her simge", "çarpım işareti", "Eylem fonksiyonu",
                  "üst frekans sınırı"):
        assert ifade in out, (ifade, out)
    for yanlis in ("belirteç", "iç çarpım", "aktivasyon", "ses üstü"):
        assert yanlis not in out, (yanlis, out)


def test_kaynakta_terim_yoksa_qc_bulgusu_uygulanmaz():
    fx = _fixer(EN_DOGRU)
    out, fixes = fx._fix_wrong_translation(
        TR_DOGRU, [_issue("simge", "belirteç", "token", 2)],
        _find_math_spans(TR_DOGRU))
    assert out == TR_DOGRU and fixes == []


def test_kaynakta_terim_varsa_qc_bulgusu_uygulanir():
    en = "\n".join(["\\section{Input}",
                    "Each token is mapped to a vector.",
                    "The vectors form a sequence."])
    tr = "\n".join(["\\section{Girdi}",
                    "Her simge bir vektöre eşlenir.",
                    "Vektörler bir dizi oluşturur."])
    fx = _fixer(en)
    out, fixes = fx._fix_wrong_translation(
        tr, [_issue("simge", "belirteç", "token", 2)], _find_math_spans(tr))
    assert "Her belirteç bir vektöre eşlenir." in out
    assert len(fixes) == 1


def test_cok_satirli_matematikten_sonra_satir_dogru_bulunur():
    # Saklanan display matematik birden çok satırdır; eşleşmenin özgün
    # satırı doğru hesaplanmalı (ilk "simge" kaynakta "symbol", sonuncusu
    # "token" karşılığı; aradaki dolgu pencereyi aşar).
    dolgu_en = [f"Filler line {i} of the derivation." for i in range(8)]
    dolgu_tr = [f"Türetmenin {i} numaralı dolgu satırı." for i in range(8)]
    en = "\n".join(["Each symbol here is a constant.", "\\[", "a = b",
                    "\\]"] + dolgu_en + ["Each token is a word piece."])
    tr = "\n".join(["Buradaki her simge bir sabittir.", "\\[", "a = b",
                    "\\]"] + dolgu_tr + ["Her simge bir sözcük parçasıdır."])
    fx = _fixer(en)
    out, fixes = fx._fix_wrong_translation(
        tr, [_issue("simge", "belirteç", "token", 1)], _find_math_spans(tr))
    satirlar = out.split("\n")
    assert satirlar[0] == "Buradaki her simge bir sabittir."
    assert satirlar[-1] == "Her belirteç bir sözcük parçasıdır."
    assert len(fixes) == 1


def test_ingilizce_karsiligi_bilinmeyen_bulgu_uygulanmaz():
    # Sabit desen bulgusu kaynak terim taşımıyor: kaynağa bakılamaz.
    en = "Packets in a computer network pass through routers.\nNext."
    tr = "Bir bilgisayar ağı içinde paketler yönlendiricilerden geçer.\nSonra."
    issue = QCIssue("wrong_translation", "critical", 1,
                    "Bilinen yanlis ceviri: 'bilgisayar ağı' -- sabit desen",
                    True, 0.95,
                    "Replace 'bilgisayar ağı' with 'yapay sinir ağı'", "")
    fx = _fixer(en)
    out, _ = fx._fix_wrong_translation(tr, [issue], _find_math_spans(tr))
    assert out == tr


def test_sabit_tablo_yalniz_kaynak_terimin_satirinda_uygular():
    # Kaynakta "activation function" yalnız ilk paragrafta; son paragrafta
    # "action function". Aradaki satırlar hizalama penceresini aşar.
    en = "\n".join(
        ["The activation function $f$ is applied to each neuron."]
        + [f"Filler sentence number {i} about networks." for i in range(8)]
        + ["The action function $W$ solves the Hamilton equation."])
    tr = "\n".join(
        ["Eylem fonksiyonu $f$ her nörona uygulanır."]
        + [f"Ağlar üzerine {i} numaralı dolgu cümlesi." for i in range(8)]
        + ["Eylem fonksiyonu $W$ Hamilton denklemini çözer."])
    fx = _fixer(en)
    out, fixes = fx._apply_wrong_translation_map_always(tr)
    satirlar = out.split("\n")
    assert satirlar[0].startswith("Aktivasyon fonksiyonu $f$")
    assert satirlar[-1].startswith("Eylem fonksiyonu $W$")
    assert len(fixes) == 1


def test_kaynak_yoksa_sabit_tablo_calismaz():
    fx = AutoFixer(qc_engine=QCEngine(glossary_dir=None))
    out, fixes = fx._apply_wrong_translation_map_always(
        "Bu eylem fonksiyonu kullanılır.")
    assert out == "Bu eylem fonksiyonu kullanılır." and fixes == []
