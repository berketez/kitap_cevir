# -*- coding: utf-8 -*-
"""Taranmış kitapta satırları tek satıra sıkışmış tablonun sayfadan açılması.

Sayfa okuması elle kurulmuş nesnedir (sayılar ve sözcükler uydurmadır); yalnız
son sınıf gerçek macOS metin tanımasını kullanır, yoksa atlanır.
"""
from __future__ import annotations

import json
import sys

import fitz
import numpy as np
import pytest

from latex_pipeline import kayip_kurtarma as kk
from latex_pipeline import ocr_rapor, sayfa_gozu
from latex_pipeline import tablo_izgara as T
from latex_pipeline.sayfa_gozu import Okuma

ARALIK = 0.02
SAYILAR = [
    ["0,15", "1,234", "7,501", "12,48"],
    ["0,25", "1,377", "7,622", "13,59"],
    ["0,35", "1,492", "7,743", "14,61"],
    ["0,45", "1,518", "7,864", "15,72"],
    ["0,55", "1,639", "7,985", "16,83"],
]
BASLIK = "| Z | A | B | C |\n|---|---|---|---|\n"


def _goz(hucreler, oylar=None, ust=0.3, kay=None):
    """Tablo okuması: ``hucreler[satır][sütun]`` metni (liste ise alt alta
    ``(metin, satır kayması)``), ``oylar[(satır, sütun)]`` özel oy sözlüğü."""
    n = max(map(len, hucreler))
    sutun = [round(0.1 + 0.8 * i / n, 4) for i in range(n + 1)]
    satir = [[] for _ in range(n)]
    for r, h in enumerate(hucreler):
        for c, m in enumerate(h):
            parcalar = m if isinstance(m, list) else [(m, 0.0)]
            for metin, kayma in parcalar:
                ozel = (oylar or {}).get((r, c))
                if not metin and ozel is None:
                    continue
                y = ust + 0.01 + (r + kayma) * ARALIK + (kay or {}).get(c, 0.0)
                satir[c].append([y, y + 0.014, sutun[c] + 0.01, sutun[c + 1] - 0.01,
                                 {metin: 3} if ozel is None else dict(ozel)])
    alt = max(ln[1] for s in satir for ln in s) + 0.006
    return {"sutun": sutun, "cizgi": [ust - 0.04, ust, alt], "ust": ust - 0.04, "alt": alt,
            "satir": satir}


def _okuma(goz, ek=()):
    """Sayfanın bütün hâldeki okuması tablo sayılarını taşır (sayfa böyle bulunur)."""
    metinler = [m for s in goz["satir"] for ln in s for m in ln[4]] + list(ek)
    return Okuma(dil="en", sayfa_sayisi=1, sayfalar={0: {"aci": 0, "satir": [
        [m, 1.0, [0.1, 0.1 + 0.002 * i, 0.2, 0.11 + 0.002 * i]]
        for i, m in enumerate(metinler)]}}, tablolar={0: [goz]})


def _kur(md, goz, ek=()):
    okuma = _okuma(goz, ek)
    return T.kur(md, okuma, lambda s: sayfa_gozu.tablo_oku(okuma, s))


def _yigin(hucreler, at=(), degistir=None):
    """Bütün satırları tek Marker satırına sıkıştır; ``at``: düşen hücreler."""
    sutunlar = []
    for c in range(len(hucreler[0])):
        p = [(degistir or {}).get((r, c), h[c]) for r, h in enumerate(hucreler)
             if (r, c) not in at and h[c]]
        sutunlar.append("<br>".join(p))
    return "| " + " | ".join(sutunlar) + " |"


def _tablo(md):
    return [[h.strip() for h in s.strip("|").split("|")]
            for s in md.split("\n") if s.startswith("|") and "---" not in s]


class TestSayiTablosu:
    def test_degeri_dusmus_sutunlar_dogru_satira_acilir(self):
        md = BASLIK + _yigin(SAYILAR, at={(1, 1), (3, 2), (0, 0)})
        yeni, r = _kur(md, _goz(SAYILAR))
        assert _tablo(yeni) == [["Z", "A", "B", "C"]] + SAYILAR
        assert [(t.sayfa, t.satir, t.sutun, t.sayi_hucresi, t.kesin) for t in r] == [
            (1, 5, 4, 20, 20)]
        assert r[0].supheli == [] and r[0].eklenen == 3

    def test_bos_hucreler_bos_kalir(self):
        seyrek = [["0,15", "", "", "12,48"], ["0,25", "1,377", "", "13,59"]] + SAYILAR[2:]
        yeni, _r = _kur(BASLIK + _yigin(seyrek), _goz(seyrek))
        assert _tablo(yeni)[1:] == seyrek

    def test_yalniz_etiketi_dolu_satir_korunur(self):
        seyrek = [["0,05", "", "", ""]] + SAYILAR
        yeni, _r = _kur(BASLIK + _yigin(seyrek), _goz(seyrek))
        assert _tablo(yeni)[1:] == seyrek

    def test_celisen_hucre_yazilir_ve_listelenir(self):
        md = BASLIK + _yigin(SAYILAR, degistir={(2, 1): "1,482"})
        yeni, r = _kur(md, _goz(SAYILAR))
        assert _tablo(yeni)[1:] == SAYILAR
        assert r[0].supheli == [{"satir": 3, "etiket": "0,35", "sutun": "A",
                                 "yazilan": "1,492", "oteki": ["1,482"]}]

    def test_tek_oylu_okuma_markerin_degerini_ezmez(self):
        goz = _goz(SAYILAR, {(2, 1): {"1,402": 1}})
        yeni, r = _kur(BASLIK + _yigin(SAYILAR), goz)
        assert _tablo(yeni)[1:] == SAYILAR
        assert [(s["yazilan"], s["oteki"]) for s in r[0].supheli] == [("1,492", ["1,402"])]

    def test_iki_motorun_gordugu_deger_cogunluga_ragmen_kesindir(self):
        goz = _goz(SAYILAR, {(2, 1): {"1,402": 2, "1,492": 1}})
        yeni, r = _kur(BASLIK + _yigin(SAYILAR), goz)
        assert _tablo(yeni)[1:] == SAYILAR and not r[0].supheli

    def test_okunamayan_hucre_konumundan_dolar(self):
        goz = _goz(SAYILAR, {(2, 1): {}})
        yeni, r = _kur(BASLIK + _yigin(SAYILAR), goz)
        assert _tablo(yeni)[1:] == SAYILAR and not r[0].supheli

    def test_hic_okunamayan_hucre_bos_birakilir_ve_listelenir(self):
        goz = _goz(SAYILAR, {(2, 1): {}})
        yeni, r = _kur(BASLIK + _yigin(SAYILAR, at={(2, 1)}), goz)
        beklenen = [list(s) for s in SAYILAR]
        beklenen[2][1] = ""
        assert _tablo(yeni)[1:] == beklenen
        assert [(s["satir"], s["sutun"], s["yazilan"]) for s in r[0].supheli] == [(3, "A", "")]

    def test_dongu_yinelemesi_kanit_sayilmaz(self):
        md = (BASLIK + _yigin(SAYILAR)).replace("7,743", "<br>".join(["7,743"] * 60))
        yeni, r = _kur(md, _goz(SAYILAR))
        assert _tablo(yeni)[1:] == SAYILAR and not r[0].supheli

    def test_ayirici_kaynagin_ayiricisidir(self):
        md = BASLIK + _yigin(SAYILAR, degistir={(1, 3): "13;59", (2, 3): "14.61"})
        yeni, _r = _kur(md, _goz(SAYILAR))
        assert _tablo(yeni)[1:] == SAYILAR
        noktali = [[h.replace(",", ".") for h in s] for s in SAYILAR]
        yeni, _r = _kur(BASLIK + _yigin(noktali), _goz(noktali))
        assert _tablo(yeni)[1:] == noktali

    def test_bir_kismi_sikismis_tabloda_saglam_satir_aynen_kalir(self):
        md = (BASLIK + "| **0,15** | 1,234 | 7,501 | 12,48 |\n" + _yigin(SAYILAR[1:4], at={(0, 2)})
              + "\n| 0,55 | 1,639 | 7,985 | 16,83 |")
        yeni, _r = _kur(md, _goz(SAYILAR))
        assert _tablo(yeni)[1:] == [["**0,15**"] + SAYILAR[0][1:]] + SAYILAR[1:]

    def test_aralik_degerinin_ikinci_satiri_yeni_satir_acmaz(self):
        satirlar = [list(s) for s in SAYILAR]
        satirlar[1][2] = [("7,6-", 0.0), ("7,9", 0.9)]
        for r in (2, 3, 4):                 # iki katlı satır yer kaplar
            satirlar[r] = [[(h, 1.0)] for h in satirlar[r]]
        md = BASLIK + _yigin(SAYILAR[:1]).replace("<br>", "") + \
            "\n| 0,25 | 1,377 | 7,6—<br>7,9 | 13,59 |\n" + _yigin(SAYILAR[2:], at={(1, 1)})
        yeni, _r = _kur(md, _goz(satirlar))
        assert _tablo(yeni)[2] == ["0,25", "1,377", "7,6—<br>7,9", "13,59"]
        assert _tablo(yeni)[3:] == SAYILAR[2:]

    def test_iki_satirin_ortasindaki_etiket_ilk_satira_gider(self):
        satirlar = [[""] + s[1:] for s in SAYILAR[:4]]
        satirlar[0][0], satirlar[2][0] = [("0,5", 0.5)], [("1,5", 0.5)]
        md = BASLIK + "| 0,5<br>1,5 | " + _yigin([s[1:] for s in SAYILAR[:4]], at={(1, 1)})[2:]
        yeni, _r = _kur(md, _goz(satirlar))
        assert [s[0] for s in _tablo(yeni)[1:]] == ["0,5", "", "1,5", ""]


class TestDokunulmayan:
    def test_temiz_tablo_hic_okunmaz(self):
        md = BASLIK + "\n".join("| " + " | ".join(s) + " |" for s in SAYILAR)
        cagri = []
        assert T.kur(md, _okuma(_goz(SAYILAR)), lambda s: cagri.append(s) or {}) == (md, [])
        assert not cagri

    @pytest.mark.parametrize("bozma", ["sutun_eksik", "baska_degerler", "cizgisiz"])
    def test_izgara_tutmuyorsa_metin_degismez(self, bozma):
        md = BASLIK + _yigin(SAYILAR, at={(1, 1)})
        goz = _goz(SAYILAR)
        okuma = _okuma(goz)
        if bozma == "sutun_eksik":          # sayfada, çıkarımda olmayan dolu sütun
            goz = _goz([s + ["99,1%d" % i] for i, s in enumerate(SAYILAR)])
        elif bozma == "baska_degerler":     # ikinci sütun bambaşka
            goz = _goz([[s[0], "4,00%d" % i] + s[2:] for i, s in enumerate(SAYILAR)])
        assert T.kur(md, okuma, lambda s: {0: [] if bozma == "cizgisiz" else [goz]}) == (md, [])

    def test_oteki_sayfanin_satiri_kaybolmaz(self):
        ek = "| 0,95 | 8,111 | 3,222 | 44,33 |"
        md = BASLIK + _yigin(SAYILAR, at={(1, 1)}) + "\n" + ek
        yeni, _r = _kur(md, _goz(SAYILAR))
        assert ek in yeni

    def test_okuma_yolu_bilinmiyorsa_denetim_surer(self):
        okuma = _okuma(_goz(SAYILAR))
        okuma.tablolar = {}
        md = BASLIK + _yigin(SAYILAR, at={(1, 1)})
        yeni, r = kk.taranmis_denetle(md, okuma)
        assert yeni == md and r.tablolar == []


class TestBaslik:
    UYDURMA = "| the state of the state of the | in the self of the party |  | **** |\n"

    def test_sayfada_olmayan_baslik_metni_silinir_ve_raporlanir(self):
        md = self.UYDURMA + "|---|---|---|---|\n| Z | A | B | C |\n" + _yigin(SAYILAR, at={(1, 1)})
        yeni, r = _kur(md, _goz(SAYILAR), ek=["Zugfestigkeit", "Dehnung", "Kerbe"])
        assert _tablo(yeni) == [["Z", "A", "B", "C"]] + SAYILAR
        assert yeni.split("\n")[1].startswith("|---")
        assert [(s["yer"], s["metin"][:9]) for s in r[0].silinen] == [
            ("tablo başlığı, 1. sütun", "the state"), ("tablo başlığı, 2. sütun", "in the se")]
        assert not r[0].supheli

    def test_sayfada_okunan_baslik_kalir(self):
        md = self.UYDURMA.replace("****", "D") + "|---|---|---|---|\n" + \
            _yigin(SAYILAR, at={(1, 1)})
        ek = ["the state of the state", "in the self party"]
        yeni, r = _kur(md, _goz(SAYILAR), ek=ek)
        assert _tablo(yeni)[0][0].startswith("the state") and not r[0].silinen

    def test_tablonun_altindaki_uydurma_sozcuk_silinir_sayi_kalir(self):
        md = BASLIK + _yigin(SAYILAR, at={(1, 1)}) + "\n| L-Marie |  |  |  |"
        yeni, r = _kur(md, _goz(SAYILAR), ek=["Zugfestigkeit", "Dehnung", "Kerbe"])
        assert _tablo(yeni)[1:] == SAYILAR
        assert r[0].silinen == [{"yer": "tablonun altı, 1. sütun", "metin": "L-Marie"}]

    def test_essiz_ters_tirnak_hucreleri_yutmaz(self):
        md = "| Z | A, `C | B | C |\n|---|---|---|---|\n" + \
            _yigin(SAYILAR, degistir={(2, 3): "14,67"})
        yeni, r = _kur(md, _goz(SAYILAR))
        assert _tablo(yeni) == [["Z", "A, `C", "B", "C"]] + SAYILAR
        assert [s["sutun"] for s in r[0].supheli] == ["C"]


# Sayı sütunlarının yanında metin sütunu olan tablo: Marker metnin ikinci
# satırını bir alttaki tablo satırına kaydırmış.
METINLI = [
    [[("Harbour", 0), ("lantern", 1)], "1,234", "7,501", [("Not dura-", 0), ("ble", 1)]],
    ["Cedar box", "1,377", "7,622", "Durable"],
    ["Copper", "1,492", "7,743", "»"],
]


class TestMetinSutunu:
    def _goz(self, ozel=None):
        satirlar = [METINLI[0]] + [[[(h, 1.0)] for h in s] for s in METINLI[1:]]
        return _goz(satirlar, ozel)

    def test_kaymis_metin_kendi_satirina_doner(self):
        md = (BASLIK + "| Harbour<br>lantern | 1,234 | 7,501 | Not dura- |\n"
              "| Cedar box Copper | 1,377<br>1,492 | 7,622<br>7,743 | ble<br>Durable<br>» |")
        yeni, r = _kur(md, self._goz())
        assert _tablo(yeni)[1:] == [
            ["Harbour<br>lantern", "1,234", "7,501", "Not durable"],
            ["Cedar box", "1,377", "7,622", "Durable"], ["Copper", "1,492", "7,743", "»"]]
        assert not r[0].supheli

    def test_dusen_metin_satiri_ve_isaret_geri_konur(self):
        md = (BASLIK + "| Harbour<br>lantern | 1,234 | 7,501 | Not dura- |\n"
              "| Cedar box Copper | 1,377<br>1,492 | 7,622<br>7,743 | Durable |")
        yeni, r = _kur(md, self._goz())
        assert [s[3] for s in _tablo(yeni)[1:]] == ["Not durable", "Durable", "»"]
        assert r[0].eklenen == 2

    def test_iki_kez_yazilmis_parca_silinir_ve_raporlanir(self):
        md = (BASLIK + "| Harbour lantern | 1,234 | 7,501 | Not dura- |\n"
              "| lantern<br>Cedar box Copper | 1,377<br>1,492 | 7,622<br>7,743 "
              "| ble<br>Durable<br>» |")
        yeni, r = _kur(md, self._goz())
        assert [s[0] for s in _tablo(yeni)[1:]] == ["Harbour lantern", "Cedar box", "Copper"]
        assert [s["metin"] for s in r[0].silinen] == ["lantern"]

    def test_tek_oylu_metin_uydurulmaz(self):
        md = (BASLIK + "| Harbour<br>lantern | 1,234 | 7,501 |  |\n"
              "| Cedar box Copper | 1,377<br>1,492 | 7,622<br>7,743 | Durable<br>» |")
        goz = self._goz()
        for ln in goz["satir"][3][:2]:
            ln[4] = {k: 1 for k in ln[4]}
        yeni, _r = _kur(md, goz)
        assert _tablo(yeni)[1][3] == ""

    def test_sayisi_son_satirda_duran_etiket(self):
        satirlar = [["Middle", "1,234", "7,501", "2,1"],
                    [[("Periph-", 0), ("eral", 1)], [("1,377", 1)], [("7,622", 1)], [("2,2", 1)]],
                    [[("Periph-", 1), ("ery", 2)], [("1,492", 2)], [("7,743", 2)], [("2,3", 2)]]]
        md = (BASLIK + "| Middle | 1,234 | 7,501 | 2,1 |\n| Periph-<br>eral<br>Periph- "
              "| 1,377 | 7,622 | 2,2<br>2,3 |\n| ery | 1,492 | 7,743 |  |")
        yeni, _r = _kur(md, _goz(satirlar))
        assert _tablo(yeni)[1:] == [["Middle", "1,234", "7,501", "2,1"],
                                    ["Peripheral", "1,377", "7,622", "2,2"],
                                    ["Periphery", "1,492", "7,743", "2,3"]]

    def test_tek_matematikte_yan_yana_yazilmis_satirlar(self):
        assert T._matematik_ayir(r"$ \delta_{a} = 25 \delta_{a} = 40 \delta_{a} = 25 $") == [
            r"$\delta_{a} = 25$", r"$\delta_{a} = 40$", r"$\delta_{a} = 25$"]
        for tek in (r"$x_1 + x_2 = 3$", r"$1050$", "düz"):
            assert T._matematik_ayir(tek) == [tek]


class TestRapor:
    def test_acilan_tablo_ve_supheli_hucre_rapora_yazilir(self, tmp_path):
        okuma = _okuma(_goz(SAYILAR))
        md = BASLIK + _yigin(SAYILAR, degistir={(2, 1): "1,482"}, at={(0, 3)})
        yeni, r = kk.taranmis_denetle(md, okuma)
        assert _tablo(yeni)[1:] == SAYILAR and not [k for k in r.kayip if k["tur"] == "tablo"]
        ocr_rapor.sayfa_denetimi_yaz(str(tmp_path), r)
        v = json.loads((tmp_path / ocr_rapor.SAYFA_DENETIMI_ADI).read_text(encoding="utf-8"))
        assert v["ozet"]["tablo"] == 1 and v["ozet"]["tablo_supheli"] == 1
        assert v["ozet"]["tablo_silinen"] == 0
        assert v["tablo"][0]["sayfa"] == 1 and v["tablo"][0]["supheli"][0]["oteki"] == ["1,482"]
        cumle = ocr_rapor.sayfa_denetimi_cumlesi(ocr_rapor.sayfa_denetimi_oku(str(tmp_path)))
        assert "1 tablonun sıkışmış satırları açıldı (1 şüpheli hücre)" in cumle

    def test_tablo_acilmadiysa_rapor_eskisi_gibi(self, tmp_path):
        _yeni, r = kk.taranmis_denetle("Kısa bir metin parçası.", _okuma(_goz(SAYILAR)))
        ocr_rapor.sayfa_denetimi_yaz(str(tmp_path), r)
        v = json.loads((tmp_path / ocr_rapor.SAYFA_DENETIMI_ADI).read_text(encoding="utf-8"))
        assert "tablo" not in v and set(v["ozet"]) == {
            "kayip", "kayip_sayfa", "kurtarilan", "dondurulen_sayfa"}


class TestOkumaParcalari:
    """Alt süreçte çalışan parçalar; metin tanıma çağrılmaz."""

    def _sayfa(self, dikey=(200, 400), kesik=0):
        g = np.full((1000, 700), 255, dtype=np.uint8)
        for y in (300, 360, 800):
            g[y:y + 3, 80:620] = 0
        for x in dikey:
            g[300:800, x:x + 2] = 0
            if kesik:
                g[500:500 + kesik, x:x + 2] = 255
        return g

    def test_cizgilerden_sutun_ve_baslik_siniri(self):
        t, = sayfa_gozu._cizgili_tablolar(self._sayfa())
        assert [round(x * 700) for x in t["sutun"][1:-1]] == [201, 401]
        assert t["sutun"][0] < 80 / 700 and t["sutun"][-1] > 620 / 700
        assert [round(y * 1000) for y in t["cizgi"]] == [302, 362, 802]
        assert sayfa_gozu._bantlar(t)[0][1] == pytest.approx(t["cizgi"][1])

    def test_iki_piksellik_kopukluk_cizgiyi_bolmez(self):
        assert len(sayfa_gozu._cizgili_tablolar(self._sayfa(kesik=2))[0]["sutun"]) == 4

    def test_dikey_cizgisiz_sayfada_tablo_yok(self):
        assert sayfa_gozu._cizgili_tablolar(self._sayfa(dikey=())) == []

    def test_murekkep_tire_ile_lekeyi_ayirir(self):
        g = np.full((200, 100), 255, dtype=np.uint8)
        g[10:30, 40:60] = 0                 # yazı
        g[60:62, 30:60] = 0                 # "—" (geniş, ince)
        g[90:96, 40:46] = 0                 # leke
        g[120:124, 2:98] = 0                # tablo çizgisi
        g[150:170, 50:52] = 0               # dikey çizgi artığı
        assert [s[:2] for s in sayfa_gozu._murekkep(g, 4.0)] == [[10, 30], [60, 62]]

    @pytest.mark.parametrize("ham,beklenen", [
        ("- 259,21", "-259,21"), ("15; 0948", "15,0948"), ("10,4912îŚ", "10,4912"),
        ("8/3", "8/3"), ("Не чувстви-", "Не чувстви-"), ("H2O 3", "H2O 3"), ("73)", "73)")])
    def test_okunan_metnin_bicimi(self, ham, beklenen):
        assert sayfa_gozu._oy_bicimi(ham) == beklenen

    @pytest.mark.parametrize("okunan,beklenen", [
        ("0000", ("0", 2)), ("381 381 381 381", ("381", 2)), ("« « « «", ("»", 2)),
        ("Not dura- Not dura- Not dura- Not dura-", ("Not dura-", 2)),
        ("381 381 381 391", ("381", 1)), ("II1I", ("", 0)), ("", ("", 0))])
    def test_yinelenen_kesimin_okumasi(self, okunan, beklenen):
        assert sayfa_gozu._yinelenen(okunan, 4) == beklenen

    def test_birkac_sutunu_kaplayan_parca_bolunur(self):
        sutun = [0.0, 0.2, 0.4, 0.6]
        assert [p[:2] for p in sayfa_gozu._satira_dagit("1,5 2,5", (0.05, 0, 0.35, 0), sutun)] \
            == [(0, "1,5"), (1, "2,5")]
        assert sayfa_gozu._satira_dagit("1,5 2,5 3,5", (0.05, 0, 0.35, 0), sutun) == []

    def test_degen_iki_satir_ayrilir(self):
        satirlar = [[0.10, 0.11, 0, 1, {}], [0.12, 0.145, 0, 1, {}]]
        y = [s[:2] for s in sayfa_gozu._satir_ayir(satirlar, [[0.105], [0.105, 0.125, 0.14]], 0.01)]
        assert y == [[0.10, 0.11], [0.12, pytest.approx(0.1325)], [pytest.approx(0.1325), 0.145]]


class TestTabloOku:
    def _kitap(self, tmp_path, monkeypatch):
        pdf = tmp_path / "source_book.pdf"
        with fitz.open() as d:
            d.new_page()
            d.save(str(pdf))
        cagri = []

        def sahte(_pdf, sayfalar, *_a, tablo_acilari=None, **_k):
            cagri.append((list(sayfalar), tablo_acilari))
            if tablo_acilari is None:
                return {0: {"aci": 90, "en": 1, "boy": 1, "satir": [["x", 1.0, [0, 0, 1, 1]]]}}
            return {s: {"satir": [], "tablolar": [_goz(SAYILAR)]} for s in sayfalar}

        monkeypatch.setattr(sayfa_gozu, "_oku_sayfalar", sahte)
        monkeypatch.setattr(sayfa_gozu, "kullanilabilir", lambda: True)
        return pdf, cagri

    def test_bir_kez_okunur_ve_kitap_klasorunde_saklanir(self, tmp_path, monkeypatch):
        pdf, cagri = self._kitap(tmp_path, monkeypatch)
        okuma = sayfa_gozu.kitap_oku(pdf, tmp_path, dil="en")
        assert sayfa_gozu.tablo_oku(okuma, [0]) == {0: [_goz(SAYILAR)]}
        assert cagri[-1] == ([0], {0: 90})  # yan yatık sayfa dik çevrilerek okunur
        n = len(cagri)
        sayfa_gozu.tablo_oku(okuma, [0])
        yeniden = sayfa_gozu.kitap_oku(pdf, tmp_path, dil="en")
        assert len(sayfa_gozu.tablo_oku(yeniden, [0])[0]) == 1 and len(cagri) == n

    def test_tanima_kapaliysa_bos(self, tmp_path, monkeypatch):
        pdf, _cagri = self._kitap(tmp_path, monkeypatch)
        okuma = sayfa_gozu.kitap_oku(pdf, tmp_path, dil="en")
        monkeypatch.setattr(sayfa_gozu, "kullanilabilir", lambda: False)
        assert sayfa_gozu.tablo_oku(okuma, [0]) == {}


@pytest.mark.skipif(sys.platform != "darwin" or not sayfa_gozu.kullanilabilir(),
                    reason="macOS metin tanıma yok")
def test_gercek_tanima_tabloyu_sutun_sutun_okur(tmp_path):
    """Görüntü olarak basılmış (metin katmansız) tablo gerçek alt süreçle okunur."""
    satirlar = [["%d,%03d" % (r + 1, 137 * (r + 2) % 1000) for _ in range(1)]
                + ["%d,%02d" % (3 * r + c, 17 * (r + c + 1) % 100) for c in range(3)]
                for r in range(10)]
    with fitz.open() as d:
        s = d.new_page(width=420, height=595)
        for y in (120, 150, 330):
            s.draw_line((40, y), (380, y), width=1)
        for x in (125, 210, 295):
            s.draw_line((x, 120), (x, 330), width=0.7)
        for c, ad in enumerate("ZABC"):
            s.insert_text((70 + 85 * c, 140), ad, fontsize=10)
        for r, h in enumerate(satirlar):
            for c, m in enumerate(h):
                s.insert_text((60 + 85 * c, 168 + 16 * r), m, fontsize=10)
        png = s.get_pixmap(dpi=300).tobytes("png")
        with fitz.open() as g:
            g.new_page(width=420, height=595).insert_image(fitz.Rect(0, 0, 420, 595), stream=png)
            g.save(str(tmp_path / "t.pdf"))
    out = sayfa_gozu._oku_sayfalar(str(tmp_path / "t.pdf"), [0], ["en-US"], tablo_acilari={0: 0})
    if not out:
        pytest.skip("metin tanıma bu makinede yanıt vermedi")
    goz, = out[0]["tablolar"]
    assert len(goz["sutun"]) == 5
    okuma = _okuma(goz)
    md = BASLIK + _yigin(satirlar, at={(2, 1), (5, 3), (6, 3)}, degistir={(4, 2): "9,99"})
    yeni, r = T.kur(md, okuma, lambda s: sayfa_gozu.tablo_oku(okuma, s))
    assert _tablo(yeni)[1:] == satirlar
    assert [s["oteki"] for s in r[0].supheli] == [["9,99"]]
