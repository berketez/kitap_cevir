"""llama-cpp-python arka ucu: ``.gguf`` dosyasını süreç içinde doğrudan açar (TASARIM B.7).

llama-cpp-python İSTEĞE BAĞLI bağımlılıktır (KARARLAR 3): kurulu değilse
uygulama açılır, yalnız bu arka uç ``MSG_LLAMA_MISSING`` (+ kurulum komutu)
ile kullanılamaz. Modül yalnız ``importlib.util.find_spec`` ile aranır ve
yalnız ``load()`` içinde içe aktarılır (testte ``sys.modules`` ile değiştirilir).

- ``load()``: ``Llama(model_path, n_ctx, n_gpu_layers=-1, seed=0, verbose=False)``.
  Yükleme ana iş parçacığında ve zaman aşımı penceresinin dışında yapılır
  (MLX yüklemesiyle aynı; R3).
- Biçim ``chat`` -> ``create_chat_completion`` (şablon GGUF üst verisindeki
  ``tokenizer.chat_template``'ten gelir); biçim ``hymt`` -> ham
  ``create_completion`` (deneysel; HY-MT özel token'ları durdurucu).
- Süre sınırı: yöntem ``stopping_criteria`` kabul ediyorsa ölçüt
  ``time.monotonic() > son_an`` olduğunda üretimi durdurur ve öğe
  ``MSG_TIMEOUT`` alır — zombi üretim sınırlanır. Kurulu 0.3.35'te
  ``create_chat_completion`` bu parametreyi KABUL ETMİYOR (kaynak okundu,
  25 Eyl 2026); o yolda yalnız latex_pipeline'ın iş parçacığı zaman aşımı
  kalır (TASARIM B.7'deki yedek).
- Toplu üretim sıralıdır: ``Llama`` nesnesi iş parçacığı güvenli değildir.
- Düşünme (2026-09-28, KARARLAR 16): GGUF sohbet şablonu düşünme belirtisi
  taşıyorsa (``<think>``, ``enable_thinking``, harmony) ya da bir yanıtta
  düşünme ölçüldüyse sohbet yanıtı ``stream=True`` ile okunur: düşünme bütçeyi
  aşınca ya da süre dolunca döngüden çıkılır ve üreteç kapatılır (kurulu
  0.3.35 ``create_chat_completion`` düşünmeyi kapatacak şablon değişkeni
  almadığı için bütçe tek frendir). Düşünmeyen modelde çağrı değişmez.

B4 (2026-11-11) — öteki model kaynakları Beta çıkışı:

- Düşünme kapatma (``thinking.template_switch_effective``): GGUF şablonundaki
  ``enable_thinking`` anahtarı istemi gerçekten değiştiriyorsa (Qwen3,
  Qwen3.5+ ailesi) şablon kütüphanenin kendi biçimleyicisiyle
  (``llama_cpp.llama_chat_format.Jinja2ChatFormatter``; ``create_chat_completion``
  ile AYNI işleme) ``enable_thinking=False`` verilerek işlenir ve belirteç
  listesi ``create_completion``'a gider (MLX'in ``chat_template_kwargs`` yolu
  ile eşit). Biçimleyici yoksa / şablon işlenemezse kapatma yolu yapışkan
  olarak "kullanılamadı" sayılır ve sohbet ucuna dönülür.
- Süre sınırı sohbet yolunda da işler: kurulu 0.3.35 ``create_chat_completion``
  ``stopping_criteria`` almadığı için yanıt akışla okunur ve süre dolunca
  üreteç kapatılır (zombi üretim yok). Şablon ve ham yolda ölçüt verilir.
- Ham istem (HY-MT) belirteç listesi olarak verilir (``special=True``,
  ``add_bos=False``; model BOS istiyor ve istem BOS ile başlamıyorsa BOS
  eklenir): istem ``<|startoftext|>`` ile başladığı için kütüphanenin dize
  istemine eklediği BOS ile çift BOS oluşmaz.
- Bağlam (``resolve_n_ctx``): ``options.n_ctx`` ya da ``MT_CONTEXT_TOKENS``,
  modelin eğitim bağlamıyla (GGUF ``<mimari>.context_length``) sınırlı —
  Ollama ``num_ctx`` kuralıyla eşit; keşfin bellek kapısı aynı fonksiyonu
  kullanır.
- HY-MT ailesi şablonu taşıyan GGUF sohbet biçiminde açılırsa (dosya adı
  HY-MT demiyor) sohbet isteğine HY-MT özel belirteçleri durdurucu olarak
  eklenir (Hy-MT2'nin ikinci EOS'u ``<|extra_5|>`` GGUF'ta EOS sayılmayabilir).
"""

from __future__ import annotations

import importlib
import importlib.util
import inspect
import logging
import os
import re
import sys
import threading
import time
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional

from config.defaults import MT_CONTEXT_TOKENS

from . import backends as _b
from .contracts import (
    BACKEND_LABELS,
    BACKEND_LLAMACPP,
    FORMAT_HYMT,
    LLAMA_CPP_INSTALL_CMD,
    MSG_BAD_ID,
    MSG_CONTEXT_EXCEEDED,
    MSG_EMPTY_OUTPUT,
    MSG_GGUF_LOAD_FAILED,
    MSG_GGUF_MISSING,
    MSG_LLAMA_MISSING,
    MSG_THINK_BUDGET,
    MSG_TIMEOUT,
    THINKING_NONE,
    THINKING_OFF_TEMPLATE_KWARGS,
    THINKING_OFF_TEMPLATE_SWITCH,
    BackendUnavailable,
    GenerationRequest,
    GenerationResult,
)
from .thinking import ThinkingProfile, template_profile, template_text

logger = logging.getLogger(__name__)

__all__ = ["LlamaCppBackend", "llama_cpp_available", "LLAMA_MODULE"]

LLAMA_MODULE = "llama_cpp"
# llama-cpp-python bağlam aşımı iletisi: "Requested tokens (N) exceed context window of M"
_CONTEXT_EXCEEDED_RE = re.compile(
    r"requested\s+tokens\s*\((\d+)\)\s*exceed\s+context\s+window\s+of\s+(\d+)",
    re.IGNORECASE)
# Tam GPU yükü (-1 = tüm katmanlar); options.n_gpu_layers ile değişir (0 = yalnız CPU).
_ALL_GPU_LAYERS = -1
# Greedy üretimde çekirdek örnekleme kapalı
_TOP_P_GREEDY = 1.0
# llama-cpp-python'ın şablon biçimleyicisi (create_chat_completion'ın kullandığı sınıf)
_CHAT_FORMAT_ATTR = "llama_chat_format"
_FORMATTER_CLS = "Jinja2ChatFormatter"
# GGUF üst veri anahtarları (llama-cpp-python ``Llama.metadata``: değerler dize)
_META_TEMPLATE = "tokenizer.chat_template"
_META_ADD_BOS = "tokenizer.ggml.add_bos_token"
_META_TRUE = "true"
# HY-MT ailesi şablon izleri (hymt.HYMT_BOS / HYMT_USER_END): ikisi birlikte
# geçen GGUF şablonu HY-MT ailesidir (dosya adı ne derse desin).
_HYMT_TEMPLATE_MARKS = ("<|startoftext|>", "<|extra_0|>")
# Üretim yolları (süre sınırı ölçütünün kabulü yol başına denetlenir)
_MODE_CHAT, _MODE_RAW, _MODE_TEMPLATE = "chat", "raw", "template"


def resolve_n_ctx(options: Any, train_context: Optional[int] = None) -> int:
    """llama.cpp bağlamı: ``options.n_ctx`` ya da ``MT_CONTEXT_TOKENS``; modelin
    eğitim bağlamı (GGUF ``<mimari>.context_length``) biliniyorsa onunla sınırlı.

    B4 (2026-11-11): Ollama ``num_ctx`` kuralıyla eşit (``min(num_ctx,
    context_length)``); eğitim bağlamını aşan bağlam kalitesiz çıktı verir
    (llama.cpp uyarısı "n_ctx_per_seq > n_ctx_train"). Keşfin bellek kapısı
    (``discovery._gguf_context``) AYNI fonksiyonu kullanır: KV tahmini ile
    gerçek ayırma tutarlı kalır.
    """
    opts = options if isinstance(options, dict) else {}
    requested = _b._positive_int(opts.get("n_ctx")) or int(MT_CONTEXT_TOKENS)
    train = _b._positive_int(train_context)
    return min(requested, train) if train else requested


def _gguf_train_context(path: str) -> Optional[int]:
    """GGUF başlığındaki eğitim bağlamı (yalnız başlık okunur; model YÜKLENMEZ)."""
    try:
        from .discovery import read_gguf_meta   # çağrı anında: döngüsel içe aktarma olmasın
        meta = read_gguf_meta(Path(path))
    except Exception:   # başlık okunamadı: sınır yok (eski kural)
        return None
    if getattr(meta, "error", ""):
        return None
    return _b._positive_int(getattr(meta, "context_length", 0))


def is_hymt_template(template: Any) -> bool:
    """GGUF sohbet şablonu HY-MT ailesinin mi (``<|startoftext|>`` + ``<|extra_0|>``)."""
    text = template_text(template)
    return bool(text) and all(mark in text for mark in _HYMT_TEMPLATE_MARKS)


def llama_cpp_available() -> bool:
    """llama-cpp-python bulunuyor mu (içe AKTARMADAN)."""
    try:
        return importlib.util.find_spec(LLAMA_MODULE) is not None
    except (ValueError, ImportError):
        # sys.modules'ta __spec__'siz bir nesne varsa find_spec ValueError verir
        return sys.modules.get(LLAMA_MODULE) is not None


def _accepts_param(fn: Callable, name: str) -> bool:
    """Yöntem ``name`` adlı parametreyi AÇIKÇA kabul ediyor mu (**kwargs sayılmaz)."""
    try:
        return name in inspect.signature(fn).parameters
    except (TypeError, ValueError):
        return False


class LlamaCppBackend(_b.MTBackend):
    """``gguf:`` kimlikleri ve ``backend: "llamacpp"`` kayıtları."""

    kind = BACKEND_LLAMACPP

    def __init__(self, spec):
        super().__init__(spec)
        self.path = str(getattr(spec, "path", "") or "")
        if not self.path:
            raise BackendUnavailable(MSG_BAD_ID.format(
                engine_id=getattr(spec, "name", ""), why="GGUF dosya yolu yok"))
        self.raw = getattr(spec, "format", "") == FORMAT_HYMT
        self.n_ctx = resolve_n_ctx(self.options)
        self._llm: Any = None
        self._stopping_cls: Any = None
        self._deadline_ok: Dict[str, bool] = {_MODE_CHAT: False, _MODE_RAW: False}
        # B4: düşünme kapatma için şablon biçimleyicisi (yalnız istemi değiştiren
        # enable_thinking anahtarında ve kayıt düşünmeyi kapatmak istiyorsa)
        self._formatter: Any = None
        # B4: HY-MT ailesi şablonunda sohbet isteğine eklenen durdurucular
        self._chat_stop: List[str] = []
        self._llm_lock = threading.Lock()
        self._template_thinking = False   # GGUF sohbet şablonunda düşünme belirtisi
        # Şablon düşünmeyi üretim isteminde açıyor (ör. DeepSeek-R1 damıtması,
        # Qwen3 *-Thinking-2507): yanıt </think>'e kadar düşünmedir (VTD 2026-09-28).
        self._template_forced_open = False

    # ---------------------------------------------------------------- bilgi
    def describe(self) -> str:
        return f"{BACKEND_LABELS[BACKEND_LLAMACPP]} · {Path(self.path).name} · {self.path}"

    def max_parallel(self) -> int:
        return 1   # Llama nesnesi iş parçacığı güvenli değil

    def n_gpu_layers(self) -> int:
        value = self.options.get("n_gpu_layers")
        if value is None or isinstance(value, bool):
            return _ALL_GPU_LAYERS
        try:
            return int(value)
        except (TypeError, ValueError):
            return _ALL_GPU_LAYERS

    # ---------------------------------------------------------------- yükleme
    def load(self) -> None:
        self.check_circuit()
        if not llama_cpp_available():
            raise BackendUnavailable(MSG_LLAMA_MISSING, hint=LLAMA_CPP_INSTALL_CMD)
        if not os.path.isfile(self.path):
            raise BackendUnavailable(MSG_GGUF_MISSING.format(path=self.path))
        train = _gguf_train_context(self.path)
        requested = resolve_n_ctx(self.options)
        self.n_ctx = resolve_n_ctx(self.options, train)
        if self.n_ctx < requested:
            logger.warning("[MT ARKA UÇ] GGUF eğitim bağlamı %d token; istenen %d yerine %d "
                           "kullanılıyor", train, requested, self.n_ctx)
        try:
            module = importlib.import_module(LLAMA_MODULE)
            llama_cls = getattr(module, "Llama")
        except Exception:   # kırık kurulum (yerel kütüphane yüklenemedi vb.)
            raise BackendUnavailable(MSG_LLAMA_MISSING, hint=LLAMA_CPP_INSTALL_CMD) from None
        try:
            self._llm = llama_cls(
                model_path=self.path,
                n_ctx=self.n_ctx,
                n_gpu_layers=self.n_gpu_layers(),
                seed=self.seed(),
                verbose=False,
            )
        except Exception as exc:
            raise BackendUnavailable(MSG_GGUF_LOAD_FAILED.format(
                why=_b.short_detail(f"{type(exc).__name__}: {exc}"), path=self.path)) from None
        try:
            actual = _b._positive_int(self._llm.n_ctx())
        except Exception:
            actual = None
        if actual:
            self.n_ctx = actual
        self._stopping_cls = getattr(module, "StoppingCriteriaList", None)
        self._deadline_ok = {
            _MODE_CHAT: _accepts_param(self._llm.create_chat_completion, "stopping_criteria"),
            _MODE_RAW: _accepts_param(self._llm.create_completion, "stopping_criteria"),
        }
        metadata = getattr(self._llm, "metadata", None)
        template = metadata.get(_META_TEMPLATE) if isinstance(metadata, dict) else None
        self._template_thinking = (not self.raw) and _b.template_signals_thinking(template)
        self._template_forced_open = self._template_thinking and \
            _b.template_opens_thinking(template)
        # G2b-1: düşünme sınıfı (keşifle aynı kural; HY-MT ham biçimi düşünmez).
        profile = (ThinkingProfile(THINKING_NONE, basis="HY-MT ham biçimi") if self.raw
                   else template_profile(template, backend=BACKEND_LLAMACPP,
                                         soft_switch=_b.supports_no_think(self.spec)))
        self.thinking_monitor.set_profile(profile)
        self._formatter = None
        if (not self.raw and profile.off_path == THINKING_OFF_TEMPLATE_SWITCH
                and _b.wants_thinking_off(self.spec)):
            self._formatter = self._make_formatter(module, template)
        if not self.raw and is_hymt_template(template):
            self._chat_stop = self._hymt_stop_tokens()
            logger.warning("[MT ARKA UÇ] %s: GGUF şablonu HY-MT ailesinin ama motor sohbet "
                           "biçiminde; HY-MT özel belirteçleri durdurucu olarak ekleniyor",
                           self.describe())
        if not self.raw and not self._deadline_ok[_MODE_CHAT]:
            logger.info("[MT ARKA UÇ] Kurulu llama-cpp-python sohbet yolunda süre sınırı "
                        "(stopping_criteria) almıyor; yanıt akışla okunur, süre dolunca "
                        "üretim kesilir")
        if self.raw and not self._deadline_ok[_MODE_RAW]:
            logger.info("[MT ARKA UÇ] Kurulu llama-cpp-python ham yolda süre sınırı "
                        "(stopping_criteria) almıyor; yalnız iş parçacığı zaman aşımı geçerli")
        logger.info("[MT ARKA UÇ] %s hazır (n_ctx=%d, n_gpu_layers=%d)",
                    self.describe(), self.n_ctx, self.n_gpu_layers())
        self._log_thinking_profile()

    # ------------------------------------------------- şablon / belirteç (B4)
    def _make_formatter(self, module: Any, template: Any) -> Any:
        """Kütüphanenin şablon biçimleyicisi (create_chat_completion ile aynı sınıf ve
        aynı BOS/EOS); kurulamazsa None + kapatma yolu yapışkan "kullanılamadı"."""
        text = template_text(template)
        fmt_mod = getattr(module, _CHAT_FORMAT_ATTR, None)
        cls = getattr(fmt_mod, _FORMATTER_CLS, None)
        reason = ""
        formatter = None
        if text is None or cls is None:
            reason = "llama-cpp-python şablon biçimleyicisi bulunamadı"
        else:
            try:
                eos_id, bos_id = int(self._llm.token_eos()), int(self._llm.token_bos())
                formatter = cls(template=text, eos_token=self._token_text(eos_id),
                                bos_token=self._token_text(bos_id), stop_token_ids=[eos_id])
            except Exception as exc:   # şablon derlenemedi / belirteç okunamadı
                reason = _b.short_detail(f"{type(exc).__name__}: {exc}")
        if formatter is None:
            self.thinking_monitor.mark_off_unavailable(THINKING_OFF_TEMPLATE_SWITCH, reason)
            return None
        logger.info("[MT DÜŞÜNME] %s: düşünme GGUF şablonuyla kapatılıyor (enable_thinking=False; "
                    "şablon kütüphanenin biçimleyicisiyle işlenir)", self.describe())
        return formatter

    def _token_text(self, token: int) -> str:
        if token is None or token < 0:
            return ""
        try:
            return self._llm.detokenize([token], special=True).decode("utf-8", "replace")
        except Exception:   # belirteç metni okunamadı: şablon boş dizeyle işler
            return ""

    def _wants_bos(self) -> bool:
        """Model istemin başında BOS istiyor mu (llama.cpp ``add_bos_token``)."""
        model = getattr(self._llm, "_model", None)
        method = getattr(model, "add_bos_token", None)
        if callable(method):
            try:
                return bool(method())
            except Exception:   # iç API yok/değişti: üst veriye bak
                pass
        metadata = getattr(self._llm, "metadata", None)
        if isinstance(metadata, dict):
            return str(metadata.get(_META_ADD_BOS, "")).strip().lower() == _META_TRUE
        return False

    def _prompt_tokens(self, prompt: str) -> Optional[List[int]]:
        """Ham istemi belirteç listesine çevir (özel belirteçler tanınır, BOS tek).

        İstem zaten BOS ile başlıyorsa (HY-MT ``<|startoftext|>``) ikinci BOS
        eklenmez; model BOS istiyor ve istem onunla başlamıyorsa eklenir.
        Belirteçleme olmazsa None (çağıran dize istemle sürer — eski yol).
        """
        tokenize = getattr(self._llm, "tokenize", None)
        if not callable(tokenize):
            return None
        try:
            tokens = list(tokenize(prompt.encode("utf-8"), add_bos=False, special=True))
            bos = int(self._llm.token_bos())
        except Exception:   # belirteçleme yok/başarısız: eski dize yolu
            return None
        if self._wants_bos() and bos >= 0 and (not tokens or tokens[0] != bos):
            tokens.insert(0, bos)
        return tokens

    @staticmethod
    def _hymt_stop_tokens() -> List[str]:
        """HY-MT ailesinin özel belirteçleri (hymt.py tek kaynak; Hy-MT2 ikinci EOS dahil)."""
        from .hymt import HYMT2_EXTRA_STOP_TOKENS, HYMT_SPECIAL_TOKENS
        out: List[str] = []
        for token in list(HYMT_SPECIAL_TOKENS) + list(HYMT2_EXTRA_STOP_TOKENS):
            if token and token not in out:
                out.append(token)
        return out

    # ---------------------------------------------------------------- düşünme
    def thinking_capable(self) -> bool:
        return bool(self._template_thinking)

    def thinking_off_requested(self, hard: bool) -> bool:
        """Şablon yolunda her istek ``enable_thinking=False`` taşır (resmî kapatma)."""
        if self._formatter is not None and not self.raw:
            return True
        return super().thinking_off_requested(hard)

    # ---------------------------------------------------------------- üretim
    def generate_once(self, engine, req: GenerationRequest, *, hard: bool = False,
                      deadline: Optional[float] = None) -> GenerationResult:
        self.check_circuit()
        if self._llm is None:
            raise BackendUnavailable(MSG_GGUF_LOAD_FAILED.format(
                why="model yüklenmedi", path=self.path))
        timeout = self.request_timeout()
        if deadline is None:
            deadline = time.monotonic() + timeout
        # G2b-2: denemenin düşünme sınırı (kipte parçanın payı) ve zaman aşımı
        # iletisindeki süre (kipte parçanın süre sınırı; değilse istek zaman aşımı).
        budget = self.attempt_think_budget(req)
        label = self.attempt_time_label(req)
        state = {"timed_out": False}

        def _past_deadline(input_ids, logits) -> bool:
            if time.monotonic() > deadline:
                state["timed_out"] = True
                return True
            return False

        kwargs: Dict[str, Any] = {
            "max_tokens": int(req.max_tokens),
            "temperature": self.temperature(),
            "top_p": _TOP_P_GREEDY,
            "repeat_penalty": self.repeat_penalty(),
            "seed": self.seed(),
        }
        criteria: List[Callable] = []   # süre ölçütüne eklenecek ölçütler (şablon EOS)
        forced_open = self._template_forced_open
        if self.raw:
            mode = _MODE_RAW
            prompt = engine.build_raw_prompt(req.instruction, req.text)
            prompt_chars = len(prompt)
            stop: List[str] = [t for t in engine.input_strip_tokens() if t]
            if stop:
                kwargs["stop"] = stop
            # B4: belirteç listesi (çift BOS yok); olmazsa eski dize istem
            raw_prompt: Any = self._prompt_tokens(prompt) or prompt

            def _call(kw):
                return self._llm.create_completion(prompt=raw_prompt, **kw)
        else:
            mode = _MODE_CHAT
            messages = engine.build_chat_messages(req.instruction, req.text)
            if hard and _b.supports_no_think(self.spec):
                messages = _b.with_no_think(messages)
            prompt_chars = sum(len(m.get("content") or "") for m in messages)
            rendered = self._render(messages)
            if rendered is not None:
                # B4: şablon enable_thinking=False ile işlendi -> ham tamamlama
                mode = _MODE_TEMPLATE
                template_prompt = rendered.prompt
                tokens = self._llm.tokenize(template_prompt.encode("utf-8"),
                                            add_bos=not rendered.added_special, special=True)
                stop = [t for t in (rendered.stop or []) if isinstance(t, str) and t]
                stop += [t for t in self._chat_stop if t not in stop]
                if stop:
                    kwargs["stop"] = stop
                if rendered.stopping_criteria is not None:
                    criteria.extend(list(rendered.stopping_criteria))
                forced_open = _b.prompt_opens_thinking(template_prompt)

                def _call(kw):
                    return self._llm.create_completion(prompt=tokens, **kw)
            else:
                if self._chat_stop:
                    kwargs["stop"] = list(self._chat_stop)

                def _call(kw):
                    return self._llm.create_chat_completion(messages=messages, **kw)

        think_stream = mode != _MODE_RAW and self.use_stream()
        # B4: 0.3.35 create_chat_completion süre ölçütü almıyor -> yanıt akışla
        # okunur ve süre dolunca üreteç kapatılır (zombi üretim yok).
        deadline_ok = self._deadline_ok.get(_MODE_RAW if mode == _MODE_TEMPLATE else mode)
        stream = think_stream or (mode == _MODE_CHAT and not deadline_ok)
        if think_stream:
            kwargs["max_tokens"] = self.stream_max_tokens(req)
        if stream:
            kwargs["stream"] = True
        # F4-03: sınır bağlamda kalan yere kısılır; istem sığmıyorsa istek yok.
        requested = int(kwargs["max_tokens"])
        limit, early = _b.context_budget(prompt_chars, requested, self.n_ctx)
        if early:
            return GenerationResult(error=early)
        kwargs["max_tokens"] = limit
        if deadline_ok and self._stopping_cls is not None:
            kwargs["stopping_criteria"] = self._stopping_cls([_past_deadline] + criteria)
        elif criteria and self._stopping_cls is not None:
            kwargs["stopping_criteria"] = self._stopping_cls(criteria)

        meter = _b.ThinkingMeter(budget, req.text,
                                 forced_open=think_stream and forced_open)
        try:
            with self._llm_lock:
                out = _call(kwargs)
                if stream:
                    out = self._consume_stream(out, meter, deadline, state)
        except Exception as exc:
            text = f"{exc}"
            m = _CONTEXT_EXCEEDED_RE.search(text)
            if m:
                return GenerationResult(error=MSG_CONTEXT_EXCEEDED.format(
                    need=int(m.group(1)), ctx=int(m.group(2))))
            message = _b.MSG_GENERATE_FAILED.format(
                server=BACKEND_LABELS[BACKEND_LLAMACPP],
                detail=_b.short_detail(f"{type(exc).__name__}: {text}"))
            if self.record_failure(message):
                raise BackendUnavailable(self.health() or message) from None
            return GenerationResult(error=message)

        self.record_success()
        if stream:
            result = self._stream_result(meter, state, label)
        elif state["timed_out"]:
            return GenerationResult(error=MSG_TIMEOUT.format(
                seconds=_b.format_seconds(label)))
        else:
            result = self._parse(out, _MODE_RAW if mode == _MODE_TEMPLATE else mode,
                                 req.text, budget)
        return _b.context_overflow(result, limit, requested, prompt_chars, self.n_ctx)

    def _render(self, messages: List[Dict[str, str]]) -> Any:
        """Şablonu ``enable_thinking=False`` ile işle (B4); yol yoksa / işlenemezse None.

        İşleme hatası yolu bu koşu için kapatır (yapışkan "kullanılamadı";
        düşünme ölçümü ve düşünerek çeviri kipi bekçide sürer).
        """
        formatter = self._formatter
        if formatter is None:
            return None
        try:
            return formatter(messages=messages, **dict(THINKING_OFF_TEMPLATE_KWARGS))
        except Exception as exc:   # Jinja hatası: sohbet ucuna dön
            self._formatter = None
            self.thinking_monitor.mark_off_unavailable(
                THINKING_OFF_TEMPLATE_SWITCH,
                _b.short_detail(f"şablon işlenemedi: {type(exc).__name__}: {exc}"))
            return None

    def _consume_stream(self, chunks: Any, meter: "_b.ThinkingMeter", deadline: float,
                        state: Dict[str, Any]) -> None:
        """``stream=True`` parçalarını ölçerek oku; bütçe/süre aşılınca üreteci kapat."""
        try:
            for chunk in chunks:
                choices = chunk.get("choices") if isinstance(chunk, dict) else None
                choice = choices[0] if isinstance(choices, list) and choices \
                    and isinstance(choices[0], dict) else {}
                delta = choice.get("delta") if isinstance(choice.get("delta"), dict) else None
                if delta is None:
                    # create_completion akışı (ham / şablon yolu, B4): parça metni "text"
                    text = choice.get("text")
                    meter.add_content(text if isinstance(text, str) else None)
                else:
                    reasoning = delta.get("reasoning_content")
                    meter.add_thinking(reasoning if isinstance(reasoning, str) else None)
                    content = delta.get("content")
                    meter.add_content(content if isinstance(content, str) else None)
                if choice.get("finish_reason"):
                    reason = choice.get("finish_reason")
                    state["finish"] = "length" if reason == "length" else "stop"
                    state["done"] = True
                if meter.exceeded:
                    break
                if time.monotonic() > deadline:
                    state["timed_out"] = True
                    break
        finally:
            close = getattr(chunks, "close", None)
            if callable(close):
                close()
        return None

    def _stream_result(self, meter: "_b.ThinkingMeter", state: Dict[str, Any],
                       timeout: float) -> GenerationResult:
        fields = meter.result_fields()
        if meter.exceeded:
            logger.warning("[MT DÜŞÜNME] llama.cpp: düşünme %d token'da kesildi (sınır %d)",
                           meter.tokens, meter.budget)
            return GenerationResult(error=MSG_THINK_BUDGET.format(
                tokens=meter.tokens, budget=meter.budget), **fields)
        if state.get("timed_out"):
            return GenerationResult(error=MSG_TIMEOUT.format(
                seconds=_b.format_seconds(timeout)), **fields)
        finish = state.get("finish")
        if not meter.content.strip() or not meter.answer_text().strip():
            return GenerationResult(text="", finish_reason=finish, error=MSG_EMPTY_OUTPUT,
                                    output_tokens=meter.answer_tokens, **fields)
        return GenerationResult(text=meter.content, finish_reason=finish,
                                output_tokens=meter.answer_tokens, **fields)

    def _parse(self, out: Any, mode: str, source: str = "",
               budget: Optional[int] = None) -> GenerationResult:
        choices = out.get("choices") if isinstance(out, dict) else None
        if not isinstance(choices, list) or not choices or not isinstance(choices[0], dict):
            return GenerationResult(error=_b.MSG_BAD_RESPONSE.format(
                server=BACKEND_LABELS[BACKEND_LLAMACPP], detail="'choices' alanı yok"))
        first = choices[0]
        reason = first.get("finish_reason")
        finish = None if reason in (None, "") else ("length" if reason == "length" else "stop")
        if mode == "raw":
            content = first.get("text")
        else:
            message = first.get("message")
            content = message.get("content") if isinstance(message, dict) else None
        usage = out.get("usage") if isinstance(out.get("usage"), dict) else {}
        output_tokens = _b._positive_int(usage.get("completion_tokens"))
        meter = _b.ThinkingMeter(budget or self.think_budget, source)
        meter.add_whole(None, content if isinstance(content, str) else "")
        fields = meter.result_fields()
        if meter.tokens:
            output_tokens = None   # sayaç düşünmeyi de içerir; yanıt payı bilinmiyor
        if not isinstance(content, str) or not content.strip() \
                or not meter.answer_text().strip():
            error = (MSG_THINK_BUDGET.format(tokens=meter.tokens, budget=meter.budget)
                     if meter.exceeded else MSG_EMPTY_OUTPUT)
            return GenerationResult(text="", finish_reason=finish, error=error,
                                    output_tokens=output_tokens, **fields)
        return GenerationResult(text=content, finish_reason=finish,
                                output_tokens=output_tokens, **fields)
