"""B3 (11 Kasım 2026): arayüzde kaldığı yerden devam, baştan çevir, kitap
sözlüğü onayı (hazırla -> düzenle -> çevir), terim ilerlemesi ve etiketler.

Yalıtım test_ui_model_secici_20260925 düzeninde: keşif ve son kontrol sahte,
CLI koşturulmaz (Run.start komutu kaydeder), çıktı klasörleri tmp_path'te.
Durum dosyaları (koşu kaydı, künye, sözlük) translate_book'un kendi
yazıcılarıyla yazılır: arayüzün kararı GERÇEK dosya durumundan sınanır.
Metinler ve modeller sentetik test verisidir.
"""

from __future__ import annotations

import ast
import functools
import re
import sys
import tempfile
import time
from pathlib import Path
from types import SimpleNamespace

import pytest
import streamlit
from streamlit.testing.v1 import AppTest

import core.memory
import translate_book as tb
from core.events import classify
from core.mt_engines.contracts import (
    MSG_SOURCE_COUNT_MODELS,
    DiscoveredModel,
    DiscoveryReport,
    EngineCheck,
    SourceStatus,
)
from latex_pipeline import kitap_sozlugu as ks
from ui import branding, runner
from ui.runner import PROJECT_ROOT, Run

APP = PROJECT_ROOT / "app.py"
B3_APP_SURE_SN = 60
B3_KITAP_DOSYASI = "B3 Sentetik Kitap.pdf"
B3_OLLAMA_ADRESI = "http://127.0.0.1:11434"


def _model(engine_id: str, label: str) -> DiscoveredModel:
    return DiscoveredModel(engine_id=engine_id, label=label, source="ollama",
                           backend="ollama", format_guess="chat", usable=True,
                           reason="", size_bytes=5_000_000_000, detail="",
                           reasoning=False)


MODEL_A = _model("ollama:model-a", "model-a")
MODEL_B = _model("ollama:model-b", "model-b")
OLLAMA_UP = SourceStatus("ollama", "Ollama", True, MSG_SOURCE_COUNT_MODELS.format(n=2),
                         B3_OLLAMA_ADRESI)


class _StubMemory:
    def __init__(self, *args, **kwargs):
        pass

    def get_stats(self):
        return {"total_entries": 0, "confirmed_entries": 0}

    def find_similar(self, *args, **kwargs):
        return []

    def close(self):
        pass


@pytest.fixture
def env(monkeypatch, tmp_path, mt_isolation):
    root = tmp_path / "proje"
    (root / "output").mkdir(parents=True)
    monkeypatch.setattr(runner, "PROJECT_ROOT", root)
    store: dict = {}

    def cache_resource(func=None, **_options):
        if func is None:
            return cache_resource

        @functools.wraps(func)
        def cached(*args, **kwargs):
            if func.__name__ not in store:
                store[func.__name__] = func(*args, **kwargs)
            return store[func.__name__]

        return cached

    monkeypatch.setattr(streamlit, "cache_resource", cache_resource)
    monkeypatch.setattr(core.memory, "TranslationMemory", _StubMemory)
    monkeypatch.setattr(runner, "memory_db_path", lambda: tmp_path / "bellek_yok.db")
    monkeypatch.setattr(runner, "platform_problem", lambda: None)
    temp_root = tmp_path / "gecici"
    temp_root.mkdir()
    monkeypatch.setattr(tempfile, "tempdir", str(temp_root))
    report = DiscoveryReport(models=(MODEL_A, MODEL_B), sources=(OLLAMA_UP,),
                             scanned_at=time.time())
    monkeypatch.setattr(runner, "discover_models", lambda: report)
    monkeypatch.setattr(runner, "engine_check",
                        lambda engine_id: EngineCheck(engine_id, True, engine_id))
    started: list = []

    def fake_start(self):
        started.append(list(self.command))
        self.started_at = time.time()
        self._process = SimpleNamespace(poll=lambda: None, pid=-1)

    monkeypatch.setattr(runner.Run, "start", fake_start)
    assert runner.save_engine_choice(MODEL_A.engine_id)
    import fitz

    book = tmp_path / B3_KITAP_DOSYASI
    with fitz.open() as doc:
        doc.new_page()
        doc.save(str(book))
    store["_job"] = {"book": book, "upload_key": (book.name, book.stat().st_size),
                     "run": None, "run_book": None, "run_name": None, "name": None}
    out = runner.tex_files(book).output_dir
    out.mkdir(parents=True)
    return SimpleNamespace(store=store, started=started, book=book, out=out)


def _run_app() -> AppTest:
    at = AppTest.from_file(str(APP), default_timeout=B3_APP_SURE_SN)
    at.run()
    assert not at.exception, at.exception
    return at


def _buttons(at: AppTest) -> dict:
    return {b.key: b for b in at.button}


def _captions(at: AppTest) -> list:
    return [c.value for c in at.caption]


def _yarim_kosu(out: Path, engine: str, phase: str = tb.KOSU_FAZ_CEVIRI) -> None:
    (out / "checkpoints").mkdir(parents=True, exist_ok=True)
    tb._kosu_durumu_yaz(out, engine=engine, body_sha1="x", phase=phase)


def _bitmis_ceviri(out: Path, engine: str) -> None:
    (out / "source").mkdir(parents=True, exist_ok=True)
    (out / "source" / "translated_body.tex").write_text(
        "Türkçe çeviri gövdesi. " * 20, encoding="utf-8")
    tb._write_mt_notice_info(out / "source", engine, "en",
                             __import__("logging").getLogger("test"))


# ---------------------------------------------------------------------------
# runner: komut kipleri ve devam durumu (gerçek dosyalardan)
# ---------------------------------------------------------------------------
class TestRunner:
    BOOK = Path("/kitaplar/a.pdf")

    @pytest.mark.parametrize("mode, flag", [
        (runner.MODE_RESUME, "--resume"), (runner.MODE_RESTART, "--bastan"),
        (runner.MODE_GLOSSARY, "--sozluk-hazirla")])
    def test_kip_bayragi(self, mode, flag):
        command = runner.translate_command(self.BOOK, engine=MODEL_A.engine_id, mode=mode)
        assert command[-1] == flag
        assert runner.translate_command(self.BOOK)[-1] == str(self.BOOK)

    def test_bilinmeyen_kip(self):
        with pytest.raises(ValueError):
            runner.translate_command(self.BOOK, mode="uydurma")

    def test_cikis_kodu_esit(self):
        assert runner.EXIT_RESUME_ENGINE_MISMATCH == tb.EXIT_RESUME_ENGINE_MISMATCH == 6

    def test_kayit_yoksa_yarim_is_yok(self, env):
        assert runner.resume_state(env.book, None, MODEL_A.engine_id) == runner.NO_RESUME

    def test_yarim_ceviri_ayni_model(self, env):
        _yarim_kosu(env.out, MODEL_A.engine_id)
        state = runner.resume_state(env.book, None, MODEL_A.engine_id)
        assert state.interrupted and state.can_resume
        assert state.phase == tb.KOSU_FAZ_CEVIRI and state.engine == MODEL_A.engine_id
        assert runner.format_stamp(state.updated)

    def test_yarim_ceviri_baska_model(self, env):
        _yarim_kosu(env.out, MODEL_A.engine_id)
        state = runner.resume_state(env.book, None, MODEL_B.engine_id)
        assert state.interrupted and not state.can_resume
        assert state.engine == MODEL_A.engine_id

    def test_bitmis_ceviriye_kunyedeki_model_esas(self, env):
        _yarim_kosu(env.out, MODEL_B.engine_id, phase=tb.KOSU_FAZ_KALITE)
        _bitmis_ceviri(env.out, MODEL_A.engine_id)
        state = runner.resume_state(env.book, None, MODEL_B.engine_id)
        assert not state.can_resume and state.engine == MODEL_A.engine_id

    def test_bitmis_kosu_yarim_sayilmaz(self, env):
        _yarim_kosu(env.out, MODEL_A.engine_id, phase=tb.KOSU_FAZ_BITTI)
        assert not runner.resume_state(env.book, None, MODEL_A.engine_id).interrupted

    def test_bicimsiz_an_bos(self):
        assert runner.format_stamp("yok") == "" and runner.format_stamp(None) == ""


class TestSozlukKaydi:
    def test_dogrulama_hatalari_dosyaya_dokunmaz(self, env):
        yol = runner.glossary_path(env.book)
        yol.write_text("orbit\työrünge\n", encoding="utf-8")
        hatalar = runner.save_glossary(env.book, None, [
            ("orbit", "yörünge", ""), ("Orbit", "yörünge 2", ""), ("", "boş", ""),
            ("comet", "", "")])
        assert len(hatalar) == 3
        assert yol.read_text(encoding="utf-8") == "orbit\työrünge\n"

    def test_degistir_sil_ekle_kaydet(self, env):
        yol = runner.glossary_path(env.book)
        yol.write_text("orbit\työrünge\ncomet\tkuyrukluyıldız\n", encoding="utf-8")
        hatalar = runner.save_glossary(env.book, None, [
            ("orbit", "yörünge yolu", "elle"), (None, None, None),
            ("dark belt", "kara\tkuşak", "")])
        assert hatalar == []
        assert yol.read_text(encoding="utf-8") == (
            "orbit\työrünge yolu\telle\ndark belt\tkara kuşak\n")
        assert ks.tsv_oku(yol)[1].hedef == "kara kuşak"
        assert not list(env.out.glob("*.yaziliyor"))

    def test_kaydedilen_sozluk_duzenlenmis_sayilir(self, env):
        yol = runner.glossary_path(env.book)
        yol.write_text("orbit\työrünge\n", encoding="utf-8")
        ks.sozluk_kimligi_yaz(env.out, "kaynak-1", olusturan=ks.OLUSTURAN_MODEL)
        assert not ks.sozluk_kimligini_denetle(env.out, "kaynak-1").duzenlenmis
        assert runner.save_glossary(env.book, None, [("orbit", "yörünge yolu", "")]) == []
        durum = ks.sozluk_kimligini_denetle(env.out, "kaynak-2")
        assert durum.duzenlenmis and durum.baska_kaynak and not durum.kenara_al

    def test_cikarim_kimlik_dosyasi_adi_esit(self):
        assert tb.EXTRACTION_INFO_NAME in ks.CIKARIM_KIMLIK_DOSYALARI


# ---------------------------------------------------------------------------
# Arayüz (AppTest)
# ---------------------------------------------------------------------------
class TestModelKarti:
    def test_yarim_is_yoksa_cevir(self, env):
        at = _run_app()
        buttons = _buttons(at)
        assert "model_translate" in buttons and "model_resume" not in buttons
        assert buttons["model_translate"].label == branding.TRANSLATE_BUTTON

    def test_yarim_iste_iki_secenek_ve_komutlar(self, env):
        _yarim_kosu(env.out, MODEL_A.engine_id)
        at = _run_app()
        buttons = _buttons(at)
        assert "model_translate" not in buttons
        assert not buttons["model_resume"].disabled
        assert buttons["model_resume"].label == branding.RESUME_BUTTON
        assert any(c.startswith("Bu kitabın çevirisi yarıda kalmış (model-a, ")
                   for c in _captions(at))
        buttons["model_resume"].click().run()
        assert env.started[-1][-1] == "--resume"
        assert MODEL_A.engine_id in env.started[-1]

    def test_kalite_asamasinda_kalan_is_notu(self, env):
        _yarim_kosu(env.out, MODEL_A.engine_id, phase=tb.KOSU_FAZ_KALITE)
        _bitmis_ceviri(env.out, MODEL_A.engine_id)
        at = _run_app()
        notlar = [c for c in _captions(at) if c.startswith("Bu kitabın çevirisi bitmiş")]
        assert notlar and notlar[0].startswith(
            "Bu kitabın çevirisi bitmiş; kalite denetimi ve dizgi yarıda kalmış (model-a, ")
        assert not _buttons(at)["model_resume"].disabled

    def test_bastan_cevir_komutu(self, env):
        _yarim_kosu(env.out, MODEL_A.engine_id)
        at = _run_app()
        _buttons(at)["model_restart"].click().run()
        assert env.started[-1][-1] == "--bastan"

    def test_baska_modelin_yarim_isi_devam_kapali(self, env):
        _yarim_kosu(env.out, MODEL_B.engine_id)
        at = _run_app()
        buttons = _buttons(at)
        assert buttons["model_resume"].disabled
        assert not buttons["model_restart"].disabled
        assert branding.RESUME_OTHER_MODEL_NOTE.format(
            previous="model-b", selected="model-a") in _captions(at)

    def test_sozlugu_hazirla_komutu_ve_is_turu(self, env):
        at = _run_app()
        _buttons(at)["model_glossary"].click().run()
        assert env.started[-1][-1] == "--sozluk-hazirla"
        assert env.store["_job"]["run"].kind == "glossary"

    def test_sozluk_hazirsa_not(self, env):
        runner.glossary_path(env.book).write_text("orbit\työrünge\n", encoding="utf-8")
        at = _run_app()
        assert branding.GLOSSARY_READY_NOTE.format(
            count=1, tab=branding.quoted(branding.TERMS_TAB)) in _captions(at)


def _finished(kind: str, code: int, env) -> Run:
    run = Run(kind, [sys.executable, "-c", "pass"])
    run.started_at = time.time() - 5
    run.finished_at = time.time()
    run.returncode = code
    env.store["_job"].update(run=run, run_book=env.book, run_name=None)
    return run


class TestSonuc:
    def test_sozluk_isi_basarili(self, env):
        runner.glossary_path(env.book).write_text("a\tb\nc\td\n", encoding="utf-8")
        _finished("glossary", 0, env)
        at = _run_app()
        assert branding.GLOSSARY_DONE_MESSAGE.format(
            count=2, tab=branding.quoted(branding.TERMS_TAB)) in [s.value for s in at.success]

    def test_sozluk_isi_terim_yok(self, env):
        _finished("glossary", 0, env)
        at = _run_app()
        assert branding.GLOSSARY_EMPTY_MESSAGE in [i.value for i in at.info]

    def test_sozluk_isi_basarisiz(self, env):
        _finished("glossary", 1, env)
        at = _run_app()
        assert any(e.value.startswith(branding.GLOSSARY_FAILED_MESSAGE) for e in at.error)

    def test_motor_uyusmazligi_iletisi(self, env):
        _finished("translate", tb.EXIT_RESUME_ENGINE_MISMATCH, env)
        at = _run_app()
        assert branding.RESUME_ENGINE_MISMATCH_MESSAGE in [e.value for e in at.error]


class TestTerimlerSekmesi:
    def _editor(self, monkeypatch, rows):
        seen = {}

        def fake_editor(data, **kwargs):
            seen["data"] = list(data)
            seen["kwargs"] = kwargs
            return rows if rows is not None else data

        monkeypatch.setattr(streamlit, "data_editor", fake_editor)
        return seen

    def test_duzenleyici_tum_satirlari_notla_verir(self, env, monkeypatch):
        runner.glossary_path(env.book).write_text(
            "orbit\työrünge\tnot bir\ncomet\tkuyrukluyıldız\n", encoding="utf-8")
        seen = self._editor(monkeypatch, None)
        _run_app()
        assert seen["kwargs"]["num_rows"] == "dynamic"
        assert seen["data"][0] == {branding.TERMS_COLUMN_SOURCE: "orbit",
                                   branding.TERMS_COLUMN_TARGET: "yörünge",
                                   branding.TERMS_COLUMN_NOTE: "not bir"}

    def test_kaydet_dosyayi_yazar(self, env, monkeypatch):
        yol = runner.glossary_path(env.book)
        yol.write_text("orbit\työrünge\ncomet\tkuyrukluyıldız\n", encoding="utf-8")
        S, T, N = (branding.TERMS_COLUMN_SOURCE, branding.TERMS_COLUMN_TARGET,
                   branding.TERMS_COLUMN_NOTE)
        self._editor(monkeypatch, [{S: "orbit", T: "yörünge yolu", N: ""},
                                   {S: "dark belt", T: "kara kuşak", N: None}])
        at = _run_app()
        at.button(key="terms_save").click().run()
        assert not at.exception
        assert yol.read_text(encoding="utf-8") == "orbit\työrünge yolu\ndark belt\tkara kuşak\n"
        assert branding.TERMS_SAVED_MESSAGE.format(count=2) in [s.value for s in at.success]

    def test_hatali_duzenleme_kaydedilmez(self, env, monkeypatch):
        yol = runner.glossary_path(env.book)
        yol.write_text("orbit\työrünge\n", encoding="utf-8")
        S, T = branding.TERMS_COLUMN_SOURCE, branding.TERMS_COLUMN_TARGET
        self._editor(monkeypatch, [{S: "orbit", T: ""}])
        at = _run_app()
        at.button(key="terms_save").click().run()
        assert yol.read_text(encoding="utf-8") == "orbit\työrünge\n"
        assert ks.DOGRULAMA_BOS_HEDEF.format(satir=1, kaynak="orbit") in [
            e.value for e in at.error]

    def test_is_surerken_duzenlenmez(self, env, monkeypatch):
        runner.glossary_path(env.book).write_text("orbit\työrünge\n", encoding="utf-8")
        seen = self._editor(monkeypatch, None)
        run = Run("glossary", [sys.executable, "-c", "pass"])
        run.start()
        env.store["_job"].update(run=run, run_book=env.book)
        at = _run_app()
        assert "data" not in seen
        assert "terms_save" not in _buttons(at)
        assert branding.TERMS_EDIT_LOCKED in _captions(at)


# ---------------------------------------------------------------------------
# İlerleme ve etiketler
# ---------------------------------------------------------------------------
class TestIlerlemeVeEtiket:
    def test_terim_sayaci_olayi(self):
        assert classify("[09:01:02] INFO    Kitap sözlüğü: 8/13 terim çevrildi.") == {
            "kind": "progress", "unit": "term", "current": 8, "total": 13}

    def test_terim_sayaci_run_oranina_girer(self):
        run = Run("glossary", ["true"])
        run._handle_stdout_line("[09:01:02] INFO    Kitap sözlüğü: 4/16 terim çevrildi.")
        assert run.progress_unit == "term" and run.percent() == 0.25

    def test_app_birim_etiketleri(self):
        tree = ast.parse(APP.read_text(encoding="utf-8"))
        units = jobs = None
        for node in tree.body:
            if isinstance(node, ast.Assign) and isinstance(node.targets[0], ast.Name):
                if node.targets[0].id == "UNIT_LABELS":
                    units = ast.literal_eval(node.value)
                if node.targets[0].id == "JOB_LABELS":
                    jobs = {k.value for k in node.value.keys}
        assert units["term"] == "terim"
        assert {"translate", "glossary"} <= jobs

    def test_her_qc_bulgusunun_turkce_etiketi_var(self):
        """Kalem 5: QCIssue üreten her modüldeki bulgu adının etiketi var
        (eksik etiket ekranda ham ad olarak görünürdü)."""
        adlar: set = set()
        for yol in [*(PROJECT_ROOT / "latex_pipeline").glob("*.py"),
                    *(PROJECT_ROOT / "core").glob("*.py"), PROJECT_ROOT / "translate_book.py"]:
            kaynak = yol.read_text(encoding="utf-8")
            if "QCIssue(" not in kaynak and "_aggregate(" not in kaynak:
                continue
            for blok in re.finditer(r"(?:QCIssue|_aggregate)\((.{0,400}?)\)", kaynak, re.S):
                adlar.update(re.findall(r'check_name\s*=\s*"([a-z_]+)"', blok.group(1)))
        assert len(adlar) >= 50
        eksik = sorted(a for a in adlar if a not in branding.QC_CHECK_LABELS)
        assert eksik == [], eksik
