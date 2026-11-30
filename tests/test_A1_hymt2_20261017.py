"""A1 (17 Ekim 2026): önerilen ve varsayılan yerel model Hy-MT2-7B.

HY-MT 1.5 (``hymt-7b``) kayıtlı kalır, davranışı BİREBİR aynıdır; Hy-MT2
(``hymt2-7b``) aynı HY-MT biçim ailesinden geçer, yalnız istem profili
(model kartının tek kullanıcı mesajı) ve bellek havuzu ayrıdır.

Kaynak: https://huggingface.co/tencent/Hy-MT2-7B (revizyon
9b0eb4e8f001def3e5ff6469a0ac96fdb39ec223) — README "Hy-MT2 Translation Task
Instruction Examples" ve "Inference and Deployment", chat_template.jinja,
generation_config.json (Apache-2.0). Model YÜKLENMEZ: sahte ``mlx_lm`` ve
``tests/fakes`` arka uçları. Test metinleri sentetiktir.
"""

from __future__ import annotations

import sys
import types
from pathlib import Path

import pytest

from core.mt_engines import registry
from core.mt_engines.base import EngineSpec
from core.mt_engines.hymt import HYMTFormatEngine

PROJECT_ROOT = Path(__file__).resolve().parent.parent

# Hy-MT2-7B chat_template.jinja (revizyon 9b0eb4e…, Apache-2.0) — HY-MT 1.5'in
# şablonuyla bayt bayt aynı. Şablonun çıktısını Jinja ile üretip motorun ham
# istemiyle karşılaştırmak için birebir kopya.
HYMT2_CHAT_TEMPLATE = (
    "{% set ns = namespace(has_head=true) %}{% set loop_messages = messages %}"
    "{% for message in loop_messages %}{% set content = message['content'] %}"
    "{% if loop.index0 == 0 %}{% if content == '' %}{% set ns.has_head = false %}"
    "{% elif message['role'] == 'system' %}"
    "{% set content = '<|startoftext|>' + content + '<|extra_4|>' %}{% endif %}{% endif %}"
    "{% if message['role'] == 'user' %}{% if loop.index0 == 1 and ns.has_head %}"
    "{% set content = content + '<|extra_0|>' %}{% else %}"
    "{% set content = '<|startoftext|>' + content + '<|extra_0|>' %}{% endif %}"
    "{% elif message['role'] == 'assistant' %}{% set content = content + '<|eos|>' %}"
    "{% endif %}{{ content }}{% endfor %}"
)

INSTRUCTION = "Translate from English to Turkish. Output only the translation."
TEXT = "The probe crossed the orbit of the outer moon."
TEXT_PH = "The force <<LATEX_0>> acts on the body <<LATEX_1>>."


def _render(messages) -> str:
    import jinja2
    return jinja2.Environment().from_string(HYMT2_CHAT_TEMPLATE).render(messages=messages)


def _engine(name: str) -> HYMTFormatEngine:
    eng = registry.create_engine(name)
    assert isinstance(eng, HYMTFormatEngine)
    return eng


# ===========================================================================
# Kalem 2 — istem profili
# ===========================================================================
class TestIstemProfili:
    def test_hymt15_sistem_ayracli_birebir(self):
        eng = _engine("hymt-7b")
        assert eng.build_mlx_prompt(None, INSTRUCTION, TEXT) == (
            f"<|startoftext|>{INSTRUCTION}<|extra_4|>{TEXT}<|extra_0|>")
        # şablonun [sistem, kullanıcı] çıktısıyla da aynı dize
        assert eng.build_mlx_prompt(None, INSTRUCTION, TEXT) == _render(
            [{"role": "system", "content": INSTRUCTION}, {"role": "user", "content": TEXT}])

    def test_hymt2_tek_kullanici_mesaji(self):
        eng = _engine("hymt2-7b")
        prompt = eng.build_mlx_prompt(None, INSTRUCTION, TEXT)
        assert prompt == f"<|startoftext|>{INSTRUCTION}\n\n{TEXT}<|extra_0|>"
        assert "<|extra_4|>" not in prompt
        # kartın şablonu tek kullanıcı mesajına AYNI dizeyi üretir
        messages = eng.build_chat_messages(INSTRUCTION, TEXT)
        assert messages == [{"role": "user", "content": f"{INSTRUCTION}\n\n{TEXT}"}]
        assert _render(messages) == prompt

    def test_ham_tamamlama_mlx_ile_ayni(self):
        for name in ("hymt-7b", "hymt2-7b"):
            eng = _engine(name)
            assert eng.build_raw_prompt(INSTRUCTION, TEXT_PH) == \
                eng.build_mlx_prompt(None, INSTRUCTION, TEXT_PH), name

    def test_sohbet_ucu_iki_profilde_tek_kullanici_mesaji(self):
        for name in ("hymt-7b", "hymt2-7b"):
            messages = _engine(name).build_chat_messages(INSTRUCTION, TEXT)
            assert [m["role"] for m in messages] == ["user"], name

    def test_kaynaktaki_ozel_belirtec_etkisiz(self):
        eng = _engine("hymt2-7b")
        prompt = eng.build_mlx_prompt(None, INSTRUCTION, "Model emits <|extra_0|> here.")
        assert prompt.count("<|extra_0|>") == 1 and prompt.endswith("<|extra_0|>")
        assert "< |extra_0|>" in prompt

    def test_hymt2_ikinci_eos_belirteci_suzulur(self):
        # generation_config.json eos_token_id [127960, 127967] = <|eos|>, <|extra_5|>
        eng = _engine("hymt2-7b")
        assert "<|extra_5|>" in eng.input_strip_tokens()
        assert eng.clean_output("Sonda belirteç var.<|extra_5|>") == "Sonda belirteç var."
        # HY-MT 1.5 belirteç listesi DEĞİŞMEDİ
        from core.mt_engines.hymt import HYMT_SPECIAL_TOKENS
        assert _engine("hymt-7b").input_strip_tokens() == HYMT_SPECIAL_TOKENS

    def test_kart_istemi_varsayilan_kapali(self):
        for name in ("hymt-7b", "hymt2-7b"):
            eng = _engine(name)
            assert eng.card_instruction("Turkish") is None, name
            assert eng.card_instruction("Turkish", placeholders=True) is None, name

    def test_kart_kipi_varsayilan_istem(self):
        import dataclasses
        spec = dataclasses.replace(registry.BUILTIN_SPECS["hymt2-7b"], prompt_mode="card")
        eng = HYMTFormatEngine(spec)
        expected = ("Translate the following text into Turkish. Note that you should only "
                    "output the translated result without any additional explanation:")
        assert eng.card_instruction("Turkish") == expected
        assert eng.card_instruction("Turkish", is_heading=True) == expected
        assert eng.card_instruction("Turkish", placeholders=True) == expected
        assert eng.build_mlx_prompt(None, expected, TEXT) == (
            f"<|startoftext|>{expected}\n\n{TEXT}<|extra_0|>")

    def test_ayrac_kipi_yalniz_yer_tutuculu_segmentte(self):
        import dataclasses
        spec = dataclasses.replace(registry.BUILTIN_SPECS["hymt2-7b"], prompt_mode="delimiters")
        eng = HYMTFormatEngine(spec)
        delimiters = ("Please accurately translate the following text into Turkish.\n"
                      "You must retain the exact same number of delimiters in the "
                      "translation. Strictly do not omit, escape, or translate these "
                      "symbols, and pay close attention to their placement.")
        assert eng.card_instruction("Turkish", placeholders=True) == delimiters
        assert eng.card_instruction("Turkish", placeholders=False).startswith(
            "Translate the following text into Turkish.")

    def test_kart_kipi_hymt15te_etkisiz(self):
        import dataclasses
        spec = dataclasses.replace(registry.BUILTIN_SPECS["hymt-7b"], prompt_mode="card")
        assert HYMTFormatEngine(spec).card_instruction("Turkish") is None

    def test_kart_yankisi_hymt2de_temizlenir(self):
        eng = _engine("hymt2-7b")
        echo = ("Translate the following text into Turkish. Note that you should only "
                "output the translated result without any additional explanation:\n\n"
                "Sonda bir çeviri var.")
        assert eng.clean_output(echo, source=TEXT) == "Sonda bir çeviri var."
        # kaynakta aynı cümle varsa meşru içeriktir: dokunulmaz
        assert eng.clean_output(echo, source=echo) == echo
        # HY-MT 1.5 temizliği değişmez (yalnız özel belirteç)
        assert _engine("hymt-7b").clean_output(echo, source=TEXT) == echo.strip()


# ===========================================================================
# Kalem 1 — kayıt defteri: yerleşik hymt2-7b, varsayılan motor
# ===========================================================================
class TestKayit:
    def test_varsayilan_motor_hymt2(self):
        assert registry.DEFAULT_ENGINE == "hymt2-7b"
        from core.translator import TranslationConfig
        assert TranslationConfig().mt_engine == "hymt2-7b"

    def test_hymt2_yerlesik_spec(self):
        spec = registry.resolve_spec("hymt2-7b")
        assert spec.source == "builtin" and spec.backend == "mlx"
        assert spec.format == "hymt" and spec.prompt_profile == "hymt2"
        assert spec.local_dir == "hymt2-7b"
        assert spec.model_id == "tencent/Hy-MT2-7B"
        assert spec.prompt_mode == "" and spec.sampling == ""   # kart kipleri KAPALI

    def test_hymt15_kayitli_kalir_degismeden(self):
        spec = registry.resolve_spec("hymt-7b")
        assert spec.source == "builtin" and spec.format == "hymt"
        assert spec.local_dir == "hymt-7b-mlx" and spec.model_id == "tencent/HY-MT1.5-7B"
        assert spec.prompt_profile == "" and spec.prompt_mode == "" and spec.sampling == ""
        assert "varsayılan" not in spec.description

    def test_ekrandaki_etiketler(self):
        from core.mt_engines.discovery import engine_label
        assert engine_label(registry.resolve_spec("hymt2-7b")) == "Hy-MT2 7B (MLX)"
        assert engine_label(registry.resolve_spec("hymt-7b")) == "HY-MT1.5 7B (MLX)"

    def test_kullanici_kaydi_yerlesigi_ezemez(self, tmp_path):
        import json
        path = tmp_path / "mt_engines.json"
        path.write_text(json.dumps({"hymt2-7b": {"format": "chat", "local_dir": "sahte"}}),
                        encoding="utf-8")
        assert registry.available_engines(path)["hymt2-7b"].format == "hymt"


# ===========================================================================
# Kalem 4 — çeviri belleği: Hy-MT2 HY-MT 1.5 kayıtlarını görmez
# ===========================================================================
MEM_PROJECT = "sentetik-kitap"
MEM_SOURCE = "The lantern swung slowly above the quiet harbour."


def _memory_skeleton(engine_id, db_path, project=MEM_PROJECT, source_lang="en"):
    """Model yüklemeden yalnız belleği kur (_init_memory gerçek kod)."""
    from core.translator import BookTranslator, TranslationConfig
    bt = BookTranslator.__new__(BookTranslator)
    bt.config = TranslationConfig(mt_engine=engine_id, project_name=project,
                                  memory_db_path=str(db_path), source_lang=source_lang)
    bt.memory = None
    bt.stats = {"memory_entries_loaded": 0}
    bt._init_memory()
    assert bt.memory is not None
    return bt


class TestBellek:
    def test_anahtarlar(self, tmp_path):
        db = tmp_path / "tm.db"
        keys = {}
        for engine in ("hymt-7b", "hymt2-7b", "ollama:qwen3:8b"):
            bt = _memory_skeleton(engine, db)
            keys[engine] = bt.memory.project_name
            bt.memory.close()
        assert keys == {"hymt-7b": MEM_PROJECT,                      # eski anahtar AYNEN
                        "hymt2-7b": f"{MEM_PROJECT}@hymt2-7b",
                        "ollama:qwen3:8b": f"{MEM_PROJECT}@ollama:qwen3:8b"}

    def test_kaynak_dil_eki_korunur(self, tmp_path):
        db = tmp_path / "tm.db"
        bt = _memory_skeleton("hymt2-7b", db, source_lang="de")
        assert bt.memory.project_name == f"{MEM_PROJECT}#de@hymt2-7b"
        bt.memory.close()
        bt = _memory_skeleton("hymt-7b", db, source_lang="de")
        assert bt.memory.project_name == f"{MEM_PROJECT}#de"
        bt.memory.close()

    def test_proje_adindaki_ayrac_kacislanir(self, tmp_path):
        bt = _memory_skeleton("hymt2-7b", tmp_path / "tm.db", project="Kitap@x#y")
        assert bt.memory.project_name == "Kitap%40x%23y@hymt2-7b"
        bt.memory.close()

    def test_iki_motor_birbirinin_kaydini_gormez(self, tmp_path):
        from core.memory import TranslationMemory
        db = tmp_path / "tm.db"
        with TranslationMemory(db_path=str(db), project_name=MEM_PROJECT) as old:
            assert old.add(MEM_SOURCE, "HY-MT 1.5: fener ağır ağır sallandı.")   # eski kayıt
        # Hy-MT2 eski HY-MT 1.5 kaydını GÖRMEZ (ne tam ne benzer eşleşme)
        h2 = _memory_skeleton("hymt2-7b", db)
        assert h2.memory.get(MEM_SOURCE) is None
        assert h2.memory.get_or_similar(MEM_SOURCE, 80)[0] is None
        assert h2.memory.add(MEM_SOURCE, "Hy-MT2: fener yavaşça sallandı.")
        h2.memory.close()
        # hymt-7b eski kaydını AYNEN görür; Hy-MT2'nin kaydı ona karışmaz
        h1 = _memory_skeleton("hymt-7b", db)
        assert h1.memory.get(MEM_SOURCE)["target_text"] == "HY-MT 1.5: fener ağır ağır sallandı."
        h1.memory.close()
        # yeni Hy-MT2 koşusu yalnız kendi kaydını görür
        h2b = _memory_skeleton("hymt2-7b", db)
        assert h2b.memory.get(MEM_SOURCE)["target_text"] == "Hy-MT2: fener yavaşça sallandı."
        h2b.memory.close()
        with TranslationMemory(db_path=str(db), project_name=MEM_PROJECT) as tm:
            assert tm.get_stats()["by_project"] == {MEM_PROJECT: 1,
                                                    f"{MEM_PROJECT}@hymt2-7b": 1}


# ===========================================================================
# Kalem 6 — keşif: models/hymt2-7b yerleşik spec'e eşlenir
# ===========================================================================
HYMT2_CONFIG_EXTRA = {"num_hidden_layers": 32, "num_attention_heads": 32,
                      "num_key_value_heads": 8, "hidden_size": 4096, "head_dim": 128,
                      "torch_dtype": "bfloat16", "vocab_size": 128167}


@pytest.fixture
def mlx_arch(monkeypatch):
    """Kurulu mlx-lm yerine sahte mimari listesi (makineden bağımsız)."""
    from core.mt_engines import discovery
    monkeypatch.setattr(discovery, "_mlx_lm_layout", lambda: ("/yok/mlx_lm", ()))
    monkeypatch.setattr(discovery, "mlx_arch_supported",
                        lambda model_type: model_type in ("hunyuan_v1_dense", "qwen3"))


def _hy_dir(path: Path) -> Path:
    from tests.fakes import write_fake_mlx_dir
    return write_fake_mlx_dir(path, "hunyuan_v1_dense", config_extra=HYMT2_CONFIG_EXTRA)


class TestKesif:
    def test_klasor_yerlesige_eslenir(self, mt_isolation, mlx_arch):
        from core.mt_engines import discovery
        _hy_dir(mt_isolation.models_dir / "hymt2-7b")
        report = discovery.discover_all()
        ids = [m.engine_id for m in report.models]
        assert ids[0] == "hymt2-7b"                       # önerilen motor başta
        assert "mlx:hymt2-7b" not in ids                  # genel mlx: kimliği YOK
        model = report.model_by_id("hymt2-7b")
        assert model.source == "builtin" and model.usable, model.reason
        assert model.label == "Hy-MT2 7B" and model.format_guess == "hymt"
        assert model.thinking == "yok"
        status = {s.source: s for s in report.sources}["mlx"]
        assert "hymt2-7b dahil" in status.message

    def test_sembolik_bag_ve_tekillestirme(self, mt_isolation, mlx_arch, tmp_path):
        from core.mt_engines import discovery
        real = _hy_dir(tmp_path / "uygulama-verisi" / "hymt2-7b")
        (mt_isolation.models_dir / "hymt2-7b").symlink_to(real, target_is_directory=True)
        # aynı klasöre ikinci bir bağ (başka adla) ayrıca listelenmez
        (mt_isolation.models_dir / "Hy-MT2-7B").symlink_to(real, target_is_directory=True)
        report = discovery.discover_all()
        assert [m.engine_id for m in report.models if m.source in ("builtin", "mlx")] \
            == ["hymt2-7b"]
        assert report.model_by_id("hymt2-7b").usable

    def test_nosync_varyanti(self, mt_isolation, mlx_arch):
        from core.mt_engines import discovery
        _hy_dir(mt_isolation.models_dir / "hymt2-7b.nosync")
        report = discovery.discover_all()
        assert report.model_by_id("hymt2-7b").usable
        assert not [m for m in report.models if m.source == "mlx"]

    def test_eski_hymt_yalniz_kuruluysa_listelenir(self, mt_isolation, mlx_arch):
        from core.mt_engines import discovery
        report = discovery.discover_all()
        assert [m.engine_id for m in report.models if m.source == "builtin"] == ["hymt2-7b"]
        assert not report.model_by_id("hymt2-7b").usable     # kurulu değil: nedeniyle listede
        _hy_dir(mt_isolation.models_dir / "hymt-7b-mlx")
        report = discovery.discover_all()
        assert [m.engine_id for m in report.models if m.source == "builtin"] \
            == ["hymt2-7b", "hymt-7b"]
        assert report.model_by_id("hymt-7b").usable
        # kayıt silinmedi: kimlik her zaman çözülür ve denetlenir
        assert discovery.check_engine("hymt-7b").ok

    def test_eksik_eski_hymt_denetimi_neden_verir(self, mt_isolation):
        from core.mt_engines import discovery
        check = discovery.check_engine("hymt-7b")
        assert not check.ok and "hymt-7b-mlx" in check.reason

    def test_onekli_kimlikte_hymt2_profili_tahmin_edilir(self, mt_isolation):
        assert registry.resolve_spec("mlx:Hy-MT2-7B-4bit").prompt_profile == "hymt2"
        assert registry.resolve_spec("gguf:Hy-MT2-7B-Q4_K_M.gguf").prompt_profile == "hymt2"
        # HY-MT 1.5 adları ve HY-MT dışı adlar eski biçimde kalır
        assert registry.resolve_spec("mlx:hymt-7b-mlx").prompt_profile == ""
        assert registry.resolve_spec("gguf:HY-MT1.5-7B-Q8_0.gguf").prompt_profile == ""
        assert registry.resolve_spec("mlx:qwen3-8b-mlx").prompt_profile == ""
        eng = registry.create_engine("gguf:Hy-MT2-7B-Q4_K_M.gguf")
        assert eng.build_raw_prompt(INSTRUCTION, TEXT) == (
            f"<|startoftext|>{INSTRUCTION}\n\n{TEXT}<|extra_0|>")

    def test_ad_tahmini(self):
        from core.mt_engines.hymt import guess_hymt_profile
        for name in ("Hy-MT2-7B", "hymt2-7b", "hy_mt_2-1.8b", "HY-MT2-7B-Q8_0.gguf"):
            assert guess_hymt_profile(name) == "hymt2", name
        for name in ("hymt-7b-mlx", "HY-MT1.5-7B", "hymt-20b", "qwen2-7b", ""):
            assert guess_hymt_profile(name) == "", name


# ===========================================================================
# Kalem 5 — core/translator.py: Hy-MT2 HY-MT yollarından geçer
# ===========================================================================
_OFF = dict(use_memory=False, glossary_mode="off", run_qa=False, check_consistency=False)


class _FakeTokenizer:
    """Kodlanan istemleri kaydeden sahte tokenizer (batch_generate yolu)."""

    def __init__(self):
        self.encoded: list = []
        self.chat_template = None

    def encode(self, text, add_special_tokens=True):
        self.encoded.append(text)
        return [len(self.encoded) - 1]


class _FakeMlx(types.ModuleType):
    """``mlx_lm`` sahtesi: ``generate`` (+ istenirse ``batch_generate``).

    Çağrıların istemini ve ek argümanlarını kaydeder; istemdeki metni Hy-MT2 /
    HY-MT 1.5 iskeletinden çıkarıp "TR(<metin>)" döndürür. ``suffix`` modelin
    çıktıya eklediği özel belirteci taklit eder.
    """

    def __init__(self, *, with_batch: bool, suffix: str = ""):
        super().__init__("mlx_lm")
        self.calls: list = []
        self.batch_calls: list = []
        self.suffix = suffix

        def _reply(prompt: str) -> str:
            body = prompt.split("<|startoftext|>", 1)[-1].rsplit("<|extra_0|>", 1)[0]
            text = body.split("<|extra_4|>", 1)[1] if "<|extra_4|>" in body \
                else body.split("\n\n", 1)[-1]
            return f"TR({text}){self.suffix}"

        def generate(model, tokenizer, prompt="", max_tokens=0, **kwargs):
            self.calls.append({"prompt": prompt, "max_tokens": max_tokens, "kwargs": kwargs})
            return _reply(prompt)

        self.generate = generate
        if with_batch:
            def batch_generate(model, tokenizer, prompts=(), max_tokens=0, **kwargs):
                texts = [tokenizer.encoded[ids[0]] for ids in prompts]
                self.batch_calls.append({"prompts": texts, "max_tokens": max_tokens,
                                         "kwargs": kwargs})
                return types.SimpleNamespace(texts=[_reply(t) for t in texts])

            self.batch_generate = batch_generate


def _mlx_translator(monkeypatch, engine_id, fake, **config):
    from core.translator import BookTranslator, TranslationConfig
    monkeypatch.setitem(sys.modules, "mlx_lm", fake)
    bt = BookTranslator.__new__(BookTranslator)
    bt.config = TranslationConfig(mt_engine=engine_id, **{**_OFF, **config})
    bt.stats = {}
    bt.memory = None
    bt.glossary = None
    bt.mt_model = object()
    bt.mt_tokenizer = _FakeTokenizer()
    bt._use_mlx = True
    return bt


SRC_LANGS = {"en": "English", "de": "German", "ru": "Russian", "fr": "French",
             "es": "Spanish", "it": "Italian"}


class TestCevirmenYollari:
    def test_toplu_mlx_hymt2_istemi_ve_temizlik(self, monkeypatch):
        fake = _FakeMlx(with_batch=True, suffix="<|extra_5|>")
        bt = _mlx_translator(monkeypatch, "hymt2-7b", fake, book_type="general")
        out = bt._translate_batch_hymt(["First line.", "Second <<LATEX_0>> line."])
        assert out == ["TR(First line.)", "TR(Second <<LATEX_0>> line.)"]
        prompts = fake.batch_calls[0]["prompts"]
        assert prompts[0] == ("<|startoftext|>Translate from English to Turkish. Output only "
                              "the translation.\n\nFirst line.<|extra_0|>")
        assert "Keep placeholder tokens like <<LATEX_N>> exactly as they are." in prompts[1]
        assert all("<|extra_4|>" not in p for p in prompts)
        # varsayılan çözümleme: örnekleyici / tekrar cezası VERİLMEZ (bugünkü çağrı)
        assert fake.batch_calls[0]["kwargs"] == {}

    def test_sirali_mlx_hymt2(self, monkeypatch):
        fake = _FakeMlx(with_batch=False)
        bt = _mlx_translator(monkeypatch, "hymt2-7b", fake)
        assert bt._translate_batch_hymt(["Only one."]) == ["TR(Only one.)"]
        assert fake.calls[0]["prompt"].endswith("\n\nOnly one.<|extra_0|>")
        assert fake.calls[0]["kwargs"] == {}

    def test_hymt15_toplu_istem_birebir(self, monkeypatch):
        fake = _FakeMlx(with_batch=True)
        bt = _mlx_translator(monkeypatch, "hymt-7b", fake, book_type="general")
        bt._translate_batch_hymt(["First line.", "Second line."])
        assert fake.batch_calls[0]["prompts"][0] == (
            "<|startoftext|>Translate from English to Turkish. Output only the "
            "translation.<|extra_4|>First line.<|extra_0|>")

    @pytest.mark.parametrize("code", sorted(SRC_LANGS))
    def test_alti_kaynak_dil_tam_ingilizce_ad(self, monkeypatch, code):
        fake = _FakeMlx(with_batch=False)
        bt = _mlx_translator(monkeypatch, "hymt2-7b", fake, source_lang=code,
                             book_type="general")
        bt._validate_langs()
        assert (bt._hymt_src_lang, bt._hymt_tgt_lang) == (code, "tr")
        bt._translate_with_hymt("Kaynak cümle.")
        assert fake.calls[0]["prompt"].startswith(
            f"<|startoftext|>Translate from {SRC_LANGS[code]} to Turkish.")

    def test_dusunen_akis_yoluna_girmez(self, monkeypatch):
        bt = _mlx_translator(monkeypatch, "hymt2-7b", _FakeMlx(with_batch=False))
        assert bt._mlx_stream_active() is False

    def test_model_kimligi_ve_istatistik(self, monkeypatch):
        from unittest.mock import MagicMock
        from core.translator import BookTranslator, TranslationConfig
        for engine_id, expected in (("hymt2-7b", "tencent/Hy-MT2-7B"),
                                    ("hymt-7b", TranslationConfig().hymt_7b_model)):
            bt = BookTranslator.__new__(BookTranslator)
            bt.config = TranslationConfig(mt_engine=engine_id, **_OFF)
            bt._init_hymt_model = MagicMock()
            bt._init_mt_model()
            bt._init_hymt_model.assert_called_once_with(expected)
            bt.stats, bt.memory, bt.glossary = {}, None, None
            assert bt.get_stats()["mt_model"] == expected, engine_id

    def test_yukleme_hatasi_etiketi(self):
        from unittest.mock import MagicMock
        from core.translator import BookTranslator, TranslationConfig
        labels = {}
        for engine_id in ("hymt2-7b", "hymt-7b"):
            bt = BookTranslator.__new__(BookTranslator)
            bt.config = TranslationConfig(mt_engine=engine_id, **_OFF)
            bt._init_hymt_model = MagicMock(side_effect=Exception("indirilemedi"))
            with pytest.raises(RuntimeError) as exc:
                bt._init_mt_model()
            labels[engine_id] = str(exc.value)
        assert labels["hymt2-7b"].startswith("Hy-MT2 7B (MLX) modeli yüklenemedi")
        assert labels["hymt-7b"].startswith("HY-MT 7B modeli yüklenemedi")   # sözleşme

    def test_kart_kipi_cevirmen_talimatina_gecer(self, monkeypatch):
        import dataclasses
        fake = _FakeMlx(with_batch=False)
        bt = _mlx_translator(monkeypatch, "hymt2-7b", fake)
        bt._engine = HYMTFormatEngine(dataclasses.replace(
            registry.BUILTIN_SPECS["hymt2-7b"], prompt_mode="delimiters"))
        bt._translate_batch_hymt(["Plain sentence here."])
        bt._translate_batch_hymt(["With <<LATEX_3>> inside."])
        assert fake.calls[0]["prompt"] == (
            "<|startoftext|>Translate the following text into Turkish. Note that you should "
            "only output the translated result without any additional explanation:\n\n"
            "Plain sentence here.<|extra_0|>")
        assert fake.calls[1]["prompt"].startswith(
            "<|startoftext|>Please accurately translate the following text into Turkish.\n"
            "You must retain the exact same number of delimiters")
        # varsayılan kipte boru hattının talimatı (sahte self'te de güvenli)
        from unittest.mock import MagicMock
        from core.translator import BookTranslator
        mock_self = MagicMock()
        mock_self.config.book_type = "general"
        assert BookTranslator._build_translation_instruction(
            mock_self, "English", "Turkish") == ("Translate from English to Turkish. "
                                                 "Output only the translation.")


# ===========================================================================
# Kalem 3 — örnekleme: varsayılan açgözlü; kartın ayarları seçilebilir alan
# ===========================================================================
class _FakeSampleUtils(types.ModuleType):
    """``mlx_lm.sample_utils`` sahtesi: kurulan örnekleyicinin ayarlarını kaydeder."""

    def __init__(self):
        super().__init__("mlx_lm.sample_utils")
        self.samplers: list = []
        self.processors: list = []

        def make_sampler(temp=0.0, top_p=0.0, min_p=0.0, min_tokens_to_keep=1, top_k=0,
                         **kwargs):
            self.samplers.append({"temp": temp, "top_p": top_p, "top_k": top_k})
            return ("sampler", temp, top_p, top_k)

        def make_logits_processors(logit_bias=None, repetition_penalty=None,
                                   repetition_context_size=20, **kwargs):
            self.processors.append({"repetition_penalty": repetition_penalty})
            return [("rep", repetition_penalty)]

        self.make_sampler = make_sampler
        self.make_logits_processors = make_logits_processors


class TestOrnekleme:
    def test_kart_ayarlari_speccte_belgeli(self):
        spec = registry.resolve_spec("hymt2-7b")
        assert spec.card_sampling == {"temperature": 0.7, "top_p": 0.6, "top_k": 20,
                                      "repetition_penalty": 1.05, "max_tokens": 4096}
        assert spec.sampling == ""                         # seçili DEĞİL
        from core.mt_engines.hymt import card_sampling_of
        assert card_sampling_of(spec) is None              # -> açgözlü çözümleme
        assert registry.resolve_spec("hymt-7b").card_sampling == {}

    def test_varsayilan_mlx_cagrisi_degismez(self, monkeypatch):
        utils = _FakeSampleUtils()
        monkeypatch.setitem(sys.modules, "mlx_lm.sample_utils", utils)
        for with_batch in (True, False):
            fake = _FakeMlx(with_batch=with_batch)
            bt = _mlx_translator(monkeypatch, "hymt2-7b", fake)
            bt._translate_batch_hymt(["One.", "Two."])
            bt._translate_with_hymt("Three.")
            for call in fake.calls + fake.batch_calls:
                assert call["kwargs"] == {}
        assert utils.samplers == [] and utils.processors == []

    def test_kart_orneklemesi_secilince_mlxe_gecer(self, monkeypatch):
        import dataclasses
        utils = _FakeSampleUtils()
        monkeypatch.setitem(sys.modules, "mlx_lm.sample_utils", utils)
        spec = dataclasses.replace(registry.BUILTIN_SPECS["hymt2-7b"], sampling="card")
        for with_batch in (True, False):
            fake = _FakeMlx(with_batch=with_batch)
            bt = _mlx_translator(monkeypatch, "hymt2-7b", fake)
            bt._engine = HYMTFormatEngine(spec)
            bt._translate_batch_hymt(["One.", "Two."])
            bt._translate_with_hymt("Three.")
            calls = fake.calls + fake.batch_calls
            assert calls and all(c["kwargs"] == {"sampler": ("sampler", 0.7, 0.6, 20),
                                                 "logits_processors": [("rep", 1.05)]}
                                 for c in calls)
            # mlx_lm 0.30.7 batch_generate logits_processors'ı iletmiyor: tekrar
            # cezası seçiliyken toplu yol atlanır (sıralı generate uygular)
            assert fake.batch_calls == []
        assert utils.samplers[0] == {"temp": 0.7, "top_p": 0.6, "top_k": 20}
        assert utils.processors[0] == {"repetition_penalty": 1.05}

    def test_tekrar_cezasi_yoksa_toplu_yol_ornekleyiciyle(self, monkeypatch):
        import dataclasses
        utils = _FakeSampleUtils()
        monkeypatch.setitem(sys.modules, "mlx_lm.sample_utils", utils)
        spec = dataclasses.replace(registry.BUILTIN_SPECS["hymt2-7b"], sampling="card",
                                   card_sampling={"temperature": 0.7, "top_p": 0.6})
        fake = _FakeMlx(with_batch=True)
        bt = _mlx_translator(monkeypatch, "hymt2-7b", fake)
        bt._engine = HYMTFormatEngine(spec)
        bt._translate_batch_hymt(["One.", "Two."])
        assert fake.calls == []
        assert fake.batch_calls[0]["kwargs"] == {"sampler": ("sampler", 0.7, 0.6, 0)}

    def test_kart_orneklemesi_hymt15te_bos_ayarla_etkisiz(self, monkeypatch):
        import dataclasses
        utils = _FakeSampleUtils()
        monkeypatch.setitem(sys.modules, "mlx_lm.sample_utils", utils)
        fake = _FakeMlx(with_batch=False)
        bt = _mlx_translator(monkeypatch, "hymt-7b", fake)
        bt._engine = HYMTFormatEngine(dataclasses.replace(
            registry.BUILTIN_SPECS["hymt-7b"], sampling="card"))    # card_sampling boş
        bt._translate_with_hymt("One.")
        assert fake.calls[0]["kwargs"] == {} and utils.samplers == []


# ===========================================================================
# Ayarlanabilirlik: mt_engines.json kaydı istem kipini / örneklemeyi seçer
# ===========================================================================
class TestKullaniciKaydi:
    def _load(self, tmp_path, entry):
        import json
        path = tmp_path / "mt_engines.json"
        path.write_text(json.dumps({"deneme": entry}), encoding="utf-8")
        return registry.load_user_specs(path).get("deneme")

    def test_hymt2_olcum_kaydi(self, tmp_path):
        spec = self._load(tmp_path, {"format": "hymt", "prompt_profile": "hymt2",
                                     "local_dir": "hymt2-7b", "prompt_mode": "delimiters",
                                     "sampling": "card"})
        assert (spec.prompt_profile, spec.prompt_mode, spec.sampling) == \
            ("hymt2", "delimiters", "card")
        # kart ayarı verilmediyse Hy-MT2 profilinin 7B değerleri
        assert spec.card_sampling["top_p"] == 0.6
        eng = registry.create_engine("deneme", tmp_path / "mt_engines.json")
        assert eng.card_instruction("Turkish", placeholders=True).startswith(
            "Please accurately translate")

    def test_kart_ayari_kayittan(self, tmp_path):
        spec = self._load(tmp_path, {"format": "hymt", "prompt_profile": "hymt2",
                                     "local_dir": "x", "sampling": "card",
                                     "card_sampling": {"temperature": 0.5, "top_p": 0.8,
                                                       "bilinmeyen": 1}})
        assert spec.card_sampling == {"temperature": 0.5, "top_p": 0.8}

    @pytest.mark.parametrize("entry,field,value", [
        ({"format": "hymt", "local_dir": "x", "prompt_profile": "hymt9"}, "prompt_profile", ""),
        ({"format": "hymt", "local_dir": "x", "prompt_mode": "baska"}, "prompt_mode", ""),
        ({"format": "hymt", "local_dir": "x", "sampling": "sicak"}, "sampling", ""),
        ({"format": "chat", "local_dir": "x", "prompt_profile": "hymt2"}, "prompt_profile", ""),
    ])
    def test_gecersiz_deger_yok_sayilir(self, tmp_path, entry, field, value):
        spec = self._load(tmp_path, entry)
        assert spec is not None and getattr(spec, field) == value

    def test_eski_kayitlar_degismez(self, tmp_path):
        spec = self._load(tmp_path, {"format": "hymt", "local_dir": "hymt-7b-mlx"})
        assert (spec.prompt_profile, spec.prompt_mode, spec.sampling, spec.card_sampling) \
            == ("", "", "", {})


# ===========================================================================
# Kalem 7 — donanım kapısı: ağırlık diskten, KV şekli config.json'dan
# ===========================================================================
# Hy-MT2-7B bf16 ağırlık: 4 safetensors parçasının diskteki toplamı
# (4 949 503 392 + 4 967 588 264 + 4 925 662 096 + 1 216 368 504; 17 Ekim 2026,
# ~/Library/Application Support/Kitapçevir/veri/models/hymt2-7b, ls -l).
HYMT2_WEIGHTS = 16_059_122_256
GIB = 1024 ** 3
# Metal çalışma kümesi = bellek × 2/3 (tests/test_donanim_20260928.py'deki 8 ve
# 16 GB ölçüm günlükleriyle aynı oran; 24 GB ölçülmedi, aynı orandan türetildi).
MAC_16GB = (16 * GIB, int(16 * GIB * 2 / 3))
MAC_24GB = (24 * GIB, int(24 * GIB * 2 / 3))
MAC_36GB = (38_654_705_664, 30_150_672_384)     # M4 Max, mx.device_info() ölçümü


def _use_hw(monkeypatch, scenario):
    from core import hardware
    memory, available = scenario
    info = hardware.HardwareInfo(available_bytes=available, memory_bytes=memory,
                                 chip="Test Mac", source=hardware.SOURCE_METAL)
    monkeypatch.setattr(hardware, "_measure", lambda: info)
    monkeypatch.setattr(hardware, "_CACHE", None)
    return info


def _hymt2_dir_sized(models_dir: Path, weights: int = HYMT2_WEIGHTS) -> Path:
    """Sahte Hy-MT2 klasörü: gerçek config şekli + seyrek ağırlık (st_size = weights)."""
    path = _hy_dir(models_dir / "hymt2-7b")
    small = (path / "model.safetensors").stat().st_size
    with open(path / "model-00002-of-00002.safetensors", "wb") as handle:
        handle.truncate(weights - small)
    return path


class TestDonanimKapisi:
    def test_36gb_sigar_toplu_is_20(self, monkeypatch, mt_isolation, mlx_arch):
        from core.mt_engines import discovery
        _use_hw(monkeypatch, MAC_36GB)
        _hymt2_dir_sized(mt_isolation.models_dir)
        model = discovery.discover_all().model_by_id("hymt2-7b")
        assert model.usable and model.size_bytes == HYMT2_WEIGHTS
        assert model.memory.fits and model.memory.batch_size == 20
        assert model.memory.weights_bytes == HYMT2_WEIGHTS
        assert model.memory.kv_bytes_per_token == 128 * 1024      # 2·32·8·128·2 bayt
        assert discovery.local_memory_fit("hymt2-7b").batch_size == 20
        assert discovery.hardware_check("hymt2-7b").ok

    @pytest.mark.parametrize("scenario", [MAC_16GB, MAC_24GB], ids=["16gb", "24gb"])
    def test_16_ve_24gb_sigmaz(self, monkeypatch, mt_isolation, mlx_arch, scenario):
        from core import hardware
        from core.mt_engines import discovery
        _use_hw(monkeypatch, scenario)
        _hymt2_dir_sized(mt_isolation.models_dir)
        model = discovery.discover_all().model_by_id("hymt2-7b")
        assert not model.usable and model.memory.fits is False
        assert model.reason == hardware.too_big_message(model.memory)
        check = discovery.check_engine("hymt2-7b")
        assert not check.ok and check.reason == model.reason
        assert not discovery.hardware_check("hymt2-7b", hint="İPUCU").ok

    def test_hukum_formulle_ayni(self, monkeypatch, mt_isolation, mlx_arch):
        # Kapı modele özel sabit taşımaz: hüküm core.hardware.assess'in aynısı.
        from core import hardware
        from core.mt_engines import discovery
        info = _use_hw(monkeypatch, MAC_36GB)
        _hymt2_dir_sized(mt_isolation.models_dir)
        kv = hardware.KvShape(32, 8, 128, 128, 2, hardware.KV_SOURCE_CONFIG)
        expected = hardware.assess(HYMT2_WEIGHTS, kv, hw=info)
        got = discovery.discover_all().model_by_id("hymt2-7b").memory
        assert (got.minimum_bytes, got.required_bytes, got.batch_size) == \
            (expected.minimum_bytes, expected.required_bytes, expected.batch_size)


# ===========================================================================
# Kalem 8 — paketleme: sürüm sabitleri ve manifest bileşeni Hy-MT2
# ===========================================================================
SURUM_DIZINI = PROJECT_ROOT / "packaging" / "surum"
HYMT2_REVIZYON = "9b0eb4e8f001def3e5ff6469a0ac96fdb39ec223"


@pytest.fixture
def surum(monkeypatch):
    """packaging/surum modülleri (sürüm betiği; ağ yok)."""
    import importlib
    monkeypatch.syspath_prepend(str(SURUM_DIZINI))
    SA = importlib.import_module("surum_ayarlari")
    S = importlib.import_module("surum_cikar")
    ob = importlib.import_module("onbellek")
    return types.SimpleNamespace(SA=SA, S=S, ob=ob)


class _SahteHfOnbellegi:
    """HF ağacı + küçük dosyalar (sentetik; gerçek ölçümü sürüm betiği yapar)."""

    def __init__(self, ob, kok: Path, agac_url: str, agac: list, dosyalar: dict):
        self.ob, self.kok, self.agac_url, self.agac, self.dosyalar = ob, kok, agac_url, agac, dosyalar
        self.istenen: list = []

    def json_oku(self, url):
        assert url == self.agac_url, url
        return self.agac

    def dosya(self, url, *, ad=None, basla_denetle=True, **kwargs):
        import hashlib
        self.istenen.append(url)
        icerik = self.dosyalar[url.rsplit("/", 1)[-1]]
        yol = self.kok / (ad or "dosya")
        yol.write_bytes(icerik)
        return self.ob.Kayit(url=url, yol=yol, bayt=len(icerik),
                             sha256=hashlib.sha256(icerik).hexdigest())


def _sentetik_hymt2_agaci():
    import hashlib
    import json as _json
    config = _json.dumps({"model_type": "hunyuan_v1_dense", "num_hidden_layers": 32,
                          "num_attention_heads": 32, "num_key_value_heads": 8,
                          "head_dim": 128, "hidden_size": 4096}).encode()
    kucuk = {"config.json": config, "LICENSE.txt": b"Apache License\nVersion 2.0\n",
             "tokenizer_config.json": b"{}", "chat_template.jinja": b"{{ x }}",
             "generation_config.json": b"{}", ".gitattributes": b"*.safetensors lfs\n",
             "ds_zero2_offload.json": b"{}"}
    agac = [{"type": "directory", "path": "train"},
            {"type": "file", "path": "train/deepspeed_support/ds_zero2_offload.json",
             "size": len(kucuk["ds_zero2_offload.json"])}]
    for ad in ("config.json", "LICENSE.txt", "tokenizer_config.json", "chat_template.jinja",
               "generation_config.json", ".gitattributes"):
        agac.append({"type": "file", "path": ad, "size": len(kucuk[ad])})
    for i, bayt in ((1, 7000), (2, 3000)):
        ad = f"model-0000{i}-of-00002.safetensors"
        agac.append({"type": "file", "path": ad, "size": 134,
                     "lfs": {"oid": hashlib.sha256(ad.encode()).hexdigest(), "size": bayt}})
    return agac, kucuk


class TestPaketleme:
    def test_surum_sabitleri_hymt2(self, surum):
        SA = surum.SA
        spec = registry.BUILTIN_SPECS[registry.DEFAULT_ENGINE]
        assert SA.HYMT_DEPO == spec.model_id == "tencent/Hy-MT2-7B"
        assert SA.HYMT_COMMIT == HYMT2_REVIZYON
        assert SA.HYMT_KLASORU == f"veri/models/{spec.local_dir}"
        assert SA.HYMT_LISANS_SPDX == "Apache-2.0"
        assert SA.HYMT_BILESEN == "hymt2"
        assert SA.BILESEN_METINLERI[SA.HYMT_BILESEN][0].startswith("Hy-MT2 7B")
        assert "hymt" not in SA.BILESEN_METINLERI
        assert all("hymt2-7b" in y or HYMT2_REVIZYON in y for y in SA.HYMT_YENIDEN_KULLAN)
        for eski in ("TENCENT_LISANS_DEPO", "TENCENT_LISANS_COMMIT", "TENCENT_LISANS_SHA256"):
            assert not hasattr(SA, eski), eski

    def test_hf_agaci_yalniz_kok_dosyalari_ve_lisans(self, surum, tmp_path):
        SA, S = surum.SA, surum.S
        agac, kucuk = _sentetik_hymt2_agaci()
        url = f"{SA.HF_KOKU}/api/models/{SA.HYMT_DEPO}/tree/{SA.HYMT_COMMIT}?recursive=true"
        on = _SahteHfOnbellegi(surum.ob, tmp_path, url, agac, kucuk)
        hymt = S._hymt(on, {})
        hedefler = sorted(o["hedef"] for o in hymt["ogeler"])
        assert hedefler == sorted(f"{SA.HYMT_KLASORU}/{ad}" for ad in (
            "config.json", "LICENSE.txt", "tokenizer_config.json", "chat_template.jinja",
            "generation_config.json", "model-00001-of-00002.safetensors",
            "model-00002-of-00002.safetensors"))
        assert not any("train/" in o["url"] or ".gitattributes" in o["url"]
                       for o in hymt["ogeler"])
        assert all(f"/{SA.HYMT_DEPO}/resolve/{SA.HYMT_COMMIT}/" in o["url"]
                   for o in hymt["ogeler"])
        assert not any(o["hedef"].startswith("indirilen/") for o in hymt["ogeler"])
        assert hymt["agirlik_bayt"] == 10000
        assert hymt["toplam_bayt"] == sum(o["bayt"] for o in hymt["ogeler"])
        assert hymt["kv"] == {"katman": 32, "kv_basligi": 8, "head_dim": 128, "oge_bayt": 2}
        assert hymt["lisans_gorunen"] == (f"{SA.HF_KOKU}/{SA.HYMT_DEPO}/blob/"
                                          f"{SA.HYMT_COMMIT}/LICENSE.txt")

    def test_manifest_bileseni_onaysiz_apache(self, surum, tmp_path):
        SA, S = surum.SA, surum.S
        agac, kucuk = _sentetik_hymt2_agaci()
        url = f"{SA.HF_KOKU}/api/models/{SA.HYMT_DEPO}/tree/{SA.HYMT_COMMIT}?recursive=true"
        hymt = S._hymt(_SahteHfOnbellegi(surum.ob, tmp_path, url, agac, kucuk), {})
        veri = _sentetik_manifest(surum, hymt)
        bilesenler = {b["kimlik"]: b for b in veri["bilesenler"]}
        assert "hymt" not in bilesenler
        b = bilesenler["hymt2"]
        assert b["ad"].startswith("Hy-MT2 7B") and b["zorunluluk"] == "istege_bagli"
        assert b["surum"] == HYMT2_REVIZYON[:7]
        assert b["lisans"] == {"spdx": "Apache-2.0", "onay_gerekli": False,
                               "dagitim": "indirilir", "metin_url": hymt["lisans_gorunen"]}
        assert not [a for a in b["adimlar"] if a.get("tur") == "lisans_yaz"]
        sigar = b["donanim_kosulu"][0]
        assert sigar["tur"] == "model_sigar" and sigar["agirlik_bayt"] == 10000
        metin = str(veri)
        assert "Tencent HY Community" not in metin and "bolge" not in metin
        m = S.yonetici_modulleri(PROJECT_ROOT)
        assert S.manifest_dogrula(m, veri, PROJECT_ROOT)["stdlib"] == "geçti"
        # sihirbaz: lisans onayı istenmez
        lisans_mod = m["lisans"]
        assert not lisans_mod.onay_gerekli(b)

    def test_lisans_klasorunde_tencent_yok(self, surum, tmp_path):
        SA, S = surum.SA, surum.S
        agac, kucuk = _sentetik_hymt2_agaci()
        url = f"{SA.HF_KOKU}/api/models/{SA.HYMT_DEPO}/tree/{SA.HYMT_COMMIT}?recursive=true"
        hymt = S._hymt(_SahteHfOnbellegi(surum.ob, tmp_path, url, agac, kucuk), {})
        veri = _sentetik_manifest(surum, hymt)
        metin = S.oku_beni(veri, "1.0.0", {})
        # yayıncı adı (Tencent) bileşen adında kalır; Tencent HY lisansı ve kopyası yok
        assert "Tencent HY Community" not in metin and "tencent-hy/" not in metin
        assert f"{SA.HYMT_KLASORU}/LICENSE.txt" in metin
        assert "Hy-MT2 7B" in metin and "Apache-2.0" in metin


def _sentetik_manifest(surum, hymt):
    """packaging/surum/test_surum.py'deki sentetik ölçümlerin küçük kopyası (ağ yok)."""
    import hashlib
    S, ob, SA = surum.S, surum.ob, surum.SA

    def kayit(ad, bayt):
        return ob.Kayit(url=f"https://example.org/{ad}", yol=Path(ad), bayt=bayt,
                        sha256=hashlib.sha256(ad.encode()).hexdigest())

    def oge(kimlik, bayt, hedef, **ek):
        o = {"kimlik": kimlik, "url": f"https://files.pythonhosted.org/{kimlik}", "bayt": bayt,
             "sha256": hashlib.sha256(kimlik.encode()).hexdigest(), "hedef": hedef}
        o.update(ek)
        return o

    def tek(ad, **ek):
        return oge(ad, 1000, f"indirilen/tekerlekler/{ad}", tur="tekerlek", **ek)

    m = S.yonetici_modulleri(PROJECT_ROOT)
    tekerlekler = {
        "cekirdek": [tek("streamlit-1.55.0-py3-none-any.whl")],
        "mlx": [tek("mlx_metal-0.31.0-py3-none-macosx_14_0_arm64.whl")],
        "pdf": [tek("torch-2.10.0-cp312-none-macosx_11_0_arm64.whl")],
        "gguf": [tek("llama_cpp_python-0.3.35-py3-none-macosx_14_0_arm64.whl")],
    }
    datalab = [oge("datalab-layout-model.safetensors", 5000,
                   "modeller/datalab/layout/2025_09_23/model.safetensors", tur="dosya")]
    return S.manifest_kur(
        surum="1.0.0", kaynak={"kisa": "a6cccf0", "kirli": True}, sabitler={"MIN_MACOS": "14.0"},
        m=m, olcum_bilgisi={"tarih": "2026-10-17", "makine": "Apple M4 Max",
                            "macos": "26.7.1", "yontem": "sınama"},
        marka={"model_tirnakli": "“Yerel model ile çevir”"},
        pbs=kayit(SA.PBS_ARSIV_ADI, 25), uv=kayit("uv.tar.gz", 17),
        tectonic=kayit("t.tgz", 21),
        mactex={"bayt": 6_865_013_189, "sha256": "e" * 64, "sha512": "f" * 128,
                "son_degisiklik": "Tue, 24 Mar 2026 18:03:18 GMT"},
        tekerlekler=tekerlekler, datalab={"ogeler": datalab, "lisans_sha256": "a" * 64},
        hymt=hymt, disk={k: 10 for k in ("cekirdek", "mlx", "pdf", "tex-hafif", "gguf")},
        sayac=352, olcum_notu="sınama",
        kilit_surumleri={"marker-pdf": "1.10.2", "mlx": "0.31.0", "llama-cpp-python": "0.3.35"},
        bagimli={"cekirdek": [], "mlx": ["cekirdek"], "pdf": ["cekirdek", "mlx"],
                 "gguf": ["cekirdek"]})


class TestLisansKlasoru:
    def test_arsivde_tencent_kopyasi_yok(self, surum, tmp_path):
        import hashlib
        SA, S, ob = surum.SA, surum.S, surum.ob
        agac, kucuk = _sentetik_hymt2_agaci()
        url = f"{SA.HF_KOKU}/api/models/{SA.HYMT_DEPO}/tree/{SA.HYMT_COMMIT}?recursive=true"
        hymt = S._hymt(_SahteHfOnbellegi(ob, tmp_path, url, agac, kucuk), {})
        veri = _sentetik_manifest(surum, hymt)

        class _Spdx:
            def dosya(self, url, *, ad=None, **kwargs):
                yol = tmp_path / (ad or "x.txt")
                yol.write_text("SPDX metni", encoding="utf-8")
                return ob.Kayit(url=url, yol=yol, bayt=10,
                                sha256=hashlib.sha256(b"SPDX metni").hexdigest())

        kaynak = tmp_path / "kaynak"
        kaynak.mkdir()
        (kaynak / "LICENSE").write_text("GPL-3.0", encoding="utf-8")
        datalab = tmp_path / "MODEL_LICENSE"
        datalab.write_text("datalab", encoding="utf-8")
        hedef = tmp_path / "LICENSES"
        sonuc = S.lisanslari_hazirla(
            hedef, on=_Spdx(), kaynak={"dizin": kaynak, "commit": "a" * 40, "kirli": False},
            m=S.yonetici_modulleri(PROJECT_ROOT),
            datalab_lisans=ob.Kayit(url="https://x.invalid/M", yol=datalab, bayt=7, sha256="0" * 64),
            kilit_surumleri={}, surum="1.0.0", manifest_veri=veri, ucuncu_taraf={})
        assert not (hedef / "tencent-hy").exists()
        assert not any("tencent" in d.lower() for d in sonuc["dosyalar"])
        assert (hedef / "datalab" / SA.MARKER_LISANS_DOSYASI).is_file()


# ===========================================================================
# Kalem 2 (arka uçlar) — ham tamamlama uçları MLX ile aynı dizeyi, sohbet uçları
# tek kullanıcı mesajını alır (Hy-MT2 profili)
# ===========================================================================
def _req2(text=TEXT, max_tokens=256):
    from core.mt_engines.contracts import GenerationRequest
    return GenerationRequest(INSTRUCTION, text, max_tokens)


def _loaded2(spec):
    from core.mt_engines.backends import create_backend
    backend = create_backend(spec)
    backend.load()
    return backend, HYMTFormatEngine(spec)


class TestHamTamamlama:
    def test_llamacpp_create_completion(self, fake_llama, mt_isolation):
        from tests.fakes import write_fake_gguf
        path = write_fake_gguf(mt_isolation.models_dir / "Hy-MT2-7B-Q4_K_M.gguf", "hunyuan-dense")
        spec = registry.resolve_spec("gguf:Hy-MT2-7B-Q4_K_M.gguf")
        assert spec.format == "hymt" and spec.prompt_profile == "hymt2" and spec.path == str(path)
        backend, eng = _loaded2(spec)
        backend.generate(eng, _req2())
        name, kw = fake_llama.calls[-1]
        assert name == "create_completion"
        assert kw["prompt"] == f"<|startoftext|>{INSTRUCTION}\n\n{TEXT}<|extra_0|>"
        assert kw["prompt"] == eng.build_mlx_prompt(None, INSTRUCTION, TEXT)
        assert "<|extra_5|>" in kw["stop"] and "<|eos|>" in kw["stop"]
        assert kw["temperature"] == 0 and kw["top_p"] == 1.0     # bugünkü açgözlü çözümleme

    def test_ollama_ham_generate_ve_sohbet(self, fake_llm_server):
        srv = fake_llm_server("ollama", models=["hy-mt2"])
        raw_spec = EngineSpec(name="hymt2-ollama", backend="ollama", model="hy-mt2",
                              base_url=srv.url, source="user", format="hymt",
                              prompt_profile="hymt2", raw=True)
        backend, eng = _loaded2(raw_spec)
        backend.generate(eng, _req2())
        body = [b for b in srv.requests_to("/api/generate") if b.get("prompt")][-1]
        assert body["raw"] is True
        assert body["prompt"] == eng.build_mlx_prompt(None, INSTRUCTION, TEXT)
        assert "<|extra_4|>" not in body["prompt"]
        # raw kaydı yoksa sohbet ucu: tek kullanıcı mesajı (taban biçim)
        chat_spec = EngineSpec(name="hymt2-ollama-sohbet", backend="ollama", model="hy-mt2",
                               base_url=srv.url, source="user", format="hymt",
                               prompt_profile="hymt2")
        backend, eng = _loaded2(chat_spec)
        backend.generate(eng, _req2())
        assert srv.requests_to("/api/chat")[-1]["messages"] == [
            {"role": "user", "content": f"{INSTRUCTION}\n\n{TEXT}"}]

    def test_openai_ham_completions(self, fake_llm_server):
        srv = fake_llm_server("openai", models=["hy-mt2"])
        spec = EngineSpec(name="hymt2-openai", backend="openai", model="hy-mt2",
                          base_url=srv.base_url, source="user", format="hymt",
                          prompt_profile="hymt2", raw=True)
        backend, eng = _loaded2(spec)
        backend.generate(eng, _req2())
        body = [b for b in srv.requests_to("/v1/completions") if b.get("prompt")][-1]
        assert body["prompt"] == eng.build_mlx_prompt(None, INSTRUCTION, TEXT)
