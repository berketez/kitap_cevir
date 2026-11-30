"""C1 (dalga C, 11 Kasım 2026) kalem 5 — okuma bulgusu B-8: düz metindeki
Unicode Yunan harfleri ve tek simgeler.

Not: bulgunun kanıt cümlesinde ("Mu'nun bazı sayısal değerleri") kaynak
PDF'in kendisi "mu" yazıyor; o koşuda düz metindeki Yunan harflerinin
hepsi korunmuştu. Buradaki kural koruma bekçisidir: model harfi okunuşuna
çevirirse geri yazılır, ek doğru bağlanır, kayıp sayılır (katı kipte parça
geri alınır).

Bütün cümleler SENTETİKTİR. Model yok (sahte model, iki profil).
"""
from __future__ import annotations

import re

import pytest

from latex_pipeline import yerel_dizgi as yd
from latex_pipeline.translator import glued_turkish_suffix
from tests.fakes.c1_sahte import C1_PROFIL_ADLARI, KuralliModel, cevirmen


@pytest.fixture(params=C1_PROFIL_ADLARI)
def kur(request, fake_llm_server, monkeypatch):
    def _kur(kurallar=(), dil="en"):
        model = KuralliModel(kurallar)
        return model, cevirmen(request.param, model, fake_llm_server,
                               monkeypatch, dil)
    return _kur


class TestOkunusuGeriYaz:
    @pytest.mark.parametrize("kaynak, cikti, beklenen", [
        ("the angle ν grows", "Nu açısı büyür", "ν açısı büyür"),
        ("the angle ν grows", "nu açısı büyür", "ν açısı büyür"),
        ("values of μ are listed", "Mu'nun değerleri verilir", "μ'nun değerleri verilir"),
        ("values of µ are listed", "Mü'nün değerleri verilir", "µ'nün değerleri verilir"),
        ("between 0 and π holds", "0 ile pi arasında geçerlidir", "0 ile π arasında geçerlidir"),
        ("the sum Σ and the step Δ", "Sigma toplamı ve Delta adımı", "Σ toplamı ve Δ adımı"),
        ("the ratio α/β", "alfa/beta oranı", "α/β oranı"),
        ("the angle θ and ϕ", "teta ve fi açısı", "θ ve fi açısı"),      # "fi" riskli ad: dokunulmaz
    ])
    def test_okunus_harfe_doner(self, kaynak, cikti, beklenen):
        out, onarilan, _kayip = yd.yunan_harflerini_onar(cikti, kaynak)
        assert out == beklenen
        assert onarilan >= 1

    @pytest.mark.parametrize("kaynak, cikti", [
        # Kaynakta okunuş sözcük olarak geçiyor: yazarın yazdığı korunur.
        ("values of mu are listed for μ", "μ için Mu'nun değerleri verilir"),
        # Harf zaten yerinde.
        ("the angle ν grows", "ν açısı büyür"),
        # Türkçe soru eki "mu" (harf kaybı var ama küçük harfli, kesmesiz).
        ("is the value of μ large", "değer büyük mu"),
        # Mikro işareti ile Yunan mü aynı harftir.
        ("values of µ are listed", "μ değerleri verilir"),
        ("the angle ϕ grows", "φ açısı büyür"),
    ])
    def test_dokunulmayanlar(self, kaynak, cikti):
        assert yd.yunan_harflerini_onar(cikti, kaynak)[:2] == (cikti, 0)

    def test_kayip_sayilir(self):
        out, onarilan, kayip = yd.yunan_harflerini_onar("açı büyür", "the angle ν grows")
        assert (out, onarilan) == ("açı büyür", 0)
        assert dict(kayip) == {"ν": 1}
        # Denk biçim kayıp değildir; yer tutucunun içi sayılmaz.
        assert not yd.yunan_harflerini_onar("μ ve <<LATEX_3>>", "µ and <<LATEX_3>>")[2]

    def test_iki_aday_harf_varsa_tahmin_yok(self):
        """Hem δ hem Δ kayıpsa "delta" hangisi? Belirsiz: dokunulmaz."""
        out, onarilan, kayip = yd.yunan_harflerini_onar(
            "delta adımı ve delta farkı", "the step δ and the gap Δ")
        assert onarilan == 0 and out.startswith("delta")
        assert dict(kayip) == {"δ": 1, "Δ": 1}


class TestSimgeKaybi:
    def test_tek_simgeler(self):
        assert dict(yd.simge_kaybi("x → ∞ and ± 2", "x sonsuza gider ve 2")) == {
            "→": 1, "∞": 1, "±": 1}
        assert not yd.simge_kaybi("x → ∞", "x → ∞ olur")
        assert not yd.simge_kaybi("<<LATEX_1>> ∞", "∞ <<LATEX_1>>")


class TestEkBaglama:
    @pytest.mark.parametrize("cikti, beklenen", [
        ("açı νnün değeri", "açı ν'nün değeri"),
        ("açı ν nün değeri", "açı ν'nün değeri"),
        ("oran αyı verir", "oran α'yı verir"),
        ("katsayı λ dır.", "katsayı λ'dır."),
    ])
    def test_ek_kesme_isaretiyle_bitisir(self, cikti, beklenen):
        out, n = yd.yunan_eki_bitistir(cikti, "ν α λ", glued_turkish_suffix)
        assert (out, n) == (beklenen, 1)

    @pytest.mark.parametrize("cikti, kaynak", [
        ("kalınlık 5 μm olur", "the size is 5 μm"),       # birim öneki
        ("ν ile gösterilir", "denoted by ν"),             # "ile" ayrı sözcük
        ("ν de büyür", "ν grows too"),                    # "de" bağlaç olabilir
        ("ν açısı büyür", "the angle ν grows"),
        ("Νikos geldi", "Νikos came"),                    # sözcük içi harf
    ])
    def test_dokunulmayanlar(self, cikti, kaynak):
        assert yd.yunan_eki_bitistir(cikti, kaynak, glued_turkish_suffix) == (cikti, 0)


class TestUctanUca:
    C1G_CUMLE = ("Letting ν be the angle between the fixed bar and the moving "
                 "arm of the frame, the load on the gate grows slowly.")

    def test_okunusa_cevrilen_harf_geri_yazilir(self, kur):
        model, lt = kur([(r"Letting ν", lambda t, tr: tr.replace("ν", "Nu'nun"))])
        out = lt.translate(self.C1G_CUMLE + "\n")
        assert "ν'nun" in out and "Nu" not in out, out
        assert lt.stats.greek_letters_restored == 1
        assert lt.stats.kept_source_segments == 0

    def test_dusen_harf_sayilir_varsayilan_kipte_geri_alinmaz(self, kur):
        model, lt = kur([(r"Letting ν", lambda t, tr: tr.replace("ν ", ""))])
        out = lt.translate(self.C1G_CUMLE + "\n")
        assert "Letting" not in out                    # çeviri basıldı
        assert lt.stats.greek_letters_lost == 1

    def test_kati_kipte_dusen_harf_parcayi_geri_alir(self, kur, monkeypatch):
        monkeypatch.setenv(yd.SIMGE_BEKCISI_ORTAM_DEGISKENI, "geri_al")
        model, lt = kur([(r"Letting ν", lambda t, tr: tr.replace("ν ", ""))])
        out = lt.translate(self.C1G_CUMLE + "\n")
        assert "ν" in out and "Letting ν" in out, out   # kaynak korundu
        assert lt.stats.kept_source_segments == 1

    def test_korunan_harf_degismez(self, kur):
        model, lt = kur()
        out = lt.translate(self.C1G_CUMLE + "\n")
        assert out.count("ν") == 1
        assert lt.stats.greek_letters_restored == 0
        assert lt.stats.greek_letters_lost == 0
