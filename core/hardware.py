"""Donanım kapısı: bu Mac'in yerel model için kullanılabilir belleği ve bir
modelin tahmini bellek gereksinimi (KARARLAR 17 ve 17a, 28 Eylül 2026).

Ölçüm GERÇEKTİR, uydurma sayı yoktur:

1. MLX: ``mx.device_info()`` (eski sürümlerde ``mx.metal.device_info()``) ->
   ``max_recommended_working_set_size`` (Metal'in
   ``recommendedMaxWorkingSetSize`` değeri) ve ``memory_size``. mlx-lm modeli
   yüklerken bellek sınırını da bu değere çeker (``mlx_lm.generate.wired_limit``).
2. MLX yoksa (ya da değer vermediyse) AYNI Metal değeri stdlib ``ctypes`` ile
   (``MTLCreateSystemDefaultDevice()`` -> ``recommendedMaxWorkingSetSize``;
   packaging/TASARIM.md A.3 ve §F F3, 5 Ekim 2026). Ölçüldü: bu Mac'te iki
   yol da 30.150.672.384 bayt verir. Kaynak yine ``SOURCE_METAL``'dir; MLX
   kurulmadan (kurulum sihirbazı, MLX'siz kurulum) yedeğe düşülmez.
3. Yedek: ``sysctl -n hw.memsize`` × ``HW_WORKING_SET_FALLBACK_RATIO``
   (kaynaklı oran; yedek kullanıldığı ``HardwareInfo.problem``'da yazar).
4. Hiçbiri alınamazsa "ölçülemedi": kapı AÇIK kalır, uyarı yazılır.

Çip adı ``sysctl -n machdep.cpu.brand_string``'ten (yoksa MLX'in
``device_name``'i ya da Metal aygıtının adı). Ölçüm süreç başına bir kez
yapılır (önbellek).

Tahmin (KARARLAR 17a; sayıların tek kaynağı config/defaults.py, kaynaklar
docs/DONANIM_VARSAYIMLARI.md)::

    gerekli = ağırlık (diskte / sunucuda ölçülen gerçek bayt)
            + KV önbelleği = katman × KV başlığı × (anahtar + değer boyutu)
                             × öğe baytı × token
            + çalışma payı = ağırlık × HW_WORKSPACE_FRACTION  (TEK varsayım)
    kullanılabilir = max_recommended_working_set_size

KV şekli modelin kendi üst verisinden okunur: MLX'te ``config.json``, GGUF'ta
başlık, Ollama'da ``/api/show`` ``model_info`` (GGUF anahtarlarıyla aynı).
Katmanları farklı modellerde (Gemma 4: katman başına KV başı, kayan pencereli
katmanlar) KV katman katman toplanır; kayan pencereli katmanın KV'si
pencereyle sınırlıdır (``HW_SWA_EXTRA_TOKENS``).
Okunamazsa ağırlıkla orantılı yedek kullanılır (referans modelin KV /
ağırlık oranı; ``KV_SOURCE_RATIO``).

İki kip vardır:

- ``MODE_BATCHED`` (süreç içi MLX): KV parça başına büyür ve toplu üretimde
  (``mlx_lm.batch_generate``) parça sayısıyla çarpılır. Token = giriş üst
  sınırı (``MT_MAX_INPUT_TOKENS``) + çıktı üst sınırı (çıktı token kuralı,
  toplu yolda en uzun parça ``MAX_SEGMENT_LENGTH``); tek parça yolunda çıktı
  tavanı ``MT_OUTPUT_TOKENS_CAP``. Sığan en büyük toplu iş boyutu
  (≤ ``DEFAULT_BATCH_SIZE_HYMT_LOCAL``) hesaplanır.
- ``MODE_CONTEXT`` (llama.cpp, Ollama, LM Studio): KV bağlam uzunluğu kadar
  baştan ayrılır; toplu iş yoktur.

Düşünerek çeviri (G2b-2, 2026-10-05; KARARLAR 22): düşünmesi kapatılamayan
modelde istek başına düşünme payı (``assess(think_tokens=...)``; keşif
"kapatilamaz" MLX modelinde pay tavanını, ``MT_THINK_ALLOWANCE_CAP_TOKENS``
ya da motorun ``options.think_budget``'ını verir) toplu kipte HER dizinin KV
token'ına eklenir: sığan toplu iş küçülür, toplu iş 1 bile sığmazsa mevcut
kural (kapı) geçerlidir. Bağlam kipinde KV bağlam kadar baştan ayrıldığı için
değişmez; pay bağlamın içinde kalır (tavan, giriş üst sınırı + en uzun
parçanın çeviri sınırı + tavan <= ``MT_CONTEXT_TOKENS`` olacak biçimde
seçildi — config/defaults.py).

Genel kapı: referans 4 bit 7B model toplu iş 1 ile sığmıyorsa "Yerel model
ile çevir" bu Mac'te kapalıdır.

Hükmün bağlayıcılığı (``MemoryFit.verdict``; 2026-09-30, MT-12): MLX / GGUF
dosyası ve Ollama modelinde "sığmaz" ENGELDİR (``VERDICT_BINDING``). LM Studio
ve OpenAI uyumlu sunucu KV şeklini bildirmez; oradaki tahmin ağırlıkla
orantılı yedektir (``KV_SOURCE_RATIO``) ve MoE / karma dikkatli modellerde
gerçeğin çok üstünde çıkar (lmstudio:qwen/qwen3.5-35b-a3b "~33,5 GB"). Bu
modellerde "sığmaz" yalnız gerekçeli UYARIDIR (``VERDICT_ADVISORY``): yükleme
ve bellek denetimi sunucunundur. Sunucunun şu an yüklü tuttuğu modele "sığmaz"
hükmü verilmez (``VERDICT_LOADED``; zaten çalışıyor). Bkz. ``server_verdict``.

GPU kalıcı bellek sınırı (B5, 2026-11-11): ``sysctl iogpu.wired_limit_mb``
elle ayarlanmışsa (0 = sistem varsayılanı) kullanılabilir bellek
``min(Metal önerisi, sınır)``'dır (``HardwareInfo.wired_limit_bytes``).

Katman türleri (B5, 2026-11-11; Ek 1 "tak-çıkar"): MLX ``config.json``'da
``layer_types`` (``sliding_attention`` / ``linear_attention``),
``full_attention_interval`` (Qwen3-Next / Qwen3.5) ve tamsayı
``sliding_window_pattern`` (Gemma 3) okunur: kayan pencereli katmanın KV'si
pencereyle sınırlıdır, doğrusal dikkatli katman KV tutmaz (sabit boyutlu
durum çalışma payının içinde). Kurallar mlx-lm'in ``make_cache``'iyle aynıdır.
Süreç içi MLX'te kayan pencere önbelleği ön doldurma sırasında pencere + parça
boyu kadar büyür (``RotatingKVCache``); pay dizi başına ``MT_MAX_INPUT_TOKENS``.

Ağırlık ayak izi (B5): ``dense_parameter_counts`` / ``mlx_quantized_weights_bytes``
model inmeden (kurulum sihirbazı, nicemli Hy-MT2 seçeneği) yoğun bir modelin
nicemlenmiş MLX ağırlığını ``config.json``'dan hesaplar;
``tied_head_duplicate_bytes`` Hugging Face özgün ağırlıklarında bağlı
gömmenin (``tie_word_embeddings``) diskte duran ama mlx-lm'in yüklemediği
``lm_head.weight`` kopyasını verir (Hy-MT2 7B: 1 049 944 064 bayt).

Hafif modüldür: yalnız stdlib + ``config.defaults``; ``mlx`` ve ``ctypes`` YALNIZ
ölçüm fonksiyonlarının, çıktı token kuralı (``core.mt_engines.backends``) YALNIZ
``output_token_limit``'in içinde içe aktarılır. İletiler ``oom``/``mps``/``cuda``/``out
of memory`` alt dizgilerini içermez (core/translator.py'nin bölme dalı).
"""

from __future__ import annotations

import logging
import math
import shutil
import subprocess
import threading
from dataclasses import dataclass, replace
from typing import Any, List, Mapping, Optional, Sequence, Tuple

from config.defaults import (
    DEFAULT_BATCH_SIZE_HYMT_LOCAL,
    HW_KV_DTYPE_BYTES,
    HW_OLLAMA_NUM_PARALLEL,
    HW_REFERENCE_HEAD_DIM,
    HW_REFERENCE_KV_HEADS,
    HW_REFERENCE_LAYERS,
    HW_REFERENCE_WEIGHTS_BYTES,
    HW_SWA_EXTRA_TOKENS,
    HW_SYSCTL_TIMEOUT_S,
    HW_WORKING_SET_FALLBACK_RATIO,
    HW_WORKSPACE_FRACTION,
    MAX_SEGMENT_LENGTH,
    MT_CONTEXT_TOKENS,
    MT_MAX_INPUT_TOKENS,
    MT_OUTPUT_TOKENS_CAP,
)

logger = logging.getLogger(__name__)

__all__ = [
    "HardwareInfo",
    "KvShape",
    "MemoryFit",
    "GateVerdict",
    "hardware_info",
    "kv_shape_from_hf_config",
    "kv_shape_from_gguf_keys",
    "gguf_needs_per_layer",
    "reference_kv",
    "fallback_kv_bytes_per_token",
    "ollama_context_tokens",
    "output_token_limit",
    "batch_sequence_tokens",
    "single_sequence_tokens",
    "batched_kv_tokens",
    "assess",
    "reference_fit",
    "general_gate",
    "too_big_label",
    "too_big_message",
    "server_verdict",
    "blocks",
    "fit_warning",
    "hardware_caption",
    "batch_note",
    "format_gb",
    "format_fit_gb",
    "apply_wired_limit",
    "tied_head_duplicate_bytes",
    "dense_parameter_counts",
    "mlx_quantized_weights_bytes",
]

# Ölçüm kaynağı (HardwareInfo.source)
SOURCE_METAL = "metal"        # Metal recommendedMaxWorkingSetSize (MLX ya da ctypes)
SOURCE_SYSCTL = "sysctl"      # yedek: hw.memsize × HW_WORKING_SET_FALLBACK_RATIO

# MLX'siz Metal ölçümü (F3): Objective-C çalışma zamanı ve Metal çerçevesi
# ctypes ile açılır, varsayılan aygıta üç ileti gönderilir. Seçici adları
# Apple'ın MTLDevice / NSString arayüzündeki adlardır.
_OBJC_LIBRARY = "objc"
_METAL_FRAMEWORK = "/System/Library/Frameworks/Metal.framework/Metal"
_SEL_RESPONDS = b"respondsToSelector:"
_SEL_WORKING_SET = b"recommendedMaxWorkingSetSize"
_SEL_NAME = b"name"
_SEL_UTF8 = b"UTF8String"

# GPU kalıcı (wired) bellek sınırı (B5, 2026-11-11). macOS Metal'in GPU'ya
# kalıcı ayırabileceği belleği bu sysctl ile sınırlar; 0 sistem varsayılanıdır
# (bu Mac'te 0, 2026-11-11). Kullanıcı ``sudo sysctl iogpu.wired_limit_mb=N``
# ile değiştirebilir. Sınır öneri değerinin ALTINA indirilmişse Metal'in önerisi
# sınırı aşan bir kapı verirdi (yükleme Metal bellek hatasıyla düşer); bu yüzden
# kullanılabilir = min(öneri, sınır). Sınır öneriden yüksekse öneri kalır
# (temkinli; mlx-lm de kalıcı sınırı öneri değerine çeker: generate.wired_limit).
# Claim: değer MiB cinsindendir (ad "_mb"; yaygın kullanımda 56 GiB için 57344).
# Evidence: bu Mac'te `sysctl iogpu.wired_limit_mb` = 0; birim Apple belgesinden
#   değil, yaygın kullanımdan. Confidence: medium. Date checked: 2026-11-11.
_WIRED_LIMIT_SYSCTL = "iogpu.wired_limit_mb"
_WIRED_LIMIT_UNIT_BYTES = 1 << 20

# config.json katman türleri (transformers ``layer_types`` değerleri; mlx-lm
# make_cache: llama.py / gpt_oss.py "sliding_attention" -> RotatingKVCache,
# qwen3_next.py / qwen3_5.py doğrusal katman -> ArraysCache, KV yok).
_LAYER_TYPE_SLIDING = "sliding_attention"
_LAYER_TYPE_LINEAR = "linear_attention"
_KIND_FULL, _KIND_SLIDING, _KIND_LINEAR = "full", "sliding", "linear"
# Yoğun olmayan (MoE) modelin config.json işaretleri: ayak izi formülü yalnız
# yoğun çözücü içindir; bunlarda ağırlık diskteki dosyadan ölçülür.
_MOE_CONFIG_KEYS = ("num_experts", "num_local_experts", "n_routed_experts",
                    "moe_intermediate_size", "num_experts_per_tok")
# Ağırlık öğe baytı (config.json torch_dtype; birim tanımı, varsayım değil).
_WEIGHT_DTYPE_BYTES = {"bfloat16": 2, "float16": 2, "float32": 4}
# mlx-lm "affine" nicemleme (mlx.core.quantize; mlx_lm.utils.quantize_model):
# her grupta bir ölçek + bir sapma, ikisi de ağırlığın özgün türünde (bf16 = 2
# bayt; 64'lük grupta ağırlık başına 0,5 bit). Desteklenen bit ve grup boyları
# MLX belgesindeki "affine" kipinin değerleridir; varsayılan grup 64
# (quantize_model defaults_for_mode: "affine" -> (64, 4)).
_QUANT_GROUP_VALUES = 2
_MLX_AFFINE_BITS = (2, 3, 4, 5, 6, 8)
_MLX_AFFINE_GROUP_SIZES = (32, 64, 128)
_BITS_PER_BYTE = 8
# Süreç içi MLX'te kayan pencere önbelleğinin dizi başına ek payı (B5): mlx-lm
# RotatingKVCache çok belirteçli güncellemede "the largest size is
# self.max_size + S - 1" (S = ön doldurma parçası; generate'te en çok
# prefill_step_size 2048, batch_generate'te 512). Parça girişten büyük
# olamaz: üst sınır giriş sınırı MT_MAX_INPUT_TOKENS (yeni sayı değil).
_MLX_SWA_PREFILL_TOKENS = MT_MAX_INPUT_TOKENS
# Bağlı gömmenin diskteki kopyasının ağırlık adı (Hugging Face kuralı).
_LM_HEAD_SUFFIX = "lm_head.weight"

# KV şeklinin kaynağı (KvShape.source / MemoryFit.kv_source)
KV_SOURCE_CONFIG = "config.json"
KV_SOURCE_GGUF = "gguf"
KV_SOURCE_OLLAMA = "ollama"
KV_SOURCE_REFERENCE = "referans"
KV_SOURCE_RATIO = "oran"      # şekil bilinmiyor: ağırlıkla orantılı yedek

# Tahmin kipi (MemoryFit.mode)
MODE_BATCHED = "toplu"        # süreç içi MLX: KV × toplu iş
MODE_CONTEXT = "bağlam"       # llama.cpp / sunucu: KV = bağlam uzunluğu

# Hükmün bağlayıcılığı (MemoryFit.verdict; 2026-09-30, MT-12)
VERDICT_BINDING = "engel"     # sığmıyorsa model kullanılamaz (MLX, GGUF, Ollama)
VERDICT_ADVISORY = "uyarı"    # KV şekli bilinmeyen sunucu modeli: "sığmaz" yalnız uyarı
VERDICT_LOADED = "yüklü"      # sunucu modeli şu an yüklü tutuyor: "sığmaz" hükmü verilmez

# Ekrandaki bellek birimi: ondalık GB (arayüzün model boyutlarıyla aynı birim).
BYTES_PER_GB = 10 ** 9
_GB_TENTHS = 10               # bir ondalık basamak

# Ölçüm ve kapı iletileri (CLI ve arayüz AYNI metni gösterir).
MSG_HW_TOO_SMALL = ("Bu Mac yerel model için yetersiz: en az {need} GB kullanılabilir "
                    "bellek gerekir, bu Mac'te {have} GB.")
MSG_HW_TOO_BIG_LABEL = "bu Mac'e sığmaz (gerekli ~{need} GB, kullanılabilir {have} GB)"
MSG_HW_TOO_BIG = "Bu model " + MSG_HW_TOO_BIG_LABEL + "."
MSG_HW_UNMEASURED = ("Bu Mac'in kullanılabilir belleği ölçülemedi ({why}); bellek "
                     "denetimi yapılmadan devam ediliyor.")
MSG_HW_FALLBACK = ("Metal ölçümü alınamadı ({why}); kullanılabilir bellek toplam "
                   "belleğin {ratio} katı sayıldı.")
MSG_HW_CAPTION = "{chip} · yerel model için kullanılabilir bellek {have} GB"
MSG_HW_CAPTION_UNMEASURED = "{chip} · bellek ölçülemedi"
MSG_HW_CAPTION_FALLBACK_NOTE = " (yedek ölçüm)"
# B5: kullanılabilir bellek elle ayarlı GPU sınırına (iogpu.wired_limit_mb) indirildi.
MSG_HW_CAPTION_WIRED_NOTE = " (GPU bellek sınırı elle ayarlı)"
MSG_HW_WIRED_CAPPED = ("GPU bellek sınırı (iogpu.wired_limit_mb) {limit} GB: kullanılabilir "
                       "bellek Metal önerisi {metal} GB yerine bu sınır sayıldı.")
MSG_HW_BATCH = ("Bellek: aynı anda en çok {batch} parça çevrilir (tahmini gerekli "
                "~{need} GB, kullanılabilir {have} GB).")
# MT-12 (2026-09-30): KV şekli bilinmeyen sunucu modelinde (LM Studio, OpenAI
# uyumlu sunucu) "sığmaz" engel değil, gerekçeli uyarı. Seçicideki kısa not ve
# CLI / ön kontrol uyarısı.
MSG_HW_ROUGH_LABEL = "bu Mac'e sığmayabilir (kaba tahmin ~{need} GB, kullanılabilir {have} GB)"
MSG_HW_ROUGH = ("Bellek uyarısı: bu model bu Mac'e sığmayabilir (kaba tahmin ~{need} GB, "
                "kullanılabilir {have} GB). Sunucu modelin KV önbelleği yapısını "
                "bildirmediği için tahmin ağırlıkla orantılı bir üst sınırdır; MoE ve "
                "karma dikkatli modellerde gerçeğin çok üstünde çıkabilir. Model "
                "kullanılabilir kalır: modeli yükleyen ve belleği denetleyen sunucunun "
                "kendisidir.")
# Sunucunun şu an yüklü tuttuğu model: sığma hükmü verilmez (zaten çalışıyor).
MSG_HW_LOADED_NOTE = "model şu an sunucu tarafından yüklü tutuluyor; sığma hükmü verilmez"
_UNKNOWN_CHIP = "Apple Silicon"


# ---------------------------------------------------------------------------
# Ölçüm
# ---------------------------------------------------------------------------
@dataclass(frozen=True)
class HardwareInfo:
    """Bu Mac'in ölçülen belleği (uydurma değer yok; bilinmiyorsa None)."""
    available_bytes: Optional[int]   # yerel model için kullanılabilir (çalışma kümesi)
    memory_bytes: Optional[int]      # toplam birleşik bellek
    chip: str = ""                   # "Apple M4 Max"
    source: str = ""                 # SOURCE_METAL | SOURCE_SYSCTL | "" (ölçülemedi)
    problem: str = ""                # Türkçe: yedek kullanıldıysa / ölçülemediyse neden
    # B5 (2026-11-11): elle ayarlı GPU kalıcı bellek sınırı (iogpu.wired_limit_mb
    # × MiB); ayarlı değilse (0) None. Kullanılabilir bellek bunu aşmaz.
    wired_limit_bytes: Optional[int] = None

    @property
    def measured(self) -> bool:
        return isinstance(self.available_bytes, int) and self.available_bytes > 0


def _positive_int(value: Any) -> Optional[int]:
    if isinstance(value, bool) or not isinstance(value, int) or value <= 0:
        return None
    return value


def _run_sysctl(name: str) -> str:
    """``sysctl -n <ad>`` çıktısı; alınamazsa ""."""
    exe = shutil.which("sysctl") or "/usr/sbin/sysctl"
    try:
        done = subprocess.run([exe, "-n", name], capture_output=True, text=True,
                              timeout=HW_SYSCTL_TIMEOUT_S, check=False)
    except (OSError, subprocess.SubprocessError, ValueError):
        return ""
    return done.stdout.strip() if done.returncode == 0 else ""


def _memsize() -> Optional[int]:
    raw = _run_sysctl("hw.memsize")
    return _positive_int(int(raw)) if raw.isdigit() else None


def _wired_limit() -> Optional[int]:
    """Elle ayarlı GPU kalıcı bellek sınırı (bayt); 0 (sistem varsayılanı) ya da
    okunamazsa None (B5)."""
    raw = _run_sysctl(_WIRED_LIMIT_SYSCTL)
    value = int(raw) if raw.isdigit() else 0
    return value * _WIRED_LIMIT_UNIT_BYTES if value > 0 else None


def apply_wired_limit(available: Optional[int], wired: Optional[int]) -> Optional[int]:
    """Kullanılabilir bellek elle ayarlı GPU sınırını aşmaz: ``min(available, wired)``.

    Sınır yoksa ya da ölçüm yoksa ``available`` aynen döner (B5, 2026-11-11).
    """
    if available is None or wired is None:
        return available
    return min(available, wired)


def _metal_device_info() -> tuple:
    """(MLX aygıt bilgisi sözlüğü ya da None, Türkçe neden)."""
    try:
        import mlx.core as mx   # yalnız burada: modül içe aktarımı hafif kalsın
    except Exception as exc:    # ImportError, Metal başlatma hatası ...
        return None, f"MLX yüklenemedi: {type(exc).__name__}"
    getters = (getattr(mx, "device_info", None),
               getattr(getattr(mx, "metal", None), "device_info", None))
    for getter in getters:
        if not callable(getter):
            continue
        try:
            info = getter()
        except Exception as exc:
            return None, f"MLX aygıt bilgisi alınamadı: {type(exc).__name__}"
        if isinstance(info, dict):
            return info, ""
    return None, "MLX aygıt bilgisi sunmuyor"


def _metal_ctypes_info() -> tuple:
    """(kullanılabilir bayt ya da None, Metal aygıtının adı, Türkçe neden) — MLX'siz.

    ``MTLCreateSystemDefaultDevice()`` -> ``recommendedMaxWorkingSetSize``:
    MLX'in ``max_recommended_working_set_size``'ı bu değerin kendisidir
    (TASARIM A.3; yöntem packaging/yonetici/donanim.py ``metal_olc`` ile aynı).
    ``objc_msgSend`` her ileti için kendi dönüş türüyle çağrılır; seçiciyi
    tanımayan aygıta ileti gönderilmez (Objective-C istisnası süreci
    düşürürdü). Her hata ölçümsüzlük sayılır, neden döner.
    """
    try:
        import ctypes   # yalnız burada: modül içe aktarımı hafif kalsın
        import ctypes.util

        objc_path = ctypes.util.find_library(_OBJC_LIBRARY)
        if not objc_path:
            return None, "", "Metal ölçülemedi: objc kitaplığı bulunamadı"
        objc = ctypes.cdll.LoadLibrary(objc_path)
        metal = ctypes.cdll.LoadLibrary(_METAL_FRAMEWORK)
        create_device = metal.MTLCreateSystemDefaultDevice
        create_device.restype = ctypes.c_void_p
        create_device.argtypes = []
        selector = objc.sel_registerName
        selector.restype = ctypes.c_void_p
        selector.argtypes = [ctypes.c_char_p]
        device = create_device()
        if not device:
            return None, "", "Metal aygıtı yok"
        send = ("objc_msgSend", objc)
        send_bool = ctypes.CFUNCTYPE(ctypes.c_bool, ctypes.c_void_p, ctypes.c_void_p,
                                     ctypes.c_void_p)(send)
        send_u64 = ctypes.CFUNCTYPE(ctypes.c_uint64, ctypes.c_void_p, ctypes.c_void_p)(send)
        send_id = ctypes.CFUNCTYPE(ctypes.c_void_p, ctypes.c_void_p, ctypes.c_void_p)(send)
        send_text = ctypes.CFUNCTYPE(ctypes.c_char_p, ctypes.c_void_p, ctypes.c_void_p)(send)
        working_set = selector(_SEL_WORKING_SET)
        if not send_bool(device, selector(_SEL_RESPONDS), working_set):
            return None, "", "Metal aygıtı çalışma kümesi değerini sunmuyor"
        available = int(send_u64(device, working_set))
        name = ""
        ns_name = send_id(device, selector(_SEL_NAME))
        if ns_name:
            raw = send_text(ns_name, selector(_SEL_UTF8))
            if raw:
                name = raw.decode("utf-8", "replace").strip()
    except Exception as exc:    # OSError (çerçeve yok), AttributeError (sembol yok) ...
        return None, "", f"Metal ölçülemedi: {type(exc).__name__}"
    if available <= 0:
        return None, name, "Metal kullanılabilir bellek değeri vermedi"
    return available, name, ""


def _measure() -> HardwareInfo:
    """Gerçek ölçüm (önbelleksiz). Testler bunu sabit bir değerle değiştirir."""
    chip = _run_sysctl("machdep.cpu.brand_string")
    wired = _wired_limit()
    info, problem = _metal_device_info()
    mlx_total: Optional[int] = None
    if info is not None:
        available = _positive_int(info.get("max_recommended_working_set_size"))
        mlx_total = _positive_int(info.get("memory_size"))
        if not chip:
            chip = str(info.get("device_name") or "").strip()
        if available:
            return _metal_info(available, wired, memory=mlx_total or _memsize(), chip=chip)
        problem = "MLX kullanılabilir bellek değeri vermedi"
    # F3: MLX yoksa aynı Metal değeri ctypes ile. Yedek değildir (kaynak
    # SOURCE_METAL, uyarı yok); yalnız o da alınamazsa sysctl yedeğine düşülür.
    available, device, metal_problem = _metal_ctypes_info()
    if available:
        return _metal_info(available, wired, memory=mlx_total or _memsize(),
                           chip=chip or device)
    problem = "; ".join(part for part in (problem, metal_problem) if part)
    total = _memsize()
    if total:
        return HardwareInfo(
            available_bytes=apply_wired_limit(int(total * HW_WORKING_SET_FALLBACK_RATIO), wired),
            memory_bytes=total, chip=chip, source=SOURCE_SYSCTL, problem=problem,
            wired_limit_bytes=wired)
    return HardwareInfo(available_bytes=None, memory_bytes=None, chip=chip, source="",
                        problem=problem or "sysctl hw.memsize okunamadı",
                        wired_limit_bytes=wired)


def _metal_info(metal: int, wired: Optional[int], *, memory: Optional[int],
                chip: str) -> HardwareInfo:
    """Metal ölçümü + elle ayarlı GPU sınırı (B5): sınır öneriden düşükse o kullanılır
    ve nedeni ``problem``'a yazılır (Metal kaynağında uyarı değil, bilgi)."""
    available = apply_wired_limit(metal, wired)
    problem = ""
    if available != metal:
        problem = MSG_HW_WIRED_CAPPED.format(limit=format_gb(available, round_up=False),
                                             metal=format_gb(metal, round_up=False))
        logger.info("%s", problem)
    return HardwareInfo(available_bytes=available, memory_bytes=memory, chip=chip,
                        source=SOURCE_METAL, problem=problem, wired_limit_bytes=wired)


_CACHE: Optional[HardwareInfo] = None
_CACHE_LOCK = threading.Lock()


def hardware_info(refresh: bool = False) -> HardwareInfo:
    """Bu Mac'in ölçümü (süreç başına bir kez; ``refresh`` yeniden ölçer)."""
    global _CACHE
    with _CACHE_LOCK:
        if _CACHE is None or refresh:
            _CACHE = _measure()
            if not _CACHE.measured:
                logger.warning("Donanım ölçülemedi: %s", _CACHE.problem)
        return _CACHE


# ---------------------------------------------------------------------------
# KV önbelleği şekli
# ---------------------------------------------------------------------------
@dataclass(frozen=True)
class KvShape:
    """Token başına KV önbelleğini belirleyen mimari değerleri."""
    layers: int
    kv_heads: int
    key_dim: int
    value_dim: int
    dtype_bytes: int
    source: str
    # 2026-09-30 (MT-11): katmanlar farklıysa tam dikkatli katmanların toplam
    # token başına KV'si (None: tekdüze formül); kayan pencereli katmanlar ayrı.
    full_bytes_per_token: Optional[int] = None
    swa_bytes_per_token: int = 0
    swa_window: int = 0

    @property
    def bytes_per_token(self) -> int:
        """Bağlamla doğrusal büyüyen (tam dikkatli katmanların) token başına KV."""
        if self.full_bytes_per_token is not None:
            return self.full_bytes_per_token
        return self.layers * self.kv_heads * (self.key_dim + self.value_dim) * self.dtype_bytes

    def kv_bytes(self, tokens: int, sequences: int = 1,
                 extra_tokens: Optional[int] = None) -> int:
        """``tokens`` token (``sequences`` dizi) için KV baytı; kayan pencereli
        katmanlar dizi başına pencere + ``extra_tokens`` ile sınırlı (verilmezse
        llama.cpp'nin payı ``HW_SWA_EXTRA_TOKENS``; süreç içi MLX'te ``assess``
        ön doldurma payını verir, bkz. ``_MLX_SWA_PREFILL_TOKENS``)."""
        tokens = max(0, int(tokens))
        total = self.bytes_per_token * tokens
        if self.swa_bytes_per_token:
            extra = HW_SWA_EXTRA_TOKENS if extra_tokens is None else max(0, int(extra_tokens))
            cap = self.swa_window * max(1, int(sequences)) + extra
            total += self.swa_bytes_per_token * min(tokens, cap)
        return total


def reference_kv() -> KvShape:
    """Genel kapının referans 4 bit 7B modelinin KV şekli (config/defaults.py)."""
    return KvShape(HW_REFERENCE_LAYERS, HW_REFERENCE_KV_HEADS, HW_REFERENCE_HEAD_DIM,
                   HW_REFERENCE_HEAD_DIM, HW_KV_DTYPE_BYTES, KV_SOURCE_REFERENCE)


# 32 bitlik kayan nokta = 4 bayt (birim tanımı; varsayım değil)
_FLOAT32_NAMES = ("float32", "fp32")
_FLOAT32_BYTES = 4


def _dtype_bytes(name: Any) -> int:
    """config.json'daki hesap türü -> KV öğe baytı (yalnız float32 farklıdır)."""
    if isinstance(name, str) and name.strip().lower() in _FLOAT32_NAMES:
        return _FLOAT32_BYTES
    return HW_KV_DTYPE_BYTES


def _hf_text_config(config: Mapping) -> Mapping:
    """Görsel-dil modellerinde metin modelinin alanları ``text_config`` altındadır."""
    text = config.get("text_config")
    if isinstance(text, Mapping) and _positive_int(text.get("num_hidden_layers")):
        return text
    return config


def _hf_layer_kinds(src: Mapping, layers: int) -> Optional[List[str]]:
    """Katman başına dikkat türü (``_KIND_*``); tekdüze modelde None (B5, Ek 1).

    Kurallar mlx-lm'in ``make_cache``'iyle aynıdır (kurulu mlx-lm 0.30.7):

    - ``layer_types`` (transformers): ``sliding_attention`` kayan pencereli
      (``RotatingKVCache``, llama.py / gpt_oss.py), ``linear_attention``
      doğrusal (KV yok), ``full_attention`` ve bilinmeyen türler tam (üst sınır).
      Dizi katman sayısıyla uyuşmazsa tekdüze sayılır (üst sınır).
    - ``full_attention_interval`` (qwen3_next.py, qwen3_5.py): ``(i + 1) %
      aralık != 0`` olan katman doğrusal.
    - tamsayı ``sliding_window_pattern`` (gemma3_text.py): ``i % desen ==
      desen - 1`` tam, öteki kayan pencereli.

    Kayan pencere boyu (``sliding_window``) bilinmiyorsa kayan katmanlar tam
    sayılır (üst sınır).
    """
    window = _positive_int(src.get("sliding_window"))
    raw = src.get("layer_types")
    kinds: Optional[List[str]] = None
    if isinstance(raw, list) and len(raw) == layers and all(isinstance(t, str) for t in raw):
        kinds = [_KIND_SLIDING if t == _LAYER_TYPE_SLIDING
                 else _KIND_LINEAR if t == _LAYER_TYPE_LINEAR else _KIND_FULL for t in raw]
    elif (_positive_int(src.get("full_attention_interval")) or 0) > 1:
        interval = int(src["full_attention_interval"])
        kinds = [_KIND_FULL if (i + 1) % interval == 0 else _KIND_LINEAR for i in range(layers)]
    elif (_positive_int(src.get("sliding_window_pattern")) or 0) > 1:
        pattern = int(src["sliding_window_pattern"])
        kinds = [_KIND_FULL if i % pattern == pattern - 1 else _KIND_SLIDING
                 for i in range(layers)]
    if kinds is None:
        return None
    if not window:
        kinds = [_KIND_FULL if k == _KIND_SLIDING else k for k in kinds]
    return kinds if any(k != _KIND_FULL for k in kinds) else None


def kv_shape_from_hf_config(config: Any) -> Optional[KvShape]:
    """MLX / Hugging Face ``config.json``'dan KV şekli; okunamazsa None.

    Görsel-dil modellerinde değerler ``text_config`` altındadır. Sıkıştırılmış
    KV'li (MLA: ``kv_lora_rank``) modellerde formül farklıdır -> None (yedek).
    B5 (2026-11-11, Ek 1): kayan pencereli ve doğrusal dikkatli katmanlar
    ``_hf_layer_kinds`` kuralıyla ayrılır (kayan pencerenin KV'si pencereyle
    sınırlı, doğrusal katmanın KV'si yok); katman başı / boyutu farklı
    karma modellerde (ör. ayrı küresel başlık boyutu) formül üst sınır verir.
    """
    if not isinstance(config, Mapping):
        return None
    src = _hf_text_config(config)
    if src.get("kv_lora_rank") is not None or config.get("kv_lora_rank") is not None:
        return None
    layers = _positive_int(src.get("num_hidden_layers"))
    heads = _positive_int(src.get("num_attention_heads"))
    kv_heads = _positive_int(src.get("num_key_value_heads")) or heads
    hidden = _positive_int(src.get("hidden_size"))
    head_dim = _positive_int(src.get("head_dim"))
    if head_dim is None and hidden and heads and hidden % heads == 0:
        head_dim = hidden // heads
    if not (layers and kv_heads and head_dim):
        return None
    dtype = src.get("torch_dtype") or src.get("dtype") or config.get("torch_dtype") \
        or config.get("dtype")
    item = _dtype_bytes(dtype)
    kinds = _hf_layer_kinds(src, layers)
    if kinds is None:
        return KvShape(layers, kv_heads, head_dim, head_dim, item, KV_SOURCE_CONFIG)
    per_layer = kv_heads * (head_dim + head_dim) * item
    return KvShape(layers, kv_heads, head_dim, head_dim, item, KV_SOURCE_CONFIG,
                   full_bytes_per_token=per_layer * kinds.count(_KIND_FULL),
                   swa_bytes_per_token=per_layer * kinds.count(_KIND_SLIDING),
                   swa_window=_positive_int(src.get("sliding_window")) or 0)


def _weight_dtype_bytes(config: Mapping) -> Optional[int]:
    src = _hf_text_config(config)
    dtype = src.get("torch_dtype") or src.get("dtype") or config.get("torch_dtype") \
        or config.get("dtype")
    return _WEIGHT_DTYPE_BYTES.get(dtype.strip().lower()) if isinstance(dtype, str) else None


def tied_head_duplicate_bytes(config: Any, weight_names: Sequence[Any]) -> int:
    """Bağlı gömmenin (``tie_word_embeddings``) diskte duran ``lm_head.weight`` kopyası (bayt).

    Hugging Face'teki özgün ağırlıklar bağlı modelde de ``lm_head.weight``'i
    ayrı tensör olarak taşıyabilir (Hy-MT2 7B: index.json ``weight_map``'te var,
    ``total_parameters`` 8 029 540 352 = bağlı 7 504 568 320 + 128 167 × 4096).
    mlx-lm bağlı modelde bu tensörü YÜKLEMEZ (model ``sanitize``'ı atar, ör.
    hunyuan_v1_dense.py, qwen3_next.py; atmayan model ``strict`` yüklemede
    hata verirdi): diskteki toplam bu kadar fazladır. Nicemli (mlx-lm
    kaydettiği) klasörde kopya olmaz -> 0. Bağlı değilse, ad listesinde
    yoksa ya da tür bilinmiyorsa 0 (düzeltme yok; temkinli yön). B5, 2026-11-11.
    """
    if not isinstance(config, Mapping):
        return 0
    src = _hf_text_config(config)
    if src.get("tie_word_embeddings", config.get("tie_word_embeddings")) is not True:
        return 0
    if config.get("quantization") is not None or config.get("quantization_config") is not None:
        return 0
    if not any(isinstance(n, str) and n.endswith(_LM_HEAD_SUFFIX) for n in weight_names or ()):
        return 0
    vocab = _positive_int(src.get("vocab_size"))
    hidden = _positive_int(src.get("hidden_size"))
    item = _weight_dtype_bytes(config)
    return vocab * hidden * item if vocab and hidden and item else 0


def dense_parameter_counts(config: Any) -> Optional[Tuple[int, int]]:
    """Yoğun çözücü modelin (nicemlenebilir, nicemlenmeyen) parametre sayısı; hesaplanamazsa None.

    Nicemlenebilir: dikkat (q, k, v, o) ve MLP (gate, up, down) doğrusal
    katmanları + gömme (+ bağlı değilse ``lm_head``). Nicemlenmeyen: katman
    normları (+ ``use_qk_norm``'da baş normları, + açıksa sapmalar). Bağlılık
    yalnız ``tie_word_embeddings`` açıkça True ise kabul edilir (değilse
    ``lm_head`` sayılır: üst sınır yönü). MoE (``_MOE_CONFIG_KEYS``), MLA
    (``kv_lora_rank``) ve doğrusal dikkatli modellerde formül geçmez -> None
    (ağırlık diskteki dosyadan ölçülür). Doğrulama: Hy-MT2 7B'de index.json
    ``total_parameters`` ile birebir (tests/test_B5_donanim.py). B5, 2026-11-11.
    """
    if not isinstance(config, Mapping):
        return None
    src = _hf_text_config(config)
    if any(src.get(k) is not None or config.get(k) is not None
           for k in _MOE_CONFIG_KEYS + ("kv_lora_rank",)):
        return None
    layers = _positive_int(src.get("num_hidden_layers"))
    hidden = _positive_int(src.get("hidden_size"))
    inter = _positive_int(src.get("intermediate_size"))
    heads = _positive_int(src.get("num_attention_heads"))
    kv_heads = _positive_int(src.get("num_key_value_heads")) or heads
    vocab = _positive_int(src.get("vocab_size"))
    head_dim = _positive_int(src.get("head_dim"))
    if head_dim is None and hidden and heads and hidden % heads == 0:
        head_dim = hidden // heads
    if not (layers and hidden and inter and heads and kv_heads and vocab and head_dim):
        return None
    kinds = _hf_layer_kinds(src, layers)
    if kinds is not None and _KIND_LINEAR in kinds:
        return None
    attn_out = heads * head_dim
    kv_out = kv_heads * head_dim
    per_layer = hidden * attn_out + 2 * hidden * kv_out + attn_out * hidden + 3 * hidden * inter
    tied = src.get("tie_word_embeddings", config.get("tie_word_embeddings")) is True
    quantizable = layers * per_layer + vocab * hidden * (1 if tied else 2)
    other = layers * 2 * hidden + hidden          # giriş ve dikkat sonrası normlar + son norm
    if src.get("use_qk_norm") is True:
        other += layers * 2 * head_dim
    if src.get("attention_bias") is True:
        other += layers * (attn_out + 2 * kv_out + hidden)
    if src.get("mlp_bias") is True:
        other += layers * (2 * inter + hidden)
    return quantizable, other


def mlx_quantized_weights_bytes(config: Any, bits: int, group_size: int) -> Optional[int]:
    """Yoğun modelin mlx-lm "affine" nicemlemesindeki ağırlık baytı; hesaplanamazsa None.

    = nicemlenebilir × bit / 8 + grup sayısı × (ölçek + sapma) × öğe baytı
      + nicemlenmeyen × öğe baytı.
    Model inmeden ve dönüştürülmeden kapının girdisidir (kurulum sihirbazı,
    nicemli Hy-MT2; B5, 2026-11-11). Hy-MT2 7B: 8 bit 7 973 861 120, 4 bit
    4 221 714 176 bayt (64'lük grup). Bir boyut grup boyuna bölünmüyorsa mlx-lm
    o katmanı nicemlemez; formül bunu modellemez -> None.
    """
    if bits not in _MLX_AFFINE_BITS or group_size not in _MLX_AFFINE_GROUP_SIZES:
        return None
    counts = dense_parameter_counts(config)
    if counts is None:
        return None
    src = _hf_text_config(config)
    hidden = int(src["hidden_size"])
    heads = int(src["num_attention_heads"])
    head_dim = _positive_int(src.get("head_dim")) or hidden // heads
    if any(dim % group_size for dim in (hidden, heads * head_dim, int(src["intermediate_size"]))):
        return None
    item = _weight_dtype_bytes(config) or _WEIGHT_DTYPE_BYTES["bfloat16"]
    quantizable, other = counts
    return (quantizable * bits // _BITS_PER_BYTE
            + quantizable // group_size * _QUANT_GROUP_VALUES * item
            + other * item)


def kv_shape_from_gguf_keys(values: Any, source: str = KV_SOURCE_GGUF) -> Optional[KvShape]:
    """GGUF üst verisinden (ya da Ollama ``model_info``'dan) KV şekli; yoksa None.

    Anahtarlar mimari önekli: ``<mimari>.block_count``,
    ``<mimari>.attention.head_count(_kv)``, ``<mimari>.attention.key_length`` /
    ``value_length`` (yoksa ``embedding_length / head_count``). llama.cpp ve
    Ollama KV'yi varsayılan olarak f16 tutar (``HW_KV_DTYPE_BYTES``).
    """
    if not isinstance(values, Mapping):
        return None
    arch = values.get("general.architecture")
    if not isinstance(arch, str) or not arch.strip():
        return None
    arch = arch.strip()

    def num(key: str) -> Optional[int]:
        return _positive_int(values.get(f"{arch}.{key}"))

    if values.get(f"{arch}.attention.kv_lora_rank") is not None:
        return None
    # 2026-09-30 (MT-11): anahtar VAR ama değeri null = Ollama'nın kısa
    # /api/show'u katman başına diziyi gizlemiş (gemma4). Eskiden MHA sanılıp
    # KV 8 kat büyük tahmin ediliyordu (gemma4:31b "~57 GB, sığmaz"); artık
    # şekil bilinmiyor -> None (oran yedeği). Anahtar hiç yoksa GGUF kuralı: MHA.
    if gguf_needs_per_layer(values):
        return None
    layers = num("block_count")
    heads = num("attention.head_count")
    embedding = num("embedding_length")
    per_head = embedding // heads if embedding and heads and embedding % heads == 0 else None
    key_dim = num("attention.key_length") or per_head
    value_dim = num("attention.value_length") or per_head
    raw_kv = values.get(f"{arch}.attention.head_count_kv")
    pattern = values.get(f"{arch}.attention.sliding_window_pattern")
    if isinstance(raw_kv, list) or isinstance(pattern, list):
        return _per_layer_shape(values, arch, layers, heads, key_dim, value_dim, source)
    kv_heads = num("attention.head_count_kv") or heads
    if not (layers and kv_heads and key_dim and value_dim):
        return None
    return KvShape(layers, kv_heads, key_dim, value_dim, HW_KV_DTYPE_BYTES, source)


def gguf_needs_per_layer(values: Any) -> bool:
    """Katman başına dizisi null gelen üst veri mi (Ollama kısa ``/api/show``)?

    Ollama ``verbose`` olmadan dizi değerlerini null döndürür; gemma4'te
    ``head_count_kv`` ve ``sliding_window_pattern`` dizidir. True ise KV şekli
    ``verbose=true`` yanıtından okunmalıdır.
    """
    if not isinstance(values, Mapping):
        return False
    arch = values.get("general.architecture")
    if not isinstance(arch, str) or not arch.strip():
        return False
    arch = arch.strip()
    return any(f"{arch}.attention.{k}" in values and values[f"{arch}.attention.{k}"] is None
               for k in ("head_count_kv", "sliding_window_pattern"))


def _per_layer_shape(values: Mapping, arch: str, layers: Optional[int], heads: Optional[int],
                     key_dim: Optional[int], value_dim: Optional[int],
                     source: str) -> Optional[KvShape]:
    """Katmanları farklı model (Gemma 4): KV katman katman toplanır.

    ``head_count_kv`` katman başına dizi (ya da tek sayı), ``sliding_window_pattern``
    katman başına (true = kayan pencereli). Kayan pencereli katmanda anahtar /
    değer boyutu ``key_length_swa`` / ``value_length_swa`` (yoksa tam katmanınki),
    KV pencereyle sınırlı (``KvShape.kv_bytes``). Diziler katman sayısıyla
    uyuşmazsa şekil bilinmiyor sayılır (None).
    """
    if not (layers and key_dim and value_dim):
        return None
    raw_kv = values.get(f"{arch}.attention.head_count_kv")
    if isinstance(raw_kv, list):
        kv_list = [_positive_int(v) for v in raw_kv]
    else:
        kv_list = [_positive_int(raw_kv) or heads] * layers
    pattern = values.get(f"{arch}.attention.sliding_window_pattern")
    window = _positive_int(values.get(f"{arch}.attention.sliding_window"))
    swa_list = [bool(v) for v in pattern] if isinstance(pattern, list) else [False] * layers
    if len(kv_list) != layers or len(swa_list) != layers or not all(kv_list):
        return None
    if any(swa_list) and not window:
        swa_list = [False] * layers          # pencere bilinmiyor: tam katman say (üst sınır)
    key_swa = _positive_int(values.get(f"{arch}.attention.key_length_swa")) or key_dim
    value_swa = _positive_int(values.get(f"{arch}.attention.value_length_swa")) or value_dim
    full = sum(kv * (key_dim + value_dim) for kv, swa in zip(kv_list, swa_list) if not swa)
    sliding = sum(kv * (key_swa + value_swa) for kv, swa in zip(kv_list, swa_list) if swa)
    return KvShape(layers, max(kv_list), key_dim, value_dim, HW_KV_DTYPE_BYTES, source,
                   full_bytes_per_token=full * HW_KV_DTYPE_BYTES,
                   swa_bytes_per_token=sliding * HW_KV_DTYPE_BYTES,
                   swa_window=window or 0)


def ollama_context_tokens(configured: Any = None, model_context: Any = None) -> int:
    """Ollama arka ucunun istediği bağlam (http_backends ile aynı kural).

    ``max(MT_CONTEXT_TOKENS, options.num_ctx)``, modelin bağlam sınırı
    biliniyorsa onunla kırpılır; sonra ``HW_OLLAMA_NUM_PARALLEL`` ile çarpılır.
    """
    tokens = max(int(MT_CONTEXT_TOKENS), _positive_int(configured) or 0)
    limit = _positive_int(model_context)
    if limit:
        tokens = min(tokens, limit)
    return tokens * HW_OLLAMA_NUM_PARALLEL


# ---------------------------------------------------------------------------
# Token üst sınırları (config/defaults.py'deki kurallardan türer)
# ---------------------------------------------------------------------------
def output_token_limit(chars: int) -> int:
    """Çıktı token kuralı (KARARLAR 15): karakter / MT_CONTEXT_CHARS_PER_TOKEN ×
    MT_OUTPUT_TOKENS_FACTOR; en az MT_OUTPUT_TOKENS_FLOOR, en çok
    MT_OUTPUT_TOKENS_CAP.

    2026-09-28 (VTD): kuralın ikinci kopyası tutulmaz; çevirinin gerçek üretim
    sınırını veren TEK hesap (``core.mt_engines.backends.output_token_limit``)
    çağrılır. İçe aktarma fonksiyon içindedir: bu modülün içe aktarımı hafif
    kalır (mlx / sunucu katmanı yüklenmez).
    """
    from core.mt_engines.backends import output_token_limit as translation_rule

    return translation_rule(chars)


def batch_sequence_tokens(think_tokens: int = 0) -> int:
    """Toplu yolda bir parçanın KV'de tuttuğu en çok token (giriş + çıktı
    + düşünerek çeviride istek başı düşünme payı)."""
    return MT_MAX_INPUT_TOKENS + output_token_limit(MAX_SEGMENT_LENGTH) + max(0, int(think_tokens))


def single_sequence_tokens(think_tokens: int = 0) -> int:
    """Tek parça yolunda (uzun parça) en çok token: giriş + çıktı tavanı
    (+ düşünme payı)."""
    return MT_MAX_INPUT_TOKENS + MT_OUTPUT_TOKENS_CAP + max(0, int(think_tokens))


def batched_kv_tokens(batch: int, think_tokens: int = 0) -> int:
    """``batch`` parçalık toplu üretimde KV'deki en çok token (*think_tokens*:
    istek başı düşünme payı, her diziye eklenir)."""
    return max(max(1, int(batch)) * batch_sequence_tokens(think_tokens),
               single_sequence_tokens(think_tokens))


# ---------------------------------------------------------------------------
# Tahmin
# ---------------------------------------------------------------------------
@dataclass(frozen=True)
class MemoryFit:
    """Bir modelin bu Mac'teki bellek hükmü (keşif JSON'unda ``memory``)."""
    weights_bytes: int            # ölçülen ağırlık (disk / sunucu)
    kv_bytes_per_token: int
    kv_source: str                # KV_SOURCE_*
    mode: str                     # MODE_BATCHED | MODE_CONTEXT
    kv_tokens: int                # required_bytes'taki KV token sayısı
    workspace_bytes: int          # çalışma payı (varsayım)
    required_bytes: int           # batch_size'da (sığmıyorsa toplu iş 1'de) gereken
    minimum_bytes: int            # toplu iş 1'de gereken
    available_bytes: Optional[int]
    # None: donanım ölçülemedi ya da hüküm verilmedi (verdict VERDICT_LOADED)
    fits: Optional[bool]
    batch_size: Optional[int]     # sığan en büyük toplu iş; sığmıyor/ölçülemedi: None
    hardware_source: str = ""     # SOURCE_METAL | SOURCE_SYSCTL | ""
    # MT-12 (2026-09-30): "sığmaz" hükmünün bağlayıcılığı (VERDICT_*; bkz. server_verdict)
    verdict: str = VERDICT_BINDING


def fallback_kv_bytes_per_token(weights_bytes: int) -> int:
    """Şekil bilinmiyorsa token başına KV: ağırlıkla orantılı, referans modelin
    KV / ağırlık oranıyla (üst sınır yönünde; kaynak docs/DONANIM_VARSAYIMLARI.md)."""
    return max(1, math.ceil(weights_bytes * reference_kv().bytes_per_token
                            / HW_REFERENCE_WEIGHTS_BYTES))


def assess(weights_bytes: int, kv: Optional[KvShape], *, mode: str = MODE_BATCHED,
           context_tokens: Optional[int] = None, hw: Optional[HardwareInfo] = None,
           max_batch: int = DEFAULT_BATCH_SIZE_HYMT_LOCAL,
           think_tokens: int = 0) -> MemoryFit:
    """Modelin gereken belleğini hesapla ve bu Mac'e sığıp sığmadığına bak.

    *think_tokens* (G2b-2): düşünerek çeviride istek başı düşünme payı. Toplu
    kipte her dizinin KV token'ına eklenir (sığan toplu iş küçülür; toplu iş 1
    bile sığmazsa ``fits`` False — mevcut kapı). Bağlam kipinde KV bağlam
    uzunluğudur, değişmez.
    """
    hw = hw if hw is not None else hardware_info()
    weights = max(0, int(weights_bytes))
    fallback = fallback_kv_bytes_per_token(weights)
    # Gösterilen token başı KV: pencere sınırı uygulanmadan önceki en yüksek oran
    per_token = kv.bytes_per_token + kv.swa_bytes_per_token if kv is not None else fallback
    kv_source = kv.source if kv is not None else KV_SOURCE_RATIO

    def kv_need(tokens: int, sequences: int) -> int:
        if kv is None:
            return fallback * tokens
        if mode == MODE_BATCHED:
            # B5: mlx-lm kayan pencere önbelleği dizi başına ön doldurma payı ister.
            return kv.kv_bytes(tokens, sequences,
                               extra_tokens=max(1, int(sequences)) * _MLX_SWA_PREFILL_TOKENS)
        return kv.kv_bytes(tokens, sequences)
    workspace = math.ceil(weights * HW_WORKSPACE_FRACTION)
    base = weights + workspace
    available = hw.available_bytes if hw.measured else None

    if mode == MODE_BATCHED:
        def need(batch: int) -> int:
            return base + kv_need(batched_kv_tokens(batch, think_tokens), batch)

        minimum, tokens = need(1), batched_kv_tokens(1, think_tokens)
        required, batch_size, fits = minimum, None, None
        if available is not None:
            fits = minimum <= available
            if fits:
                batch_size = 1
                for candidate in range(max(1, int(max_batch)), 0, -1):
                    if need(candidate) <= available:
                        batch_size = candidate
                        break
                required, tokens = need(batch_size), batched_kv_tokens(batch_size,
                                                                       think_tokens)
    else:
        tokens = _positive_int(context_tokens) or int(MT_CONTEXT_TOKENS)
        minimum = required = base + kv_need(tokens, HW_OLLAMA_NUM_PARALLEL)
        fits = None if available is None else minimum <= available
        batch_size = 1 if fits else None

    return MemoryFit(weights_bytes=weights, kv_bytes_per_token=per_token,
                     kv_source=kv_source, mode=mode, kv_tokens=tokens,
                     workspace_bytes=workspace, required_bytes=required,
                     minimum_bytes=minimum, available_bytes=available, fits=fits,
                     batch_size=batch_size, hardware_source=hw.source)


def reference_fit(hw: Optional[HardwareInfo] = None) -> MemoryFit:
    """Referans 4 bit 7B model (toplu kip) bu Mac'te."""
    return assess(HW_REFERENCE_WEIGHTS_BYTES, reference_kv(), mode=MODE_BATCHED, hw=hw)


@dataclass(frozen=True)
class GateVerdict:
    """Genel kapının hükmü: ``allowed`` False ise "Yerel model ile çevir" kapalı."""
    allowed: bool
    reason: str                   # kapalıysa Türkçe neden
    warning: str                  # ölçülemediyse / yedek ölçümse Türkçe not
    hardware: HardwareInfo
    reference: MemoryFit


def _ratio_text(value: float) -> str:
    return f"{value:.2f}".replace(".", ",")


def _hardware_warning(hw: HardwareInfo) -> str:
    if not hw.measured:
        return MSG_HW_UNMEASURED.format(why=hw.problem or "neden bilinmiyor")
    if hw.source == SOURCE_SYSCTL:
        return MSG_HW_FALLBACK.format(why=hw.problem or "neden bilinmiyor",
                                      ratio=_ratio_text(HW_WORKING_SET_FALLBACK_RATIO))
    return ""


def general_gate(hw: Optional[HardwareInfo] = None) -> GateVerdict:
    """Bu Mac referans 4 bit 7B modeli toplu iş 1 ile çalıştırabiliyor mu?

    Ölçülemezse kapı AÇIK kalır (``warning`` doludur): ölçemediğimiz makineyi
    kapatmak uydurma hüküm olurdu.
    """
    hw = hw if hw is not None else hardware_info()
    fit = reference_fit(hw)
    warning = _hardware_warning(hw)
    if fit.fits is False:
        reason = MSG_HW_TOO_SMALL.format(need=format_gb(fit.minimum_bytes, round_up=True),
                                         have=format_gb(hw.available_bytes, round_up=False))
        return GateVerdict(False, reason, warning, hw, fit)
    return GateVerdict(True, "", warning, hw, fit)


# ---------------------------------------------------------------------------
# Biçim ve iletiler
# ---------------------------------------------------------------------------
def _gb_tenths(num_bytes: Optional[int], *, round_up: bool) -> int:
    tenths_exact = (num_bytes or 0) * _GB_TENTHS / BYTES_PER_GB
    return math.ceil(tenths_exact) if round_up else math.floor(tenths_exact)


def _tenths_text(tenths: int) -> str:
    return f"{tenths // _GB_TENTHS},{tenths % _GB_TENTHS}"


def format_gb(num_bytes: Optional[int], *, round_up: bool) -> str:
    """Ondalık GB, bir basamak, Türkçe virgülle. Gereken yukarı, eldeki aşağı
    yuvarlanır: gösterilen gereksinim hiçbir zaman eksik, eldeki fazla görünmez."""
    return _tenths_text(_gb_tenths(num_bytes, round_up=round_up))


def format_fit_gb(required_bytes: Optional[int], available_bytes: Optional[int]) -> str:
    """SIĞAN modelin gereken belleği (``required <= available``) ekranda.

    2026-09-29 (F4-13): gereken yukarı, eldeki aşağı yuvarlandığı için dar
    bir bantta "gerekli ~30,2 GB · kullanılabilir 30,1 GB · sığar" çelişkisi
    çıkıyordu. Sığan modelde gereken, eldekinin gösteriminden büyük
    gösterilmez: ``min(yukarı(gereken), aşağı(eldeki))`` ("~" yaklaşık
    işaretiyle; fark < 0,1 GB). Eldeki bilinmiyorsa ya da gereken ondan
    büyükse (hüküm sığmaz) ``format_gb(..., round_up=True)`` ile aynı.
    """
    need = _gb_tenths(required_bytes, round_up=True)
    if (isinstance(available_bytes, int) and available_bytes > 0
            and isinstance(required_bytes, int) and required_bytes <= available_bytes):
        need = min(need, _gb_tenths(available_bytes, round_up=False))
    return _tenths_text(need)


def server_verdict(fit: MemoryFit, *, loaded: Optional[bool] = None) -> MemoryFit:
    """LM Studio / OpenAI uyumlu sunucu modelinin hükmü (MT-12, 2026-09-30).

    Bu sunucular KV şeklini bildirmez; tahmin ağırlıkla orantılı yedektir
    (``KV_SOURCE_RATIO``) ve MoE / karma dikkatli modellerde aşırıdır
    (lmstudio:qwen/qwen3.5-35b-a3b "~33,5 GB, sığmaz"). Yükleme ve bellek
    denetimi sunucunundur:

    - sunucu modeli ŞU AN yüklü tutuyorsa (*loaded* True) "sığmaz" hükmü
      verilmez: ``fits`` None, ``verdict`` ``VERDICT_LOADED`` (zaten çalışıyor);
    - KV şekli bilinmiyorsa (oran yedeği) "sığmaz" ENGEL değil uyarıdır:
      ``fits`` False kalır, ``verdict`` ``VERDICT_ADVISORY``;
    - şekil biliniyorsa ya da tahmin sığıyorsa hüküm aynen kalır.

    MLX / GGUF dosyası ve Ollama modeli bu fonksiyondan GEÇMEZ (engel aynen).
    """
    if fit.fits is not False:
        return fit
    if loaded is True:
        return replace(fit, fits=None, batch_size=None, verdict=VERDICT_LOADED)
    if fit.kv_source == KV_SOURCE_RATIO:
        return replace(fit, verdict=VERDICT_ADVISORY)
    return fit


def blocks(fit: Optional[MemoryFit]) -> bool:
    """Hüküm modeli kullanılamaz yapar mı ("sığmaz" + bağlayıcı)?"""
    return fit is not None and fit.fits is False and fit.verdict == VERDICT_BINDING


def fit_warning(fit: Optional[MemoryFit]) -> str:
    """Engel olmayan "sığmayabilir" hükmünün uyarısı (CLI ve ön kontrol); yoksa ""."""
    if fit is None or fit.fits is not False or fit.verdict != VERDICT_ADVISORY:
        return ""
    return MSG_HW_ROUGH.format(need=format_gb(fit.minimum_bytes, round_up=True),
                               have=format_gb(fit.available_bytes, round_up=False))


def too_big_label(fit: MemoryFit) -> str:
    """Seçicideki kısa not: "bu Mac'e sığmaz (gerekli ~X GB, kullanılabilir Y GB)".

    MT-12: hüküm yalnız uyarıysa (``VERDICT_ADVISORY``) "bu Mac'e sığmayabilir
    (kaba tahmin ~X GB, …)" — seçici modeli kullanılamaz göstermez.
    """
    template = (MSG_HW_ROUGH_LABEL if fit.verdict == VERDICT_ADVISORY
                else MSG_HW_TOO_BIG_LABEL)
    return template.format(need=format_gb(fit.minimum_bytes, round_up=True),
                           have=format_gb(fit.available_bytes, round_up=False))


def too_big_message(fit: MemoryFit) -> str:
    """Model başına kapının nedeni (CLI ve arayüz aynı metin)."""
    return MSG_HW_TOO_BIG.format(need=format_gb(fit.minimum_bytes, round_up=True),
                                 have=format_gb(fit.available_bytes, round_up=False))


def batch_note(fit: Optional[MemoryFit]) -> str:
    """Toplu iş belleğe göre küçüldüyse not; küçülmediyse ""."""
    if (fit is None or fit.mode != MODE_BATCHED or not fit.batch_size
            or fit.batch_size >= DEFAULT_BATCH_SIZE_HYMT_LOCAL):
        return ""
    return MSG_HW_BATCH.format(batch=fit.batch_size,
                               need=format_fit_gb(fit.required_bytes, fit.available_bytes),
                               have=format_gb(fit.available_bytes, round_up=False))


def hardware_caption(hw: Optional[HardwareInfo] = None) -> str:
    """Kenar çubuğu satırı: "Apple M4 Max · yerel model için kullanılabilir bellek 30,1 GB"."""
    hw = hw if hw is not None else hardware_info()
    chip = hw.chip or _UNKNOWN_CHIP
    if not hw.measured:
        return MSG_HW_CAPTION_UNMEASURED.format(chip=chip)
    caption = MSG_HW_CAPTION.format(chip=chip,
                                    have=format_gb(hw.available_bytes, round_up=False))
    # Yedek (sysctl × oran) değer gerçek Metal ölçümü gibi gösterilmez.
    caption += MSG_HW_CAPTION_FALLBACK_NOTE if hw.source == SOURCE_SYSCTL else ""
    # B5: değer elle ayarlı GPU sınırına indirildiyse söylenir (gerçek sysctl değeri).
    capped = (hw.wired_limit_bytes is not None and hw.available_bytes is not None
              and hw.available_bytes == hw.wired_limit_bytes)
    return caption + (MSG_HW_CAPTION_WIRED_NOTE if capped else "")
