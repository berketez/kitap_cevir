"""B3 (11 Kasım 2026): kesinti, devam, iptal ve sözlük onayı — uçtan uca.

``translate_book.py`` gerçek süreç olarak koşar; model yerine sahte Ollama
sunucusu yanıt verir (tests/fakes/b3_sahte_kosu.py). Model yüklenmez, gerçek
sunucuya gidilmez; çeviri belleği ve ayarlar geçici veri kökündedir.

Kırmızı kanıtlar (düzeltmeden önce, RAPOR.md kalem 1-4):
- kesintisiz koşudan sonra bellekte 0 kayıt; kesilen koşu yeniden
  başlayınca 24 segmentin 24'ü modele yeniden gitti;
- sözlük kurulumu kesilince bütün terimler yeniden soruldu;
- --resume başka modelle verildiğinde öteki modelin çevirisi sürdürülüyordu
  (çeviriler karışırdı); --bastan ve --sozluk-hazirla yoktu.

Metinler sentetiktir.
"""

from __future__ import annotations

import inspect
import json
import os
import signal
import sqlite3
import time

import pytest

import translate_book as tb
from tests.fakes.b3_sahte_kosu import SahteKosu

pytestmark = pytest.mark.sahte_sunucu

PARAGRAF = 24
# Alt parti (toplu iş) boyutu: sahte koşuda LatexTranslator 8'li gönderir.
ALT_PARTI = 8
# Kesme anı: ilk alt parti bitmiş, ikincisi yarıda.
KESME_SEGMENT = ALT_PARTI + 3
# Yavaş sahte model: segment başına bekleme (sn); kesme anını yakalamaya yeter.
SEGMENT_GECIKMESI = 0.12
# Arayüzün iptal sözü (ui/runner.CANCEL_GRACE_SEC) ile aynı üst sınır.
IPTAL_UST_SINIR_SN = 10


def _devam_kayitlari(k: SahteKosu) -> int:
    if not k.bellek_yolu.exists():
        return 0
    con = sqlite3.connect(f"file:{k.bellek_yolu}?mode=ro", uri=True)
    try:
        return int(con.execute("SELECT COUNT(*) FROM devam_kayitlari").fetchone()[0])
    except sqlite3.OperationalError:
        return 0
    finally:
        con.close()


def _yarim_dosyalar(k: SahteKosu) -> list:
    return sorted(p.name for p in k.cikti.rglob("*" + tb.ATOMIK_GECICI_EKI))


def _alt_parti_yamasi_var() -> bool:
    """B1'in dosyasına önerilen yama (B3/oneri.patch) uygulandı mı?"""
    from latex_pipeline.translator import LatexTranslator
    return "on_batch" in inspect.signature(LatexTranslator._batch_mt_call).parameters


@pytest.fixture
def kosu(tmp_path):
    with SahteKosu(tmp_path, paragraf=PARAGRAF, gecikme=0.0) as k:
        yield k


def _kes(k: SahteKosu, sinyal, *ek, segment: int = KESME_SEGMENT) -> int:
    k.sunucu.set_delay("/api/chat", SEGMENT_GECIKMESI)
    p = k.baslat(*ek)
    assert k.bekle(lambda: k.yanit.sayi("segment") >= segment, 120), k.log()[-2000:]
    os.killpg(p.pid, sinyal)
    rc = p.wait(15)
    # Uçuştaki isteğin sahte yanıtı gecikmeden sonra kaydedilir: sayaçlar
    # sıfırlanmadan önce sunucu boşalsın.
    k.bekle(lambda: k.sunucu._active == 0, 5)
    return rc


# ---------------------------------------------------------------------------
# Kalem 1: kesinti ve devam
# ---------------------------------------------------------------------------
class TestKesintiDevam:
    @pytest.mark.parametrize("sinyal,devam_bayragi", [
        (signal.SIGTERM, ()), (signal.SIGKILL, ("--resume",))])
    def test_ikinci_kosuda_yalniz_kalan_parcalar_modele_gider(
            self, kosu, sinyal, devam_bayragi):
        cikarim = kosu.cikti / "full_book.md"
        cikarim_mtime = cikarim.stat().st_mtime_ns
        rc = _kes(kosu, sinyal, "--skip-qc")
        assert rc == -sinyal
        assert _yarim_dosyalar(kosu) == []
        # Sözlük-önce: sözlük çeviriden önce yazıldı; kesinti onu etkilemez.
        assert kosu.sozluk_yolu.is_file()
        durum = tb.kosu_durumu_oku(kosu.cikti)
        assert durum["phase"] == tb.KOSU_FAZ_CEVIRI and durum["engine"] == kosu.motor
        bitmis = _devam_kayitlari(kosu)

        kosu.yanit.sifirla()
        assert kosu.calistir("--skip-qc", *devam_bayragi) == 0, kosu.log()[-3000:]
        # Sayaçla kanıt: modele giden farklı parça = toplam - bellekteki.
        assert kosu.yanit.farkli("segment") == PARAGRAF - bitmis
        assert kosu.yanit.sayi("sozluk") == 0          # sözlük yeniden kurulmadı
        assert cikarim.stat().st_mtime_ns == cikarim_mtime   # çıkarım yeniden kullanıldı
        ceviri = kosu.ceviri_yolu.read_text(encoding="utf-8")
        assert "<<" not in ceviri
        assert ceviri.count("kaydeder") == PARAGRAF   # kayıpsız: her paragraf çevrildi
        assert tb.kosu_durumu_oku(kosu.cikti)["phase"] == tb.KOSU_FAZ_BITTI

    @pytest.mark.xfail(not _alt_parti_yamasi_var(), strict=True,
                       reason="B1 dosyası: alt parti başına bellek kaydı "
                              "(B3/oneri.patch) uygulanmadı; bellek yalnız "
                              "toplu geçiş bitince yazılıyor")
    def test_biten_alt_parti_kesintiden_once_bellekte(self, kosu):
        assert _kes(kosu, signal.SIGKILL, "--skip-qc") == -signal.SIGKILL
        assert _devam_kayitlari(kosu) >= ALT_PARTI

    def test_bitmis_kosu_yeniden_modele_gitmez(self, kosu):
        assert kosu.calistir("--skip-qc") == 0
        kosu.yanit.sifirla()
        assert kosu.calistir("--skip-qc") == 0
        assert kosu.yanit.farkli("segment") == 0 and kosu.yanit.sayi("sozluk") == 0

    def test_bastan_bellegi_okumaz(self, kosu):
        assert kosu.calistir("--skip-qc") == 0
        kosu.yanit.sifirla()
        assert kosu.calistir("--skip-qc", "--bastan") == 0
        assert kosu.yanit.farkli("segment") == PARAGRAF
        assert kosu.yanit.sayi("sozluk") == 0          # sözlük korunur
        assert "BAŞTAN ÇEVİRİ" in kosu.pipeline_log()

    def test_resume_ve_bastan_birlikte_reddedilir(self, kosu):
        assert kosu.calistir("--resume", "--bastan") == 1
        assert "aynı anda kullanılamaz" in kosu.log()
        assert kosu.yanit.sayi() == 0


class TestMotorDegisimi:
    """Ek 1 (tak-çıkar): yarım ya da bitmiş iş başka modelle sürdürülmez."""

    def _ikinci_model(self, k: SahteKosu, ad: str = "baska") -> str:
        k.sunucu.set_models([k.model, ad])
        return f"ollama:{ad}"

    def test_bitmis_ceviri_baska_modelle_resume_durur(self, kosu):
        assert kosu.calistir("--skip-qc") == 0
        once = kosu.ceviri_yolu.read_bytes()
        diger = self._ikinci_model(kosu)
        kosu.yanit.sifirla()
        rc = kosu.calistir("--skip-qc", "--resume", "--mt-engine", diger)
        assert rc == tb.EXIT_RESUME_ENGINE_MISMATCH
        assert kosu.yanit.sayi() == 0
        assert kosu.ceviri_yolu.read_bytes() == once
        assert "DEVAM EDİLEMEDİ" in kosu.pipeline_log()

    def test_yarim_kosu_baska_modelle_resume_durur(self, kosu):
        assert _kes(kosu, signal.SIGKILL, "--skip-qc") == -signal.SIGKILL
        diger = self._ikinci_model(kosu)
        kosu.sunucu.set_delay("/api/chat", 0.0)
        kosu.yanit.sifirla()
        assert (kosu.calistir("--skip-qc", "--resume", "--mt-engine", diger)
                == tb.EXIT_RESUME_ENGINE_MISMATCH)
        assert kosu.yanit.sayi("segment") == 0

    def test_baska_model_bastan_cevirir_ve_karismaz(self, kosu):
        assert kosu.calistir("--skip-qc") == 0
        diger = self._ikinci_model(kosu)
        kosu.yanit.sifirla()
        # --resume olmadan: öteki modelin belleği (havuzu) kullanılmaz.
        assert kosu.calistir("--skip-qc", "--mt-engine", diger) == 0
        assert kosu.yanit.farkli("segment") == PARAGRAF
        kunye = json.loads((kosu.cikti / "source" / tb.MT_NOTICE_INFO_NAME)
                           .read_text(encoding="utf-8"))
        assert kunye["engine"] == diger
        assert tb.kosu_durumu_oku(kosu.cikti)["engine"] == diger


# ---------------------------------------------------------------------------
# Kalem 2: iptal en çok 10 sn (arayüzün gerçek iptal yolu: Run.cancel)
# ---------------------------------------------------------------------------
class TestIptal:
    @pytest.mark.parametrize("asama", ["sozluk", "ceviri", "kalite"])
    def test_iptal_sunucu_yanitini_beklemez(self, kosu, monkeypatch, asama):
        from ui import runner

        if asama == "ceviri":
            kosu.sozluk_yolu.write_text("orbital resonance\työrüngesel çınlama\n",
                                        encoding="utf-8")
        ek = ["--skip-qc"]
        if asama == "kalite":
            assert kosu.calistir() in (0, 3), kosu.log()[-2000:]
            ek = ["--resume"]
        # Uzun yanıt: istek iptal anında uçuşta.
        kosu.sunucu.set_delay("/api/chat", 60.0)
        monkeypatch.setenv("KITAPCEVIR_VERI_KOKU", str(kosu.veri))
        run = runner.Run("translate", kosu.komut(*ek))
        run.start()
        try:
            if asama == "kalite":
                assert kosu.bekle(lambda: "Phase 5.5" in kosu.pipeline_log()
                                  .rsplit("RESUME", 1)[-1], 60)
            else:
                assert kosu.bekle(lambda: kosu.sunucu._active >= 1, 60)
            t0 = time.monotonic()
            run.cancel()
            sure = time.monotonic() - t0
        finally:
            if run.running:
                os.killpg(run.pid, signal.SIGKILL)
        assert run.cancelled and run.returncode is not None
        assert sure < IPTAL_UST_SINIR_SN, sure
        with pytest.raises(ProcessLookupError):
            os.killpg(run.pid, 0)                     # süreç grubunda kimse kalmadı
        assert run.event_path is not None and not run.event_path.parent.exists()
        assert _yarim_dosyalar(kosu) == []


# ---------------------------------------------------------------------------
# Kalem 4: sözlük onayı (her motor biçiminde aynı)
# ---------------------------------------------------------------------------
class TestSozlukOnayi:
    @pytest.mark.parametrize("model", ["sahte", "hy-mt2-7b"])
    def test_hazirla_duzenle_cevir(self, tmp_path, model):
        with SahteKosu(tmp_path, paragraf=PARAGRAF, gecikme=0.0, model=model) as k:
            assert k.calistir("--sozluk-hazirla") == 0, k.log()[-2000:]
            assert k.yanit.sayi("segment") == 0          # yalnız terimler
            assert k.sozluk_yolu.is_file()
            assert tb.kosu_durumu_oku(k.cikti) is None   # çeviri işi sayılmaz
            satirlar = k.sozluk_yolu.read_text(encoding="utf-8").splitlines()
            terim, eski = satirlar[0].split("\t")[:2]
            yeni = "elle düzeltilmiş karşılık"
            satirlar[0] = f"{terim}\t{yeni}"
            k.sozluk_yolu.write_text("\n".join(satirlar) + "\n", encoding="utf-8")
            duzenlenmis = k.sozluk_yolu.read_bytes()

            k.yanit.sifirla()
            assert k.calistir("--skip-qc") == 0, k.log()[-2000:]
            assert k.yanit.sayi("sozluk") == 0
            assert k.sozluk_yolu.read_bytes() == duzenlenmis   # ezilmedi
            talimatlar = k.yanit.talimatlar(terim)
            assert talimatlar, "terimi taşıyan parça modele gitmedi"
            assert all(yeni in t for t in talimatlar), talimatlar[0]
            assert not any(f" {eski}\n" in t + "\n" for t in talimatlar
                           if eski != yeni)

    def test_sozluk_kurulumu_kesilince_ara_kayittan_surer(self, kosu):
        kosu.sunucu.set_delay("/api/chat", SEGMENT_GECIKMESI)
        p = kosu.baslat("--sozluk-hazirla")
        # İlk parti (8 terim) bitti, ikinci parti yarıda
        assert kosu.bekle(lambda: kosu.yanit.sayi("sozluk") >= ALT_PARTI + 2, 60)
        os.killpg(p.pid, signal.SIGKILL)
        p.wait(15)
        kosu.bekle(lambda: kosu.sunucu._active == 0, 5)
        assert not kosu.sozluk_yolu.exists()
        ara = kosu.cikti / ("glossary_shared.tsv" + ".yarim")
        assert ara.is_file()
        ara_terimler = [s.split("\t")[0] for s in ara.read_text(encoding="utf-8")
                        .splitlines() if s and not s.startswith("#")]
        assert len(ara_terimler) >= ALT_PARTI
        kosu.sunucu.set_delay("/api/chat", 0.0)
        kosu.yanit.sifirla()
        assert kosu.calistir("--sozluk-hazirla") == 0
        soruldu = {c[2].rsplit("\n\n", 1)[-1] for c in kosu.yanit.cagrilar
                   if c[0] == "sozluk"}
        assert soruldu, "kalan terimler sorulmadı"
        assert not soruldu & set(ara_terimler)          # bitmişler modele gitmedi
        sozluk = kosu.sozluk_yolu.read_text(encoding="utf-8")
        assert all(f"{t}\t" in sozluk for t in ara_terimler)
        assert not ara.exists()
        assert "önceki kurulumdan alındı" in kosu.pipeline_log()

    def test_baska_kaynagin_dokunulmamis_sozlugu_yeniden_kurulur(self, kosu):
        from latex_pipeline import kitap_sozlugu as ks

        assert kosu.calistir("--sozluk-hazirla") == 0
        kimlik = ks.sozluk_kimligi_oku(kosu.cikti)
        kimlik["kaynak_kimligi"] = "baska-kaynak"
        (kosu.cikti / ks.SOZLUK_KIMLIK_ADI).write_text(json.dumps(kimlik),
                                                      encoding="utf-8")
        kosu.yanit.sifirla()
        assert kosu.calistir("--sozluk-hazirla") == 0
        assert kosu.yanit.sayi("sozluk") > 0               # yeniden kuruldu
        assert (kosu.cikti / ks.ONCEKI_SOZLUK_ADI).is_file()

    def test_baska_kaynagin_duzenlenmis_sozlugu_ezilmez_uyarilir(self, kosu):
        from latex_pipeline import kitap_sozlugu as ks

        assert kosu.calistir("--sozluk-hazirla") == 0
        kimlik = ks.sozluk_kimligi_oku(kosu.cikti)
        kimlik["kaynak_kimligi"] = "baska-kaynak"
        (kosu.cikti / ks.SOZLUK_KIMLIK_ADI).write_text(json.dumps(kimlik),
                                                      encoding="utf-8")
        with open(kosu.sozluk_yolu, "a", encoding="utf-8") as f:
            f.write("dark belt\tkara kuşak\n")
        once = kosu.sozluk_yolu.read_bytes()
        kosu.yanit.sifirla()
        assert kosu.calistir("--sozluk-hazirla") == 0
        assert kosu.yanit.sayi("sozluk") == 0
        assert kosu.sozluk_yolu.read_bytes() == once
        assert "başka bir kaynak dosya için hazırlanmış ve elle düzenlenmiş" \
            in kosu.pipeline_log()
