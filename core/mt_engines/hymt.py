"""HY-MT biçim ailesi motoru — HY-MT 1.5 (bugünkü) ve Hy-MT2 istem profilleri.

HY-MT 1.5 profili (``prompt_profile`` boş ya da "hymt1.5"; ``hymt-7b``)
core/translator.py'nin 2026-07-27 öncesi gövdesine gömülü olan biçimi üretir;
davranış DEĞİŞMEMİŞTİR:

- MLX prompt'u: ``<|startoftext|>{talimat}<|extra_4|>{metin}<|extra_0|>``
  (<|extra_4|> sistem talimatını kullanıcı metninden ayırır; model talimatı
  çevrilecek içerik sanmaz)
- Çıktı temizliği: 4 özel token (<|eos|>, <|extra_0|>, <|extra_4|>,
  <|startoftext|>) süzülür
- Transformers yolu: taban sınıfın tek-user-mesajlı chat biçimi
- Ham tamamlama arka uçları (2026-09-25; llama.cpp ``create_completion``,
  Ollama ``/api/generate`` raw, OpenAI ``/completions``): ``build_raw_prompt``
  MLX prompt'uyla AYNI dizeyi verir. Sohbet uçlarında (Ollama ``/api/chat``,
  OpenAI ``/chat/completions``) taban ``build_chat_messages`` kullanılır —
  transformers yolunun birebir aynısı (TASARIM B.8).

Hy-MT2 profili ("hymt2"; ``hymt2-7b``, 2026-10-17 A1) aynı ailedendir: aynı
özel belirteçler, aynı MLX toplu üretim / ham tamamlama / düşünmeyen yol.
Farkı yalnız istemin yerleşimidir — kartın tek kullanıcı mesajı:

- MLX ve ham tamamlama: ``<|startoftext|>{talimat}\\n\\n{metin}<|extra_0|>``
  (kartın şablonunun tek kullanıcı mesajına ürettiği dizeyle aynı)
- Sohbet uçları: tek kullanıcı mesajı ``{talimat}\\n\\n{metin}`` (taban biçim)
- Çıktı temizliği: HY-MT belirteçleri + ikinci EOS belirteci ``<|extra_5|>``
  ve kartın istem cümlesinin baştaki yankısı (kaynakta yoksa)
- ``prompt_mode`` "card" / "delimiters": kartın istem cümleleri (varsayılan
  KAPALI; seçimi Berke'nin izniyle yapılacak gerçek model koşusu belirler)

Kaynak (Hy-MT2):
    Claim: Hy-MT2'nin varsayılan sistem istemi yoktur; çeviri isteği TEK
      kullanıcı mesajıdır: talimat + boş satır + kaynak metin (dil adı tam
      İngilizce ad, ör. "Turkish"). Şablon kullanıcı mesajını
      ``<|startoftext|>`` + içerik + ``<|extra_0|>`` diye sarar; sistem
      mesajı ``<|extra_4|>`` ile biter (Hy-MT2 kullanmaz). EOS belirteçleri
      127960 (<|eos|>) ve 127967 (<|extra_5|>).
    Evidence: https://huggingface.co/tencent/Hy-MT2-7B/blob/9b0eb4e8f001def3e5ff6469a0ac96fdb39ec223/README.md
      ("Hy-MT2 Translation Task Instruction Examples" tablosu, "Inference and
      Deployment": "our models do not have a default system_prompt"); aynı
      revizyonun chat_template.jinja, generation_config.json ve
      tokenizer_config.json dosyaları.
    Date checked: 2026-10-17
"""

from __future__ import annotations

import re
import shlex
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

from .base import EngineSpec, MTEngine

# HY-MT üretim çıktısından süzülen özel token'lar (sıra korunmuştur)
HYMT_SPECIAL_TOKENS: List[str] = [
    "<|eos|>", "<|extra_0|>", "<|extra_4|>", "<|startoftext|>",
]

# İstem iskeletinin özel belirteçleri (iki profilde aynı sözlük)
HYMT_BOS = "<|startoftext|>"
HYMT_SYSTEM_END = "<|extra_4|>"
HYMT_USER_END = "<|extra_0|>"

# ---------------------------------------------------------------------------
# İstem profilleri (EngineSpec.prompt_profile; yalnız format "hymt")
# ---------------------------------------------------------------------------
HYMT_PROFILE_V15 = "hymt1.5"   # sistem ayraçlı (bugünkü; boş profil de budur)
HYMT_PROFILE_V2 = "hymt2"      # kartın tek kullanıcı mesajı
HYMT_PROFILES: Tuple[str, ...] = (HYMT_PROFILE_V15, HYMT_PROFILE_V2)

# Ad / dosya adından Hy-MT2 tahmini (keşif ve önekli kimlikler): "Hy-MT2-7B",
# "hymt2-7b", "Hy-MT2-7B-Q4_K_M.gguf", "hy_mt_2". HY-MT 1.5 adları ("HY-MT1.5-7B",
# "hymt-7b-mlx") ve "hymt-20b" gibi başka sayılar eşleşmez.
HYMT2_NAME_RE = re.compile(r"(?i)hy[-_]?mt[-_]?2(?!\d)")

# Hy-MT2 generation_config.json eos_token_id [127960, 127967]: <|eos|> zaten
# HY-MT listesinde; <|extra_5|> ikinci EOS'tur. Ham tamamlamada (llama.cpp,
# Ollama raw, /completions) durdurma listesine, çıktı temizliğine girer.
# HY-MT 1.5 listesi BİREBİR kalır (hymt-7b kilidi).
HYMT2_EXTRA_STOP_TOKENS: List[str] = ["<|extra_5|>"]

# ---------------------------------------------------------------------------
# Kartın istem cümleleri (README "Hy-MT2 Translation Task Instruction
# Examples", İngilizce sütun; kalın yazı / ters tırnak biçimlendirmedir, düz
# metin alındı; <br> satır sonu). {target_lang}: tam İngilizce dil adı.
# ---------------------------------------------------------------------------
HYMT2_CARD_DEFAULT_INSTRUCTION = (
    "Translate the following text into {target_lang}. Note that you should only "
    "output the translated result without any additional explanation:"
)
HYMT2_CARD_DELIMITERS_INSTRUCTION = (
    "Please accurately translate the following text into {target_lang}.\n"
    "You must retain the exact same number of delimiters in the translation. "
    "Strictly do not omit, escape, or translate these symbols, and pay close "
    "attention to their placement."
)

# EngineSpec.prompt_mode (yalnız Hy-MT2 profili)
PROMPT_MODE_PIPELINE = "pipeline"       # boru hattının talimatı (varsayılan; "" de budur)
PROMPT_MODE_CARD = "card"               # her segmentte kartın varsayılan istemi
PROMPT_MODE_DELIMITERS = "delimiters"   # yer tutuculu segmentte "Delimiters", diğerlerinde kart
PROMPT_MODES: Tuple[str, ...] = (PROMPT_MODE_PIPELINE, PROMPT_MODE_CARD, PROMPT_MODE_DELIMITERS)

# EngineSpec.sampling
SAMPLING_GREEDY = "greedy"   # bugünkü politika: temperature 0 / argmax, tekrar cezası yok
SAMPLING_CARD = "card"       # EngineSpec.card_sampling (yalnız açıkça seçilince)
SAMPLINGS: Tuple[str, ...] = (SAMPLING_GREEDY, SAMPLING_CARD)
# card_sampling'de tanınan anahtarlar (README "Inference and Deployment" JSON'u)
CARD_SAMPLING_KEYS: Tuple[str, ...] = (
    "temperature", "top_p", "top_k", "repetition_penalty", "max_tokens")

# Hy-MT2 1.8B / 7B için kartın önerdiği örnekleme (README "Inference and
# Deployment", revizyon 9b0eb4e…, 2026-10-17). DİKKAT — aynı revizyonun
# generation_config.json'ı top_p 0.8 der (diğerleri aynı: temperature 0.7,
# top_k 20, repetition_penalty 1.05); README değeri alındı, çelişki A1 raporunda.
# Varsayılan çözümleme açgözlü KALIR; bu değerler yalnız sampling "card" ile.
HYMT2_7B_CARD_SAMPLING: Dict[str, Any] = {
    "temperature": 0.7,
    "top_p": 0.6,
    "top_k": 20,
    "repetition_penalty": 1.05,
    "max_tokens": 4096,
}

# ---------------------------------------------------------------------------
# Nicemli Hy-MT2 (B5, 11 Kasım 2026): 16 ve 24 GB Mac için seçenek
# ---------------------------------------------------------------------------
# Yerleşik motor kimliği -> (bit, grup boyu). Ağırlıklar bf16 Hy-MT2'den
# kullanıcının makinesinde mlx-lm ile üretilir (``convert_hint``; kurulum
# sihirbazında "mlx_nicemle" adımı). Grup boyu mlx-lm "affine" kipinin
# varsayılanıdır (mlx_lm.utils.quantize_model defaults_for_mode: (64, 4)).
# Kurulum sihirbazında otomatik nicemleme seçeneği kapalıdır; 8 bit sürüm,
# tam model sığmayan Mac'te öneri olarak gösterilir. Varsayılan model DEĞİŞMEZ.
MLX_QUANT_GROUP_SIZE = 64
HYMT2_QUANT_VARIANTS: Dict[str, Tuple[int, int]] = {
    "hymt2-7b-8bit": (8, MLX_QUANT_GROUP_SIZE),
    "hymt2-7b-4bit": (4, MLX_QUANT_GROUP_SIZE),
}
# Nicemli seçeneğin kaynağı: yerel bf16 klasörü (registry "hymt2-7b" local_dir)
# varsa o, yoksa spec'in Hugging Face kimliği (mlx_lm.convert kendisi indirir).
HYMT2_BF16_LOCAL_DIR = "hymt2-7b"
_NOSYNC = ".nosync"


def quant_variant_of(spec: Optional[EngineSpec]) -> Optional[Tuple[int, int]]:
    """Nicemli yerleşik Hy-MT2 motorunun (bit, grup boyu); değilse None."""
    if getattr(spec, "source", "") != "builtin":
        return None
    return HYMT2_QUANT_VARIANTS.get(getattr(spec, "name", ""))


# Kartın istem cümlesinin çıktının BAŞINDA yankısı (yalnız Hy-MT2 profili;
# kaynakta aynı cümle varsa dokunulmaz). latex_pipeline/patterns.py'deki
# "translate the following" kalıbı yalnız üç sözcüğü siliyor, cümlenin geri
# kalanı çıktıda kalırdı; burada cümle bütün olarak ve yalnız başta silinir.
_CARD_ECHO_CORES: Tuple[str, ...] = (
    r"Translate the following text into [^\n.:]{1,40}\.\s*Note that you should only "
    r"output the translated result without any additional explanation\s*:?",
    r"Please accurately translate the following text into [^\n.:]{1,40}\.\s*You must "
    r"retain the exact same number of delimiters in the translation\.\s*Strictly do "
    r"not omit, escape, or translate these symbols, and pay close attention to their "
    r"placement\.?",
)
# (çıktının başı, kaynağın herhangi bir yeri) kalıp çiftleri
_CARD_ECHO_RES: Tuple[Tuple["re.Pattern[str]", "re.Pattern[str]"], ...] = tuple(
    (re.compile(r"\A\s*" + core + r"[ \t]*\n*", re.IGNORECASE),
     re.compile(core, re.IGNORECASE))
    for core in _CARD_ECHO_CORES)


def guess_hymt_profile(name: str) -> str:
    """Klasör / dosya / model adından HY-MT istem profili: Hy-MT2 ise "hymt2", değilse "".

    Boş profil HY-MT 1.5 biçimidir (bugünkü varsayılan; ``guess_format``
    "hymt" dediği her ad için geçerli kalır).
    """
    return HYMT_PROFILE_V2 if HYMT2_NAME_RE.search(name or "") else ""


def is_hymt2(spec: Optional[EngineSpec]) -> bool:
    """Spec Hy-MT2 profilinde mi (format "hymt" + prompt_profile "hymt2")?"""
    return (getattr(spec, "format", "") == "hymt"
            and getattr(spec, "prompt_profile", "") == HYMT_PROFILE_V2)


def card_sampling_of(spec: Optional[EngineSpec]) -> Optional[Dict[str, Any]]:
    """Seçilmişse kartın örnekleme ayarları, değilse None (açgözlü çözümleme).

    Yalnız ``sampling == "card"`` ve ``card_sampling`` doluyken sözlük döner;
    bilinmeyen anahtarlar atılır. Çağıranlar None'da bugünkü yolu AYNEN yürütür.
    """
    if getattr(spec, "sampling", "") != SAMPLING_CARD:
        return None
    values = getattr(spec, "card_sampling", None)
    if not isinstance(values, dict) or not values:
        return None
    picked = {k: values[k] for k in CARD_SAMPLING_KEYS if k in values}
    return picked or None


class HYMTFormatEngine(MTEngine):
    """HY-MT biçim ailesi: HY-MT1.5 (varsayılan) ve Hy-MT2 istem profilleri."""

    def __init__(self, spec: EngineSpec):
        super().__init__(spec)
        self._v2 = getattr(spec, "prompt_profile", "") == HYMT_PROFILE_V2
        # Kullanıcı spec'i ek strip token verdiyse HY-MT setinin üstüne eklenir
        merged = list(HYMT_SPECIAL_TOKENS)
        extra = list(HYMT2_EXTRA_STOP_TOKENS) if self._v2 else []
        for tok in extra + list(spec.strip_tokens):
            if tok and tok not in merged:
                merged.append(tok)
        self._strip = merged

    def input_strip_tokens(self) -> List[str]:
        # Girdi temizliğinde HY-MT'nin tam token seti kullanılır
        return list(self._strip)

    def convert_hint(self, models_dir: Path) -> str:
        """Model diskte yoksa gösterilecek dönüştürme komutu.

        Nicemli yerleşik Hy-MT2 (B5): ``-q --q-bits N --q-group-size G``; yerel
        bf16 klasörü (``models/hymt2-7b`` ya da ``.nosync``) varsa kaynak odur,
        yoksa Hugging Face kimliği. Öteki motorlarda taban komut AYNEN.
        """
        variant = quant_variant_of(self.spec)
        if variant is None:
            return super().convert_hint(models_dir)
        bits, group = variant
        target = models_dir / (self.spec.local_dir or self.spec.name)
        source: Any = self.spec.model_id or "<huggingface-model-id>"
        for name in (HYMT2_BF16_LOCAL_DIR, HYMT2_BF16_LOCAL_DIR + _NOSYNC):
            if (models_dir / name).is_dir():
                source = models_dir / name
                break
        # Yollar kabuk için tırnaklanır: paketli kurulumda model klasörü boşluk
        # içerir ("Application Support"); tırnaksız komut kopyalanınca bozulur.
        return (f"mlx_lm.convert --hf-path {shlex.quote(str(source))} "
                f"--mlx-path {shlex.quote(str(target))} "
                f"-q --q-bits {bits} --q-group-size {group}")

    def card_instruction(self, target_lang: str, *, is_heading: bool = False,
                         placeholders: bool = False) -> Optional[str]:
        # Yalnız Hy-MT2 profili ve açıkça seçilmiş kart kipi (varsayılan KAPALI).
        # Başlık için kartta ayrı kalıp yok: kart kipinde başlık da kartın
        # varsayılan istemini alır (is_heading bilerek kullanılmaz).
        if not self._v2:
            return None
        mode = getattr(self.spec, "prompt_mode", "") or PROMPT_MODE_PIPELINE
        lang = target_lang or "Turkish"
        if mode == PROMPT_MODE_DELIMITERS and placeholders:
            return HYMT2_CARD_DELIMITERS_INSTRUCTION.format(target_lang=lang)
        if mode in (PROMPT_MODE_CARD, PROMPT_MODE_DELIMITERS):
            return HYMT2_CARD_DEFAULT_INSTRUCTION.format(target_lang=lang)
        return None

    def build_mlx_prompt(self, tokenizer, instruction: str, text: str) -> str:
        # tokenizer bilerek kullanılmaz: HY-MT ham özel-token biçimi
        # chat template'e ihtiyaç duymaz (imza, chat tabanlı motorlarla
        # ortak olsun diye tokenizer alır).
        # Metin/talimat sanitize_input'tan geçer: kaynakta geçen literal
        # <|extra_0|> prompt'u ortadan bölerdi (sessiz içerik kaybı).
        if self._v2:
            # Kartın tek kullanıcı mesajı: sohbet uçlarının aldığı içerikle
            # AYNI dize, şablonun kullanıcı sarmalayıcısıyla.
            content = self.build_chat_messages(instruction, text)[0]["content"]
            return f"{HYMT_BOS}{content}{HYMT_USER_END}"
        safe_instruction = self.sanitize_input(instruction)
        safe_text = self.sanitize_input(text)
        return f"{HYMT_BOS}{safe_instruction}{HYMT_SYSTEM_END}{safe_text}{HYMT_USER_END}"

    def build_raw_prompt(self, instruction: str, text: str) -> str:
        # Ham tamamlama uçları için MLX prompt'uyla birebir aynı dize
        # (tokenizer'a ihtiyaç yok; bkz. build_mlx_prompt).
        return self.build_mlx_prompt(None, instruction, text)

    def clean_output(self, raw: str, source: str = "") -> str:
        # HY-MT 1.5: source bilerek kullanılmaz, temizlik değişmez (yalnız özel token).
        result = raw.strip()
        for tok in self._strip:
            result = result.replace(tok, "")
        if self._v2:
            result = self._strip_card_echo(result, source)
        return result.strip()

    @staticmethod
    def _strip_card_echo(result: str, source: str) -> str:
        """Hy-MT2: kartın istem cümlesinin çıktının başındaki yankısını sil.

        Kaynakta da geçen cümle meşru içeriktir (silinmez); yankıdan sonra
        hiçbir şey kalmıyorsa çıktı aynen döner (boş segment üretilmez).
        """
        for at_start, anywhere in _CARD_ECHO_RES:
            match = at_start.match(result)
            if not match or anywhere.search(source or ""):
                continue
            rest = result[match.end():].strip()
            if rest:
                result = rest
        return result
