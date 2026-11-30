"""B4 (2026-11-11) — kaynak × özellik matrisi: Ollama, LM Studio, genel OpenAI uyumlu, GGUF.

Önerilen yolun (Hy-MT2, MLX) boru hattı özellikleri her kaynakta aynı mı ve
"model kullanılamıyor" koşulları her kaynakta çıkış 5'e giden aynı yoldan mı
geçiyor? Gerçek ``LatexTranslator`` (registry -> keşif -> arka uç) sahte
sunuculara / sahte ``llama_cpp``'ye bağlanır. Model YÜKLENMEZ, gerçek
Ollama / LM Studio'ya gidilmez; çeviri belleği kapalı. Cümleler sentetik.

1. Eşitlik (her kaynak): istem kitap sözlüğü terim bloğunu (sözlük-önce),
   yer tutucu koruma cümlesini ve kaynak dil adını taşır; LaTeX yapıları
   korunur, model ham LaTeX görmez.
2. İki davranış profili (Ek 1): HY-MT benzeri (yalnız çeviri) ve genel sohbet
   modeli benzeri (önsöz, tırnak, sona not, düşünme bloğu, tur sonu
   belirteci) — çıktı her iki profilde temiz.
3. Çıkış 5 koşulları: sunucu kapalı / dosya yok, model yok, çeviri ortasında
   kopma -> ``discovery.check_engine`` ya da ``translate_book``'un okuduğu
   sağlık iletisi (``_translator_backend_problem``) Türkçe nedenle dolu.
"""

from __future__ import annotations

import re

import pytest

from core.mt_engines import backends, discovery
from core.mt_engines.contracts import (
    MSG_GGUF_MISSING,
    MSG_LMSTUDIO_NOT_LOADED,
    MSG_MODEL_NOT_ON_SERVER,
    MSG_SERVER_LOST,
    SourcesConfig,
    build_engine_id,
)
from tests.fakes import write_fake_gguf

pytestmark = pytest.mark.sahte_sunucu

SAHTE_MODEL = "sahte-model"
GGUF_NAME = "Sahte-7B-Q4_K_M.gguf"
KAYNAKLAR = ("ollama", "lmstudio", "openai", "gguf")
TERM_SRC, TERM_TR = "Brücke", "köprü"
PLACEHOLDER_CLAUSE_HEAD = "Keep placeholder tokens like"

_WORDS = {"die": "bu", "ist": "dır", "lang": "uzun", "breit": "geniş", "der": "şu",
          "fluss": "nehir", "absatz": "paragraf", "einleitung": "giriş", "brücke": TERM_TR,
          "und": "ve", "siehe": "bakınız", "anhang": "ek"}
_PLACEHOLDER_SPLIT_RE = re.compile(r"(<<[A-Z]+_\d+>>)")
_WORD_RE = re.compile(r"[A-Za-zÄÖÜäöüß]+")


def _tr(text: str) -> str:
    """Sözcük sözcük sahte Türkçe; yer tutucular AYNEN (yalnız test verisi)."""
    def word(m: re.Match) -> str:
        out = _WORDS.get(m.group(0).lower(), "sözcük")
        return out.capitalize() if m.group(0)[0].isupper() else out
    return "".join(p if _PLACEHOLDER_SPLIT_RE.fullmatch(p) else _WORD_RE.sub(word, p)
                   for p in _PLACEHOLDER_SPLIT_RE.split(text))


def _chatty(text: str) -> str:
    """Genel sohbet modeli profili: önsöz + tırnak + sona not."""
    return f'Here is the translation:\n\n"{_tr(text)}"\n\nNote: I kept the tokens as they are.'


def _body(paragraphs: int = 6) -> str:
    return ("\\section{Einleitung}\n\n"
            "Die Brücke $x^2$ ist lang.\\footnote{Siehe Anhang.}\n\n"
            + "\n\n".join(f"Absatz {i} und der Fluss ist breit." for i in range(1, paragraphs + 1))
            + "\n")


_LATEX_KEPT = ("\\section{", "$x^2$", "\\footnote{")


# ---------------------------------------------------------------------------
# Kaynak kurulumu
# ---------------------------------------------------------------------------
class _Kaynak:
    """Bir kaynağın sahte arka ucu + motor kimliği + gönderilen istem metinleri."""

    def __init__(self, kind, engine_id, srv=None, llama=None, url=""):
        self.kind, self.engine_id, self.srv, self.llama, self.url = kind, engine_id, srv, llama, url

    def sent_texts(self):
        """Modele giden kullanıcı içerikleri (talimat + metin)."""
        if self.kind == "gguf":
            out = []
            for name, kw in self.llama.calls:
                msgs = kw.get("messages") or []
                out += [m.get("content", "") for m in msgs if m.get("role") == "user"]
            return out
        path = "/api/chat" if self.kind == "ollama" else "/v1/chat/completions"
        out = []
        for body in self.srv.requests_to(path):
            msgs = body.get("messages") or []
            out += [m.get("content", "") for m in msgs if m.get("role") == "user"
                    and m.get("content") != backends_warmup()]
        return out


def backends_warmup() -> str:
    from core.mt_engines.http_backends import WARMUP_TEXT
    return WARMUP_TEXT


def _sources(monkeypatch, *, ollama="http://127.0.0.1:9", lmstudio="http://127.0.0.1:9/v1"):
    cfg = SourcesConfig(ollama_url=ollama, lmstudio_url=lmstudio, openai_servers=())
    monkeypatch.setattr(discovery, "load_sources", lambda path=None: cfg)


def _kur(kind, fake_llm_server, fake_llama, mt_isolation, monkeypatch, reply=_tr):
    if kind == "gguf":
        write_fake_gguf(mt_isolation.models_dir / GGUF_NAME, "llama")
        fake_llama.config.reply = reply
        _sources(monkeypatch)
        return _Kaynak(kind, f"gguf:{GGUF_NAME}", llama=fake_llama)
    flavor = {"ollama": "ollama", "lmstudio": "lmstudio", "openai": "openai"}[kind]
    srv = fake_llm_server(flavor, models=[SAHTE_MODEL], reply=reply)
    if kind == "ollama":
        _sources(monkeypatch, ollama=srv.url)
        return _Kaynak(kind, f"ollama:{SAHTE_MODEL}", srv=srv, url=srv.url)
    if kind == "lmstudio":
        _sources(monkeypatch, lmstudio=srv.base_url)
        return _Kaynak(kind, f"lmstudio:{SAHTE_MODEL}", srv=srv, url=srv.base_url)
    _sources(monkeypatch)
    return _Kaynak(kind, build_engine_id("openai", SAHTE_MODEL, srv.base_url), srv=srv,
                   url=srv.base_url)


def _lt(engine_id, source_lang="de"):
    from latex_pipeline.config import PipelineConfig
    from latex_pipeline.translator import LatexTranslator
    return LatexTranslator(
        pipeline_config=PipelineConfig(translate=True, segment_timeout=30),
        mt_engine=engine_id, source_lang=source_lang, target_lang="tr",
        translation_overrides=dict(use_memory=False, glossary_mode="off",
                                   run_qa=False, check_consistency=False))


def _sozluk():
    from latex_pipeline.kitap_sozlugu import KitapSozlugu, SozlukGirdisi
    return KitapSozlugu([SozlukGirdisi(TERM_SRC, TERM_TR)], "de", istem_acik=True)


@pytest.fixture
def no_sleep(monkeypatch):
    calls = []
    monkeypatch.setattr(backends, "_sleep", lambda s: calls.append(s))
    return calls


# ---------------------------------------------------------------------------
# 1. Eşitlik: sözlük-önce, yer tutucu cümlesi, kaynak dil
# ---------------------------------------------------------------------------
@pytest.mark.parametrize("kind", KAYNAKLAR)
def test_istem_esitligi(kind, fake_llm_server, fake_llama, mt_isolation, monkeypatch, no_sleep):
    src = _kur(kind, fake_llm_server, fake_llama, mt_isolation, monkeypatch)
    lt = _lt(src.engine_id)
    lt.kitap_sozlugu_ata(_sozluk())
    out = lt.translate(_body())
    sent = src.sent_texts()
    assert sent, "modele istek gitmedi"
    term_lines = [t for t in sent if TERM_SRC in t.split("\n\n", 1)[-1]]
    assert term_lines, "terimli segment gönderilmedi"
    for text in term_lines:
        assert f"{TERM_SRC} = {TERM_TR}" in text            # sözlük-önce terim bloğu
    assert all("from German to Turkish" in t for t in sent)  # kaynak dil adı
    ph = [t for t in sent if re.search(r"<<[A-Z]+_\d+>>", t.split("\n\n", 1)[-1])]
    assert ph and all(PLACEHOLDER_CLAUSE_HEAD in t for t in ph)
    assert not any("$x^2$" in t or "\\footnote" in t for t in sent)   # ham LaTeX gitmez
    for token in _LATEX_KEPT:
        assert token in out, token
    assert "Köprü" in out or "köprü" in out
    assert "[MT_FAIL]" not in out and "<<" not in out
    assert lt.backend_health() is None


# ---------------------------------------------------------------------------
# 2. İki davranış profili: HY-MT benzeri ve genel sohbet benzeri
# ---------------------------------------------------------------------------
def _sohbet_gguf(text: str) -> str:
    return "<think>\nkısa düşünce\n</think>\n\n" + _chatty(text) + "<|im_end|>"


@pytest.mark.parametrize("kind,reply", [
    ("ollama", _tr),            # HY-MT benzeri: yalnız çeviri
    ("lmstudio", _chatty),      # genel sohbet: önsöz + tırnak + not
    ("openai", _chatty),
    ("gguf", _sohbet_gguf),     # + düşünme bloğu + tur sonu belirteci
])
def test_davranis_profilleri_temiz_cikti(kind, reply, fake_llm_server, fake_llama, mt_isolation,
                                          monkeypatch, no_sleep):
    src = _kur(kind, fake_llm_server, fake_llama, mt_isolation, monkeypatch, reply=reply)
    lt = _lt(src.engine_id)
    out = lt.translate(_body(paragraphs=3))
    for bad in ("Here is", "Note:", '"Paragraf', "<think>", "<|im_end|>", "[MT_FAIL]"):
        assert bad not in out, bad
    for i in range(1, 4):
        assert f"Paragraf {i} ve şu Nehir dır geniş." in out
    for token in _LATEX_KEPT:
        assert token in out, token
    assert lt.backend_health() is None


# ---------------------------------------------------------------------------
# 3. Çıkış 5 koşulları
# ---------------------------------------------------------------------------
class TestCikis5:
    @pytest.mark.parametrize("kind", ["ollama", "lmstudio", "openai"])
    def test_sunucu_kapali_on_kontrol(self, kind, mt_isolation, monkeypatch):
        closed = mt_isolation.closed_url
        _sources(monkeypatch, ollama=closed, lmstudio=closed + "/v1")
        engine_id = {"ollama": f"ollama:{SAHTE_MODEL}", "lmstudio": f"lmstudio:{SAHTE_MODEL}",
                     "openai": build_engine_id("openai", SAHTE_MODEL, closed + "/v1")}[kind]
        check = discovery.check_engine(engine_id)
        assert not check.ok and check.reason
        assert any(w in check.reason for w in ("kapalı", "yanıt vermiyor")), check.reason

    def test_gguf_dosya_yok_on_kontrol(self, fake_llama, mt_isolation):
        check = discovery.check_engine("gguf:Yok-7B-Q4_K_M.gguf")
        assert not check.ok
        assert check.reason == MSG_GGUF_MISSING.format(
            path=mt_isolation.models_dir / "Yok-7B-Q4_K_M.gguf")

    @pytest.mark.parametrize("kind", ["ollama", "lmstudio", "openai"])
    def test_model_yok_on_kontrol(self, kind, fake_llm_server, fake_llama, mt_isolation,
                                  monkeypatch):
        src = _kur(kind, fake_llm_server, fake_llama, mt_isolation, monkeypatch)
        missing = src.engine_id.replace(SAHTE_MODEL, "baska-model")
        if kind == "lmstudio":
            src.srv.jit = False   # isteğe bağlı yükleme kapalı: yalnız yüklüler listelenir
        check = discovery.check_engine(missing)
        assert not check.ok
        if kind == "lmstudio":
            assert check.reason == MSG_LMSTUDIO_NOT_LOADED.format(model="baska-model")
        else:
            assert "baska-model" in check.reason

    def test_gguf_yuklenemez_saglik_dolu(self, fake_llama, mt_isolation, monkeypatch):
        import translate_book
        write_fake_gguf(mt_isolation.models_dir / GGUF_NAME, "yeni-mimari")
        fake_llama.config.load_error = "unknown model architecture: 'yeni-mimari'"
        _sources(monkeypatch)
        lt = _lt(f"gguf:{GGUF_NAME}")
        lt.translate(_body(paragraphs=2))
        problem = translate_book._translator_backend_problem(lt)
        assert problem and "yüklenemedi" in problem

    @pytest.mark.parametrize("kind", ["ollama", "lmstudio", "openai"])
    def test_ceviri_ortasinda_kopma(self, kind, fake_llm_server, fake_llama, mt_isolation,
                                    monkeypatch, no_sleep):
        import translate_book
        state = {"n": 0, "src": None}

        def reply(text):
            state["n"] += 1
            if state["n"] == 3:
                state["src"].srv.stop()
            return _tr(text)

        src = _kur(kind, fake_llm_server, fake_llama, mt_isolation, monkeypatch, reply=reply)
        state["src"] = src
        lt = _lt(src.engine_id)
        out = lt.translate(_body(paragraphs=10))
        assert translate_book._translator_backend_problem(lt) == MSG_SERVER_LOST.format(
            url=src.url)
        assert "Absatz 10" in out              # kalan segment özgün kaldı (kayıp yok)
        for token in _LATEX_KEPT:
            assert token in out, token

    def test_gguf_uretim_ortasinda_coker(self, fake_llama, mt_isolation, monkeypatch, no_sleep):
        import translate_book
        state = {"n": 0}

        def reply(text):
            state["n"] += 1
            if state["n"] >= 3:
                raise RuntimeError("llama_decode returned -3")
            return _tr(text)

        src = _kur("gguf", None, fake_llama, mt_isolation, monkeypatch, reply=reply)
        lt = _lt(src.engine_id)
        out = lt.translate(_body(paragraphs=10))
        problem = translate_book._translator_backend_problem(lt)
        assert problem and "llama.cpp üretimi başarısız" in problem
        assert "Absatz 10" in out

    def test_model_yok_iletisi_genel_sunucu(self, fake_llm_server, fake_llama, mt_isolation,
                                            monkeypatch):
        src = _kur("openai", fake_llm_server, fake_llama, mt_isolation, monkeypatch)
        check = discovery.check_engine(build_engine_id("openai", "yok", src.url))
        assert check.reason == MSG_MODEL_NOT_ON_SERVER.format(
            model="yok", server=src.srv.host_port)
