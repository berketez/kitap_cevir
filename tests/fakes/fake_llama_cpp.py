"""Sahte ``llama_cpp`` modülü (llama-cpp-python yerine) — gerçek model YÜKLENMEZ.

``make_fake_llama_module()`` bağımsız bir modül nesnesi üretir; fixture
``fake_llama`` onu ``sys.modules["llama_cpp"]``'ye koyar. Böylece:

- ``importlib.util.find_spec("llama_cpp")`` sahte modülün ``__spec__``'ini döner
  (``__spec__`` None olsaydı ``find_spec`` ValueError verirdi);
- ``from llama_cpp import Llama`` sahte sınıfı verir.

Sahte ``Llama``:

- kurucu argümanlarını kaydeder (``mod.instances[i].kwargs``); ``model_path``
  yoksa gerçek kütüphane gibi ``ValueError("Model path does not exist: …")``;
  ``mod.config.load_error`` doluysa ``ValueError(load_error)`` (desteklenmeyen
  mimari benzetimi);
- ``create_chat_completion`` / ``create_completion`` OpenAI biçimli sözlük
  döner; üretim "token token" (sözcük sözcük) benzetilir: her adımda
  ``stopping_criteria(input_ids, logits)`` çağrılır (True -> durur,
  ``finish_reason "stop"``), ``max_tokens`` aşılırsa ``"length"``, ``stop``
  dizgilerinde kesilir; ``config.token_delay_s`` adım başına bekler.
- her çağrı ``mod.calls``'a ``(yöntem, kwargs)`` olarak eklenir.
- ``create_chat_completion(stream=True)`` gerçek kütüphane gibi parça üreteci
  döner (ilk parça ``delta.role``, sonra ``delta.content`` parçaları, son
  parçada ``finish_reason``); her akış ``mod.streams``'e
  ``{"yielded", "total", "closed_early"}`` olarak kaydedilir (üreteç erken
  kapatılınca ``closed_early`` True — "döngüden çıkıldı" kanıtı).

Varsayılan yanıt sahte sunucuyla aynı: sohbette son user içeriğinin ilk
boş satırdan sonrası, ham prompt'ta ``<|extra_4|>`` … ``<|extra_0|>`` arası
-> ``"ÇEVRİLDİ: " + metin``.

B4 (2026-11-11) eklemeleri (varsayılanlar eski davranışı AYNEN korur):

- ``real_chat_signature=True``: ``create_chat_completion`` kurulu 0.3.35'in
  imzasıyla — ``stopping_criteria`` parametresi YOK (gerçekte de yok; süre
  sınırı bu yolda ölçütle verilemez).
- Geri çevrilebilir sahte belirteçleme: ``tokenize(metin, add_bos, special)``
  parça kimlikleri, ``detokenize(kimlikler, special=...)`` aynı metni verir;
  ``special=True`` iken ``<|…|>`` biçimli dizgi TEK belirteçtir ve
  ``bos_text`` BOS kimliğine (1) döner. ``add_bos`` (None/True/False):
  ``_model.add_bos_token()`` ve üst veri ``tokenizer.ggml.add_bos_token``.
- ``create_completion(prompt=[kimlikler])``: gerçekteki gibi liste istemine
  BOS EKLENMEZ; dize istemine ``add_bos`` True ise eklenir (çift BOS
  benzetimi). İstem metni ``mod.prompts``'a kaydedilir; çağrı kaydında
  ``prompt`` istemin metni, verilen belirteç listesi ``prompt_tokens``. ``stream=True`` ->
  metin parçası üreteci (``choices[0].text``).
- ``mod.llama_chat_format.Jinja2ChatFormatter``: gerçek sınıfın sade eşi
  (korumalı jinja2, ``**kwargs`` şablona geçer -> ``enable_thinking``);
  işlenen istem -> mesaj eşlemesi tutulur, sahte üretim çevrilecek metni
  mesajdan bulur.
- ``context_length``: üst veri ``<mimari>.context_length`` (dize) ve
  ``n_ctx=0`` iken bağlam; ``n_ctx_train()`` (``_model``).
"""

from __future__ import annotations

import importlib.machinery
import inspect
import json
import os
import re
import time
import types
from typing import Any, Callable, Dict, List, Optional, Sequence

from .fake_llm_server import (
    THINK_BLOCK,
    default_reply,
    extract_chat_text,
    extract_prompt_text,
    stream_pieces,
)

__all__ = ["FAKE_LLAMA_VERSION", "make_fake_llama_module"]

FAKE_LLAMA_VERSION = "0.3.35-sahte"


def make_fake_llama_module(reply: Optional[Callable[..., str]] = None, *,
                           think_block: bool = False, prefix: str = "",
                           finish_reason: str = "stop", token_delay_s: float = 0.0,
                           load_error: Optional[str] = None,
                           chat_template: Optional[str] = None,
                           architecture: str = "qwen3",
                           real_chat_signature: bool = False,
                           add_bos: Optional[bool] = None,
                           bos_text: str = "<s>", eos_text: str = "</s>",
                           context_length: Optional[int] = None) -> types.ModuleType:
    """Yeni bir sahte ``llama_cpp`` modülü üret (ayarlar ``mod.config``'te, değiştirilebilir)."""
    mod = types.ModuleType("llama_cpp")
    mod.__spec__ = importlib.machinery.ModuleSpec("llama_cpp", None)
    mod.__version__ = FAKE_LLAMA_VERSION
    mod.__file__ = "<sahte llama_cpp>"
    mod.config = types.SimpleNamespace(
        reply=reply or default_reply,   # reply(text) ya da reply(text, kwargs) -> str
        think_block=think_block,
        prefix=prefix,
        finish_reason=finish_reason,
        token_delay_s=token_delay_s,
        load_error=load_error,
        chat_template=chat_template,
        architecture=architecture,
        real_chat_signature=real_chat_signature,
        add_bos=add_bos,
        bos_text=bos_text,
        eos_text=eos_text,
        context_length=context_length,
    )
    mod.instances = []   # oluşturulan Llama nesneleri
    mod.calls = []       # (yöntem adı, kwargs) — tüm nesneler
    mod.streams = []     # akışlı çağrıların kaydı
    mod.prompts = []     # create_completion'a giden istem metinleri (belirteç listesi çözülmüş)
    mod.rendered = {}    # Jinja2ChatFormatter: işlenen istem -> mesajlar
    mod.render_kwargs = []   # Jinja2ChatFormatter'a geçen ek değişkenler

    bos_id, eos_id = 1, 0
    special_re = re.compile(r"<\|[^\s<>|]{1,64}\|>")
    piece_re = re.compile(r"\s+|[^\s<]+|<")

    class StoppingCriteriaList(list):
        """Gerçekteki gibi: ölçütlerden biri True dönerse üretim durur."""

        def __call__(self, input_ids, logits) -> bool:
            return any(criterion(input_ids, logits) for criterion in self)

    class LogitsProcessorList(list):
        def __call__(self, input_ids, scores):
            for processor in self:
                scores = processor(input_ids, scores)
            return scores

    class Llama:
        def __init__(self, model_path: str, *, n_ctx: int = 512, n_gpu_layers: int = 0,
                     seed: int = 4294967295, verbose: bool = True, **kwargs: Any):
            self.kwargs: Dict[str, Any] = dict(model_path=model_path, n_ctx=n_ctx,
                                               n_gpu_layers=n_gpu_layers, seed=seed,
                                               verbose=verbose, **kwargs)
            mod.instances.append(self)
            cfg = mod.config
            if cfg.load_error:
                raise ValueError(cfg.load_error)
            if not os.path.exists(model_path):
                raise ValueError(f"Model path does not exist: {model_path}")
            self.model_path = model_path
            self._n_ctx = n_ctx if n_ctx or not cfg.context_length else cfg.context_length
            self.metadata: Dict[str, str] = {"general.architecture": cfg.architecture}
            if cfg.chat_template is not None:
                self.metadata["tokenizer.chat_template"] = cfg.chat_template
            if cfg.context_length:
                self.metadata[f"{cfg.architecture}.context_length"] = str(cfg.context_length)
            if cfg.add_bos is not None:
                self.metadata["tokenizer.ggml.add_bos_token"] = "true" if cfg.add_bos else "false"
            self.metadata["tokenizer.ggml.bos_token_id"] = str(bos_id)
            self.metadata["tokenizer.ggml.eos_token_id"] = str(eos_id)
            self._model = types.SimpleNamespace(
                add_bos_token=lambda: bool(cfg.add_bos),
                n_ctx_train=lambda: int(cfg.context_length or 0))
            self._vocab: Dict[str, int] = {cfg.bos_text: bos_id, cfg.eos_text: eos_id}
            self._pieces: Dict[int, str] = {bos_id: cfg.bos_text, eos_id: cfg.eos_text}
            self.calls: List[tuple] = []
            self.closed = False
            if cfg.real_chat_signature:
                self.create_chat_completion = self._real_signature_chat()

        # ---------------------------------------------------------- yardımcı
        def n_ctx(self) -> int:
            return self._n_ctx

        def _piece_id(self, piece: str) -> int:
            if piece not in self._vocab:
                new_id = len(self._pieces) + 2
                self._vocab[piece] = new_id
                self._pieces[new_id] = piece
            return self._vocab[piece]

        def tokenize(self, text: bytes, add_bos: bool = True, special: bool = False) -> List[int]:
            """Geri çevrilebilir sahte belirteçleme (``detokenize`` aynı metni verir)."""
            raw = text.decode("utf-8", "replace") if isinstance(text, bytes) else text
            out: List[int] = [bos_id] if add_bos else []
            pos = 0
            while pos < len(raw):
                m = special_re.match(raw, pos) if special else None
                if m is None:
                    m = piece_re.match(raw, pos)
                piece = m.group(0)
                if special and piece in (mod.config.bos_text, mod.config.eos_text):
                    out.append(bos_id if piece == mod.config.bos_text else eos_id)
                else:
                    out.append(self._piece_id(piece))
                pos = m.end()
            return out

        def detokenize(self, tokens: List[int], prev_tokens=None, special: bool = False) -> bytes:
            parts = []
            for tok in tokens:
                if tok in (bos_id, eos_id) and not special:
                    continue
                parts.append(self._pieces.get(tok, ""))
            return "".join(parts).encode("utf-8")

        def token_bos(self) -> int:
            return bos_id

        def token_eos(self) -> int:
            return eos_id

        def _real_signature_chat(self):
            """0.3.35 imzası: stopping_criteria YOK, **kwargs YOK (bilinmeyen ad TypeError)."""
            def create_chat_completion(messages, functions=None, function_call=None,
                                       tools=None, tool_choice=None, temperature=0.2,
                                       top_p=0.95, top_k=40, min_p=0.05, typical_p=1.0,
                                       stream=False, stop=[], seed=None,
                                       response_format=None, max_tokens=None,
                                       presence_penalty=0.0, frequency_penalty=0.0,
                                       repeat_penalty=1.0, tfs_z=1.0, mirostat_mode=0,
                                       mirostat_tau=5.0, mirostat_eta=0.1, model=None,
                                       logits_processor=None, grammar=None,
                                       logit_bias=None, logprobs=None, top_logprobs=None):
                return type(self).create_chat_completion(
                    self, messages, max_tokens=max_tokens, temperature=temperature,
                    top_p=top_p, repeat_penalty=repeat_penalty, stop=stop or None,
                    seed=seed, **({"stream": True} if stream else {}))
            return create_chat_completion

        def close(self) -> None:
            self.closed = True

        def _record(self, name: str, kwargs: Dict[str, Any]) -> None:
            self.calls.append((name, kwargs))
            mod.calls.append((name, kwargs))

        def _reply(self, text: str, kwargs: Dict[str, Any]) -> str:
            fn = mod.config.reply
            try:
                nparams = len(inspect.signature(fn).parameters)
            except (TypeError, ValueError):
                nparams = 1
            out = fn(text, kwargs) if nparams >= 2 else fn(text)
            out = mod.config.prefix + out
            if mod.config.think_block:
                out = THINK_BLOCK + out
            return out

        def _generate(self, content: str, max_tokens: Optional[int],
                      stop: Optional[Sequence[str]], stopping_criteria) -> tuple:
            """Sözcük sözcük üretim benzetimi -> (metin, finish_reason, token sayısı)."""
            finish = mod.config.finish_reason
            if stop:
                for s in ([stop] if isinstance(stop, str) else stop):
                    if s and s in content:
                        content = content.split(s, 1)[0]
                        finish = "stop"
            tokens = content.split(" ")
            produced: List[str] = []
            input_ids: List[int] = []
            for i, tok in enumerate(tokens):
                if max_tokens is not None and max_tokens > 0 and len(produced) >= max_tokens:
                    finish = "length"
                    break
                if mod.config.token_delay_s:
                    time.sleep(mod.config.token_delay_s)
                produced.append(tok)
                input_ids.append(i + 2)
                if stopping_criteria is not None and stopping_criteria(list(input_ids), []):
                    finish = "stop"
                    break
            return " ".join(produced), finish, len(produced)

        def _stream_chat(self, content: str, max_tokens: Optional[int]):
            """``stream=True``: parça üreteci (her içerik parçası bir token)."""
            pieces = stream_pieces(content)
            state = {"yielded": 0, "total": len(pieces), "closed_early": False}
            mod.streams.append(state)
            cid = f"chatcmpl-sahte-{len(mod.calls)}"

            def chunk(delta: Dict[str, Any], finish: Optional[str]) -> Dict[str, Any]:
                return {"id": cid, "object": "chat.completion.chunk", "created": 0,
                        "model": self.model_path,
                        "choices": [{"index": 0, "delta": delta, "logprobs": None,
                                     "finish_reason": finish}]}

            def gen():
                finished = False
                try:
                    yield chunk({"role": "assistant"}, None)
                    finish = mod.config.finish_reason
                    for piece in pieces:
                        if max_tokens is not None and max_tokens > 0 \
                                and state["yielded"] >= max_tokens:
                            finish = "length"
                            break
                        if mod.config.token_delay_s:
                            time.sleep(mod.config.token_delay_s)
                        state["yielded"] += 1
                        yield chunk({"content": piece}, None)
                    finished = True
                    yield chunk({}, finish)
                finally:
                    if not finished:
                        state["closed_early"] = True

            return gen()

        # ---------------------------------------------------------- üretim
        def create_chat_completion(self, messages: List[Dict[str, Any]], *,
                                   max_tokens: Optional[int] = None,
                                   temperature: float = 0.2, top_p: float = 0.95,
                                   repeat_penalty: float = 1.0,
                                   stop: Optional[Sequence[str]] = None,
                                   seed: Optional[int] = None,
                                   stopping_criteria=None, **kwargs: Any) -> Dict[str, Any]:
            call = dict(messages=messages, max_tokens=max_tokens, temperature=temperature,
                        top_p=top_p, repeat_penalty=repeat_penalty, stop=stop, seed=seed,
                        stopping_criteria=stopping_criteria, **kwargs)
            self._record("create_chat_completion", call)
            text = extract_chat_text(messages)
            if kwargs.get("stream"):
                return self._stream_chat(self._reply(text, call), max_tokens)
            content, finish, n = self._generate(self._reply(text, call), max_tokens,
                                                stop, stopping_criteria)
            return {
                "id": f"chatcmpl-sahte-{len(mod.calls)}", "object": "chat.completion",
                "created": 0, "model": self.model_path,
                "choices": [{"index": 0,
                             "message": {"role": "assistant", "content": content},
                             "logprobs": None, "finish_reason": finish}],
                "usage": {"prompt_tokens": len(text.split()), "completion_tokens": n,
                          "total_tokens": len(text.split()) + n},
            }

        def _prompt_text(self, prompt: Any) -> str:
            """Gerçekteki gibi: liste istemine BOS eklenmez; dize isteme
            ``add_bos`` True ise BOS (metni) eklenir (çift BOS benzetimi)."""
            if isinstance(prompt, list):
                return self.detokenize(prompt, special=True).decode("utf-8")
            text = prompt or ""
            if mod.config.add_bos:
                text = mod.config.bos_text + text
            return text

        def _stream_text(self, content: str, max_tokens: Optional[int], stopping_criteria):
            """create_completion(stream=True): metin parçası üreteci."""
            pieces = stream_pieces(content)
            state = {"yielded": 0, "total": len(pieces), "closed_early": False}
            mod.streams.append(state)

            def chunk(text: str, finish: Optional[str]) -> Dict[str, Any]:
                return {"id": "cmpl-sahte", "object": "text_completion", "created": 0,
                        "model": self.model_path,
                        "choices": [{"index": 0, "text": text, "logprobs": None,
                                     "finish_reason": finish}]}

            def gen():
                finished = False
                try:
                    finish = mod.config.finish_reason
                    ids: List[int] = []
                    for piece in pieces:
                        if max_tokens is not None and max_tokens > 0 \
                                and state["yielded"] >= max_tokens:
                            finish = "length"
                            break
                        if mod.config.token_delay_s:
                            time.sleep(mod.config.token_delay_s)
                        ids.append(len(ids) + 2)
                        if stopping_criteria is not None and stopping_criteria(list(ids), []):
                            finish = "stop"
                            break
                        state["yielded"] += 1
                        yield chunk(piece, None)
                    finished = True
                    yield chunk("", finish)
                finally:
                    if not finished:
                        state["closed_early"] = True

            return gen()

        def create_completion(self, prompt: Any, *, max_tokens: Optional[int] = 16,
                              temperature: float = 0.8, top_p: float = 0.95,
                              repeat_penalty: float = 1.0,
                              stop: Optional[Sequence[str]] = None,
                              seed: Optional[int] = None,
                              stopping_criteria=None, **kwargs: Any) -> Dict[str, Any]:
            prompt_text = self._prompt_text(prompt)
            # Kayıt: "prompt" her zaman istemin METNİ (belirteç listesi verildiyse
            # çözülmüş hâli; eski testler dizeyle karşılaştırır), verilen liste
            # AYNEN "prompt_tokens"ta (dize istemde None).
            call = dict(prompt=prompt if isinstance(prompt, str) else prompt_text,
                        prompt_tokens=list(prompt) if isinstance(prompt, list) else None,
                        max_tokens=max_tokens, temperature=temperature,
                        top_p=top_p, repeat_penalty=repeat_penalty, stop=stop, seed=seed,
                        stopping_criteria=stopping_criteria, **kwargs)
            self._record("create_completion", call)
            mod.prompts.append(prompt_text)
            messages = mod.rendered.get(prompt_text)
            text = (extract_chat_text(messages) if messages is not None
                    else extract_prompt_text(prompt_text))
            if kwargs.get("stream"):
                return self._stream_text(self._reply(text, call), max_tokens,
                                         stopping_criteria)
            content, finish, n = self._generate(self._reply(text, call), max_tokens,
                                                stop, stopping_criteria)
            return {
                "id": f"cmpl-sahte-{len(mod.calls)}", "object": "text_completion",
                "created": 0, "model": self.model_path,
                "choices": [{"index": 0, "text": content, "logprobs": None,
                             "finish_reason": finish}],
                "usage": {"prompt_tokens": len(text.split()), "completion_tokens": n,
                          "total_tokens": len(text.split()) + n},
            }

        def __call__(self, prompt: str, **kwargs: Any) -> Dict[str, Any]:
            return self.create_completion(prompt, **kwargs)

    def llama_supports_gpu_offload() -> bool:
        return True

    class _FormatterResponse:
        def __init__(self, prompt: str, stop: List[str], stopping_criteria):
            self.prompt = prompt
            self.stop = stop
            self.stopping_criteria = stopping_criteria
            self.added_special = True

    class Jinja2ChatFormatter:
        """``llama_cpp.llama_chat_format.Jinja2ChatFormatter``'ın sade eşi."""

        def __init__(self, template: str, eos_token: str, bos_token: str,
                     add_generation_prompt: bool = True,
                     stop_token_ids: Optional[List[int]] = None):
            import jinja2
            import jinja2.ext
            from jinja2.sandbox import ImmutableSandboxedEnvironment
            self.template = template
            self.eos_token = eos_token
            self.bos_token = bos_token
            self.add_generation_prompt = add_generation_prompt
            self.stop_token_ids = set(stop_token_ids) if stop_token_ids is not None else None
            env = ImmutableSandboxedEnvironment(loader=jinja2.BaseLoader(), trim_blocks=True,
                                                lstrip_blocks=True,
                                                extensions=[jinja2.ext.loopcontrols])
            env.filters["tojson"] = lambda x, **kw: json.dumps(x, ensure_ascii=False)
            self._environment = env.from_string(template)

        def __call__(self, *, messages, functions=None, function_call=None, tools=None,
                     tool_choice=None, **kwargs: Any) -> "_FormatterResponse":
            def raise_exception(message: str):
                raise ValueError(message)

            mod.render_kwargs.append(dict(kwargs))
            prompt = self._environment.render(
                messages=messages, eos_token=self.eos_token, bos_token=self.bos_token,
                raise_exception=raise_exception,
                add_generation_prompt=self.add_generation_prompt, functions=functions,
                function_call=function_call, tools=tools, tool_choice=tool_choice,
                strftime_now=lambda f: "", **kwargs)
            mod.rendered[prompt] = list(messages)
            criteria = None
            if self.stop_token_ids is not None:
                ids = self.stop_token_ids
                criteria = StoppingCriteriaList([lambda toks, logits: toks[-1] in ids])
            return _FormatterResponse(prompt, [self.eos_token], criteria)

    mod.llama_chat_format = types.SimpleNamespace(Jinja2ChatFormatter=Jinja2ChatFormatter)
    mod.Llama = Llama
    mod.StoppingCriteriaList = StoppingCriteriaList
    mod.LogitsProcessorList = LogitsProcessorList
    mod.llama_supports_gpu_offload = llama_supports_gpu_offload
    return mod
