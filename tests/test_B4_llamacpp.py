"""B4 (2026-11-11) — GGUF dosyası (llama-cpp-python) Beta çıkışı.

Model YÜKLENMEZ: sahte ``llama_cpp`` (tests/fakes/fake_llama_cpp.py) ve
0 tensörlü sahte GGUF başlıkları. Şablonlar sentetiktir (gerçek şablonların
yapısını taklit eder; metin kopyalanmadı).

1. Bağlam: ``n_ctx`` GGUF eğitim bağlamıyla sınırlı; keşfin bellek kapısı
   aynı değeri kullanır.
2. Ham HY-MT istemi belirteç listesi: kütüphanenin BOS'uyla çift BOS yok.
3. Sohbet yolunda süre sınırı: kurulu 0.3.35 ``create_chat_completion``
   ``stopping_criteria`` almaz; yanıt akışla okunur, süre dolunca kesilir.
4. Düşünme kapatma: istemi değiştiren ``enable_thinking`` anahtarlı şablon
   (Qwen3/Qwen3.5+ benzeri) kütüphanenin biçimleyicisiyle
   ``enable_thinking=False`` işlenir; keşif "kapatilabilir" der. Anahtarı
   yalnız düşünmeyi açan şablon (Gemma 4 benzeri) eski yoldan gider.
5. HY-MT ailesi şablonlu GGUF sohbet biçiminde açılırsa durdurucular eklenir.
"""

from __future__ import annotations

import time

import pytest

from config.defaults import MT_CONTEXT_TOKENS
from core.mt_engines import discovery
from core.mt_engines.backends import create_backend
from core.mt_engines.base import EngineSpec
from core.mt_engines.chat import ChatTemplateEngine
from core.mt_engines.contracts import (
    THINKING_ALWAYS,
    THINKING_CAN_DISABLE,
    THINKING_OFF_TEMPLATE_SWITCH,
    GenerationRequest,
)
from core.mt_engines.hymt import HYMTFormatEngine
from core.mt_engines.llamacpp_backend import is_hymt_template, resolve_n_ctx
from tests.fakes import write_fake_gguf

INSTR_TR = "Translate from English to Turkish. Output only the translation."
TEXT_EN = "The weather is nice today."
HYMT_BOS = "<|startoftext|>"

# Qwen3 / Qwen3.5+ benzeri: varsayılanda düşünmeyi açar, False ile boş blok koyar.
QWEN_LIKE_TEMPLATE = (
    "{% for m in messages %}{{ '<|im_start|>' + m.role + '\\n' + m.content + '<|im_end|>\\n' }}"
    "{% endfor %}{% if add_generation_prompt %}{{ '<|im_start|>assistant\\n' }}"
    "{% if enable_thinking is defined and enable_thinking is false %}"
    "{{ '<think>\\n\\n</think>\\n\\n' }}{% else %}{{ '<think>\\n' }}{% endif %}{% endif %}"
)
# Gemma 4 benzeri: anahtar yalnız düşünmeyi AÇAR; varsayılan düşünmez.
GEMMA_LIKE_TEMPLATE = (
    "{% if enable_thinking is defined and enable_thinking %}{{ '<|think|>' }}{% endif %}"
    "{% for m in messages %}{{ '<|turn>' + m.role + '\\n' + m.content + '<turn|>\\n' }}"
    "{% endfor %}{% if add_generation_prompt %}{{ '<|turn>model\\n' }}{% endif %}"
)
# HY-MT ailesi benzeri şablon (kullanıcı iletisini <|startoftext|> … <|extra_0|> sarar)
HYMT_LIKE_TEMPLATE = (
    "{% for m in messages %}{{ '<|startoftext|>' + m.content + '<|extra_0|>' }}{% endfor %}"
)


def _gguf_spec(path, fmt="chat", **kw) -> EngineSpec:
    return EngineSpec(name=f"gguf:{path.name}", backend="llamacpp", path=str(path),
                      format=fmt, source="adhoc", **kw)


def _loaded(spec):
    backend = create_backend(spec)
    backend.load()
    engine = HYMTFormatEngine(spec) if spec.format == "hymt" else ChatTemplateEngine(spec)
    return backend, engine


def _req(text=TEXT_EN, max_tokens=256):
    return GenerationRequest(INSTR_TR, text, max_tokens)


# ---------------------------------------------------------------------------
# 1. Bağlam
# ---------------------------------------------------------------------------
class TestBaglam:
    def test_resolve_n_ctx(self):
        assert resolve_n_ctx({}) == MT_CONTEXT_TOKENS
        assert resolve_n_ctx({}, MT_CONTEXT_TOKENS // 2) == MT_CONTEXT_TOKENS // 2
        assert resolve_n_ctx({}, MT_CONTEXT_TOKENS * 4) == MT_CONTEXT_TOKENS
        assert resolve_n_ctx({"n_ctx": 2048}, 4096) == 2048
        assert resolve_n_ctx({"n_ctx": 16384}, 4096) == 4096
        assert resolve_n_ctx({"n_ctx": 0}, None) == MT_CONTEXT_TOKENS

    def test_egitim_baglami_yukte_uygulanir(self, fake_llama, tmp_path):
        train = MT_CONTEXT_TOKENS // 2
        path = write_fake_gguf(tmp_path / "Kisa-7B-Q4_K_M.gguf", "llama", context_length=train)
        backend, _ = _loaded(_gguf_spec(path))
        assert fake_llama.instances[-1].kwargs["n_ctx"] == train
        assert backend.n_ctx == train

    def test_uzun_egitim_baglaminda_varsayilan(self, fake_llama, tmp_path):
        path = write_fake_gguf(tmp_path / "Uzun-7B-Q4_K_M.gguf", "llama",
                               context_length=MT_CONTEXT_TOKENS * 32)
        _loaded(_gguf_spec(path))
        assert fake_llama.instances[-1].kwargs["n_ctx"] == MT_CONTEXT_TOKENS

    def test_kesif_bellek_kapisi_ayni_baglam(self, fake_llama, tmp_path):
        train = MT_CONTEXT_TOKENS // 4
        path = write_fake_gguf(tmp_path / "Kisa-3B-Q4_K_M.gguf", "llama", context_length=train)
        meta = discovery.read_gguf_meta(path)
        spec = _gguf_spec(path)
        backend, _ = _loaded(spec)
        assert discovery._gguf_context(spec, meta) == backend.n_ctx == train


# ---------------------------------------------------------------------------
# 2. Ham HY-MT istemi: tek BOS
# ---------------------------------------------------------------------------
class TestHamTekBos:
    @pytest.mark.parametrize("add_bos", [True, False])
    def test_istem_tek_bos_ile_baslar(self, fake_llama, tmp_path, add_bos):
        fake_llama.config.add_bos = add_bos
        fake_llama.config.bos_text = HYMT_BOS
        path = write_fake_gguf(tmp_path / "Hy-MT2-7B-Q4_K_M.gguf", "hunyuan-dense")
        spec = _gguf_spec(path, fmt="hymt", prompt_profile="hymt2")
        backend, eng = _loaded(spec)
        res = backend.generate(eng, _req())
        assert res.error is None
        sent = fake_llama.prompts[-1]
        assert sent == eng.build_raw_prompt(INSTR_TR, TEXT_EN)
        assert sent.startswith(HYMT_BOS) and not sent.startswith(HYMT_BOS * 2)
        name, kw = fake_llama.calls[-1]
        assert name == "create_completion" and isinstance(kw["prompt_tokens"], list)
        assert kw["prompt"] == sent
        assert "<|extra_5|>" in kw["stop"]

    def test_bos_istemeyen_baska_bos(self, fake_llama, tmp_path):
        # Model BOS istiyor ama istem onunla başlamıyorsa BOS eklenir.
        fake_llama.config.add_bos = True
        fake_llama.config.bos_text = "<s>"
        path = write_fake_gguf(tmp_path / "HY-MT1.5-7B-Q8_0.gguf", "hunyuan-dense")
        backend, eng = _loaded(_gguf_spec(path, fmt="hymt"))
        backend.generate(eng, _req())
        assert fake_llama.prompts[-1] == "<s>" + eng.build_raw_prompt(INSTR_TR, TEXT_EN)


# ---------------------------------------------------------------------------
# 3. Sohbet yolunda süre sınırı (gerçek 0.3.35 imzası)
# ---------------------------------------------------------------------------
class TestSohbetSureSiniri:
    def test_zaman_asiminda_uretim_kesilir(self, fake_llama, tmp_path):
        fake_llama.config.real_chat_signature = True
        fake_llama.config.token_delay_s = 0.05
        fake_llama.config.reply = lambda t: " ".join(["sözcük"] * 60)
        path = write_fake_gguf(tmp_path / "Duz-7B-Q4_K_M.gguf", "llama")
        backend, eng = _loaded(_gguf_spec(path, options={"request_timeout_s": 0.2}))
        t0 = time.monotonic()
        res = backend.generate(eng, _req())
        assert res.error == "Model 0,2 sn içinde yanıt vermedi."
        assert time.monotonic() - t0 < 2.0
        assert fake_llama.streams and fake_llama.streams[-1]["closed_early"]

    def test_kisa_yanit_akisla_tam_gelir(self, fake_llama, tmp_path):
        fake_llama.config.real_chat_signature = True
        path = write_fake_gguf(tmp_path / "Duz-7B-Q4_K_M.gguf", "llama")
        backend, eng = _loaded(_gguf_spec(path))
        res = backend.generate(eng, _req(max_tokens=64))
        assert res.error is None and res.text == "ÇEVRİLDİ: " + TEXT_EN
        name, kw = fake_llama.calls[-1]
        assert name == "create_chat_completion" and kw["max_tokens"] == 64
        assert res.finish_reason == "stop"


# ---------------------------------------------------------------------------
# 4. Düşünme kapatma: GGUF şablonu enable_thinking=False ile
# ---------------------------------------------------------------------------
class TestSablonlaKapatma:
    def _qwen_like(self, fake_llama, tmp_path, **kw):
        fake_llama.config.chat_template = QWEN_LIKE_TEMPLATE
        fake_llama.config.real_chat_signature = True
        path = write_fake_gguf(tmp_path / "Yeni-27B-Q4_K_M.gguf", "qwen35",
                               chat_template=QWEN_LIKE_TEMPLATE)
        return path, _loaded(_gguf_spec(path, **kw))

    def test_kesif_kapatilabilir_der(self, fake_llama, tmp_path):
        path = write_fake_gguf(tmp_path / "Yeni-27B-Q4_K_M.gguf", "qwen35",
                               chat_template=QWEN_LIKE_TEMPLATE)
        profile = discovery.read_gguf_meta(path).thinking
        assert (profile.cls, profile.off_path) == (THINKING_CAN_DISABLE,
                                                   THINKING_OFF_TEMPLATE_SWITCH)

    def test_istem_enable_thinking_false_ile_islenir(self, fake_llama, tmp_path):
        _, (backend, eng) = self._qwen_like(fake_llama, tmp_path)
        assert backend.thinking_class() == THINKING_CAN_DISABLE
        res = backend.generate(eng, _req())
        assert res.error is None and res.text == "ÇEVRİLDİ: " + TEXT_EN
        name, kw = fake_llama.calls[-1]
        assert name == "create_completion" and isinstance(kw["prompt_tokens"], list)
        assert fake_llama.render_kwargs[-1] == {"enable_thinking": False}
        sent = fake_llama.prompts[-1]
        assert sent.endswith("<|im_start|>assistant\n<think>\n\n</think>\n\n")
        assert f"{INSTR_TR}\n\n{TEXT_EN}" in sent
        assert kw.get("stopping_criteria") is not None   # süre + EOS ölçütü
        assert not backend.thinking_mode()
        assert backend.thinking_off_requested(False)

    def test_kapatma_tutmazsa_yapiskan_kapatilamaz(self, fake_llama, tmp_path):
        _, (backend, eng) = self._qwen_like(fake_llama, tmp_path)
        fake_llama.config.reply = lambda t: "<think>\nuzun bir düşünce\n</think>\n\nBugün hava güzel."
        backend.generate(eng, _req())
        assert backend.thinking_monitor.off_failed
        assert backend.thinking_class() == THINKING_ALWAYS

    def test_think_null_kaydinda_dokunulmaz(self, fake_llama, tmp_path):
        _, (backend, eng) = self._qwen_like(fake_llama, tmp_path, think=None)
        backend.generate(eng, _req())
        assert fake_llama.calls[-1][0] == "create_chat_completion"
        assert fake_llama.render_kwargs == []

    def test_bicimleyici_yoksa_kapatma_kullanilamadi(self, fake_llama, tmp_path):
        del fake_llama.llama_chat_format
        _, (backend, eng) = self._qwen_like(fake_llama, tmp_path)
        assert backend.thinking_monitor.off_unavailable
        assert backend.thinking_class() == THINKING_ALWAYS
        backend.generate(eng, _req())
        assert fake_llama.calls[-1][0] == "create_chat_completion"

    def test_gemma_benzeri_sablon_eski_yol(self, fake_llama, tmp_path):
        fake_llama.config.chat_template = GEMMA_LIKE_TEMPLATE
        path = write_fake_gguf(tmp_path / "Gemma-12B-Q4_0.gguf", "gemma4",
                               chat_template=GEMMA_LIKE_TEMPLATE)
        backend, eng = _loaded(_gguf_spec(path))
        backend.generate(eng, _req())
        assert fake_llama.calls[-1][0] == "create_chat_completion"
        assert fake_llama.render_kwargs == []


# ---------------------------------------------------------------------------
# 5. HY-MT ailesi şablonu sohbet biçiminde
# ---------------------------------------------------------------------------
class TestHymtSablonuSohbette:
    def test_sablon_tespiti(self):
        assert is_hymt_template(HYMT_LIKE_TEMPLATE)
        assert not is_hymt_template(QWEN_LIKE_TEMPLATE)
        assert not is_hymt_template(None)

    def test_durdurucular_eklenir(self, fake_llama, tmp_path):
        fake_llama.config.chat_template = HYMT_LIKE_TEMPLATE
        path = write_fake_gguf(tmp_path / "ceviri-modeli-q4.gguf", "hunyuan-dense",
                               chat_template=HYMT_LIKE_TEMPLATE)
        backend, eng = _loaded(_gguf_spec(path))
        backend.generate(eng, _req())
        name, kw = fake_llama.calls[-1]
        assert name == "create_chat_completion"
        assert "<|extra_5|>" in kw["stop"] and "<|eos|>" in kw["stop"]

    def test_duz_sohbet_modelinde_durdurucu_yok(self, fake_llama, tmp_path):
        path = write_fake_gguf(tmp_path / "Duz-7B-Q4_K_M.gguf", "llama")
        backend, eng = _loaded(_gguf_spec(path))
        backend.generate(eng, _req())
        assert not fake_llama.calls[-1][1].get("stop")
