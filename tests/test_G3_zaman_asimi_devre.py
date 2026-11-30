"""Asılı ya da aşırı yavaş yerel sunucu: art arda zaman aşımları devre kesiciye sayılır.

Sunucu bağlantıyı kabul edip yanıt vermiyorsa (çalıştırıcı GPU'da asılı
kaldı) ya da model her istekte zaman aşımını aşacak kadar yavaşsa, her istek
yalnız o parçanın hatası sayılırsa iş paragraf başına onlarca zaman aşımıyla
günlerce sürer. Art arda ``MT_HTTP_TIMEOUT_MAX_ITEMS`` istek zaman aşımına
uğrarsa devre açılır (``BackendUnavailable``; koşu "model kullanılamıyor"
ile biter, kaldığı yerden devam edilebilir). Araya giren başarılı yanıt
sayacı sıfırlar: tek tük uzun paragraf işi durdurmaz.

Sahte sunucular (tests/fakes): Ollama, LM Studio, OpenAI uyumlu.
"""
from __future__ import annotations

import pytest

from core.mt_engines import backends, contracts
from core.mt_engines.backends import create_backend
from core.mt_engines.base import EngineSpec
from core.mt_engines.chat import ChatTemplateEngine
from core.mt_engines.contracts import BackendUnavailable, GenerationRequest
from tests.fakes.fake_llm_server import FLAVORS

INSTR = "Translate from English to Turkish. Output only the translation."
# İstek zaman aşımı (sn) ve sahte sunucunun "asılı" bekleme süresi.
KISA_ZAMAN_ASIMI_S = 0.3
ASILI_BEKLEME_S = 3.0


def _spec(flavor: str, srv) -> EngineSpec:
    opts = {"request_timeout_s": KISA_ZAMAN_ASIMI_S}
    if flavor == "ollama":
        return EngineSpec(name="ollama:qwen3:8b", backend="ollama", model="qwen3:8b",
                          base_url=srv.url, source="adhoc", format="chat", options=opts)
    model = "qwen/qwen3-8b" if flavor == "lmstudio" else "qwen"
    kw = {"flavor": "lmstudio"} if flavor == "lmstudio" else {}
    return EngineSpec(name=f"openai:{srv.base_url}|{model}", backend="openai", model=model,
                      base_url=srv.base_url, source="adhoc", format="chat", options=opts,
                      **kw)


def _chat_path(flavor: str) -> str:
    return "/api/chat" if flavor == "ollama" else "/v1/chat/completions"


def _loaded(flavor, srv):
    spec = _spec(flavor, srv)
    backend = create_backend(spec)
    backend.load()
    return backend, ChatTemplateEngine(spec)


def _req(text: str) -> GenerationRequest:
    return GenerationRequest(INSTR, text, 256)


@pytest.fixture
def no_sleep(monkeypatch):
    monkeypatch.setattr(backends, "_sleep", lambda s: None)


@pytest.mark.parametrize("flavor", FLAVORS)
def test_art_arda_zaman_asimi_devreyi_acar(flavor, fake_llm_server, no_sleep, monkeypatch):
    monkeypatch.setattr(backends, "MT_HTTP_TIMEOUT_MAX_ITEMS", 3, raising=False)
    srv = fake_llm_server(flavor)
    backend, eng = _loaded(flavor, srv)
    srv.set_delay(_chat_path(flavor), ASILI_BEKLEME_S)
    for i in range(2):
        res = backend.generate(eng, _req(f"Paragraph number {i} is here."))
        assert res.error and backends.is_timeout_error(res.error)
        assert backend.health() is None
    with pytest.raises(BackendUnavailable) as exc:
        backend.generate(eng, _req("Paragraph number 2 is here."))
    message = str(exc.value)
    assert message == backend.health()
    assert "art arda 3 istekte" in message and "yanıt vermedi" in message
    # Devre açık: sonraki parça ağa gitmeden düşer.
    before = len(srv.requests_to(_chat_path(flavor)))
    with pytest.raises(BackendUnavailable):
        backend.generate(eng, _req("Another paragraph is here."))
    assert len(srv.requests_to(_chat_path(flavor))) == before


@pytest.mark.parametrize("flavor", FLAVORS)
def test_basarili_yanit_zaman_asimi_sayacini_sifirlar(flavor, fake_llm_server, no_sleep,
                                                      monkeypatch):
    monkeypatch.setattr(backends, "MT_HTTP_TIMEOUT_MAX_ITEMS", 3, raising=False)
    srv = fake_llm_server(flavor)
    backend, eng = _loaded(flavor, srv)
    path = _chat_path(flavor)
    # zaman aşımı, zaman aşımı, BAŞARI, zaman aşımı, zaman aşımı: hiçbir an
    # art arda 3 olmadı; devre kapalı kalır.
    plan = (True, True, False, True, True)
    for i, hang in enumerate(plan):
        if hang:
            srv.set_delay(path, ASILI_BEKLEME_S, times=1)
        res = backend.generate(eng, _req(f"Paragraph number {i} is here."))
        assert bool(res.error) == hang, (i, res.error)
    assert backend.health() is None


def test_akista_sessiz_sunucu_sayilir(fake_llm_server, no_sleep, monkeypatch):
    """Düşünen model akışla okunur; sunucu hiç parça göndermeden asılı
    kalırsa zaman aşımı aynı sayaca girer."""
    from tests.fakes import FakeModel, FakeReply

    monkeypatch.setattr(backends, "MT_HTTP_TIMEOUT_MAX_ITEMS", 2, raising=False)
    srv = fake_llm_server("ollama", models=[FakeModel("dusunur:7b", thinking=True)],
                          reply=lambda t: FakeReply(content="ÇEVİRİ", thinking="kısa"))
    spec = EngineSpec(name="ollama:dusunur:7b", backend="ollama", model="dusunur:7b",
                      base_url=srv.url, source="adhoc", format="chat",
                      options={"request_timeout_s": KISA_ZAMAN_ASIMI_S})
    backend = create_backend(spec)
    backend.load()
    eng = ChatTemplateEngine(spec)
    assert backend.use_stream()
    srv.set_delay("/api/chat", ASILI_BEKLEME_S)
    with pytest.raises(BackendUnavailable) as exc:
        for i in range(2):
            backend.generate(eng, _req(f"Paragraph number {i} is here."))
    assert "art arda 2 istekte" in str(exc.value)


def test_akista_veri_gelirken_dolan_sure_sayilmaz(fake_llm_server, no_sleep, monkeypatch):
    """Sunucu parça parça yazıyor ama süre doluyor: sunucu asılı değil, model
    bu parça için yavaş; devre açılmaz (düşünme bekçisinin alanı)."""
    from tests.fakes import FakeModel, FakeReply

    monkeypatch.setattr(backends, "MT_HTTP_TIMEOUT_MAX_ITEMS", 2, raising=False)
    srv = fake_llm_server("lmstudio",
                          models=[FakeModel("org/dusunur", thinking=True, loaded=True)],
                          stream_chunk_delay_s=0.05,
                          reply=lambda t: FakeReply(content=" ".join(["söz"] * 200)))
    spec = EngineSpec(name=f"openai:{srv.base_url}|org/dusunur", backend="openai",
                      model="org/dusunur", base_url=srv.base_url, source="adhoc",
                      format="chat", flavor="lmstudio",
                      options={"request_timeout_s": KISA_ZAMAN_ASIMI_S})
    backend = create_backend(spec)
    backend.load()
    eng = ChatTemplateEngine(spec)
    for i in range(3):
        res = backend.generate(eng, _req(f"Paragraph number {i} is here."))
        assert res.error and backends.is_timeout_error(res.error)
    assert backend.health() is None


def test_tek_paragrafin_kurtarma_zinciri_devreyi_tek_basina_acamaz():
    """Varsayılan eşik, TEK paragrafın en kötü durumda art arda gönderdiği
    istek sayısından büyük: toplu geçişte bir istek + kurtarma bütçesi kadar
    deneme. Sağlıklı sunucuda tek uzun paragraf işi durdurmaz."""
    from latex_pipeline.yerel_kurtarma import KURTARMA_DENEME_BUTCESI

    limit = getattr(backends, "MT_HTTP_TIMEOUT_MAX_ITEMS", None)
    assert isinstance(limit, int)
    assert limit > 1 + KURTARMA_DENEME_BUTCESI


def test_ileti_katalogda_ve_alanlari_belli():
    template = getattr(contracts, "MSG_SERVER_TIMEOUTS", None)
    assert template in contracts.MESSAGE_CATALOG.values()
    text = template.format(server="Ollama", count=3, seconds="2")
    assert text.startswith("Ollama art arda 3 istekte 2 sn içinde yanıt vermedi")
    assert "denenmeden geçildi" in text
