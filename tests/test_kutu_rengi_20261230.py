# -*- coding: utf-8 -*-
"""Çerçeveli kutunun zemin ve çizgi rengi kaynaktan gelir.

Kaynak PDF'teki kutu bulunuyordu ama her kutu aynı gri görünümle
basılıyordu. Renk artık sayfanın görüntüsünden ölçülür
(``kutu_onarim.kutu_renkleri``), ``\\begin{kckutu}[zemin=…,cizgi=…]``
seçeneğiyle taşınır, temizleyicide doğrulanır ve şablonda uygulanır.
Seçeneksiz yazım eski gri görünümü verir.

PDF'ler sentetiktir (PyMuPDF), cümleler uydurmadır; model yüklenmez.
"""
from __future__ import annotations

import random
import shutil
import subprocess

import fitz  # PyMuPDF
import pytest

from latex_pipeline import kutu_onarim as K
from latex_pipeline.config import PipelineConfig
from latex_pipeline.sanitizer import LatexSanitizer

_GIRIS = "The pump station was built near the river in the spring."
_KURAL1 = "First rule: the valve stays closed while the pump runs."
_KURAL2 = "Second rule: the tank level is checked every hour."
_SONRA = "After the box the report describes the pipes and the filters."
_MD = f"# Pump Station Notes\n\n{_GIRIS}\n\n{_KURAL1}\n\n{_KURAL2}\n\n{_SONRA}\n"
_KUTU = (66, 125, 530, 175)
_AC = "\\begin{kckutu}"
_KAPA = "\\end{kckutu}"


def _pdf(tmp_path, ciz, ad="k.pdf", metin_rengi=(0, 0, 0), sayfa_rengi=None) -> str:
    doc = fitz.open()
    page = doc.new_page()
    if sayfa_rengi:
        page.draw_rect(page.rect, color=None, fill=sayfa_rengi)
    ciz(page)
    for y, metin in ((80, "Pump Station Notes"), (110, _GIRIS), (142, _KURAL1),
                     (162, _KURAL2), (200, _SONRA)):
        page.insert_text((72, y), metin, fontname="helv", fontsize=10,
                         color=metin_rengi if 125 < y < 175 else (0, 0, 0))
    doc.save(str(tmp_path / ad))
    return str(tmp_path / ad)


def _dolu(page, r, renk, pay=0.0):
    x0, y0, x1, y1 = r
    page.draw_rect(fitz.Rect(x0 + pay, y0 + pay, x1 - pay, y1 - pay),
                   color=None, fill=renk)


def _cerceve(page, r, renk, kalinlik=0.5):
    x0, y0, x1, y1 = r
    for p in ((x0, y0, x1, y0 + kalinlik), (x0, y1 - kalinlik, x1, y1),
              (x0, y0, x0 + kalinlik, y1), (x1 - kalinlik, y0, x1, y1)):
        page.draw_rect(fitz.Rect(*p), color=None, fill=renk)


def _secenek(md, pdf):
    _, rap = K.onar_raporlu(md, pdf)
    assert len(rap.kutular) == 1, rap.sayac
    return K.secenek_coz(rap.kutular[0]["secenek"])


def _yakin(a: str, b: str) -> bool:
    return K._renk_farki(K._hexten(a), K._hexten(b)) <= 2


# ---------------------------------------------------------------------------
# 1. Ölçüm
# ---------------------------------------------------------------------------

class TestOlcum:
    def test_mavi_zemin_mavi_cizgi(self, tmp_path):
        def ciz(p):
            p.draw_rect(fitz.Rect(*_KUTU), color=(0.38, 0.55, 0.78),
                        fill=(0.84, 0.87, 0.97), width=1.4)
        s = _secenek(_MD, _pdf(tmp_path, ciz))
        assert _yakin(s["zemin"], "D6DEF7") and _yakin(s["cizgi"], "618CC7")

    def test_yalniz_cerceve(self, tmp_path):
        s = _secenek(_MD, _pdf(tmp_path, lambda p: _cerceve(p, _KUTU, (0, 0, 0))))
        assert s == {"zemin": "yok", "cizgi": "000000"}

    def test_yalniz_zemin(self, tmp_path):
        s = _secenek(_MD, _pdf(tmp_path, lambda p: _dolu(p, _KUTU, (1, 0.95, 0.8))))
        assert _yakin(s["zemin"], "FFF2CC") and s["cizgi"] == "yok"

    def test_ic_ice_dolgu_disi_cizgidir(self, tmp_path):
        """Dış dolgu + 0,6 pt içeride zemin: dıştaki halka kutunun çizgisidir."""
        def ciz(p):
            _dolu(p, _KUTU, (0.75, 0, 0))
            _dolu(p, _KUTU, (1, 0.95, 0.95), pay=0.6)
        s = _secenek(_MD, _pdf(tmp_path, ciz))
        assert _yakin(s["zemin"], "FFF2F2") and _yakin(s["cizgi"], "BF0000")

    def test_ic_beyazsa_zemin_yok(self, tmp_path):
        def ciz(p):
            _dolu(p, _KUTU, (0, 0.4, 0.2))
            _dolu(p, _KUTU, (1, 1, 1), pay=1.0)
        s = _secenek(_MD, _pdf(tmp_path, ciz))
        assert s["zemin"] == "yok" and _yakin(s["cizgi"], "006633")

    def test_koyu_baslik_seridinde_govdenin_zemini(self, tmp_path):
        r = (66, 128, 530, 215)
        doc = fitz.open()
        page = doc.new_page()
        _dolu(page, r, (0.1, 0.2, 0.5))
        page.draw_rect(fitz.Rect(67, 146, 529, 214), color=None, fill=(0.9, 0.93, 1))
        page.insert_text((72, 110), _GIRIS, fontname="helv", fontsize=10)
        page.insert_text((72, 141), "Safety rules for the station", fontname="helv",
                         fontsize=10, color=(1, 1, 1))
        for y, m in ((160, _KURAL1), (180, _KURAL2), (200, "Third rule: alarms are logged.")):
            page.insert_text((72, y), m, fontname="helv", fontsize=10)
        page.insert_text((72, 240), _SONRA, fontname="helv", fontsize=10)
        doc.save(str(tmp_path / "b.pdf"))
        md = (f"{_GIRIS}\n\nSafety rules for the station\n\n{_KURAL1}\n\n{_KURAL2}\n\n"
              f"Third rule: alarms are logged.\n\n{_SONRA}\n")
        s = _secenek(md, str(tmp_path / "b.pdf"))
        assert _yakin(s["zemin"], "E6EDFF") and _yakin(s["cizgi"], "1A3380")

    def test_saydam_dolgu_gorundugu_renkte(self, tmp_path):
        def ciz(p):
            p.draw_rect(fitz.Rect(*_KUTU), color=None, fill=(0, 0, 1), fill_opacity=0.2)
        s = _secenek(_MD, _pdf(tmp_path, ciz))
        assert _yakin(s["zemin"], "CCCCFF") and s["cizgi"] == "yok"

    def test_renkli_sayfada_cerceveli_kutunun_zemini_yok(self, tmp_path):
        s = _secenek(_MD, _pdf(tmp_path, lambda p: _cerceve(p, _KUTU, (0, 0, 0)),
                               sayfa_rengi=(1, 0.98, 0.9)))
        assert s == {"zemin": "yok", "cizgi": "000000"}

    def test_koyu_zemin_siyah_metin_icin_acilir(self, tmp_path):
        s = _secenek(_MD, _pdf(tmp_path, lambda p: _dolu(p, _KUTU, (0, 0, 0.5)),
                               metin_rengi=(1, 1, 1)))
        assert K.siyah_metin_karsitligi("000080") < K.ZEMIN_KARSITLIGI_EN_AZ
        assert K.siyah_metin_karsitligi(s["zemin"]) > 14
        r, g, b = K._hexten(s["zemin"])
        assert r == g < b                       # ton korunur

    def test_varsayilanla_ayni_renk_secenek_yazmaz(self, tmp_path):
        def ciz(p):
            _dolu(p, _KUTU, (0.45, 0.45, 0.45))
            _dolu(p, _KUTU, (0.95, 0.95, 0.95), pay=0.6)
        _, rap = K.onar_raporlu(_MD, _pdf(tmp_path, ciz))
        assert [k["secenek"] for k in rap.kutular] == [""]

    def test_olcum_hatasi_kutuyu_dusurmez(self, tmp_path, monkeypatch):
        def patla(*a, **k):
            raise RuntimeError("çizilemedi")
        monkeypatch.setattr(K, "kutu_renkleri", patla)
        _, rap = K.onar_raporlu(_MD, _pdf(tmp_path, lambda p: _cerceve(p, _KUTU, (0, 0, 0))))
        assert [k["secenek"] for k in rap.kutular] == [""]


class TestSecenek:
    def test_karsitlik_wcag(self):
        assert K.siyah_metin_karsitligi("FFFFFF") == pytest.approx(21.0)
        assert K.siyah_metin_karsitligi("000000") == pytest.approx(1.0)

    def test_her_koyu_renk_okunur_tona_iner(self):
        rng = random.Random(7)
        for _ in range(2000):
            z = K.okunur_zemin("%06X" % rng.randrange(1 << 24))
            assert K.siyah_metin_karsitligi(z) >= K.ZEMIN_KARSITLIGI_EN_AZ
            assert K.okunur_zemin(z) == z

    @pytest.mark.parametrize("zemin,cizgi,beklenen", [
        ("D6DFF7", "608DC7", "[zemin=D6DFF7,cizgi=608DC7]"),
        ("d6dff7", None, "[zemin=D6DFF7]"),
        ("yok", "000000", "[zemin=yok,cizgi=000000]"),
        (None, None, ""), ("F2F2F2", "737373", ""), ("kirmizi", "12345", ""),
        ("F2F2F2", "yok", "[zemin=F2F2F2,cizgi=yok]"),
    ])
    def test_yaz_coz(self, zemin, cizgi, beklenen):
        s = K.secenek_yaz(zemin, cizgi)
        assert s == beklenen
        c = K.secenek_coz(s)
        assert K.secenek_yaz(c.get("zemin"), c.get("cizgi")) == s


# ---------------------------------------------------------------------------
# 2. Dönüştürücü
# ---------------------------------------------------------------------------

def _donustur(md, pdf, tmp_path):
    from latex_pipeline.converter import MarkdownToLatex
    conv = MarkdownToLatex(PipelineConfig(document_class="book", output_dir=str(tmp_path),
                                          input_pdf=pdf))
    return conv.convert(md), conv


class TestDonusturucu:
    def test_iki_kutu_kendi_rengini_alir(self, tmp_path):
        doc = fitz.open()
        page = doc.new_page()
        _dolu(page, (66, 125, 530, 175), (1, 0.95, 0.8))
        _cerceve(page, (66, 225, 530, 275), (0.8, 0, 0))
        yeni = ("Third rule: the filters are washed on the first day.",
                "Fourth rule: every alarm is written into the log.")
        for y, m in ((110, _GIRIS), (142, _KURAL1), (162, _KURAL2), (200, _SONRA),
                     (242, yeni[0]), (262, yeni[1])):
            page.insert_text((72, y), m, fontname="helv", fontsize=10)
        doc.save(str(tmp_path / "iki.pdf"))
        md = "\n\n".join((_GIRIS, _KURAL1, _KURAL2, _SONRA) + yeni) + "\n"
        govde, conv = _donustur(md, str(tmp_path / "iki.pdf"), tmp_path)
        assert conv.kutu_sayaci == {"basildi": 2}
        ac = [s for s in govde.split("\n") if s.startswith(_AC)]
        assert ac == [_AC + "[zemin=FFF2CC,cizgi=yok]", _AC + "[zemin=yok,cizgi=CC0000]"]

    @pytest.mark.parametrize("icerik,neden", [("\\section{Valves}", "yasak_icerik"),
                                              ("", "bos")])
    def test_geri_alinan_kutunun_secenegi_kalmaz(self, tmp_path, icerik, neden):
        from latex_pipeline.converter import MarkdownToLatex
        conv = MarkdownToLatex(PipelineConfig(document_class="book", output_dir=str(tmp_path)))
        conv._kutu_olaylari = [(0, "bas"), (1, "son")]
        conv._kutu_secenekleri = ["[zemin=FFF2CC,cizgi=yok]"]
        out = ["önceki"]
        conv._kutu_olaylarini_isle(["x", ""], 0, out)
        assert out[-1] == _AC + "[zemin=FFF2CC,cizgi=yok]"
        out.append(icerik)
        conv._kutu_olaylarini_isle(["x", ""], 1, out)
        assert out == ["önceki", icerik] and conv.kutu_sayaci == {neden: 1}


# ---------------------------------------------------------------------------
# 3. Temizleyici
# ---------------------------------------------------------------------------

_SAN = {"source_lang": "en", "target_lang": "tr"}


def _temizle(govde, tam=True, **k):
    if tam:
        govde = ("\\documentclass{book}\n\\begin{document}\n" + govde + "\n\\end{document}\n")
    return LatexSanitizer(**_SAN, **k).sanitize(govde)


class TestTemizleyici:
    @pytest.mark.parametrize("ham,beklenen", [
        ("[zemin=D6DFF7,cizgi=608DC7]", "[zemin=D6DFF7,cizgi=608DC7]"),
        ("[ zemin = d6dff7 , cizgi = yok ]", "[zemin=D6DFF7,cizgi=yok]"),
        (" [zemin=D6DFF7]", "[zemin=D6DFF7]"),
        ("", ""), ("[]", ""),
        ("[zemin=\\input{/etc/passwd},cizgi=C00000]", "[cizgi=C00000]"),
        ("[zemin=\\write18{ls}]", ""),
        ("[zemin=#1,cizgi=FFFFFFF,renk=000000]", ""),
        ("[zemin=000080]", "[zemin=D9D9EC]"),
        ("[zemin=D6DFF7,\n cizgi=608DC7]", "[zemin=D6DFF7,cizgi=608DC7]"),
        ("[zemin=D6DFF7,cizgi=608DC7", "[zemin=D6DFF7,cizgi=608DC7]"),
    ])
    @pytest.mark.parametrize("tam", [True, False])
    def test_secenek_dogrulanir(self, ham, beklenen, tam):
        out, _ = _temizle(f"Önce.\n\n{_AC}{ham}\nKutunun metni.\n{_KAPA}\n\nSonra.", tam)
        assert f"{_AC}{beklenen}\nKutunun metni.\n{_KAPA}" in out
        assert "input" not in out and "write18" not in out and "FILTERED" not in out

    def test_koseli_ayracli_metin_secenek_sanilmaz(self):
        out, _ = _temizle(f"{_AC}[1] Kaynak metni.\n{_KAPA}\n\n{_AC}\n[2] Öteki.\n{_KAPA}")
        assert f"{_AC}\n[1] Kaynak metni." in out and f"{_AC}\n[2] Öteki." in out

    def test_kod_ornegindeki_acilis_satirina_dokunulmaz(self):
        kod = "\\begin{verbatim}\n" + _AC + "[zemin=kirmizi]\n\\end{verbatim}"
        assert kod in _temizle(kod)[0]

    @pytest.mark.parametrize("govde", [
        f"Önce.\n\n{_AC}[zemin=D6DFF7,cizgi=608DC7]\nMetin.\n\nSonra.",
        f"Önce.\n{_KAPA}\nMetin.\n{_AC}[zemin=D6DFF7]\nSonra.",
    ])
    def test_essiz_secenekli_satir_butunuyle_kalkar(self, govde):
        out, _ = _temizle(govde)
        assert "kckutu" not in out and "zemin" not in out
        assert all(p in out for p in ("Önce.", "Metin.", "Sonra."))

    @pytest.mark.parametrize("elle", [True, False])
    def test_rastgele_renkler_bozulmaz(self, elle):
        """Sayı, ondalık, sızan sözcük ve ek geçişleri renk değerini bozmaz."""
        rng = random.Random(11)
        renkler = ["%06X" % rng.randrange(0x808080, 1 << 24) for _ in range(300)]
        renkler += ["006100", "E10E10", "C0FFEE", "FACADE", "123456", "00B0F0", "FF9900"]
        satirlar = [_AC + K.secenek_yaz(a, b) for a, b in zip(renkler, renkler[1:])]
        govde = "\n\n".join(f"Paragraf.\n\n{s}\nKutu metni.\n{_KAPA}" for s in satirlar)
        san = LatexSanitizer(**_SAN, manual_translation=elle)
        ilk, _ = san.sanitize(govde)
        out, _ = _temizle(ilk, manual_translation=elle)
        assert [s for s in out.split("\n") if s.startswith(_AC)] == satirlar


# ---------------------------------------------------------------------------
# 4. EPUB, çevirmen, kalite denetimi
# ---------------------------------------------------------------------------

class TestOtekiTuketiciler:
    def _govde(self, secenek):
        return (f"Intro line.\n\n{_AC}{secenek}\nThe pumps were paid by the Bank of "
                f"England twice in 1874.\n{_KAPA}\n\nAfter the box.")

    def test_epub_birimlerine_secenek_sizmaz(self):
        from latex_pipeline.epub_output import _extract_text_from_tex, _tex_units
        s = "[zemin=D6DFF7,cizgi=608DC7]"
        assert [u.text for u in _tex_units(self._govde(s))] == \
            [u.text for u in _tex_units(self._govde(""))]
        assert _extract_text_from_tex(self._govde(s)) == _extract_text_from_tex(self._govde(""))

    def test_cevirmen_secenegi_yer_tutucuya_alir(self):
        from latex_pipeline.translator import _LIST_ENV_RE
        satir = _AC + "[zemin=D6DFF7,cizgi=608DC7]"
        assert _LIST_ENV_RE.fullmatch(satir)

    @pytest.mark.parametrize("elle", [True, False])
    def test_kalite_denetimi_secenegi_kayip_saymaz(self, elle):
        """Seçenekli ve seçeneksiz kutu aynı bulguları üretir; çevirmen
        seçeneği düşürürse bulgu artmaz."""
        from latex_pipeline.qc_engine import QCEngine
        kaynak = self._govde("[zemin=006100,cizgi=608DC7]")
        ceviri = ("Giriş satırı.\n\n" + _AC + "{s}\nPompaların parası 1874'te Bank of "
                  "England tarafından iki kez ödendi.\n" + _KAPA + "\n\nKutudan sonra.")

        def bulgu(k, c):
            rapor = QCEngine().analyze(c, k, manual_translation=elle)
            return sorted((i.category, i.severity) for i in rapor.issues), rapor.score

        duz = bulgu(self._govde(""), ceviri.replace("{s}", ""))
        assert bulgu(kaynak, ceviri.replace("{s}", "[zemin=006100,cizgi=608DC7]")) == duz
        assert bulgu(kaynak, ceviri.replace("{s}", "")) == duz


# ---------------------------------------------------------------------------
# 5. Şablon: gerçek derleme
# ---------------------------------------------------------------------------

@pytest.mark.skipif(shutil.which("xelatex") is None, reason="xelatex yok")
def test_sablon_rengi_uygular_bozuk_deger_derlemeyi_durdurmaz(tmp_path):
    """Temizleyiciden geçmemiş (bozuk, komutlu) seçenek de derlenir; basılan
    renkler sayfanın görüntüsünden okunur."""
    from latex_pipeline.template_engine import TemplateEngine
    ornekler = [
        ("", "F2F2F2", "737373"),
        ("[zemin=D6DFF7,cizgi=608DC7]", "D6DFF7", "608DC7"),
        ("[zemin=yok,cizgi=C00000]", "yok", "C00000"),
        ("[zemin=FFF2CC,cizgi=yok]", "FFF2CC", "yok"),
        ("[ zemin = fff2cc , cizgi = C00000 ]", "FFF2CC", "C00000"),
        ("[zemin=\\input{yok.tex},cizgi=12G456,x=1]", "F2F2F2", "737373"),
    ]
    cumle = "Kutunun metni iki satır sürer ve kaynaktaki renkle basılır, hiçbir sözcüğü düşmez. "
    govde = "\n\n".join(f"{_AC}{s}\nKutu {n}. {cumle * 2}\n{_KAPA}\n\nAra paragraf {n}."
                        for n, (s, _, _) in enumerate(ornekler))
    govde += f"\n\n{_AC}\n[1] Ayraçla başlayan kutu metni.\n{_KAPA}\n"
    tex = TemplateEngine(PipelineConfig(document_class="book")).wrap_content(govde)
    (tmp_path / "k.tex").write_text(tex, encoding="utf-8")
    subprocess.run(["xelatex", "-interaction=nonstopmode", "-halt-on-error", "k.tex"],
                   cwd=tmp_path, capture_output=True, timeout=300)
    log = (tmp_path / "k.log").read_text(encoding="utf-8", errors="replace")
    assert not [l for l in log.splitlines() if l.startswith("! ")]
    doc = fitz.open(str(tmp_path / "k.pdf"))
    metin = " ".join(doc[0].get_text().split())
    assert "[1] Ayraçla başlayan kutu metni." in metin
    for n, (_, zemin, cizgi) in enumerate(ornekler):
        satirlar = [r for r in doc[0].search_for(f"Kutu {n}.")]
        y = satirlar[0].y0
        kutular = [d["rect"] for d in doc[0].get_drawings()
                   if d["rect"].width > 200 and d["rect"].y0 < y < d["rect"].y1]
        r = max(kutular, key=lambda k: k.width * k.height)
        z, c = K.kutu_renkleri(doc, [K._Aday(0, tuple(r), [tuple(r)])])
        for olculen, beklenen in ((z, zemin), (c, cizgi)):
            assert (olculen == beklenen if "yok" in (olculen, beklenen)
                    else _yakin(olculen, beklenen)), (n, z, c)
