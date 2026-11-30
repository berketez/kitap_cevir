# -*- coding: utf-8 -*-
"""Display matematikle bölünmüş cümle: paragraf uzunluk oranı (29a) ve
kayıpsızlık kapısı.

Kaynak "… is related to … by the equation <display> and by replacing …"
biçimindeyken Türkçede fiil cümle sonuna gider: çeviri display'den ÖNCE
yalnız özneyi ("$h$ derinliği,") bırakır, cümlenin kalanı display'den SONRA
gelir; display iki yanda aynen durur. Display'in iki yanı ayrı ayrı
ölçülünce öndeki parça "çok kısa" görünür ve doğru çeviri "bilgi kaybı"
alarmı alır. İki yan TEK birim olarak ölçülür (kaynakta da aynı birim);
gerçek kayıp (display sonrası metnin silinmesi, yarıda kesilmesi, display'in
düşmesi) görünür kalır.

Bütün cümleler bu dosya için yazılmıştır (kitap metni değildir).
"""
from __future__ import annotations

import logging
from typing import List, Optional, Tuple

import pytest

from latex_pipeline.qc_engine import (
    LOSS_FORMULA,
    LOSS_PARAGRAPH,
    QCEngine,
    QCReport,
)
from tests.fakes.b2_belge import belge, birlestir, bloklar

YOLLAR = pytest.mark.parametrize("manual", [True, False],
                                 ids=["tex_yolu", "yerel_model"])


@pytest.fixture(autouse=True)
def _sessiz_gunluk():
    logging.disable(logging.CRITICAL)
    yield
    logging.disable(logging.NOTSET)


# Beş display formül (iki yanda aynen durur).
D = [
    "\\[\nW_{9} = 2\\pi \\sqrt{\\frac{a_{9}^3}{\\mu}} \\frac{1}{\\pi a_{9} "
    "b_{9}} \\frac{b_{9}}{a_{9}} \\frac{1}{2} (a_{9}^2) (h_{9} - c \\sin "
    "h_{9})\n\\]",
    "\\[\nW_{9} = \\sqrt{\\frac{a_{9}^3}{\\mu}} \\left( h_{9} - c \\sin h_{9} "
    "\\right) = \\frac{1}{n_{9}} M_{9}\n\\]",
    "\\[\nn_{9} = \\sqrt{\\frac{\\mu}{a_{9}^3}} \\; ; \\quad M_{9} = h_{9} - c "
    "\\sin h_{9}.\n\\]",
    "\\[\na_{9}\\cos h_{9} = c a_{9} + r\\cos\\nu\n\\]",
    "\\[\n\\cos h_{9} = \\frac{a_{9}-r}{c a_{9}} \\; ; \\; \\cos h_{9} = "
    "\\frac{c+\\cos\\nu}{1+c\\cos\\nu}\n\\]",
]

EN_BAS = ("The depth $h_{9}$ is related to the actual position of the gate "
          "by the equation")
EN_KUYRUK = "and by replacing either $r$ or $\\nu$, one obtains, respectively,"
EN: List[str] = [
    "As a consequence, the weight carried by the lower beam is",
    D[0],
    "that is,",
    D[1],
    "where, according to the miller, the \\textit{mean load} $n_{9}$ and the "
    "\\textit{mean draught} $M_{9}$ are defined as",
    D[2],
    EN_BAS,
    D[3],
    EN_KUYRUK,
    D[4],
    "The correct sign of $h_{9}$ follows from the side of the channel on "
    "which the gate is hinged.",
]


def _ekli(display: str, ek: str) -> str:
    """Display'in sonuna metin kipinde Türkçe ek ("…\\text{'dir.}")."""
    return display[:-3] + "\\text{" + ek + "}\n\\]"


TR_BAS = "$h_{9}$ derinliği,"
TR_KUYRUK = ("denklemi aracılığıyla kapağın gerçek konumuyla ilişkilidir ve "
             "$r$ veya $\\nu$'den biri yerine konulduğunda sırasıyla")
# Çeviri: display'den sonraki kısa devam ("yani", "… şöyle tanımlanır.")
# display'in paragrafına bitişik (araya boş satır girmemiş); bölünmüş
# cümlenin başı display'den önce, kalanı display'den sonra.
TR: List[str] = [
    "Sonuç olarak alt kirişin taşıdığı ağırlık",
    _ekli(D[0], "'dir;") + "\nyani",
    _ekli(D[1], "'dir.") + "\nDeğirmenciye göre burada \\textit{ortalama "
    "yük} $n_{9}$ ve \\textit{ortalama su çekimi} $M_{9}$ şöyle tanımlanır.",
    D[2],
    TR_BAS,
    D[3],
    TR_KUYRUK,
    D[4],
    "$h_{9}$'un doğru işareti, kapağın menteşelendiği kanal yakasından "
    "çıkar.",
]
I_BAS, I_DISPLAY, I_KUYRUK = 4, 5, 6   # TR listesindeki yerler

# b2_belge: 2. bölümün parçalı formülünden sonra (blok 12 + 6) eklenir.
_YER = 12 + 7


def _cift(tr_blok: List[str], en_blok: Optional[List[str]] = None,
          bolum: int = 3) -> Tuple[str, str]:
    en, tr = belge(bolum)
    e, t = bloklar(en), bloklar(tr)
    e[_YER:_YER] = EN if en_blok is None else en_blok
    t[_YER:_YER] = tr_blok
    return birlestir(e), birlestir(t)


def _analiz(tr_blok: List[str], manual: bool,
            en_blok: Optional[List[str]] = None) -> QCReport:
    en, tr = _cift(tr_blok, en_blok)
    return QCEngine().analyze(tr, en, manual_translation=manual)


def _oran_bulgulari(rep: QCReport) -> List[str]:
    return [i.message for i in rep.issues if i.check_name == "hallucination"]


# ---------------------------------------------------------------------------
# Doğru çeviri: alarm yok
# ---------------------------------------------------------------------------

class TestDogruCeviri:
    @YOLLAR
    def test_bolunmus_cumle_alarm_vermez(self, manual):
        """Fiil display'den sonraya gitmiş; display yerinde: kayıp yok."""
        rep = _analiz(TR, manual)
        assert _oran_bulgulari(rep) == []
        assert rep.losses == [] and not rep.loss_gate_failed
        assert rep.score == 100.0, [(i.check_name, i.message)
                                    for i in rep.issues]

    @YOLLAR
    def test_kuyruk_display_paragrafina_bitisik(self, manual):
        """Cümlenin kalanı display'in hemen ardında, araya boş satır
        girmeden duruyor (çeviri paragrafı = display + devam metni)."""
        tr = list(TR)
        tr[I_DISPLAY:I_KUYRUK + 1] = [D[3] + "\n" + TR_KUYRUK]
        rep = _analiz(tr, manual)
        assert _oran_bulgulari(rep) == []
        assert rep.losses == []

    @YOLLAR
    def test_uzun_kuyruk_tasinan_metni_tasiyor(self, manual):
        """Display'den sonraki paragraf uzun ("burada …" açıklaması):
        taşınan metin onun oranını bandın dışına çıkarmaz ama eksiği
        karakter olarak karşılar."""
        en = list(EN)
        en[8] = (EN_KUYRUK[:-1] + " the two forms that the surveyors of the "
                 "upper valley have used since the first channel was cut, "
                 "one written in terms of the measured distance and the "
                 "other in terms of the measured angle, which are equally "
                 "convenient when the gate is observed from the lower bank,")
        tr = list(TR)
        tr[I_KUYRUK] = (
            "denklemi aracılığıyla kapağın gerçek konumuyla ilişkilidir ve "
            "$r$ veya $\\nu$'den biri yerine konulduğunda, yukarı vadi "
            "haritacılarının ilk kanal açıldığından beri kullandığı, biri "
            "ölçülen uzaklık, öteki ölçülen açı cinsinden yazılmış ve kapak "
            "alt kıyıdan gözlendiğinde eşit ölçüde kullanışlı olan iki biçim "
            "sırasıyla")
        rep = _analiz(tr, manual, en_blok=en)
        assert _oran_bulgulari(rep) == []
        assert rep.losses == []

    @YOLLAR
    def test_metin_display_oncesine_tasinmis(self, manual):
        """Ters yön: kaynakta display'den sonra gelen tanım çeviride
        display'den önceye alınmış, sonrasında yalnız yüklem kalmış."""
        en = list(EN)
        en[6] = "For the gate at rest we obtain"
        en[8] = ("where $r$ denotes the distance of the hinge from the wall "
                 "of the channel and $\\nu$ the angle of the lever.")
        tr = list(TR)
        tr[I_BAS] = ("Duran kapak için, $r$ menteşenin kanal duvarına "
                     "uzaklığını, $\\nu$ ise kolun açısını göstermek üzere")
        tr[I_KUYRUK] = "elde ederiz."
        rep = _analiz(tr, manual, en_blok=en)
        assert _oran_bulgulari(rep) == []
        assert rep.losses == []


# ---------------------------------------------------------------------------
# Gerçek kayıp: alarm sürer
# ---------------------------------------------------------------------------

class TestGercekKayip:
    def test_display_sonrasi_metin_silinmis(self):
        """Display'den sonraki metin gerçekten yok: öndeki kısa parçanın
        eksiğini karşılayan bir şey kalmamış, kapı düşer."""
        tr = list(TR)
        del tr[I_KUYRUK]
        rep = _analiz(tr, False)
        par = [i for i in rep.losses if i.loss_kind == LOSS_PARAGRAPH]
        assert par and rep.loss_gate_failed
        # Bulgu, kısa kalan çeviri parçasının GERÇEK kaynak paragrafını
        # gösterir (yerel yürüyüşün karşılaştırdığı komşu display'i değil).
        assert par[0].source_excerpt == EN_BAS
        assert f"vs {len(EN_BAS)} chars" in par[0].message

    def test_display_sonrasi_metin_silinmis_tex_yolunda_bulgu(self):
        """TeX yolunda uzunluk oranı kapıya girmez ama bulgu yazılır."""
        tr = list(TR)
        del tr[I_KUYRUK]
        rep = _analiz(tr, True)
        assert any("Information loss" in m for m in _oran_bulgulari(rep))

    def test_display_sonrasi_metin_yarida_kesilmis(self):
        """Devam metninden yalnız ilk sözcük kalmış: iki yanın toplamı
        hâlâ kaynağın çok altında."""
        tr = list(TR)
        tr[I_KUYRUK] = "denklemi"
        rep = _analiz(tr, False)
        par = [i for i in rep.losses if i.loss_kind == LOSS_PARAGRAPH]
        assert par and rep.loss_gate_failed

    def test_bas_kesilmis_kuyruk_olagan(self):
        """Öndeki parça kısalmış ama display'den sonraki metin olağan
        boyda (taşınan metni taşımıyor): kayıp."""
        tr = list(TR)
        tr[I_KUYRUK] = "ve $r$ veya $\\nu$ yerine konulduğunda sırasıyla"
        rep = _analiz(tr, False)
        par = [i for i in rep.losses if i.loss_kind == LOSS_PARAGRAPH]
        assert par and rep.loss_gate_failed

    def test_bas_kesilmis_display_sonrasi_yeni_cumle(self):
        """Öndeki parça kısalmış ve çeviride display'den sonra BÜYÜK harfle
        yeni bir cümle başlıyor: öndeki cümle tamamlanmamış, metin öbür yana
        geçmemiş. Birim toplamı pencerede olsa da bulgu düşmez."""
        en = list(EN)
        en[8] = ("The two forms are equally convenient for the surveyor, "
                 "who measures either the distance or the angle.")
        tr = list(TR)
        tr[I_KUYRUK] = ("İki biçim de ya uzaklığı ya da açıyı ölçen haritacı "
                        "için eşit ölçüde kullanışlıdır.")
        rep = _analiz(tr, False, en_blok=en)
        par = [i for i in rep.losses if i.loss_kind == LOSS_PARAGRAPH]
        assert par and rep.loss_gate_failed

    def test_uzun_on_paragraf_kesilen_kuyrugu_sulandirmaz(self):
        """Display'den SONRAKİ metin yarıda kesilmiş, öndeki paragraf uzun
        ve olağan boyda: iki yanın toplamı pencerede kalır ama öndeki
        paragraf eksiği taşımıyor; kayıp görünür kalır."""
        en = [
            "The miller records the depth of the channel at the lower gate "
            "every morning before the first barge arrives, and the surveyor "
            "of the upper valley copies each value into the parish ledger "
            "at the end of the week. For the gate at rest we obtain",
            D[3],
            "where the surveyor measures the distance of the hinge from the "
            "wall of the channel and the angle of the lever.",
        ]
        tr = [
            "Değirmenci, alt kapaktaki kanal derinliğini her sabah ilk mavna "
            "gelmeden önce kaydeder; yukarı vadinin haritacısı da her değeri "
            "hafta sonunda kilise defterine geçirir. Duran kapak için",
            D[3],
            "burada haritacı",
        ]
        rep = _analiz(tr, False, en_blok=en)
        par = [i for i in rep.losses if i.loss_kind == LOSS_PARAGRAPH]
        assert par and rep.loss_gate_failed

    @YOLLAR
    def test_display_dusmus(self, manual):
        """Display'in kendisi düşmüş: formül kaybı (iki yolda)."""
        tr = list(TR)
        del tr[I_DISPLAY]
        rep = _analiz(tr, manual)
        assert LOSS_FORMULA in rep.loss_counts()
        assert rep.loss_gate_failed


# ---------------------------------------------------------------------------
# Birim: küresel hizalamada display'in iki yanı
# ---------------------------------------------------------------------------

def _bead_ok(en: List[str], tr: List[str]) -> Tuple[List[bool], List[bool]]:
    oran = sum(map(len, tr)) / sum(map(len, en))
    return QCEngine._para_dp_bead_ok(en, tr, oran)


# Çevresi: hizalamayı sabitleyen, oranı olağan düzyazı paragraflar.
_ONCE_EN = ("The miller keeps a second ledger for the years in which the "
            "river froze before the harvest was brought in.")
_ONCE_TR = ("Değirmenci, ırmağın hasat kaldırılmadan önce donduğu yıllar "
            "için ikinci bir defter tutar.")
_SONRA_EN = ("The ledger is opened again only when the first barge of the "
             "spring reaches the lower pond.")
_SONRA_TR = ("Defter ancak ilkbaharın ilk mavnası alt gölete ulaştığında "
             "yeniden açılır.")


class TestBirim:
    def test_iki_yan_birlikte_olculur(self):
        en = [_ONCE_EN, EN_BAS, D[3], EN_KUYRUK, D[4], _SONRA_EN]
        tr = [_ONCE_TR, TR_BAS, D[3], TR_KUYRUK, D[4], _SONRA_TR]
        en_ok, tr_ok = _bead_ok(en, tr)
        assert all(en_ok) and all(tr_ok)

    def test_kuyruk_olagan_boydaysa_kisa_bas_uyumsuz(self):
        en = [_ONCE_EN, EN_BAS, D[3], EN_KUYRUK, D[4], _SONRA_EN]
        tr = [_ONCE_TR, TR_BAS, D[3],
              "ve $r$ veya $\\nu$ yerine konulduğunda sırasıyla", D[4],
              _SONRA_TR]
        en_ok, tr_ok = _bead_ok(en, tr)
        assert not en_ok[1] and not tr_ok[1]

    def test_arada_ortak_display_yoksa_birim_kurulmaz(self):
        """Çevirideki display kaynaktakiyle aynı değilse (içerik değişmiş)
        iki yan birleştirilmez."""
        baska = "\\[\nq_{9} = \\frac{b_{9}}{c} + 4 r\\sin\\nu\n\\]"
        en = [_ONCE_EN, EN_BAS, D[3], EN_KUYRUK, D[4], _SONRA_EN]
        tr = [_ONCE_TR, TR_BAS, baska, TR_KUYRUK, D[4], _SONRA_TR]
        en_ok, tr_ok = _bead_ok(en, tr)
        assert not en_ok[1] and not tr_ok[1]

    def test_sekil_capasi_cumleyi_bolmez(self):
        """Şekil bloğu cümleyi bölen display değildir: iki yanındaki
        paragraflar ayrı ölçülmeye devam eder."""
        sekil = ("\\centering\n\\includegraphics[width=0.8\\textwidth]"
                 "{_page_9_Figure_2.png}")
        en = [_ONCE_EN, EN_BAS, sekil, EN_KUYRUK, D[4], _SONRA_EN]
        tr = [_ONCE_TR, TR_BAS, sekil, TR_KUYRUK, D[4], _SONRA_TR]
        en_ok, tr_ok = _bead_ok(en, tr)
        assert not en_ok[1] and not tr_ok[1]


class TestKarar:
    """``_display_unit_moved``: (kaynak önce, çeviri önce, kaynak sonra,
    çeviri sonra, sonraki metnin başı, uyumsuz yan önde mi, belge oranı)."""

    @staticmethod
    def _karar(*a) -> bool:
        return QCEngine._display_unit_moved(*a)

    def test_fiil_sona_gitmis(self):
        assert self._karar(74, 10, 60, 114, "d", True, 1.0)

    def test_sonraki_metin_yoksa_tasinma_yok(self):
        assert not self._karar(74, 10, 60, 0, "", True, 1.0)

    def test_toplam_pencerenin_altinda(self):
        assert not self._karar(74, 10, 60, 30, "d", True, 1.0)

    def test_buyuk_harfle_yeni_cumle_olagan_boyda(self):
        assert not self._karar(74, 10, 90, 92, "D", True, 1.0)

    def test_buyuk_harfle_baslayan_devam_fazlaligi_tasiyorsa(self):
        """Devam metni özel adla başlayabilir; uzunluk kanıtı yeter."""
        assert self._karar(74, 10, 60, 118, "K", True, 1.0)

    def test_matematikle_baslayan_devam(self):
        assert self._karar(74, 10, 60, 114, "$", True, 1.0)

    def test_metin_one_tasinmis(self):
        assert self._karar(47, 98, 53, 12, "ş", False, 1.0)

    def test_kuyruk_kisa_on_paragraf_olagan(self):
        assert not self._karar(300, 297, 107, 10, "b", False, 1.0)

    def test_kuyruk_sismis_on_paragraf_olagan(self):
        """Şişkinlik: fazlalığı karşılayan bir eksik yoksa bulgu düşmez."""
        assert not self._karar(300, 297, 60, 200, "v", False, 1.0)

    def test_on_parca_sismis_sonraki_olagan(self):
        assert not self._karar(60, 200, 300, 297, "v", True, 1.0)
