# -*- coding: utf-8 -*-
"""Kalite denetiminde üç yanlış alarm: cümle başındaki "A tipi" ad
tamlaması, aralıklı yüzde yazımının önerisi, kitabın kendi sözlüğüne aykırı
"yanlış karşılık" listesi. Cümleler sentetiktir."""
import json

import pytest

from latex_pipeline.kitap_sozlugu import KitapSozlugu, SozlukGirdisi
from latex_pipeline.qc_engine import QCEngine

EN = (
    "The specimens were dried in the oven and then weighed on the scale. "
    "A model is used to predict the results, and a machine records them. "
    "We compare the two groups and explain why the first one is heavier. "
    "This is an example of the kind of test that was described before, and "
    "it shows that the method works for most of the samples in the study. "
    "The oven was heated slowly, because a sudden change of temperature "
    "would have cracked the surface of the thin plates that were used here. "
    "After the first week we opened the door and measured the plates again."
)
DE = (
    "Die Proben wurden im Ofen getrocknet und danach auf der Waage gewogen. "
    "Wir vergleichen die beiden Gruppen und erklären, warum die erste "
    "schwerer ist, weil das Verfahren für die meisten Proben funktioniert."
)


def _artikel(tr, en=EN):
    rep = QCEngine().analyze(tr, en, manual_translation=True)
    return [i.message for i in rep.issues
            if i.check_name == "turkish_naturalness" and "artikel" in i.message]


@pytest.mark.parametrize("cumle", [
    "Deney yapıldı. A tipi numuneler fırında kurutuldu.",
    "Deney yapıldı. A sınıfı numuneler fırında kurutuldu.",
    "Çizim yapılır. A noktası çemberin üzerindedir.",
    "Çizim yapılır. A bendinde anlatılan koşul geçerlidir.",
    "Çizim yapılır. A grubuna eklenen numune ağırdır.",
    "Çizim yapılır. A merkezli çember çizilir.",
    "Çizim yapılır. A kare matristir ve tersi vardır.",
    "Seçenekler (A tipi yük ve B tipi yük) ayrı ölçülür.",
])
def test_a_ad_tamlamasi_artikel_degil(cumle):
    # Kaynağın dili ancak yeterince uzun metinden belirlenir.
    assert _artikel(cumle, "\n\n".join([EN] * 4)) == []


@pytest.mark.parametrize("cumle,obek", [
    ("Deney yapıldı. A model kullanılır ve sonuç verilir.", "A model"),
    ("Deney yapıldı. A machine kullanılır ve sonuç verilir.", "A machine"),
    ("Bu bölümde a model kullanılır ve sonuç verilir.", "a model"),
    ("Bu bölümde an example çözülür ve sonuç verilir.", "an example"),
])
def test_gercek_artikel_yakalanir(cumle, obek):
    assert any(obek in m for m in _artikel(cumle))


def test_almanca_kaynakta_ek_kaniti():
    assert _artikel("Deney yapıldı. A tipi numuneler kurutuldu.", DE) == []
    # Türkçe ek taşımayan sözcük: model İngilizceye kaymış olabilir.
    assert _artikel("Deney yapıldı. A machine kullanılır ve durur.", DE)
    assert _artikel("Deney yapıldı. A sample kullanılır ve durur.", DE)


def test_degisken_a_hala_muaf():
    assert _artikel("Yarıçapı a olan çemberin alanını buluruz.") == []


# -- yüzde ------------------------------------------------------------------

def _yuzde(tr):
    rep = QCEngine().analyze(tr, EN, manual_translation=True)
    return [i.message for i in rep.issues if "yüzde yazımı" in i.message]


@pytest.mark.parametrize("cumle,oneri", [
    ("Verim 10--20 \\% aralığında kaldı ve değişmedi.",
     "'10--20 \\%' -> '\\%10--20'"),
    ("Verim 10–20 \\% aralığında kaldı ve değişmedi.",
     "'10–20 \\%' -> '\\%10–20'"),
    ("Verim 37,5 \\% oldu ve değişmedi.", "'37,5 \\%' -> '\\%37,5'"),
    ("Kazanç 1 500 \\% oldu ve değişmedi.", "'1 500 \\%' -> '\\%1 500'"),
])
def test_yuzde_onerisi_sayinin_butunu(cumle, oneri):
    (ileti,) = _yuzde(cumle)
    assert ileti.endswith("işaret sayıdan sonra: " + oneri)


def test_belirsiz_yuzdede_yanlis_oneri_yazilmaz():
    (ileti,) = _yuzde("Değişim -5 \\% oldu ve orada kaldı.")
    assert "->" not in ileti and "elle" in ileti


# -- kitap sözlüğü ------------------------------------------------------------

_GENEL = {"terms": {
    "token": {"tr": "belirteç", "domain": "ml", "priority": "high",
              "wrong_alternatives": ["jeton", "simge"]},
    "tokens": {"tr": "belirteçler", "domain": "ml", "priority": "high",
               "wrong_alternatives": ["jetonlar", "simgeler"]},
}}
_EN_T = "Each token is counted once. The tokens are stored in a small box."
_TR_JETON = "Her jeton bir kez sayılır. Jetonlar küçük bir kutuda saklanır."
_TR_SIMGE = "Her token bir kez sayılır. Yeni simge küçük bir kutuda saklanır."


@pytest.fixture
def genel(tmp_path):
    (tmp_path / "curated.json").write_text(
        json.dumps(_GENEL, ensure_ascii=False), encoding="utf-8")
    return str(tmp_path)


def _yanlis(genel, tr, *ciftler):
    ks = KitapSozlugu([SozlukGirdisi(k, h) for k, h in ciftler], "en") \
        if ciftler else None
    rep = QCEngine(glossary_dir=genel, book_type="science",
                   kitap_sozlugu=ks).analyze(tr, _EN_T)
    return [i for i in rep.issues if i.check_name == "wrong_translation"]


def test_sozluk_yoksa_genel_liste_isler(genel):
    assert {i.severity for i in _yanlis(genel, _TR_JETON)} == {"critical"}


@pytest.mark.parametrize("cift", [
    ("token", "jeton"), ("Token", "Jeton"), ("token", "jeton (token)"),
    ("token", "jeton / token"),
    ("token", "token"), ("tokens", "tokens"), ("Token", "token"),
])
def test_kitabin_secimi_alarm_vermez(genel, cift):
    assert _yanlis(genel, _TR_JETON, cift) == []


def test_ozgun_birakilan_terimde_liste_uygulanmaz(genel):
    assert _yanlis(genel, _TR_SIMGE, ("token", "token")) == []


def test_secilmeyen_sozcukte_oneri_kitaba_aykiri_olmaz(genel):
    (bulgu,) = _yanlis(genel, _TR_SIMGE, ("token", "jeton"))
    assert "'simge'" in bulgu.message and "belirteç" not in bulgu.message
    assert "belirteç" not in bulgu.fix_suggestion
    assert not bulgu.auto_fixable and bulgu.severity == "medium"


def test_kitap_genel_karsiligi_sectiyse_liste_isler(genel):
    bulgular = _yanlis(genel, _TR_JETON, ("token", "belirteç"))
    assert bulgular and all(i.severity == "critical" for i in bulgular)
