"""C2 (11 Kasım 2026) — kitap sözlüğü: çekimli diller (bulgu B-18).

Ölçüm: Rusça kitabın sözlüğü çekimli anahtarlarla ("…е", "…я") ve çekimli
karşılıklarla ("formülde", "kesitler", "özgül impulslar") kuruldu; kısa
anahtar terim çekim biçimlerine bölündüğü için sözlüğe hiç girmedi; cümle
parçası aday oldu. Kural: aday sözlük biçimine (yalın tekil) iner, çekim
biçimleri birleşip sıklığı toplar, cümle parçası elenir, karşılık sözlük
biçiminde olur.

Bütün metinler SENTETİKTİR (kitap metni kopyalanmadı). Model yüklenmez.
"""

from __future__ import annotations

import pytest

from latex_pipeline import kitap_sozlugu as ks
from latex_pipeline.kitap_sozlugu import KitapSozlugu, SozlukGirdisi, TerimAdayi


BORU_RUSCA_GOVDE = "\n\n".join([
    "Насос подаёт воду в напорный трубопровод. Перед пуском насос заполняют водой.",
    "Мощность насоса растёт с подачей. К насосу подводят ток, а насосом управляет оператор.",
    "Труба соединяет насос и бак. По трубе течёт вода, а трубу крепят к стене.",
    "Диаметр трубы выбирают по расходу. За трубой следят постоянно.",
    "В напорном трубопроводе давление выше. Длину напорного трубопровода измеряют заранее.",
    "Меньше потери напора в гладкой трубе. Меньше потери напора и в коротком канале.",
    "Скорость вращения вала задают заранее. Частота вращения вала зависит от сети. "
    "Угол вращения вала мал.",
    "Корпус обратного клапана отливают из чугуна. Седло обратного клапана шлифуют.",
])

BORU_ALMANCA_GOVDE = "\n\n".join([
    "Die Rohrleitung verbindet den Behälter mit der Pumpe.",
    "Lange Rohrleitungen erhöhen den Druckverlust. In den Rohrleitungen strömt Wasser. "
    "Solche Rohrleitungen prüft man jährlich.",
    "Der Kühlkanal liegt in der Wand. Ein Kühlkanal führt das Wasser.",
    "Mehrere Kühlkanäle verteilen den Strom, und die Kühlkanäle enden am Sammler.",
    "Der Druckverlust wächst mit der Länge. Den Druckverlust misst man am Ende. "
    "Wegen des Druckverlusts sinkt die Leistung.",
])


def _adaylar(govde, dil):
    return {a.terim: a for a in ks.aday_terimler(govde, dil)}


def _aday(terim, yalin=True, tekil=True, **kw):
    return TerimAdayi(terim=terim, siklik=3, sozcuk_sayisi=len(terim.split()),
                      ilk_cumle="Bir cümle.", yalin=yalin, tekil=tekil, **kw)


# ===========================================================================
# Kaynak tarafı: sözlük biçimi, birleştirme, anahtar terim
# ===========================================================================

class TestRuscaAdaylar:
    def test_kisa_anahtar_terim_cekimleri_birlesir(self):
        t = _adaylar(BORU_RUSCA_GOVDE, "ru")
        assert "насос" in t, list(t)
        assert t["насос"].siklik == 6          # насос ×3, насоса, насосу, насосом
        assert t["насос"].yalin and t["насос"].tekil
        yuzeyler = dict(t["насос"].yuzeyler)
        assert yuzeyler.get("насоса") == 1 and yuzeyler.get("насосом") == 1

    def test_disil_ad_yalin_bicime_iner(self):
        t = _adaylar(BORU_RUSCA_GOVDE, "ru")
        # "Труба" yalnız cümle başında, öteki geçişler çekimli (трубе, трубу …)
        assert "труба" in t, list(t)
        assert t["труба"].siklik == 6
        assert not any(k.startswith("труб") and k != "труба" and " " not in k
                       for k in t), list(t)

    def test_sifat_ad_obegi_yalin_bicime_iner(self):
        t = _adaylar(BORU_RUSCA_GOVDE, "ru")
        assert "напорный трубопровод" in t, list(t)
        assert t["напорный трубопровод"].siklik == 3
        assert "напорном трубопроводе" not in t
        assert "напорного трубопровода" not in t

    def test_eylem_adi_yalin_bicimi_uretilir(self):
        # "вращения" kitapta yalnız ilgi hâlinde; -ение adı: yalını üretilir.
        t = _adaylar(BORU_RUSCA_GOVDE, "ru")
        assert "вращение вала" in t, list(t)
        assert t["вращение вала"].yalin

    def test_cumle_parcasi_aday_degil(self):
        t = _adaylar(BORU_RUSCA_GOVDE, "ru")
        assert not any("меньше" in k.lower() for k in t), list(t)

    def test_cozulemeyen_bicim_isaretlenir(self):
        # Yalını kitapta yok, cinsiyeti belirsiz (-а: eril ya da nötr ilgi
        # hâli): yüzey biçim kalır ama "yalın değil" diye işaretlenir.
        t = _adaylar(BORU_RUSCA_GOVDE, "ru")
        assert "обратного клапана" in t, list(t)
        assert not t["обратного клапана"].yalin

    def test_seyrek_kisa_sozcuk_aday_degil(self):
        t = _adaylar(BORU_RUSCA_GOVDE, "ru")
        assert "вода" not in t and "воду" not in t and "вала" not in t

    def test_baglam_cumlesi_yalin_bicimi_icerir(self):
        t = _adaylar(BORU_RUSCA_GOVDE, "ru")
        assert "насос" in t["насос"].ilk_cumle.lower()
        assert "напорный трубопровод" in t["напорный трубопровод"].ilk_cumle

    def test_deterministik(self):
        a1 = ks.aday_terimler(BORU_RUSCA_GOVDE, "ru")
        a2 = ks.aday_terimler(BORU_RUSCA_GOVDE, "ru")
        assert [(a.terim, a.siklik, a.puan, a.yuzeyler) for a in a1] == \
            [(a.terim, a.siklik, a.puan, a.yuzeyler) for a in a2]


class TestOtekiDiller:
    def test_almanca_cogul_tekile_iner(self):
        t = _adaylar(BORU_ALMANCA_GOVDE, "de")
        assert "Rohrleitung" in t and "Rohrleitungen" not in t, list(t)
        assert t["Rohrleitung"].siklik == 4

    def test_almanca_umlautlu_cogul_birlesir(self):
        t = _adaylar(BORU_ALMANCA_GOVDE, "de")
        assert "Kühlkanal" in t and "Kühlkanäle" not in t, list(t)
        assert t["Kühlkanal"].siklik == 4

    def test_almanca_ilgi_hali_birlesir(self):
        t = _adaylar(BORU_ALMANCA_GOVDE, "de")
        assert "Druckverlust" in t and t["Druckverlust"].siklik == 4

    def test_fransizca_cogul_tekile_iner(self):
        govde = "\n\n".join([
            "La pompe centrifuge aspire le liquide.",
            "Les pompes centrifuges tournent vite.",
            "Ces pompes centrifuges coûtent cher.",
            "On installe les pompes centrifuges en série.",
        ])
        t = _adaylar(govde, "fr")
        assert "pompe centrifuge" in t and "pompes centrifuges" not in t, list(t)
        assert t["pompe centrifuge"].siklik == 4

    def test_ingilizce_cogul_tekile_iner(self):
        govde = "\n\n".join([
            "The pressure vessel holds the gas.",
            "The pressure vessels are welded.",
            "Large pressure vessels need tests.",
            "Thick pressure vessels resist heat.",
        ])
        t = _adaylar(govde, "en")
        assert "pressure vessel" in t and "pressure vessels" not in t, list(t)
        assert t["pressure vessel"].tekil

    def test_yalniz_cogul_gecen_terim_cogul_kalir(self):
        govde = "\n\n".join([
            "The boundary conditions fix the solution.",
            "We state the boundary conditions first.",
            "With the boundary conditions the problem closes.",
        ])
        t = _adaylar(govde, "en")
        assert "boundary conditions" in t, list(t)
        assert not t["boundary conditions"].tekil


# ===========================================================================
# Karşılık tarafı: Türkçe sözlük biçimi
# ===========================================================================

class TestKarsilikSozlukBicimi:
    @pytest.mark.parametrize("ham,beklenen", [
        ("formülde", "formül"),
        ("boşlukta", "boşluk"),
        ("hesaplama modunda", "hesaplama modu"),
        ("çevre basıncında", "çevre basıncı"),
        ("lüle çıkışındaki", "lüle çıkışı"),
    ])
    def test_bulunma_eki_atilir(self, ham, beklenen):
        hedef, duzeltmeler = ks.karsiligi_duzelt(ham, _aday("термин"), "ru")
        assert hedef == beklenen
        assert ks.DUZELTME_BULUNMA_EKI in duzeltmeler

    @pytest.mark.parametrize("ham,beklenen", [
        ("özgül impulslar", "özgül impuls"),
        ("kesitler", "kesit"),
        ("birim vektörler", "birim vektör"),
        ("dirençler", "direnç"),
    ])
    def test_tekil_kaynakta_cogul_eki_atilir(self, ham, beklenen):
        hedef, duzeltmeler = ks.karsiligi_duzelt(ham, _aday("термин"), "ru")
        assert hedef == beklenen
        assert ks.DUZELTME_COGUL_EKI in duzeltmeler

    def test_cogul_kaynakta_cogul_kalir(self):
        aday = _aday("celestial bodies", tekil=False)
        assert ks.karsiligi_duzelt("göksel cisimler", aday, "en")[0] == \
            "göksel cisimler"

    @pytest.mark.parametrize("hedef", [
        "nokta", "madde", "hata", "liste", "kapasite", "ajanda", "moda",
        "dolar", "moleküler", "polar", "kiler", "ısı pompası", "akış hızı",
        "roket motoru", "itki", "yarı büyük eksen", "sıcaklık", "hız",
    ])
    def test_yalin_sozcuk_bozulmaz(self, hedef):
        assert ks.karsiligi_duzelt(hedef, _aday("термин"), "ru") == (hedef, [])


# ===========================================================================
# Kullanım: sözlük biçimindeki anahtar metindeki çekimli biçimi bulur
# ===========================================================================

class TestSegmentEslesmesi:
    def test_rusca_yalin_anahtar_cekimli_bicimi_bulur(self):
        s = KitapSozlugu([
            SozlukGirdisi("труба", "boru"),
            SozlukGirdisi("прогрев", "ön ısıtma"),
            SozlukGirdisi("напорный трубопровод", "basma hattı"),
        ], "ru", istem_acik=True)
        assert s.segment_terimleri("По трубам течёт вода.") == [("труба", "boru")]
        # yalın biçimi ek gibi biten ad ("-ев"): kök ortak aday üzerinden
        assert s.segment_terimleri("После прогрева агрегат запускают.") == [
            ("прогрев", "ön ısıtma")]
        assert s.segment_terimleri("В напорном трубопроводе давление выше.") == [
            ("напорный трубопровод", "basma hattı")]

    def test_almanca_tekil_anahtar_cogulu_bulur(self):
        s = KitapSozlugu([SozlukGirdisi("Kühlkanal", "soğutma kanalı")], "de",
                         istem_acik=True)
        assert s.segment_terimleri("Die Kühlkanäle enden am Sammler.") == [
            ("Kühlkanal", "soğutma kanalı")]

    def test_almanca_ad_sifatla_karismaz(self):
        s = KitapSozlugu([SozlukGirdisi("Wärme", "ısı")], "de", istem_acik=True)
        assert s.segment_terimleri("Die warme Platte kühlt langsam ab.") == []
        assert s.segment_terimleri("Die Wärme fließt zur Platte.") == [
            ("Wärme", "ısı")]

    def test_ingilizce_eslesme_degismedi(self):
        s = KitapSozlugu([SozlukGirdisi("pressure vessel", "basınçlı kap")],
                         "en", istem_acik=True)
        assert s.segment_terimleri("Two pressure vessels are welded.") == [
            ("pressure vessel", "basınçlı kap")]


# ===========================================================================
# Gerçek kitap dayanıklılığı (büyük Rusça kitapta görülen durumlar)
# ===========================================================================

KANAL_RUSCA_GOVDE = "\n\n".join([
    "Скачок уплотнения возникает в канале. За скачком уплотнения давление растёт.",
    "Перед скачком поток быстрый. Положение скачка зависит от давления. "
    "Интенсивность скачков мала.",
    "Форсунка распыляет топливо. Через форсунку идёт горючее. Диаметр форсунки мал.",
    "Ряд форсунок стоит по кругу. Число форсунок велико. Между форсунками есть зазор.",
    "Поток течёт равномерно. Газ расширяется равномерно. Топливо горит равномерно. "
    "Нужен равномерный поток, а равномерного нагрева мало.",
    "Расход зависит от тяги. Нагрев зависит от расхода.",
    "Говорят the state of the art о таком канале. Пишут the state of the art и о форсунке.",
])


class TestGercekKitapDayanikliligi:
    def test_ucucu_unlulu_eril_ad_yalina_iner(self):
        # "скачок / скачка / скачком": yalında araya giren ünlü (уçucu ünlü).
        t = _adaylar(KANAL_RUSCA_GOVDE, "ru")
        assert "скачок уплотнения" in t, list(t)
        assert not any(k.startswith("скачк") for k in t), list(t)

    def test_ucucu_unlulu_cogul_ilgi_hali_disil_adla_birlesir(self):
        # "форсунок" ("форсунка"nın çoğul ilgi hâli) ayrı aday olmaz.
        t = _adaylar(KANAL_RUSCA_GOVDE, "ru")
        assert "форсунка" in t and "форсунок" not in t, list(t)
        # форсунка, форсунку, форсунки, форсунок ×2, форсунками, форсунке
        assert t["форсунка"].siklik == 7

    def test_belirtec_ve_sifat_ailesi_aday_degil(self):
        # En sık biçimi belirteç ("равномерно") olan sıfat ailesi terim değil.
        t = _adaylar(KANAL_RUSCA_GOVDE, "ru")
        assert not any(k.startswith("равномерн") for k in t), list(t)

    def test_tek_bicimli_eylem_aday_degil(self):
        t = _adaylar(KANAL_RUSCA_GOVDE, "ru")
        assert "зависит" not in t, list(t)

    def test_rusca_kitapta_latin_harfli_dizi_aday_degil(self):
        t = _adaylar(KANAL_RUSCA_GOVDE, "ru")
        assert not any(set(k.lower().split()) & {"the", "state", "art"}
                       for k in t), list(t)

    def test_gurultulu_ailede_cekim_sinifi_bulunur(self):
        # Ailede tek tük yabancı biçim (OCR kırpıntısı, eşsesli sözcük) olsa
        # da geçişlerin büyük çoğunluğunu açıklayan sınıf seçilir.
        yalin, cins = ks._ru_ad_yalini({"тела": 40, "тело": 12, "телом": 9,
                                        "тел": 8, "телу": 3, "тель": 2})
        assert (yalin, cins) == ("тело", "n")

    def test_unsuz_kumeli_kokte_eril_yalin_uretilmez(self):
        # Yalını kitapta geçmeyen "-чк-" kökü: "скачк" üretilmez (yalın
        # "скачок" olabilir); çözülemedi sayılır.
        assert ks._ru_ad_yalini({"скачка": 4, "скачком": 3, "скачков": 2}) == \
            (None, "")

    def test_hep_daha_uzun_terimin_icinde_gecen_obek_aday_degil(self):
        govde = "\n\n".join([
            "The laminar boundary layer thickness grows slowly.",
            "The laminar boundary layer thickness is small.",
            "We measure the boundary layer thickness too.",
        ])
        t = _adaylar(govde, "en")
        assert "boundary layer thickness" in t, list(t)
        assert "boundary layer" not in t
        assert "laminar boundary layer" not in t
