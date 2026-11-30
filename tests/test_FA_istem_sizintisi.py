"""İstem sızıntısı temizliği yalnız GERÇEK yankıyı silmeli.

Olgu: istem yankısı desenleri ("açıklama yapma", "yorum ekleme", "formülleri
değiştirmeden", "çevirinin sonu", "İngilizceden Türkçeye", "çevirmen notu" …)
doğru Türkçe çevirinin içinde olağan söz öbeği olarak da geçer ("daha fazla
açıklama yapmadan önce …", "yorum ekleme alışkanlığı", "Çevirinin sonunda …").
Eski desenler öbekten satır (paragraf) sonuna kadar siliyordu: çeviri kesik
basılıyor ya da "çeviri kısaldı" denip paragraf kaynak dilde kalıyordu.

Kural:
  * yankı yalnız TALİMAT biçimindeki cümledir: cümle başında ve emir kipiyle
    (ya da işaret biçimiyle: "Çeviri notu:") gelir; silme o cümleyle sınırlıdır;
  * cümle içinde geçen olağan öbek ve onu taşıyan cümle olduğu gibi kalır;
  * başlık çevirisi temizlik yüzünden hiçbir koşulda boşalmaz (boş kalırsa
    temizlik uygulanmaz; en kötü kaynak başlık basılır).

Bütün cümleler SENTETİKTİR. Model yok (sahte model, iki profil).
"""
from __future__ import annotations

import re

import pytest

from latex_pipeline.patterns import ALL_PROMPT_LEAK_PATTERNS, PROMPT_LEAK_PATTERNS
from tests.fakes.c1_sahte import C1_PROFIL_ADLARI, KuralliModel, cevirmen

# (kaynak, modelin doğru çevirisi): çeviride talimat öbeği olağan anlamıyla geçer.
OLAGAN = [
    ("Before giving any further remarks we list the symbols. The list is short.",
     "Daha fazla açıklama yapmadan önce simgeleri sıralıyoruz. Liste kısadır."),
    ("The habit of writing comments pays off later. Every module needs it.",
     "Koda yorum ekleme alışkanlığı sonra karşılığını verir. Her modül buna gerek duyar."),
    ("We apply the rule without changing the formulas. The units come first.",
     "Kuralı formülleri değiştirmeden uygularız. Önce birimler gelir."),
    ("The parser reads the file. At the end of the pass the tables are written.",
     "Ayrıştırıcı dosyayı okur. Çevirinin sonunda tablolar yazılır."),
    ("Words that passed from one language to another are listed. Their number is large.",
     "İngilizceden Türkçeye geçen sözcükler listelenir. Sayıları büyüktür."),
    ("A careful notation keeps the expressions intact. Readers benefit from it.",
     "Özenli bir gösterim matematiksel ifadeleri korur. Okurlar bundan yararlanır."),
    ("The small dictionary gives only the equivalent, not the usage.",
     "Küçük sözlük sadece çeviri verir, kullanımı vermez."),
    ("As the preface of the edition says, the term is old.",
     "Çevirmen notunda belirtildiği gibi terim eskidir."),
    ("Explaining is not enough here; we must show the steps.",
     "Açıklama yapmak burada yetmez; adımları göstermeliyiz."),
]

# Modelin talimatı yankıladığı çıktılar: yankı silinir, çeviri kalır.
YANKI_KAYNAK = "The gauge reads the pressure of the tank. The value is stored."
YANKI_CEVIRI = "Gösterge tankın basıncını okur. Değer saklanır."
YANKILAR = [
    "Açıklama yapma, sadece çevir. " + YANKI_CEVIRI,
    YANKI_CEVIRI + " Yorum ekleme.",
    "Matematiksel ifadeleri koruyun. " + YANKI_CEVIRI,
    YANKI_CEVIRI + " Çeviri notu: bu cümle kaynakta yoktur.",
    "Formülleri değiştirmeden çevirin. " + YANKI_CEVIRI,
]


def _sil(metin, desenler=ALL_PROMPT_LEAK_PATTERNS):
    for p in desenler:
        metin = p.sub("", metin)
    return " ".join(metin.split())


@pytest.fixture(params=C1_PROFIL_ADLARI)
def kur(request, fake_llm_server, monkeypatch):
    def _kur(kurallar=(), dil="en"):
        model = KuralliModel(kurallar)
        return model, cevirmen(request.param, model, fake_llm_server,
                               monkeypatch, dil)
    return _kur


def _sozluk_kurali(ciftler):
    tablo = {" ".join(k.split()): v for k, v in ciftler}
    return [(r".", lambda t, tr: tablo.get(" ".join(t.split()), tr))]


class TestDesenler:
    @pytest.mark.parametrize("cumle", [tr for _k, tr in OLAGAN])
    def test_olagan_obek_desene_takilmaz(self, cumle):
        assert _sil(cumle) == " ".join(cumle.split())

    @pytest.mark.parametrize("cumle", [tr for _k, tr in OLAGAN])
    def test_olagan_obek_manuel_listede_de_takilmaz(self, cumle):
        assert _sil(cumle, PROMPT_LEAK_PATTERNS) == " ".join(cumle.split())

    @pytest.mark.parametrize("cikti", YANKILAR)
    def test_yanki_silinir_ceviri_kalir(self, cikti):
        assert _sil(cikti) == YANKI_CEVIRI

    @pytest.mark.parametrize("satir", [
        "Açıklama yapma.", "Açıklama yapmayın.", "Ek açıklama yapmadan çevirin.",
        "Yorum ekleme.", "Yorum eklemeyin.", "Çeviriye başla.", "Çevirinin sonu",
        "Çeviriyi bitir.", "Matematiksel gösterimleri koru.",
        "Tüm matematiksel ifadeleri koruyun.", "Formülleri değiştirmeden kullanın.",
        "Sadece çeviriyi ver.", "İngilizceden Türkçeye çevirin.",
        "Çevirmen notu: uydurma bir açıklama.",
    ])
    def test_talimat_satiri_tumden_silinir(self, satir):
        assert _sil(satir) == ""

    def test_sanitizer_govdede_olagan_obegi_korur(self):
        from latex_pipeline.sanitizer import LatexSanitizer, SanitizeReport
        govde = "\n\n".join(tr for _k, tr in OLAGAN) + "\n"
        out = LatexSanitizer()._fix_prompt_leaks(govde, SanitizeReport())
        assert out == govde

    def test_sanitizer_yanki_satirini_siler(self):
        from latex_pipeline.sanitizer import LatexSanitizer, SanitizeReport
        govde = "Yorum ekleme.\n\n" + YANKI_CEVIRI + "\n"
        out = LatexSanitizer()._fix_prompt_leaks(govde, SanitizeReport())
        assert "Yorum ekleme" not in out and YANKI_CEVIRI in out


class TestUctanUca:
    def test_olagan_obekli_ceviri_aynen_basilir(self, kur):
        model, lt = kur(_sozluk_kurali(OLAGAN))
        out = lt.translate("\n\n".join(k for k, _ in OLAGAN) + "\n")
        paras = [" ".join(p.split()) for p in out.strip().split("\n\n")]
        assert paras == [" ".join(tr.split()) for _k, tr in OLAGAN], out
        assert lt.stats.kept_source_segments == 0

    @pytest.mark.parametrize("cikti", YANKILAR)
    def test_yanki_temizlenir(self, kur, cikti):
        model, lt = kur([(r"gauge", lambda t, tr: cikti)])
        out = lt.translate(YANKI_KAYNAK + "\n")
        assert " ".join(out.split()) == YANKI_CEVIRI, out


class TestBaslik:
    @pytest.fixture(autouse=True)
    def _on_sozsuz(self, monkeypatch):
        # Sohbet motoru, kaynağında "translation" geçen metinde "İşte
        # çeviri:" ön sözünü bilerek silmiyor (meşru "Çevirisi: …" koruması);
        # bu sınıf başlık temizliğini sınar, ön sözsüz cevap kullanılır.
        import tests.fakes.c1_sahte as c1
        monkeypatch.setattr(c1, "SOHBET_ON_SOZU", "")

    @pytest.mark.parametrize("kaynak,ceviri", [
        ("Translator's Note", "Çevirmen Notu"),
        ("Notes on the Translation", "Çeviri Notu Üzerine"),
        ("A Remark on Adding Remarks", "Yorum Ekleme Üzerine bir Yorum"),
    ])
    def test_olagan_baslik_aynen_basilir(self, kur, kaynak, ceviri):
        model, lt = kur([(re.escape(kaynak), lambda t, tr: ceviri)])
        out = lt.translate("\\chapter{%s}\\label{ch:a}\n\nThe body text is here.\n"
                           % kaynak)
        m = re.search(r"\\chapter\{([^}]*)\}", out)
        assert m and m.group(1).strip() == ceviri, out

    @pytest.mark.parametrize("kaynak,ceviri", [
        ("Adding Remarks", "Yorum Ekleme"),
        ("End of the Pass", "Çevirinin Sonu"),
    ])
    def test_desene_tumden_uyan_baslik_bos_basilmaz(self, kur, kaynak, ceviri):
        # Başlığın tamamı bir talimat biçimine uyuyor: ya modelin başlığı ya
        # (çekirdek tam silmede kaynağı geri verdiğinde) kaynak başlık basılır.
        model, lt = kur([(re.escape(kaynak), lambda t, tr: ceviri)])
        out = lt.translate("\\chapter{%s}\\label{ch:a}\n\nThe body text is here.\n"
                           % kaynak)
        m = re.search(r"\\chapter\{([^}]*)\}", out)
        assert m and m.group(1).strip() in (ceviri, kaynak), out

    def test_temizlik_bosaltirsa_kaynak_baslik_kalir(self, kur):
        # Model başlık yerine yalnız talimat yankısı döndürür.
        model, lt = kur([(r"Pressure Gauges", lambda t, tr: "Açıklama yapma.")])
        out = lt.translate("\\section{Pressure Gauges}\n\nThe body text is here.\n")
        m = re.search(r"\\section\{([^}]*)\}", out)
        assert m and m.group(1).strip(), out
