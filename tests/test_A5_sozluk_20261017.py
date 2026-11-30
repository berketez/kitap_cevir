"""A5 (17 Ekim 2026) Kalem 3–5 — kitap sözlüğü: sözlük-önce akışı, sözlük
bekçisi, Phase 5.75 regresyonu.

Kalem 3 (sözlük-önce): istem desteği açıkken (``KITAPCEVIR_SOZLUK_ISTEMI=1``)
sözlük çeviriden ÖNCE kurulur, segmentte geçen terimler isteme eklenir.
Terim bloğu biçimi motora göre:
  * ``hymt-7b`` (HY-MT 1.5): bugünkü Çince resmî biçim BİREBİR;
  * Hy-MT2 (``hymt2-7b``; profil "hymt2"): model kartının terim kalıbı —
    İngilizce talimatlı istemde İngilizce kalıp ("Reference the following
    translations:" + satır başına "{kaynak} translates to {hedef}" + boş
    satır), Çince talimatta kartın Çince kalıbı;
  * sohbet modelleri: bugünkü biçim ("Use these term translations:").
Varsayılan KAPALI kalır; hangi kipte koşulduğu pipeline.log'a yazılır.

Kalem 4 (sözlük bekçisi): modelin ürettiği karşılık kaynakla aynıysa
(özel ad dışında), kaynak dilin işlev sözcüğünü içeriyorsa, çok uzunsa,
yer tutucu ya da özel belirteç taşıyorsa girdi reddedilir; kullanıcının
elle düzelttiği ``glossary_shared.tsv`` yeniden koşularda EZİLMEZ.

Kalem 5: Phase 5.75 sözlük geçişi kaynak dilde kalmış cümleye terim gömmez.

Model YÜKLENMEZ (sahte çevirmen / sahte Ollama); metinler SENTETİK.
"""

from __future__ import annotations

import logging

import pytest

from latex_pipeline import kitap_sozlugu as ks
from latex_pipeline.kitap_sozlugu import (KitapSozlugu, SozlukGirdisi,
                                          TerimAdayi)
from tests.test_kaynak_dil_20260928 import (  # noqa: F401 (fikstürler)
    OLLAMA_MODEL,
    _point_sources,
    make_book,
    pipeline_env,
    restore_root_logger,
    run_book,
)

ISI = KitapSozlugu([SozlukGirdisi("Wärmepumpe", "ısı pompası"),
                    SozlukGirdisi("Wirkungsgrad", "verim")], "de",
                   istem_acik=True)
CUMLE_DE = "Der Wirkungsgrad der Wärmepumpe sinkt bei großer Kälte."

# Hy-MT2-7B model kartı (tencent/Hy-MT2-7B, revizyon 9b0eb4e…, README
# "Hy-MT2 Translation Task Instruction Examples", Terminology satırı, İngilizce
# istem; biçimlendirme işaretleri — kalın, ters tırnak — çıkarıldı):
KART_TALIMATI = ("Translate the following text into Turkish. Note that you must "
                 "ONLY output the translated result without any additional "
                 "explanation:")


def _kart_istemi(ciftler, talimat, metin):
    return ("Reference the following translations:\n"
            + "\n".join(f"{k} translates to {h}" for k, h in ciftler)
            + "\n\n" + talimat + "\n\n" + metin)


# ===========================================================================
# Kalem 3a — terim bloğu biçimi
# ===========================================================================

class TestTerimBlokuBicimi:
    def test_hymt15_bicimi_birebir(self):
        # Sıra: segmentte geçiş sırası (Wirkungsgrad önce).
        assert ISI.istem_bloku(CUMLE_DE) == (
            "参考下面的翻译：\nWirkungsgrad 翻译成 verim\n"
            "Wärmepumpe 翻译成 ısı pompası\n\n")
        assert ISI.istem_bloku(CUMLE_DE, bicim="hymt", profil="hymt1.5",
                               motor="hymt-7b") == ISI.istem_bloku(CUMLE_DE)

    def test_hymt2_kartin_ingilizce_kalibi(self):
        blok = ISI.istem_bloku(CUMLE_DE, bicim="hymt", profil="hymt2")
        assert blok == ("Reference the following translations:\n"
                        "Wirkungsgrad translates to verim\n"
                        "Wärmepumpe translates to ısı pompası\n\n")
        # Hy-MT2 profilinin tek kullanıcı iletisi (talimat + boş satır +
        # metin) ile kartın terim istemi birebir aynı dize.
        assert blok + KART_TALIMATI + "\n\n" + CUMLE_DE == _kart_istemi(
            [("Wirkungsgrad", "verim"), ("Wärmepumpe", "ısı pompası")],
            KART_TALIMATI, CUMLE_DE)

    @pytest.mark.parametrize("motor", ["hymt2-7b", "tencent/Hy-MT2-7B",
                                       "ollama:hy-mt2:7b", "mlx:Hy_MT2_7B_8bit"])
    def test_hymt2_motor_kimliginden_taninir(self, motor):
        beklenen = ISI.istem_bloku(CUMLE_DE, profil="hymt2")
        assert ISI.istem_bloku(CUMLE_DE, bicim="hymt", motor=motor) == beklenen
        # Hy-MT2 sohbet ucundan (GGUF / Ollama) çağrılsa da kartın kalıbı.
        assert ISI.istem_bloku(CUMLE_DE, bicim="chat", motor=motor) == beklenen

    def test_hymt15_motoru_hymt2_sanilmaz(self):
        for motor in ("hymt-7b", "tencent/HY-MT1.5-7B", "hymt-1.8b"):
            assert ISI.istem_bloku(CUMLE_DE, motor=motor).startswith("参考下面")

    def test_hymt2_cince_talimatta_kartin_cince_kalibi(self):
        talimat = "将以下文本翻译为土耳其语，注意只需要输出翻译后的结果，不要额外解释："
        blok = ISI.istem_bloku(CUMLE_DE, profil="hymt2", talimat=talimat)
        # Kart: Çince istemde terim satırlarından sonra boş satır YOK.
        assert blok == ("参考下面的翻译：\nWirkungsgrad 翻译成 verim\n"
                        "Wärmepumpe 翻译成 ısı pompası\n")

    def test_sohbet_bicimi_degismez(self):
        assert ISI.istem_bloku(CUMLE_DE, bicim="chat") == (
            "Use these term translations:\nWirkungsgrad = verim\n"
            "Wärmepumpe = ısı pompası\n")

    def test_kapali_iken_her_bicimde_bos(self):
        kapali = KitapSozlugu(ISI.girdiler, "de", istem_acik=False)
        for kw in ({}, {"profil": "hymt2"}, {"bicim": "chat"}):
            assert kapali.istem_bloku(CUMLE_DE, **kw) == ""

    def test_kart_kipinde_terim_istemi_talimati(self):
        # A1'in kart kipi (prompt_mode="card") talimatı kartın VARSAYILAN
        # cümlesidir; terim bloğu eklenince kartın terim istemindeki biçim.
        varsayilan = ("Translate the following text into Turkish. Note that you "
                      "should only output the translated result without any "
                      "additional explanation:")
        assert ks.hymt2_kart_terim_talimati(varsayilan) == KART_TALIMATI
        # Boru hattının kendi talimatı ve HY-MT 1.5 talimatı AYNEN.
        for talimat in ("Translate from German to Turkish. Output only the "
                        "translation.", ""):
            assert ks.hymt2_kart_terim_talimati(talimat) == talimat

    def test_terim_istem_bicimi(self):
        assert ks.terim_istem_bicimi("hymt") == ks.TERIM_BICIMI_HYMT
        assert ks.terim_istem_bicimi("hymt", profil="hymt2") == ks.TERIM_BICIMI_HYMT2
        assert ks.terim_istem_bicimi("chat") == ks.TERIM_BICIMI_GENEL
        assert ks.terim_istem_bicimi("", motor="hymt2-7b") == ks.TERIM_BICIMI_HYMT2
        assert ks.terim_istem_bicimi(
            "hymt", profil="hymt2", talimat="将以下文本翻译") == ks.TERIM_BICIMI_HYMT2_ZH


class TestKartBlokuSizintisi:
    def test_ingilizce_kart_bloku_yankisi_temizlenir(self):
        cikti = ("Reference the following translations:\n"
                 "Wärmepumpe translates to ısı pompası\n\n"
                 "Isı pompası kışın da çalışır.")
        assert ks.istem_sizintisini_temizle(cikti) == "Isı pompası kışın da çalışır."

    def test_basliksiz_cumle_silinmez(self):
        # Başlık yoksa "X translates to Y" bir kitap cümlesi olabilir
        # (çevrilmemiş kaynak satırı): silinmez — kayıpsızlık.
        cikti = "The word Hund translates to dog in English."
        assert ks.istem_sizintisini_temizle(cikti) == cikti

    def test_kaynakta_gecen_satir_korunur(self):
        kaynak = ("Reference the following translations:\n"
                  "Hund translates to dog")
        cikti = kaynak + "\n\nKöpek havlar."
        assert ks.istem_sizintisini_temizle(cikti, kaynak) == cikti


class TestKipGunlugu:
    def test_istem_kipi_aciklamasi(self, monkeypatch):
        monkeypatch.delenv(ks.ISTEM_ORTAM_DEGISKENI, raising=False)
        assert "AÇIK" in ks.istem_kipi_aciklamasi()  # 26 Eki: varsayılan açık
        monkeypatch.setenv(ks.ISTEM_ORTAM_DEGISKENI, "0")
        assert "KAPALI" in ks.istem_kipi_aciklamasi()
        monkeypatch.setenv(ks.ISTEM_ORTAM_DEGISKENI, "1")
        aciklama = ks.istem_kipi_aciklamasi()
        assert "AÇIK" in aciklama and ks.ISTEM_ORTAM_DEGISKENI in aciklama

    def test_hazirla_kipi_gunluge_yazar(self, tmp_path, monkeypatch, caplog):
        monkeypatch.setenv(ks.ISTEM_ORTAM_DEGISKENI, "1")
        (tmp_path / ks.SOZLUK_DOSYA_ADI).write_text("Wärmepumpe\tısı pompası\n",
                                                    encoding="utf-8")
        with caplog.at_level(logging.INFO, logger="latex_pipeline.kitap_sozlugu"):
            ks.kitap_sozlugu_hazirla("Text.", "de", tmp_path)
        assert any("Kitap sözlüğü kipi: istem AÇIK" in r.getMessage()
                   for r in caplog.records)

    def test_ilk_istem_bloku_bicimi_bir_kez_yazar(self, caplog):
        s = KitapSozlugu(ISI.girdiler, "de", istem_acik=True)
        with caplog.at_level(logging.INFO, logger="latex_pipeline.kitap_sozlugu"):
            s.istem_bloku(CUMLE_DE, profil="hymt2")
            s.istem_bloku(CUMLE_DE, profil="hymt2")
        satirlar = [r.getMessage() for r in caplog.records
                    if "terim bloğu" in r.getMessage()]
        assert len(satirlar) == 1 and "hymt2" in satirlar[0], satirlar


# ===========================================================================
# Kalem 3b — boru hattı: sözlük-önce sırası (sahte Ollama)
# ===========================================================================

A5_P1 = "Die Wärmepumpe entzieht der Umgebungsluft auch im Winter Energie."
A5_P2 = "Eine gute Wärmepumpe arbeitet mit einem hohen Wirkungsgrad."
A5_P3 = "Der Wirkungsgrad der Wärmepumpe sinkt bei großer Kälte."
A5_P4 = "Ohne Wartung verliert jede Wärmepumpe an Wirkungsgrad."
A5_KITAP_DE = ("\\chapter{Heiztechnik}\n\n"
               + "\n\n".join([A5_P1, A5_P2, A5_P3, A5_P4]) + "\n")
A5_CEVIRI = {
    "Wärmepumpe": "ısı pompası",
    "Wirkungsgrad": "verim",
    A5_P1: "Isı pompası kışın da çevre havasından enerji çeker.",
    A5_P2: "İyi bir ısı pompası yüksek verimle çalışır.",
    A5_P3: "Isı pompasının verimi büyük soğukta düşer.",
    A5_P4: "Bakımsız her ısı pompası verim kaybeder.",
    "Heiztechnik": "Isıtma tekniği",
}


def _a5_yanit(text: str) -> str:
    return "\n\n".join(A5_CEVIRI.get(p.strip(), "Kısa bir açıklama cümlesi.")
                       for p in text.split("\n\n"))


def _a5_kos(fake_llm_server, monkeypatch, pipeline_env, ad, **kw):
    srv = fake_llm_server("ollama", models=[OLLAMA_MODEL], reply=_a5_yanit)
    _point_sources(monkeypatch, ollama_url=srv.url)
    out = make_book(pipeline_env, A5_KITAP_DE, ad)
    kod = run_book(out, f"ollama:{OLLAMA_MODEL}", source_lang="de",
                   skip_qc=False, **kw)
    return srv, out, kod


def _icerikler(srv):
    return [b["messages"][-1]["content"] for b in srv.requests_to("/api/chat")]


def _terim_istegi_mi(t: str) -> bool:
    return t.endswith("\n\nWärmepumpe") or t.endswith("\n\nWirkungsgrad")


def _segment_istegi_mi(t: str) -> bool:
    return any(t.endswith(p) for p in (A5_P1, A5_P2, A5_P3, A5_P4))


class TestSozlukOnceBoruHatti:
    def test_istem_acikken_sozluk_ceviriden_once(self, fake_llm_server,
                                                 monkeypatch, pipeline_env):
        monkeypatch.setenv(ks.ISTEM_ORTAM_DEGISKENI, "1")
        srv, out, kod = _a5_kos(fake_llm_server, monkeypatch, pipeline_env,
                                "acik")
        assert kod in (0, 3), kod
        icerik = _icerikler(srv)
        terim = [i for i, t in enumerate(icerik) if _terim_istegi_mi(t)]
        segment = [i for i, t in enumerate(icerik) if _segment_istegi_mi(t)]
        assert terim and segment, icerik[:4]
        # Bütün terim istekleri ilk segment isteğinden ÖNCE.
        assert max(terim) < min(segment), (terim, segment)
        # Segment istemlerinde terim bloğu (sohbet biçimi) var.
        blokta = [icerik[i] for i in segment
                  if icerik[i].startswith(ks.GENEL_TERIM_BASLIGI)]
        assert blokta and any("Wärmepumpe = ısı pompası" in t for t in blokta)
        log = (out / "pipeline.log").read_text(encoding="utf-8")
        assert "Kitap sözlüğü kipi: istem AÇIK" in log
        assert "terim bloğu biçimi genel" in log
        govde = (out / "source" / "book_tr.tex").read_text(encoding="utf-8")
        assert ks.GENEL_TERIM_BASLIGI not in govde

    def test_kapali_kipte_sozluk_ceviriden_sonra(self, fake_llm_server,
                                                  monkeypatch,
                                                  pipeline_env):
        monkeypatch.setenv(ks.ISTEM_ORTAM_DEGISKENI, "0")  # 26 Eki: varsayılan açık
        srv, out, kod = _a5_kos(fake_llm_server, monkeypatch, pipeline_env,
                                "kapali")
        assert kod in (0, 3), kod
        icerik = _icerikler(srv)
        terim = [i for i, t in enumerate(icerik) if _terim_istegi_mi(t)]
        segment = [i for i, t in enumerate(icerik) if _segment_istegi_mi(t)]
        assert terim and segment
        assert min(terim) > max(segment), (terim, segment)
        assert not any(t.startswith(ks.GENEL_TERIM_BASLIGI) for t in icerik)
        log = (out / "pipeline.log").read_text(encoding="utf-8")
        assert "Kitap sözlüğü kipi: istem KAPALI" in log


# ===========================================================================
# Kalem 4 — sözlük bekçisi ve kullanıcı dosyası
# ===========================================================================

def _aday(terim, cumle="Ein Satz.", buyuk=False):
    return TerimAdayi(terim=terim, siklik=3, sozcuk_sayisi=len(terim.split()),
                      ilk_cumle=cumle, buyuk_harfli=buyuk)


class TestKarsilikBekcisi:
    @pytest.mark.parametrize("dil,terim,cikti", [
        ("en", "heat pump", "heat-pump"),               # yankı (tire farkı)
        ("en", "heat pump", "Heat Pump"),               # yankı (harf farkı)
        ("de", "Wärmepumpe", "Warmepumpe"),             # yankı (aksan farkı)
        ("en", "heat pump", "the ısı pompası"),         # kaynak işlev sözcüğü
        ("en", "heat flux", "flux of ısı"),
        ("de", "Wärmepumpe", "die Isı pompası"),
        ("fr", "pompe à chaleur", "la pompe ısı"),
        ("es", "bomba de calor", "la bomba ısı"),
        ("it", "pompa di calore", "il pompa ısı"),
        ("en", "heat pump", "ısı <<LATEX_0>> pompası"),  # yer tutucu
        ("en", "heat pump", "ısı [[FORMÜLA_0]] pompası"),
        ("en", "heat pump", "ısı pompası<|extra_0|>"),   # özel belirteç
        ("en", "heat pump", "<think>ısı pompası"),
        ("en", "heat pump", "heat pump translates to ısı pompası"),  # istem
        ("en", "heat pump", "Reference the following translations:"),
        ("en", "heat pump", "ısı pompası \\textbf{x}"),  # LaTeX komutu
    ])
    def test_gecersiz_karsilik_reddedilir(self, dil, terim, cikti):
        assert ks.karsilik_ayikla(cikti, _aday(terim), baglamli=False,
                                  kaynak_dil=dil) is None
        # bağlamlı istekte son paragraf olarak geldiğinde de
        assert ks.karsilik_ayikla("Bir cümle.\n\n" + cikti, _aday(terim),
                                  baglamli=True, kaynak_dil=dil) is None

    @pytest.mark.parametrize("dil,terim,cikti", [
        ("en", "heat pump", "ısı pompası"),
        ("en", "decade", "on yıl"),          # "on" Türkçe sayı (en "on" değil)
        ("es", "manual", "el kitabı"),       # "el" Türkçe ad (es "el" değil)
        ("en", "heat pump", "ısı pompası (heat pump)"),
    ])
    def test_gecerli_karsilik_kabul(self, dil, terim, cikti):
        assert ks.karsilik_ayikla(cikti, _aday(terim), baglamli=False,
                                  kaynak_dil=dil) == cikti

    def test_ozel_ad_yankisi_kabul_kalir(self):
        # Özel adın karşılığı kendisidir (G2c kararı; verify_terms dokunmaz).
        assert ks.karsilik_ayikla("Carnot", _aday("Carnot", buyuk=True),
                                  baglamli=False) == "Carnot"

    def test_terimleri_cevir_islev_sozcuklu_karsiligi_almaz(self):
        class Cev:
            def translate_batch_raw(self, texts, max_length=512):
                return ["Bir cümle.\n\nder ısı pompası" for _ in texts]
        assert ks.terimleri_cevir([_aday("Wärmepumpe")], Cev(), "de") == []


def _taze_bellek(kok):
    """Yeniden koşu çeviri belleğinden beslenmesin (istekler modele gitsin):
    pipeline_env'in geçici bellek dosyası silinir, koşu boş bellekle başlar."""
    for ad in ("bellek.db", "bellek.db-wal", "bellek.db-shm"):
        (kok / ad).unlink(missing_ok=True)


class TestKullaniciDosyasiEzilmez:
    KULLANICI = ("# kullanıcı düzeltmesi\r\n"
                 "Wärmepumpe\tısı pompası (Wärmepumpe)\tbenim notum\r\n"
                 "Wirkungsgrad\tetkinlik\r\n")

    def test_hazirla_dosyayi_bayt_bayt_korur(self, tmp_path, monkeypatch):
        yol = tmp_path / ks.SOZLUK_DOSYA_ADI
        yol.write_bytes(("\ufeff" + self.KULLANICI).encode("utf-8"))
        once = yol.read_bytes()
        for deger in ("0", "1"):
            monkeypatch.setenv(ks.ISTEM_ORTAM_DEGISKENI, deger)
            s = ks.kitap_sozlugu_hazirla(A5_KITAP_DE, "de", tmp_path,
                                         lambda: pytest.fail("model açılmamalı"))
            assert s.sozluk() == {"Wärmepumpe": "ısı pompası (Wärmepumpe)",
                                  "Wirkungsgrad": "etkinlik"}
        assert yol.read_bytes() == once

    def test_ceviri_surerken_olusan_dosya_ezilmez(self, tmp_path):
        # Kullanıcı (ya da TeX yolu) terim çevirisi sürerken dosyayı koydu:
        # model sözlüğü üzerine YAZILMAZ, kullanıcının dosyası yüklenir.
        yol = tmp_path / ks.SOZLUK_DOSYA_ADI

        class Cev:
            def translate_batch_raw(self, texts, max_length=512):
                if not yol.exists():
                    yol.write_text("Wärmepumpe\tkullanıcının karşılığı\n",
                                   encoding="utf-8")
                return [_a5_yanit(t) for t in texts]

        s = ks.kitap_sozlugu_hazirla(A5_KITAP_DE, "de", tmp_path, Cev)
        assert yol.read_text(encoding="utf-8") == \
            "Wärmepumpe\tkullanıcının karşılığı\n"
        assert s.sozluk() == {"Wärmepumpe": "kullanıcının karşılığı"}

    def test_boru_hatti_yeniden_kosuda_dosyayi_korur(self, fake_llm_server,
                                                      monkeypatch,
                                                      pipeline_env):
        monkeypatch.delenv(ks.ISTEM_ORTAM_DEGISKENI, raising=False)
        srv, out, kod = _a5_kos(fake_llm_server, monkeypatch, pipeline_env,
                                "yeniden")
        assert kod in (0, 3)
        yol = out / ks.SOZLUK_DOSYA_ADI
        yol.write_bytes(self.KULLANICI.encode("utf-8"))
        once = yol.read_bytes()
        for deger in ("0", "1"):
            monkeypatch.setenv(ks.ISTEM_ORTAM_DEGISKENI, deger)
            _taze_bellek(pipeline_env)
            srv.reset_requests()
            kod = run_book(out, f"ollama:{OLLAMA_MODEL}", source_lang="de",
                           skip_qc=False, force_mt=True)
            assert kod in (0, 3)
            assert yol.read_bytes() == once, deger
            # terim çevirisi yeniden İSTENMEDİ (dosya önceliklidir)
            assert not any(_terim_istegi_mi(t) for t in _icerikler(srv))
        # istem açıkken kullanıcının karşılığı isteme girdi
        assert any("Wirkungsgrad = etkinlik" in t for t in _icerikler(srv))


# ===========================================================================
# Kalem 5 — Phase 5.75: kaynak dilde kalmış cümleye terim gömülmez
# ===========================================================================

class TestPhase575KaynakCumlesi:
    S_EN = KitapSozlugu([SozlukGirdisi("focal chord", "odak kirişi"),
                         SozlukGirdisi("heat pump", "ısı pompası")], "en")

    @pytest.mark.parametrize("metin", [
        # 5 Ekim olgusunun yapısı (sentetik cümle): İngilizce kalmış cümlenin
        # sonunda vurgulu terim.
        "The chord through the focus is called the \\textit{focal chord}.",
        "The chord through the focus is called the \\emph{focal chord}.",
        "The chord through the focus is called the focal chord.",
        "A heat pump moves energy from the cold side to the warm side.",
    ])
    def test_ingilizce_cumleye_dokunulmaz(self, metin):
        assert self.S_EN.verify_terms(metin) == metin
        assert self.S_EN.son_verify_sayisi == 0

    def test_turkce_cumlede_yine_degistirilir(self):
        metin = "Odaktan geçen kirişe \\textit{focal chord} denir ve önemlidir."
        out = self.S_EN.verify_terms(metin)
        assert "odak kirişi" in out and "focal chord" not in out

    def test_karisik_paragrafta_yalniz_turkce_cumle(self):
        metin = ("The chord through the focus is called the focal chord. "
                 "Bu kitapta focal chord her bölümde kullanılır ve önemlidir.")
        out = self.S_EN.verify_terms(metin)
        assert out.startswith("The chord through the focus is called the "
                              "focal chord. ")
        assert out.endswith("Bu kitapta odak kirişi her bölümde kullanılır ve "
                            "önemlidir.")

    @pytest.mark.parametrize("dil,terim,hedef,metin", [
        ("de", "Wärmepumpe", "ısı pompası",
         "Diese Maschine nennt man eine \\textit{Wärmepumpe}."),
        ("fr", "pompe à chaleur", "ısı pompası",
         "Cette machine est appelée une \\textit{pompe à chaleur}."),
        ("es", "bomba de calor", "ısı pompası",
         "Esta máquina se llama una \\textit{bomba de calor}."),
        ("it", "pompa di calore", "ısı pompası",
         "Questa macchina si chiama una \\textit{pompa di calore}."),
        ("ru", "тепловой насос", "ısı pompası",
         "Эта машина называется \\textit{тепловой насос}."),
    ])
    def test_alti_dilde_kaynak_cumlesine_dokunulmaz(self, dil, terim, hedef,
                                                    metin):
        s = KitapSozlugu([SozlukGirdisi(terim, hedef)], dil)
        assert s.verify_terms(metin) == metin
