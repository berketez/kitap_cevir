"""B4 (2026-11-11) — HTTP model kaynakları: Ollama, LM Studio, genel OpenAI uyumlu.

Yalnız sahte sunucu (tests/fakes): gerçek Ollama / LM Studio'ya gidilmez,
model yüklenmez. Girdiler sentetiktir.

Kapsam:
1. Ham tamamlama (HY-MT biçimi, ``raw``) durdurma dizileri: Ollama
   ``/api/generate`` ``options.stop`` ve OpenAI uyumlu ``/completions``
   ``stop`` motorun özel belirteçlerini taşır (llama.cpp ham yoluyla eşit);
   sunucu ``stop``'u reddederse alan düşürülüp istek yinelenir.
2. llama.cpp server ``GET /props``: yuva başına bağlam genel OpenAI uyumlu
   sunucuda bağlam sınırı olur (sığmayan istem gönderilmez, üretim sınırı
   kısılır); uç yoksa davranış değişmez; LM Studio'da uca gidilmez.
"""

from __future__ import annotations

import pytest

from core.mt_engines import backends
from core.mt_engines.backends import create_backend
from core.mt_engines.base import EngineSpec
from core.mt_engines.chat import ChatTemplateEngine
from core.mt_engines.contracts import MSG_CONTEXT_EXCEEDED, GenerationRequest
from core.mt_engines.hymt import HYMT_SPECIAL_TOKENS, HYMTFormatEngine

pytestmark = pytest.mark.sahte_sunucu

INSTR_DE = "Translate from German to Turkish. Output only the translation."
TEXT = "Die Brücke ist lang."
# Hy-MT2'nin ikinci EOS belirteci (hymt.HYMT2_EXTRA_STOP_TOKENS)
HYMT2_SECOND_EOS = "<|extra_5|>"


def _spec(backend: str, url: str, model: str, **kw) -> EngineSpec:
    kw.setdefault("format", "chat")
    name = f"{backend}:{model}" if backend == "ollama" else f"openai:{url}|{model}"
    return EngineSpec(name=name, backend=backend, model=model, base_url=url,
                      source="adhoc", **kw)


def _engine(spec: EngineSpec):
    return HYMTFormatEngine(spec) if spec.format == "hymt" else ChatTemplateEngine(spec)


def _loaded(spec: EngineSpec):
    backend = create_backend(spec)
    backend.load()
    return backend, _engine(spec)


@pytest.fixture
def no_sleep(monkeypatch):
    calls = []
    monkeypatch.setattr(backends, "_sleep", lambda s: calls.append(s))
    return calls


# ---------------------------------------------------------------------------
# 1. Ham tamamlama durdurma dizileri
# ---------------------------------------------------------------------------
class TestHamDurdurma:
    def test_ollama_generate_options_stop_hymt_belirtecleri(self, fake_llm_server):
        srv = fake_llm_server("ollama", models=["hy-mt"])
        spec = _spec("ollama", srv.url, "hy-mt", format="hymt", raw=True)
        backend, eng = _loaded(spec)
        res = backend.generate(eng, GenerationRequest(INSTR_DE, TEXT, 256))
        assert res.error is None
        body = [b for b in srv.requests_to("/api/generate") if b.get("prompt")][-1]
        assert body["raw"] is True
        stop = body["options"].get("stop")
        assert stop, "ham istekte durdurma dizisi yok"
        for token in HYMT_SPECIAL_TOKENS:
            assert token in stop
        # llama.cpp ham yoluyla aynı liste (tek kaynak: motorun belirteçleri)
        assert stop == [t for t in eng.input_strip_tokens() if t]

    def test_ollama_hymt2_ikinci_eos_durdurucuda(self, fake_llm_server):
        srv = fake_llm_server("ollama", models=["hy-mt2"])
        spec = _spec("ollama", srv.url, "hy-mt2", format="hymt", raw=True,
                     prompt_profile="hymt2")
        backend, eng = _loaded(spec)
        assert backend.generate(eng, GenerationRequest(INSTR_DE, TEXT, 256)).error is None
        body = [b for b in srv.requests_to("/api/generate") if b.get("prompt")][-1]
        assert HYMT2_SECOND_EOS in body["options"]["stop"]

    def test_isinma_istegi_durdurucusuz(self, fake_llm_server):
        # Isınma (boş istem) üretim değildir; gövdesi değişmez.
        srv = fake_llm_server("ollama", models=["hy-mt"])
        _loaded(_spec("ollama", srv.url, "hy-mt", format="hymt", raw=True))
        warm = [b for b in srv.requests_to("/api/generate") if not b.get("prompt")]
        assert warm and "stop" not in warm[0]["options"]

    def test_sohbet_ucu_degismez(self, fake_llm_server):
        # Sohbet biçiminde durdurucuyu sunucunun şablonu verir: gövdeye stop eklenmez.
        srv = fake_llm_server("ollama", models=["qwen3:8b"])
        backend, eng = _loaded(_spec("ollama", srv.url, "qwen3:8b"))
        assert backend.generate(eng, GenerationRequest(INSTR_DE, TEXT, 256)).error is None
        body = srv.requests_to("/api/chat")[-1]
        assert "stop" not in body["options"] and "stop" not in body

    def test_openai_completions_stop(self, fake_llm_server):
        srv = fake_llm_server("openai", models=["hy-mt"])
        spec = _spec("openai", srv.base_url, "hy-mt", format="hymt", raw=True)
        backend, eng = _loaded(spec)
        res = backend.generate(eng, GenerationRequest(INSTR_DE, TEXT, 256))
        assert res.error is None
        body = [b for b in srv.requests_to("/v1/completions") if b.get("max_tokens") != 1][-1]
        assert body["stop"] == [t for t in eng.input_strip_tokens() if t]

    def test_openai_stop_reddedilirse_alansiz_yinelenir(self, fake_llm_server, no_sleep):
        srv = fake_llm_server("openai", models=["hy-mt"], reject_body_keys=("stop",))
        spec = _spec("openai", srv.base_url, "hy-mt", format="hymt", raw=True)
        backend, eng = _loaded(spec)
        res = backend.generate(eng, GenerationRequest(INSTR_DE, TEXT, 256))
        assert res.error is None and res.text
        bodies = [b for b in srv.requests_to("/v1/completions") if b.get("max_tokens") != 1]
        assert "stop" in bodies[0] and "stop" not in bodies[-1]
        # yapışkan: sonraki istek alanı hiç göndermez
        backend.generate(eng, GenerationRequest(INSTR_DE, "Der Fluss ist breit.", 256))
        assert "stop" not in srv.requests_to("/v1/completions")[-1]


# ---------------------------------------------------------------------------
# 2. llama.cpp server GET /props -> bağlam sınırı
# ---------------------------------------------------------------------------
class TestLlamaServerBaglam:
    def test_props_baglami_sinir_olur(self, fake_llm_server):
        srv = fake_llm_server("openai", models=["qwen"], props_n_ctx=1024)
        backend, eng = _loaded(_spec("openai", srv.base_url, "qwen"))
        assert backend._ctx_limit == 1024
        res = backend.generate(eng, GenerationRequest(INSTR_DE, TEXT, 4096))
        assert res.error is None
        body = srv.requests_to("/v1/chat/completions")[-1]
        assert body["max_tokens"] < 1024

    def test_sigmayan_istem_gonderilmez(self, fake_llm_server):
        srv = fake_llm_server("openai", models=["qwen"], props_n_ctx=256)
        backend, eng = _loaded(_spec("openai", srv.base_url, "qwen"))
        before = len(srv.requests_to("/v1/chat/completions"))
        long_text = " ".join(["Satz"] * 900)
        res = backend.generate(eng, GenerationRequest(INSTR_DE, long_text, 512))
        assert res.error is not None
        assert res.error.startswith(MSG_CONTEXT_EXCEEDED.split("(", 1)[0].strip())
        assert len(srv.requests_to("/v1/chat/completions")) == before

    def test_kayittaki_num_ctx_daha_buyukse_sunucu_kazanir(self, fake_llm_server):
        srv = fake_llm_server("openai", models=["qwen"], props_n_ctx=2048)
        backend, _ = _loaded(_spec("openai", srv.base_url, "qwen",
                                   options={"num_ctx": 8192}))
        assert backend._ctx_limit == 2048

    def test_kayittaki_num_ctx_daha_kucukse_korunur(self, fake_llm_server):
        srv = fake_llm_server("openai", models=["qwen"], props_n_ctx=8192)
        backend, _ = _loaded(_spec("openai", srv.base_url, "qwen",
                                   options={"num_ctx": 4096}))
        assert backend._ctx_limit == 4096

    def test_llama_server_degilse_props_istenmez(self, fake_llm_server):
        # mlx_lm.server / vLLM / Jan: /v1/models öğesi llama.cpp'nin değil -> /props
        # isteği GİTMEZ (istek dizisi değişmez; İngilizce kilit testi), bağlam bilinmez.
        srv = fake_llm_server("openai", models=["qwen"])
        backend, _ = _loaded(_spec("openai", srv.base_url, "qwen"))
        assert backend._ctx_limit is None
        assert all(r.path != "/props" for r in srv.request_details)

    def test_lmstudio_props_istemez(self, fake_llm_server):
        srv = fake_llm_server("lmstudio", models=["qwen/qwen3-8b"])
        spec = EngineSpec(name="lmstudio:qwen/qwen3-8b", backend="openai",
                          model="qwen/qwen3-8b", base_url=srv.base_url,
                          flavor="lmstudio", source="adhoc", format="chat")
        _loaded(spec)
        assert all(r.path != "/props" for r in srv.request_details)
