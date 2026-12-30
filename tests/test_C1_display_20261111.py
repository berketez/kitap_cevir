"""C1 (dalga C, 11 Kasım 2026) kalem 1 — okuma bulgusu B-1: display
matematikten sonra ekle ya da noktalamayla başlayan satır.

Hedef: display'den sonraki satır / paragraf kesme işaretli bir ekle ya da
'.', ',', ';', ':' ile BAŞLAMAZ; içerik ve anlam kaybolmaz. Durum eki
taşıyıcı ada geçer ("'ü verir" → "ifadesini verir"), tek başına bildirme eki
düşer, noktalama display'in sonuna yazılır (``latex_pipeline.yerel_display``;
24 Aralık 2026'ya dek ek, display'in sonuna metin kipinde yazılıyordu).

Bütün cümleler SENTETİKTİR. Model yok (sahte model, iki profil).
"""
from __future__ import annotations

import re

import pytest

from latex_pipeline import yerel_display as yd
from latex_pipeline.translator import glued_turkish_suffix
from tests.fakes.c1_sahte import C1_PROFIL_ADLARI, KuralliModel, cevirmen

D1 = "\\[\nr = a - b\n\\]"
D2 = "\\[\nv = c - d\n\\]"
PH = r"(<<LATEX_\d+>>)"
SATIR_BASI = re.compile(r"^[ \t]*['’.,;:]", re.M)


def _govde(*paragraflar):
    return "\n\n".join(paragraflar) + "\n"


def _harfler(metin):
    """Karşılaştırma: yalnız harf ve rakam (yer değiştirme kayıp değildir)."""
    return sorted(re.findall(r"[^\W_]", metin))


@pytest.fixture(params=C1_PROFIL_ADLARI)
def kur(request, fake_llm_server, monkeypatch):
    def _kur(kurallar, dil="en"):
        model = KuralliModel(kurallar)
        return model, cevirmen(request.param, model, fake_llm_server,
                               monkeypatch, dil)
    return _kur


# ---------------------------------------------------------------------------
# Birim: display'in sonuna yazma
# ---------------------------------------------------------------------------
class TestDisplaySonunaAl:
    def test_ek_metin_kipinde_kapanistan_once(self):
        durum, yeni = yd.display_sonuna_al(D1, "'dir", ".")
        assert durum == "moved"
        assert yeni == "\\[\nr = a - b\\text{'dir.}\n\\]"

    def test_ek_noktalamasiz(self):
        assert yd.display_sonuna_al(D1, "’nin")[1] == "\\[\nr = a - b\\text{’nin}\n\\]"

    def test_tag_ve_label_kuyrugundan_once(self):
        eq = ("\\begin{equation*}\nx = \\exp\\left(-\\frac{t}{k}\\right) "
              "\\tag{2.3}\n\\end{equation*}")
        durum, yeni = yd.display_sonuna_al(eq, "'dür", ".")
        assert durum == "moved"
        assert "\\right)\\text{'dür.} \\tag{2.3}\n\\end{equation*}" in yeni
        eq2 = "\\begin{equation}\nx = y\n\\label{eq:a}\n\\end{equation}"
        assert "x = y\\text{'yi}\n\\label{eq:a}" in yd.display_sonuna_al(eq2, "'yi")[1]

    def test_cok_satirli_ortamda_son_satirin_sonu(self):
        eq = "\\begin{align*}\na &= b \\\\\nc &= d \\\\\n\\end{align*}"
        assert "c &= d\\text{'dir.} \\\\\n\\end{align*}" in (
            yd.display_sonuna_al(eq, "'dir", ".")[1])

    def test_ic_hizalama_ortaminda_son_satir(self):
        eq = ("\\begin{equation}\n\\begin{split}\na &= b \\\\\nc &= d\n"
              "\\end{split}\n\\end{equation}")
        yeni = yd.display_sonuna_al(eq, "'dir", ".")[1]
        assert "c &= d\\text{'dir.}\n\\end{split}\n\\end{equation}" in yeni

    def test_yorumla_biten_son_satirda_yeni_satira(self):
        eq = "\\[\nx = y + z % toplam\n\\]"
        durum, yeni = yd.display_sonuna_al(eq, "'dir", ".")
        assert durum == "moved"
        assert yeni == "\\[\nx = y + z % toplam\n\\text{'dir.}\n\\]"

    @pytest.mark.parametrize("son, ek, nokta, beklenen, durum", [
        # display virgülle bitiyor, çeviri eki noktalamasız: virgül ekten sonra
        ("x = y,", "'dir", "", "x = y\\text{'dir},", "moved"),
        # ek kendi noktalamasıyla: çevirinin noktalaması yazılır
        ("x = y,", "'dir", ".", "x = y\\text{'dir.}", "replaced"),
        ("x = y.", "'dir", ".", "x = y\\text{'dir.}", "moved"),
        # yalnız noktalama
        ("x = y,", "", ";", "x = y;", "replaced"),
        ("x = y", "", ":", "x = y{:}", "moved"),
    ])
    def test_displayin_kendi_noktalamasi(self, son, ek, nokta, beklenen, durum):
        got = yd.display_sonuna_al("\\[\n" + son + "\n\\]", ek, nokta)
        assert got == (durum, "\\[\n" + beklenen + "\n\\]")

    def test_ayni_noktalama_tekrar_yazilmaz(self):
        assert yd.display_sonuna_al("\\[\nx = y.\n\\]", "", ".") == ("duplicate", None)

    def test_gorunmez_ayrac_ve_bosluk_komutu_noktalama_degildir(self):
        eq = "\\[\n\\left. x \\right.\n\\]"
        assert yd.display_sonuna_al(eq, "", ".")[1] == "\\[\n\\left. x \\right..\n\\]"
        eq2 = "\\[\nx = y\\,\n\\]"
        assert yd.display_sonuna_al(eq2, "'dir")[1] == "\\[\nx = y\\,\\text{'dir}\n\\]"

    def test_kapanissiz_ya_da_bos_govde(self):
        assert yd.display_sonuna_al("x = y", "'dir")[0] == "unsupported"
        assert yd.display_sonuna_al("\\[\n\\]", "'dir")[0] == "unsupported"


# ---------------------------------------------------------------------------
# Birim: gövde üzerinde onarım
# ---------------------------------------------------------------------------
class TestDisplaySonrasiOnar:
    def _onar(self, metin):
        return yd.display_sonrasi_onar(metin, glued_turkish_suffix)

    @pytest.mark.parametrize("devam, ek, kalan, sayac", [
        ("'dir. Sonraki cümle burada başlar.", ".",
         "Sonraki cümle burada başlar.", "bildirme"),
        ("’nin iki katını alarak sonuç bulunur.", "",
         "ifadesinin iki katını alarak sonuç bulunur.", "tasiyici"),
        ("'i verir.", "", "ifadesini verir.", "tasiyici"),
        ("'ı anımsamak", "", "ifadesini anımsamak", "tasiyici"),
        ("'dir ve bu da kuralı gösterir.", "",
         "ve bu da kuralı gösterir.", "bildirme"),
        # Emin olunmayan ek dizisi: eski biçim.
        ("'ydı. Sonra değişti.", "\\text{'ydı.}", "Sonra değişti.", "ek"),
    ])
    def test_satir_harfle_baslar(self, devam, ek, kalan, sayac):
        govde = _govde("Giriş cümlesi şöyle olan", D1 + "\n" + devam, "Son paragraf.")
        out, sayim = self._onar(govde)
        assert "r = a - b" + ek + "\n\\]\n" + kalan in out, out
        assert not SATIR_BASI.search(out), out
        assert sayim[sayac] == 1 and sayim["kalan"] == 0
        assert yd.display_sonrasi_say(out, glued_turkish_suffix) == 0

    def test_yalniz_ekten_olusan_satir_kalmaz(self):
        govde = _govde("Değer şudur", D1 + "\n'dür.", "zaman sabiti ile")
        out, _ = self._onar(govde)
        assert out == _govde("Değer şudur", "\\[\nr = a - b.\n\\]",
                             "zaman sabiti ile")

    def test_bos_satirla_ayrilmis_ek_paragrafi(self):
        govde = _govde("Değer şudur", D1, "'dir ve sonra değişmez.")
        out, sayim = self._onar(govde)
        assert out == _govde("Değer şudur", D1, "ve sonra değişmez.")
        assert sayim["bildirme"] == 1

    def test_pes_pese_displaylerden_sonuncusuna(self):
        govde = _govde("Şunları", D1, D2 + "\n'ı anımsayarak ilerleriz.")
        out, _ = self._onar(govde)
        assert D1 + "\n\n" + D2 + "\nifadesini anımsayarak ilerleriz." in out

    def test_baska_noktalamayla_biten_displayde_cevirinin_noktalamasi(self):
        eq = ("\\begin{equation*}\nB = \\frac{k L}{m}, \\tag{2.1}\n"
              "\\end{equation*}")
        govde = _govde("Bu oran şöyle adlandırılır,", eq + "\n; burada k bir katsayıdır.")
        out, sayim = self._onar(govde)
        assert "\\frac{k L}{m}; \\tag{2.1}\n\\end{equation*}\nburada k" in out, out
        assert sayim == {"ek": 0, "tasiyici": 0, "bildirme": 0,
                         "noktalama": 1, "noktalama_degisti": 1, "kalan": 0}
        assert not SATIR_BASI.search(out)

    def test_ayni_noktalama_yinelenmez(self):
        govde = _govde("yani,", "\\[\nx = y.\n\\]\n. Sonra devam eder.")
        out, sayim = self._onar(govde)
        assert "\\[\nx = y.\n\\]\nSonra devam eder." in out and "y.." not in out
        assert sayim["noktalama"] == 1 and sayim["noktalama_degisti"] == 0

    @pytest.mark.parametrize("devam", [
        "'tek gövde' modeli burada geçerlidir.",       # alıntı açan tırnak
        "... ve sonraki terimler böyle sürer.",          # üç nokta
        ".5 katsayısı ile çarpılır.",                    # ondalık
        "'A noktası sabittir.",                          # büyük harf: ek değil
        "ve sonra değişmez.",
    ])
    def test_dokunulmayanlar(self, devam):
        govde = _govde("Giriş", D1 + "\n" + devam)
        assert self._onar(govde)[0] == govde

    def test_ham_ortam_ve_satir_sonu_araligi_display_degildir(self):
        govde = ("\\begin{verbatim}\n\\[\nx\n\\]\n'dir.\n\\end{verbatim}\n\n"
                 "\\begin{align*}\na &= b \\\\[2pt]\n'c &= d\n\\end{align*}\n")
        assert self._onar(govde)[0] == govde
        assert yd.display_bloklari(govde) == [(govde.index("\\begin{align*}"),
                                               len(govde) - 1)]

    def test_iki_kez_uygulamak_degistirmez(self):
        govde = _govde("Giriş", D1 + "\n'dir. Sonra.", D2 + "\n; burada x.")
        bir, _ = self._onar(govde)
        iki, sayim = self._onar(bir)
        assert iki == bir and not any(sayim.values())

    def test_ek_tasinmasin_secenegi(self):
        govde = _govde("Giriş", D1 + "\n'dir. Sonra.", D2 + "\n; burada x.")
        out, sayim = yd.display_sonrasi_onar(govde, glued_turkish_suffix,
                                             ek_tasinsin=False)
        assert "\n'dir. Sonra." in out and "v = c - d;" in out
        assert sayim["ek"] == 0 and sayim["noktalama"] == 1


# ---------------------------------------------------------------------------
# Uçtan uca: çevirmenin çıktısı (iki profil)
# ---------------------------------------------------------------------------
class TestUctanUca:
    C1D_GIRIS = "For a fixed weight of the gate the force on the wall is"
    C1D_DEVAM = "where the last factor is the rate of change of the speed."

    def test_ek_ve_nokta_displaye_girer(self, kur):
        # Model eki display yer tutucusuna bağlıyor, cümleyi orada bitiriyor.
        model, lt = kur([(
            re.escape(self.C1D_GIRIS) + " " + PH,
            lambda t, tr: re.sub(PH + r"\s*", r"\1'tür. ", tr, count=1))])
        govde = _govde(self.C1D_GIRIS, D1, self.C1D_DEVAM)
        out = lt.translate(govde)
        assert "\\[\nr = a - b.\n\\]" in out and "'tür" not in out, out
        assert not SATIR_BASI.search(out), out
        assert lt.stats.display_suffix_moved == 1
        assert lt.stats.kept_source_segments == 0

    def test_ekten_sonraki_sozcukler_yerinde_kalir(self, kur):
        model, lt = kur([(
            re.escape(self.C1D_GIRIS) + " " + PH,
            lambda t, tr: re.sub(PH + r"\s*", r"\1’nin ", tr, count=1))])
        out = lt.translate(_govde(self.C1D_GIRIS, D1, self.C1D_DEVAM))
        m = re.search(r"r = a - b\n\\\]\nifadesinin (\S+)", out)
        assert m is not None, out
        assert m.group(1)[0].isalpha()
        assert not SATIR_BASI.search(out), out

    def test_baska_noktalamali_display(self, kur):
        eq = "\\begin{equation*}\nB = \\frac{k L}{m}, \\tag{2.1}\n\\end{equation*}"
        model, lt = kur([(
            re.escape(self.C1D_GIRIS) + " " + PH,
            lambda t, tr: re.sub(PH + r"\s*", r"\1; ", tr, count=1))])
        out = lt.translate(_govde(self.C1D_GIRIS, eq, self.C1D_DEVAM))
        assert "\\frac{k L}{m}; \\tag{2.1}" in out, out
        assert not SATIR_BASI.search(out), out
        assert lt.stats.display_punct_replaced == 1

    def test_icerik_kaybolmaz(self, kur):
        """Yalnız ek değişir: çıktı, kuralsız çıktıyla aynı harfler + taşıyıcı
        adın harfleridir."""
        govde = _govde(self.C1D_GIRIS, D1, self.C1D_DEVAM)
        _, duz = kur([])
        temel = duz.translate(govde)
        model, lt = kur([(
            re.escape(self.C1D_GIRIS) + " " + PH,
            lambda t, tr: re.sub(PH + r"\s*", r"\1'den ", tr, count=1))])
        out = lt.translate(govde)
        assert out.count("ifadesinden ") == 1, out
        assert _harfler(out.replace("ifadesinden ", "")) == _harfler(temel)
