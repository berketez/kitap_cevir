"""C1 (dalga C, 11 Kasım 2026) kalem 6 — kısmi birleştirmenin bıraktığı
melez cümle (okuma bulgusu B-3'ün çeviri zinciri tarafı).

Olgu: bir cümle bekçiden geçemeyince özgün dilinde bırakılıyor (kısmi
kurtarma), ama cümlenin içindeki BÜTÜN stash'lenmiş vurgulu terimler
(``\\textit{…}``) ayrı çevrildiği için Türkçe kalıyordu: "… from a given
line a (\\textit{<Türkçe terim>}) is a positive constant …". Kaynak cümle
artık kaynakla aynı değildi; ardından gelen yeniden çeviri (AutoFix) bu
melez cümleyi görüp terimi düşürdü ve yineleme üretti.

Kural: özgün dilde bırakılan parçanın / cümlenin vurgulu terimleri de
özgün hâline döner (kaynak BİREBİR). Çevrilen cümlelerde değişiklik yok.

Bütün cümleler SENTETİKTİR. Model yok (sahte model, iki profil).
"""
from __future__ import annotations

import pytest

from latex_pipeline import yerel_kurtarma as yk
from tests.fakes.b1_sahte_model import sahte_turkce
from tests.fakes.c1_sahte import C1_PROFIL_ADLARI, KuralliModel, cevirmen

C1B_TERIM = "\\textit{guide line of the frame}"
C1B_TERIM2 = "\\textit{measure of the bend}"
C1B_ILK = ("A curve is the set of points whose distance from a fixed bar "
           "(" + C1B_TERIM + ") is a fixed share (" + C1B_TERIM2 + ") of the "
           "distance from the gate.")
C1B_IKINCI = "The share of the two lengths stays the same along the whole path."
# Model ilk cümlede kaynakta olmayan ilişki simgesi üretir (bekçi reddeder).
C1B_BOZ = (r"A curve is the set", lambda t, tr: tr + " < 4")


@pytest.fixture(params=C1_PROFIL_ADLARI)
def kur(request, fake_llm_server, monkeypatch):
    def _kur(kurallar=(), dil="en"):
        model = KuralliModel(kurallar)
        return model, cevirmen(request.param, model, fake_llm_server,
                               monkeypatch, dil)
    return _kur


class TestBirim:
    def test_kaynak_kalan_cumlenin_yer_tutuculari(self):
        kaynak = ("A bar (<<LATEX_3>>) holds the gate near <<LATEX_4>>. "
                  "The wall <<LATEX_5>> stays at rest all day.")
        kismi = ("A bar (<<LATEX_3>>) holds the gate near <<LATEX_4>>. "
                 "Duvar <<LATEX_5>> bütün gün durur.")
        assert yk.kaynak_kalan_yer_tutuculari(kismi, kaynak) == {
            "<<LATEX_3>>", "<<LATEX_4>>"}
        # Bütünü kaynak: hepsi.
        assert yk.kaynak_kalan_yer_tutuculari(kaynak, kaynak) == {
            "<<LATEX_3>>", "<<LATEX_4>>", "<<LATEX_5>>"}
        # Hiçbir cümle kaynakta değil: boş.
        assert yk.kaynak_kalan_yer_tutuculari(
            "Çubuk <<LATEX_3>> kapıyı tutar.", kaynak) == set()


class TestUctanUca:
    def test_kismi_kalan_cumlenin_terimleri_ozgun_kalir(self, kur):
        model, lt = kur([C1B_BOZ])
        out = lt.translate(C1B_ILK + " " + C1B_IKINCI + "\n")
        # İlk cümle kaynakla BİREBİR (terimleri dahil).
        assert C1B_ILK in out, out
        # İkinci cümle çevrildi.
        assert sahte_turkce(C1B_IKINCI) in out, out
        kalan = lt.stats.kept_source_list
        assert len(kalan) == 1 and kalan[0]["kismi"] is True
        assert "guide line of the frame" in kalan[0]["kaynak"]

    def test_butun_kalan_paragrafin_terimleri_ozgun_kalir(self, kur):
        model, lt = kur([C1B_BOZ])
        out = lt.translate(C1B_ILK + "\n")
        assert out.strip() == C1B_ILK, out
        assert lt.stats.kept_source_segments == 1

    def test_cevrilen_paragrafta_terim_cevrilir(self, kur):
        """Davranış değişmedi: çevrilen cümlede vurgulu terim Türkçedir."""
        model, lt = kur()
        out = lt.translate(C1B_ILK + " " + C1B_IKINCI + "\n")
        assert "guide line of the frame" not in out, out
        assert "\\textit{" + sahte_turkce("guide line of the frame") + "}" in out
        assert lt.stats.kept_source_segments == 0
