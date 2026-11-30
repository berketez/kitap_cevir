# -*- coding: utf-8 -*-
"""C3 kalem 4 (B-17, QC tarafı; 2026-11-11): çevrilmeden kalan tablo içeriği.

Olgu (saklı bir yerel model koşusu): Rusça kitapta bir tablonun bütün
hücreleri Rusça kaldı; QC tablo satırlarını "tablolar korunur" diye
çevrilmemiş metin denetiminden tümüyle dışlıyordu, yalnız öbek denetimi her
satıra ayrı bir MEDIUM uyarı veriyordu. Kaynak dilde kalan paya da
girmiyordu.

Kural: kaynakta aynen geçen ve kitabın kaynak dilinde olan tablo hücresi
çevrilmemiş metindir; çevrilmemiş paragraf gibi tartılır (iki ve daha çok
satırda: CRITICAL; tek satırda uzunluğa göre) ve kaynak dilde kalan paya
girer. Sayı/simge hücreleri, birimler, büyük harfli kısaltmalar ve tek
büyük harfli sözcük (özel ad olabilir: "Beton", "Saturn") tek başına kanıt
değildir; yine de başlığıyla birlikte bütün metin hücreleri kaynakta aynen
duruyorsa tablo çevrilmemiştir.

Bütün metinler sentetik (``tests/fakes/c3_tablo.py``, ``b2_belge``).
"""
from __future__ import annotations

from latex_pipeline.qc_engine import QCEngine
from tests.fakes import b2_belge, c3_tablo


def _analiz(en: str, tr: str):
    return QCEngine().analyze(tr, en)


def _tablo_bulgulari(rep):
    return [i for i in rep.issues if i.check_name == "untranslated"
            and "table" in i.message]


def _satir(govde: str, parca: str) -> int:
    for n, s in enumerate(govde.split("\n"), 1):
        if parca in s:
            return n
    return 0


class TestRuscaTablo:
    def test_cevrilmemis_tablo_critical_ve_paya_girer(self):
        en, tr = c3_tablo.rusca_belge(tablo_tr=c3_tablo.RU_TABLO_SATIRLARI)
        rep = _analiz(en, tr)
        bulgu = _tablo_bulgulari(rep)
        assert len(bulgu) == 1
        assert bulgu[0].severity == "critical"
        assert bulgu[0].line_num == _satir(tr, "Вид топлива")
        # Kısa belgede kaynak dili saptanamayabilir: hücrelerin alfabesi.
        assert ("Russian" in bulgu[0].message
                or "Cyrillic" in bulgu[0].message)
        assert rep.untranslated_share > 0.05

    def test_tablo_satirlari_ayrica_obek_bulgusu_almaz(self):
        en, tr = c3_tablo.rusca_belge(tablo_tr=c3_tablo.RU_TABLO_SATIRLARI)
        rep = _analiz(en, tr)
        satirlar = {_satir(tr, s.split(" & ")[0])
                    for s in c3_tablo.RU_TABLO_SATIRLARI if "&" in s}
        assert not [i for i in rep.issues
                    if i.check_name == "mixed_language_line"
                    and i.line_num in satirlar]

    def test_cevrilmis_tablo_bulgu_yok(self):
        en, tr = c3_tablo.rusca_belge()
        rep = _analiz(en, tr)
        assert _tablo_bulgulari(rep) == []
        assert rep.untranslated_share == 0.0

    def test_sayi_simge_birim_kisaltma_tablosu_bulgu_yok(self):
        en, tr = c3_tablo.rusca_belge(tablo_ru=c3_tablo.RU_SAYI_TABLOSU,
                                      tablo_tr=c3_tablo.RU_SAYI_TABLOSU)
        rep = _analiz(en, tr)
        assert _tablo_bulgulari(rep) == []

    def test_tek_satir_cevrilmemis_uzunluga_gore(self):
        tr_tablo = list(c3_tablo.TR_TABLO_SATIRLARI)
        tr_tablo[3] = c3_tablo.RU_TABLO_SATIRLARI[3]  # "Оливковое масло"
        en, tr = c3_tablo.rusca_belge(tablo_tr=tr_tablo)
        rep = _analiz(en, tr)
        bulgu = _tablo_bulgulari(rep)
        assert len(bulgu) == 1 and bulgu[0].severity == "medium"
        assert bulgu[0].line_num == _satir(tr, "Оливковое масло")


def _ingilizce(en_bas: str, tr_bas: str, en_govde=None, tr_govde=None):
    """b2_belge'nin tablolarında başlık/gövde satırlarını değiştir."""
    en, tr = b2_belge.belge(3)
    en = en.replace("Season & Barrels & Days", en_bas)
    tr = tr.replace("Mevsim & Fıçı & Gün", tr_bas)
    for (a, b) in (en_govde or []):
        en = en.replace(a, b)
    for (a, b) in (tr_govde or []):
        tr = tr.replace(a, b)
    return en, tr


class TestLatinAlfabeliTablo:
    def test_kucuk_harfli_baslik_hucresi_cevrilmemis(self):
        # "depth" kaynağın düzyazısında da geçen sözcük; çeviri onu
        # metinde hiç aynen kullanmıyor -> çevrilmemiş hücre.
        en, tr = _ingilizce("Season & Barrels & \\textbf{depth}",
                            "Mevsim & Fıçı & \\textbf{depth}")
        rep = _analiz(en, tr)
        bulgu = _tablo_bulgulari(rep)
        assert len(bulgu) == 3   # üç bölümde üç tablo
        assert {b.severity for b in bulgu} == {"medium"}
        assert rep.untranslated_share > 0.0

    def test_butunuyle_cevrilmemis_tablo(self):
        en, tr = b2_belge.belge(3)
        tr = (tr.replace("Mevsim & Fıçı & Gün", "Season & Barrels & Days")
              .replace("İlkbahar", "Spring").replace("Sonbahar", "Autumn"))
        rep = _analiz(en, tr)
        bulgu = _tablo_bulgulari(rep)
        assert len(bulgu) == 3
        assert {b.severity for b in bulgu} == {"critical"}

    def test_ozel_ad_hucreleri_cevrilmis_tabloda_bulgu_degil(self):
        # Başlık çevrilmiş, gövdede özel adlar ve kaynakla aynı yazılan sözcük
        # ("Saturn", "Beton") aynen: çevrilmiş tablo.
        en, tr = _ingilizce(
            "Planet & Mass & Moons", "Gezegen & Kütle & Uydular",
            en_govde=[("Spring &", "Saturn &"), ("Autumn &", "Beton &")],
            tr_govde=[("İlkbahar &", "Saturn &"), ("Sonbahar &", "Beton &")])
        rep = _analiz(en, tr)
        assert _tablo_bulgulari(rep) == []

    def test_ad_kod_ozet_hucreleri_bulgu_degil(self):
        # Yalnız tabloda geçen küçük harfli ad ("zlib"), harf-rakam karışık
        # özet değeri ve alt çizgili tanımlayıcı dil değildir.
        en, tr = _ingilizce(
            "Season & Barrels & Days", "Mevsim & Fıçı & Gün",
            en_govde=[("Spring &", "zlib &"), ("Autumn &", "b83fc1faaa &")],
            tr_govde=[("İlkbahar &", "zlib &"), ("Sonbahar &", "b83fc1faaa &")])
        en = en.replace("Season & Barrels & Days",
                        "Season & Barrels & python\\_source")
        tr = tr.replace("Mevsim & Fıçı & Gün", "Mevsim & Fıçı & python\\_source")
        rep = _analiz(en, tr)
        assert _tablo_bulgulari(rep) == []
