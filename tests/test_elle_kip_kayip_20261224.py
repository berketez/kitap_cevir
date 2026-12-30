# -*- coding: utf-8 -*-
"""Elle çeviri kipinde kayıpsızlık: denklemden düşen satır, düşen başlık,
araya eklenen paragraf, eşi görünmeyen kısa paragraf; yerel yolda cümleye
katılan parantez içi açıklama. Metinler sentetiktir."""
import pytest

from latex_pipeline.qc_engine import QCEngine


def _p(k, tr=False):
    """Birbirinden boyca farklı düzyazı paragrafları."""
    en = ("The operator checks the pump before the test and writes the "
          "result in the log. ")
    t = ("Görevli sınamadan önce pompayı denetler ve sonucu kütüğe yazar; "
         "ardından bekler. ")
    n = (3, 5, 2, 4, 6)[k % 5]
    return ((t if tr else en) * n).strip() + (" Son %d." if tr else
                                              " End %d.") % (100 + k)


def _belge(blok=None, tr_blok=None, n=10):
    """Ortasında *blok* (kaynak) / *tr_blok* (çeviri) duran belge."""
    en, tr = [], []
    for k in range(n):
        en += [f"\\section{{Topic {'abcdefghij'[k] * 4}}}", _p(k)]
        tr += [f"\\section{{Konu {'abcdefghij'[k] * 4}}}", _p(k, True)]
        if k == n // 2:
            if blok is not None:
                en.append(blok)
            if tr_blok is not None:
                tr.append(tr_blok)
    return en, tr


def _analiz(en, tr, manual=True):
    return QCEngine().analyze("\n\n".join(tr), "\n\n".join(en),
                              manual_translation=manual)


def _kayip(en, tr, manual=True):
    return [(i.loss_kind, i.message) for i in _analiz(en, tr, manual).losses]


# -- denklemden düşen satır ---------------------------------------------------

MATRIS = ("\\[\nA = \\begin{pmatrix}\n1 & 7 & 2 \\\\\n0 & 4 & 9 \\\\\n"
          "3 & 8 & 5\n\\end{pmatrix}\n\\]")
TURETME = ("\\[\n\\begin{aligned}\nE &= m v^2 + k \\\\\n &= p^2 / m + k \\\\\n"
           " &= q - 3 r\n\\end{aligned}\n\\]")


@pytest.mark.parametrize("blok,satir", [
    (MATRIS, "0 & 4 & 9 \\\\\n"), (MATRIS, "1 & 7 & 2 \\\\\n"),
    (TURETME, " &= p^2 / m + k \\\\\n"),
    (MATRIS.replace("3 & 8 & 5\n", "3 & 8 & 5 \\\\[6pt]\n"),
     "3 & 8 & 5 \\\\[6pt]\n"),
    (MATRIS.replace("\\begin{pmatrix}", "\\begin{array}{c|c@{}c}").replace(
        "\\end{pmatrix}", "\\end{array}"), "0 & 4 & 9 \\\\\n"),
])
def test_dusen_satir_kayiptir(blok, satir):
    assert satir in blok
    en, tr = _belge(blok, blok.replace(satir, "", 1))
    ((tur, ileti),) = _kayip(en, tr)
    assert tur == "formül" and "satır düşmüş" in ileti


@pytest.mark.parametrize("cevirideki", [
    MATRIS,
    MATRIS.replace("0 & 4 & 9", "0 & 4 & 6"),            # içerik onarımı
    MATRIS.replace("0 & 4 & 9 \\\\\n", "").replace("7", "1"),  # onarım + silme
    # satır eklenmiş (taramanın düşürdüğü satır geri getirilmiş)
    MATRIS.replace("0 & 4 & 9", "6 & 6 & 1 \\\\\n0 & 4 & 9"),
    MATRIS.replace("pmatrix", "bmatrix"),
])
def test_onarilan_denklem_kayip_degil(cevirideki):
    en, tr = _belge(MATRIS, cevirideki)
    assert _kayip(en, tr) == []


def test_yinelenen_satirin_silinmesi_kayip_degil():
    """Tarama döngüsü aynı satırı iki kez yazmış; çevirmen birini atmış."""
    blok = MATRIS.replace("0 & 4 & 9 \\\\\n", "0 & 4 & 9 \\\\\n" * 2)
    en, tr = _belge(blok, MATRIS)
    assert _kayip(en, tr) == []


def test_ikiye_bolunen_blok_kayip_degil():
    en, tr = _belge(
        "\\[\nx + y = 12 \\\\\nu - w = 7 q\n\\]",
        "\\[\nx + y = 12\n\\]\n\nve ayrıca\n\n\\[\nu - w = 7 q\n\\]")
    assert not any("satır düşmüş" in m for _t, m in _kayip(en, tr))


def test_etikete_tasinan_numara_satiri_kayip_degil():
    en, tr = _belge(
        "\\[\n\\begin{aligned}\nx + y &= 12 \\\\\n(9.87)\n\\end{aligned}\n\\]",
        "\\[\n\\begin{aligned}\nx + y &= 12\n\\end{aligned} \\tag{9.87}\n\\]")
    assert _kayip(en, tr) == []


def test_yerel_yol_tek_bulgu_verir():
    en, tr = _belge(MATRIS, MATRIS.replace("0 & 4 & 9 \\\\\n", ""))
    assert len(_kayip(en, tr, manual=False)) == 1


# -- başlık -------------------------------------------------------------------

@pytest.mark.parametrize("k", [0, 3, 6, 9])
def test_dusen_baslik_kayiptir(k):
    en, tr = _belge()
    del tr[2 * k]
    kayip = _kayip(en, tr)
    assert [t for t, _m in kayip] == ["başlık"]
    (bulgu,) = _analiz(en, tr).losses
    assert "abcdefghij"[k] * 4 in bulgu.source_excerpt


def test_eklenen_baslik_dusen_basligi_gizlemez():
    en, tr = [], []
    for k in range(10):         # başlık başına üç paragraf
        en += [f"\\section{{Topic {'abcdefghij'[k] * 4}}}"] + [
            _p(3 * k + a) for a in range(3)]
        tr += [f"\\section{{Konu {'abcdefghij'[k] * 4}}}"] + [
            _p(3 * k + a, True) for a in range(3)]
    del tr[4 * 7]
    tr.insert(2, "\\subsection*{Çevirmenin eklediği alt başlık}")
    assert [t for t, _m in _kayip(en, tr)] == ["başlık"]


def test_bolum_etiketi_dusen_basligi_gizlemez():
    """Çeviride "Bölüm~4" etiketi başlık sayılırsa açığı kapatıyordu."""
    en, tr = _belge()
    en.insert(8, "\\section{Chapter 4}")
    tr[8] = "\\section{Bölüm~4}"
    assert [t for t, _m in _kayip(en, tr)] == ["başlık"]


def test_baslik_yerine_cumle_artigi_kalmis():
    en, tr = _belge()
    tr[8] = "elde edilir."
    assert [t for t, _m in _kayip(en, tr)] == ["başlık"]
    tr[8] = "Konu eeee"          # komutu kalkmış, metni yerinde
    assert _kayip(en, tr) == []


def test_duzey_ve_numara_farki_kayip_degil():
    en, tr = _belge()
    en[0] = "\\chapter{Part I Received Wisdom}"
    tr[0] = "\\part{Yerleşik Bilgelik}"
    en[4] = "\\section{3.5 Topic cccc}"
    tr[6] = "\\section{4.2 Konu dddd}"
    assert _kayip(en, tr) == []


def test_bicimi_degisen_baslik_kayip_degil():
    en, tr = _belge()
    tr[6] = "\\textbf{Konu dddd}"                       # ayrı kalın satır
    assert _kayip(en, tr) == []
    en, tr = _belge()
    tr[6:8] = ["\\textbf{Konu dddd.} " + tr[7]]         # paragrafa katılmış
    assert _kayip(en, tr) == []


def test_ayni_baslikta_birlesen_iki_baslik_kayip_degil():
    en, tr = _belge()
    en[6:7] = ["\\section{Pump operation}", "\\section{Safety rules}"]
    tr[6] = "\\section{Pompanın işletilmesi: Güvenlik kuralları}"
    assert _kayip(en, tr) == []


# -- eklenen ve eşi görünmeyen paragraf ---------------------------------------

EK = ("Bu paragraf kaynakta bulunmayan bir açıklama getiriyor ve okura "
      "konunun tarihçesini uzun uzun anlatıyor; oysa yazar böyle bir şey "
      "söylememiştir.")


def _elle_bak(rep, metin):
    return [i for i in rep.issues if metin in i.message]


def test_eklenen_paragraf_gorunur_ama_kapiyi_dusurmez():
    en, tr = _belge()
    tr.insert(8, EK)
    rep = _analiz(en, tr)
    (bulgu,) = _elle_bak(rep, "karşılığı bulunamayan paragraf")
    assert bulgu.severity == "low" and not bulgu.loss_kind
    assert bulgu.context.startswith("Bu paragraf")
    assert not rep.loss_gate_failed
    # Yerel model yolunda aynı kanıt kayıptır.
    assert any(i.loss_kind == "eklenen içerik"
               for i in _analiz(en, tr, manual=False).losses)


@pytest.mark.parametrize("ek", [
    "\\textit{Çevirmen notu: " + EK + "}",
    "[Çevirmen notu: " + EK + "]", "\\textit{Ç.N.: " + EK + "}",
])
def test_cevirmen_notu_bulgu_degil(ek):
    en, tr = _belge()
    tr.insert(8, ek)
    assert not _elle_bak(_analiz(en, tr), "karşılığı bulunamayan")


def test_bolunen_paragraf_ve_display_komsusu_bulgu_degil():
    en, tr = _belge()
    yari = len(tr[9]) // 2
    kes = tr[9].index(". ", yari) + 1
    tr[9:10] = [tr[9][:kes], tr[9][kes:].strip()]
    assert not _elle_bak(_analiz(en, tr), "karşılığı bulunamayan")
    en, tr = _belge(MATRIS, MATRIS + "\n\n" + EK)
    assert not _elle_bak(_analiz(en, tr), "karşılığı bulunamayan")


def test_esi_gorunmeyen_kisa_paragraf():
    en, tr = _belge()
    en.insert(8, "Readers may skip the next part without harm.")
    rep = _analiz(en, tr)
    (bulgu,) = _elle_bak(rep, "çeviride eşi görünmüyor")
    assert bulgu.severity == "low" and not bulgu.loss_kind
    assert "Readers may skip" in bulgu.context
    tr.insert(8, "Okur bir sonraki kısmı rahatlıkla atlayabilir.")
    assert not _elle_bak(_analiz(en, tr), "çeviride eşi görünmüyor")


def test_bolunmus_cumlenin_devami_bulgu_degil():
    """Denklemin ya da sayfa sonunun böldüğü cümle: çevirmen geri katar."""
    en, tr = _belge()
    en.insert(8, "and therefore stop the pump at the end of the shift")
    assert not _elle_bak(_analiz(en, tr), "çeviride eşi görünmüyor")


# -- parantez içi açıklama (yerel yol) ----------------------------------------

@pytest.fixture
def sozluksuz(monkeypatch):
    """Paketli uygulamadaki durum: genel sözlük yok, sonda yok."""
    from latex_pipeline import qc_engine
    monkeypatch.setattr(qc_engine, "_LOSS_PAREN_DICT", {})
    monkeypatch.setattr(qc_engine, "_LOSS_PAREN_PROBE", None)


CUMLE = "The table lists the spheres of influence of planets (Laplace definition)."


def _parantez(kaynak, ceviri):
    en, tr = _belge(kaynak, ceviri)
    rep = _analiz(en, tr, manual=False)
    return ([i for i in rep.losses if "parantez" in i.message.lower()],
            _elle_bak(rep, "cümleye katılmış"))


def test_cumleye_katilan_aciklama_elle_bak(sozluksuz):
    kayip, bak = _parantez(
        CUMLE, "Çizelge gezegenlerin etki kürelerini Laplace tanımına göre "
               "sıralar.")
    assert kayip == []
    assert len(bak) == 1 and bak[0].severity == "medium"
    assert "(Laplace definition)" in bak[0].message


@pytest.mark.parametrize("kaynak,ceviri", [
    # iz yok
    (CUMLE, "Çizelge gezegenlerin etki kürelerini ayrıntılı biçimde sıralar."),
    # özel ad kaynakta iki kez, çeviride bir kez: açıklama atlanmış
    ("Laplace lists the spheres of influence of planets (Laplace definition).",
     "Laplace gezegenlerin etki kürelerini ayrıntılı biçimde sıralar."),
    # özel ad var ama cümle kısalmış
    (CUMLE.replace("planets", "all of the planets that were ever observed"),
     "Çizelge Laplace etkisini sıralar."),
    # özel ad taşımayan açıklama: ayrım yapılamaz
    ("The axis points to a fixed direction in the sky (the horn).",
     "Eksen gökyüzünde değişmeyen sabit bir doğrultuyu gösterir."),
])
def test_atlanan_aciklama_kayip_kalir(sozluksuz, kaynak, ceviri):
    kayip, bak = _parantez(kaynak, ceviri)
    assert len(kayip) == 1 and bak == []
