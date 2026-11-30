# -*- coding: utf-8 -*-
"""Kitap sözlüğü: karşılık cümleye sığmıyorsa dayatılmaz.

Ölçüm: sözlük karşılığı tamlayan ekiyle başlayan bir tamlamaysa ("X of Y"
-> "Y'lerin X'i") ve kaynakta terimin hemen ardından bir simge geliyorsa
("… Y $P$ such that …"), simge Türkçede tamlamanın İÇİNE girmek zorundadır
("$P$ Y'lerinin X'i"). İstemdeki kalıp karşılık bölünemediği için model onu
aynen yapıştırıyor, tamlayan iki kez yazılıyordu.

Kurallar:

* İstem: böyle bir geçişte (karşılık ÇOĞUL tamlayanla başlıyorsa: çoğul
  adın ardındaki simge o adın üyelerini adlandırır) terim o segmentin
  istemine EKLENMEZ (model cümleyi kendi kurar); atlanan geçiş sayılır.
* Çeviri sonrası geçiş: özgün dilde kalmış terim, karşılığı yanındaki
  sözcüğü yineleyecekse ya da tamlama bölünecekse DEĞİŞTİRİLMEZ; sayılır.
  Yanlış ama akıcı bir terim, bozuk bir cümleden iyidir.
* Metinde zaten yinelenmiş karşılık (modelin yazdığı) sayılır ve günlüğe
  yazılır; metne dokunulmaz.

Bütün cümleler SENTETİKTİR. Model yüklenmez.
"""
from __future__ import annotations

import logging

import pytest

from latex_pipeline import kitap_sozlugu as ks
from latex_pipeline.kitap_sozlugu import KitapSozlugu, SozlukGirdisi


def _en_sozluk() -> KitapSozlugu:
    return KitapSozlugu([
        SozlukGirdisi("set of nodes", "düğümlerin kümesi"),
        SozlukGirdisi("node set", "düğüm kümesi"),
        SozlukGirdisi("edge length", "kenar uzunluğu"),
        SozlukGirdisi("radius of the disk", "diskin yarıçapı"),
    ], "en", istem_acik=True)


def _terimler(sozluk: KitapSozlugu, metin: str):
    return [k for k, _h in sozluk.segment_terimleri(metin)]


# ===========================================================================
# İstem: tamlamayı bölecek geçişte terim eklenmez
# ===========================================================================

class TestIstemdeTamlamaBolunmez:
    @pytest.mark.parametrize("simge", [
        "<<LATEX_3>>",      # yer tutucu (satır içi matematik)
        "$P$",              # ham satır içi matematik
        "\\(P\\)",
        "P",                # sade biçim: kısa değişken düz metin
        "<<CMD_12>>",
    ])
    def test_ardindan_simge_gelen_tamlama_eklenmez(self, simge):
        s = _en_sozluk()
        metin = (f"A mesh is the set of nodes {simge} such that the edge "
                 f"length stays small.")
        assert _terimler(s, metin) == ["edge length"]
        assert s.istem_atlanan == 1

    def test_simge_yoksa_terim_eklenir(self):
        s = _en_sozluk()
        metin = "A mesh is defined as the set of nodes such that it is closed."
        assert _terimler(s, metin) == ["set of nodes"]
        assert s.istem_atlanan == 0

    def test_tamlayanla_baslamayan_karsilik_eklenir(self):
        # "düğüm kümesi": simge karşılığın önüne ya da ardına eksiz girer.
        s = _en_sozluk()
        metin = "We store the node set <<LATEX_1>> in memory."
        assert _terimler(s, metin) == ["node set"]
        assert s.istem_atlanan == 0

    def test_tekil_tamlayanla_baslayan_karsilik_eklenir(self):
        # Tekil tamlayandan sonraki simge çoğunlukla tamlananın simgesidir
        # ("diskin yarıçapı $r$"): karşılık aynen kullanılır.
        s = _en_sozluk()
        metin = "We compute the radius of the disk <<LATEX_4>> first."
        assert _terimler(s, metin) == ["radius of the disk"]
        assert s.istem_atlanan == 0

    @pytest.mark.parametrize("hedef, genis, cogul", [
        ("düğümlerin kümesi", True, True),
        ("noktalarının konumu", True, True),
        ("diskin yarıçapı", True, False),
        ("uzay aracının kütlesi", False, False),   # ilk sözcük yalın
        ("düğüm kümesi", False, False),
        ("kenar uzunluğu", False, False),
        ("düğümlerin küme", False, False),         # son sözcük iyeliksiz
        ("küme", False, False),
    ])
    def test_tamlayanla_baslama_olcutu(self, hedef, genis, cogul):
        assert ks._tamlayanla_baslar(hedef) is genis
        assert ks._tamlayanla_baslar(hedef, yalniz_cogul=True) is cogul

    def test_islev_sozcugu_simge_degildir(self):
        # Tek harfli sözcük kaynak dilin işlev sözcüğüyse simge sayılmaz.
        s = _en_sozluk()
        metin = "Here is the set of nodes I use in the first example."
        assert _terimler(s, metin) == ["set of nodes"]

    def test_buyuk_tek_harf_simgedir(self):
        # Cümle ortasındaki büyük tek harf tanımlık değil simgedir.
        s = _en_sozluk()
        metin = "We join the set of nodes A and B by one straight edge."
        assert _terimler(s, metin) == []
        assert s.istem_atlanan == 1

    def test_ayni_segmentte_bir_gecis_yeter(self):
        # Terim segmentte iki kez geçiyor, biri simgeli: kalıp karşılık ikisine
        # de yapıştırılırdı; terim bu segmentte eklenmez.
        s = _en_sozluk()
        metin = ("The set of nodes is finite, and the set of nodes "
                 "<<LATEX_2>> is closed.")
        assert _terimler(s, metin) == []

    def test_rusca_ilgi_hali(self):
        s = KitapSozlugu([SozlukGirdisi("множество узлов",
                                        "düğümlerin kümesi")],
                         "ru", istem_acik=True)
        assert _terimler(s, "Сетка — это множество узлов <<LATEX_1>> "
                            "с малым шагом.") == []
        # "в" işlev sözcüğüdür: simge değil
        assert _terimler(s, "Сетка — это множество узлов в области.") == [
            "множество узлов"]

    def test_almanca(self):
        s = KitapSozlugu([SozlukGirdisi("Menge der Knoten",
                                        "düğümlerin kümesi")],
                         "de", istem_acik=True)
        assert _terimler(s, "Das Netz ist die Menge der Knoten $P$ mit "
                            "kleinem Abstand.") == []
        assert _terimler(s, "Das Netz ist die Menge der Knoten mit "
                            "kleinem Abstand.") == ["Menge der Knoten"]

    @pytest.mark.parametrize("bicim, profil", [
        ("hymt", ""), ("hymt", "hymt2"), ("chat", ""),
    ])
    def test_istem_bloku_butun_bicimlerde(self, bicim, profil):
        s = _en_sozluk()
        metin = ("A mesh is the set of nodes <<LATEX_3>> such that the edge "
                 "length stays small.")
        blok = s.istem_bloku(metin, bicim=bicim, profil=profil)
        assert "edge length" in blok and "kenar uzunluğu" in blok
        assert "set of nodes" not in blok and "düğümlerin" not in blok

    def test_ayni_segment_bir_kez_sayilir(self):
        # Yeniden deneme ve kurtarma aynı segment için istemi yeniden kurar.
        s = _en_sozluk()
        metin = "A mesh is the set of nodes <<LATEX_3>> such that it is closed."
        for _ in range(3):
            s.istem_bloku(metin)
        assert s.istem_atlanan == 1
        s.istem_bloku("Another set of nodes <<LATEX_9>> is open.")
        assert s.istem_atlanan == 2

    def test_atlanan_terim_gunluge_bir_kez_yazilir(self, caplog):
        s = _en_sozluk()
        with caplog.at_level(logging.INFO, logger="latex_pipeline.kitap_sozlugu"):
            s.istem_bloku("A mesh is the set of nodes <<LATEX_3>> here.")
            s.istem_bloku("A grid is the set of nodes <<LATEX_5>> there.")
        iletiler = [r.getMessage() for r in caplog.records
                    if "isteme eklenmedi" in r.getMessage()]
        assert len(iletiler) == 1 and "set of nodes" in iletiler[0]

    def test_tutarlilik_denetiminin_eslesmesi_degismez(self):
        # İstem süzgeci yalnız isteme uygulanır; terimin metinde geçtiği
        # bilgisi (QC tutarlılık denetimi) aynı kalır.
        s = _en_sozluk()
        metin = "A mesh is the set of nodes <<LATEX_3>> such that it is closed."
        assert [g.kaynak for g in s._gecen_girdiler(metin)] == ["set of nodes"]


# ===========================================================================
# Çeviri sonrası geçiş: cümleyi bozacak değişiklik yapılmaz
# ===========================================================================

class TestGecisCumleyiBozmaz:
    def test_olagan_degisiklik_surer(self):
        s = _en_sozluk()
        assert s.verify_terms("Bu ağda set of nodes çok büyük bir yapıdır.") == \
            "Bu ağda düğümlerin kümesi çok büyük bir yapıdır."
        assert s.son_verify_sayisi == 1 and s.son_verify_bozardi == 0

    def test_onceki_sozcuk_karsiligin_ilk_sozcuguyse_dokunulmaz(self):
        s = _en_sozluk()
        metin = "Bu ağ, bütün iç düğümlerinin set of nodes olduğu bir yapıdır."
        assert s.verify_terms(metin) == metin
        assert s.son_verify_sayisi == 0 and s.son_verify_bozardi == 1

    def test_sonraki_sozcuk_karsiligin_son_sozcuguyse_dokunulmaz(self):
        s = _en_sozluk()
        metin = "Bu ağda set of nodes kümesi çok büyük bir yapıdır."
        assert s.verify_terms(metin) == metin
        assert s.son_verify_bozardi == 1

    def test_kisa_onek_yineleme_degildir(self):
        # "bir" ile "birim" aynı sözcük değil: değişiklik yapılır.
        s = KitapSozlugu([SozlukGirdisi("unit cell", "birim hücre")], "en")
        assert s.verify_terms("Burada bir unit cell seçilir ve ağ kurulur.") == \
            "Burada bir birim hücre seçilir ve ağ kurulur."
        assert s.son_verify_bozardi == 0

    def test_ayni_kisa_sozcuk_yinelemedir(self):
        s = KitapSozlugu([SozlukGirdisi("speed vector", "hız vektörü")], "en")
        metin = "Bu noktada hız speed vector ile gösterilir ve çizilir."
        assert s.verify_terms(metin) == metin
        assert s.son_verify_bozardi == 1

    @pytest.mark.parametrize("a, b, beklenen", [
        ("düğümlerinin", "düğümlerin", True),
        ("hız", "hız", True),
        ("bir", "birim", False),
        ("akışın", "akış", False),       # dört harfli kök: olağan tamlama
        ("basınç", "sıcaklık", False),
        ("", "", False),
    ])
    def test_yineleme_olcutu(self, a, b, beklenen):
        assert ks._tr_yineleme_mi(a, b) is beklenen

    def test_ardindan_simge_gelen_tamlama_bolunmez(self):
        s = _en_sozluk()
        metin = "Bu ağ, set of nodes $P$ için tanımlı bir yapıdır."
        assert s.verify_terms(metin) == metin
        assert s.son_verify_sayisi == 0 and s.son_verify_bozardi == 1

    def test_tekil_tamlayanli_karsilik_simgeyle_degisir(self):
        s = _en_sozluk()
        assert s.verify_terms(
            "Bu ağda radius of the disk $r$ için bir sınır vardır.") == \
            "Bu ağda diskin yarıçapı $r$ için bir sınır vardır."
        assert s.son_verify_bozardi == 0

    def test_tamlayansiz_karsilik_simgeyle_degisir(self):
        s = _en_sozluk()
        assert s.verify_terms("Bu ağda node set $P$ için bir sınır vardır.") == \
            "Bu ağda düğüm kümesi $P$ için bir sınır vardır."
        assert s.son_verify_bozardi == 0

    def test_bozacak_gecis_gunluge_yazilir(self, caplog):
        s = _en_sozluk()
        with caplog.at_level(logging.INFO, logger="latex_pipeline.kitap_sozlugu"):
            s.verify_terms("Bu ağ, set of nodes $P$ için tanımlı bir yapıdır.")
        metin = "\n".join(r.getMessage() for r in caplog.records)
        assert "cümleyi bozacağı için" in metin and "set of nodes" in metin


# ===========================================================================
# Metinde zaten yinelenmiş karşılık: sayılır, dokunulmaz
# ===========================================================================

class TestYinelemeSayilir:
    YINELEMELI = ("Bir ağ, kenar uzunluğunun küçük olduğu $P$ düğümlerinin "
                  "düğümlerin kümesidir.")

    def test_yineleme_sayilir_metin_degismez(self, caplog):
        s = _en_sozluk()
        with caplog.at_level(logging.INFO, logger="latex_pipeline.kitap_sozlugu"):
            assert s.verify_terms(self.YINELEMELI) == self.YINELEMELI
        assert s.son_verify_yineleme == 1
        metin = "\n".join(r.getMessage() for r in caplog.records)
        assert "düğümlerinin düğümlerin kümesi" in metin
        assert "dokunulmadı" in metin

    def test_yinelemesiz_karsilik_sayilmaz(self):
        s = _en_sozluk()
        s.verify_terms("Bir ağ, $P$ düğümlerinin kümesidir. Burada "
                       "düğümlerin kümesi sonludur.")
        assert s.son_verify_yineleme == 0

    def test_tamlayansiz_bitisik_yineleme_olagan_turkcedir(self):
        # "akışın akış hızı": ilk sözcük tamlayan, karşılık ("akış hızı")
        # tamlayanla başlamıyor: olağan Türkçe, yineleme değil.
        s = KitapSozlugu([SozlukGirdisi("flow speed", "akış hızı")], "en")
        s.verify_terms("Bu kesitte akışın akış hızı artar ve basınç düşer.")
        assert s.son_verify_yineleme == 0

    def test_baslikta_yineleme_de_sayilir(self):
        s = _en_sozluk()
        s.verify_terms("\\section{Ağ Düğümlerinin Düğümlerin Kümesi}")
        assert s.son_verify_yineleme == 1

    def test_sayaclar_her_cagrida_sifirlanir(self):
        s = _en_sozluk()
        s.verify_terms(self.YINELEMELI)
        s.verify_terms("Bu ağda node set vardır ve yapı kapalıdır.")
        assert s.son_verify_yineleme == 0 and s.son_verify_bozardi == 0
