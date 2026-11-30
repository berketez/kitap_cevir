"""B5 (11 Kasım 2026): donanım kapısı — modelden bağımsız bellek hükmü.

Kalemler:

- GPU kalıcı bellek sınırı (``iogpu.wired_limit_mb``): elle düşürülmüşse
  kullanılabilir bellek o sınırı aşmaz.
- config.json katman türleri (Ek 1, tak-çıkar): kayan pencereli
  (``layer_types`` / Gemma 3 ``sliding_window_pattern``) ve doğrusal dikkatli
  (``full_attention_interval``) katmanlar mlx-lm'in önbellek kuralıyla sayılır.
- Süreç içi MLX'te kayan pencere önbelleği ön doldurmada pencere + parça kadar
  büyür (mlx-lm RotatingKVCache).
- Ağırlık ayak izi: yoğun modelin nicemli MLX boyutu config.json'dan; bağlı
  gömmenin diskteki ``lm_head.weight`` kopyası.
- Bellek sınıfı karar tablosu (16–128 GB) formülle kilitli.
- 29 Eylül'ün yanlış redleri (MT-11, MT-12) bugünkü kodda.

Sayılar sentetik ya da kaynağı yazılı ölçümdür; kitap metni yok.
"""

from __future__ import annotations

import sys
import types

import pytest

from config import defaults
from core import hardware
from core.mt_engines import discovery
from tests.fakes import write_fake_gguf

REAL_MEASURE = hardware._measure
GIB = 2 ** 30
KV_ITEM = defaults.HW_KV_DTYPE_BYTES

# Hy-MT2 7B config.json'unun bellekle ilgili alanları (tencent/Hy-MT2-7B @ 9b0eb4e,
# deponun config.json dosyası; model üst verisi, kitap metni değil).
HYMT2_CONFIG = {
    "model_type": "hunyuan_v1_dense", "num_hidden_layers": 32, "num_attention_heads": 32,
    "num_key_value_heads": 8, "hidden_size": 4096, "head_dim": 128,
    "intermediate_size": 14336, "vocab_size": 128167, "tie_word_embeddings": True,
    "use_qk_norm": True, "attention_bias": False, "mlp_bias": False,
    "torch_dtype": "bfloat16",
}
# Ölçülen (19 Ekim, ls -l): 4 safetensors parçasının toplamı.
HYMT2_DISK_BYTES = 16_059_122_256
# Ölçülen: aynı klasörün model.safetensors.index.json "metadata" alanı.
HYMT2_INDEX_TOTAL_SIZE = 16_059_080_704
HYMT2_INDEX_TOTAL_PARAMETERS = 8_029_540_352
# HY-MT 1.5 7B (aynı mimari, lm_head kopyası YOK): docs/DONANIM_VARSAYIMLARI.md.
HYMT15_DISK_BYTES = 15_009_177_951
# Bu Mac (36 GB): Metal recommendedMaxWorkingSetSize (docs/DONANIM_VARSAYIMLARI.md).
BU_MAC_36GB = (38_654_705_664, 30_150_672_384)


def _hw(memory_gib: int, available: int) -> hardware.HardwareInfo:
    return hardware.HardwareInfo(available_bytes=available, memory_bytes=memory_gib * GIB,
                                 chip="Test Mac", source=hardware.SOURCE_METAL)


def _lower_bound(memory_gib: int) -> hardware.HardwareInfo:
    """Sınıfın temkinli kullanılabilir belleği: toplam × 2/3 (gözlenen en düşük oran,
    HW_WORKING_SET_FALLBACK_RATIO; 8 ve 16 GB günlükleri)."""
    return _hw(memory_gib, int(memory_gib * GIB * defaults.HW_WORKING_SET_FALLBACK_RATIO))


class _FakeMx(types.ModuleType):
    def __init__(self, info):
        super().__init__("mlx.core")
        self.device_info = lambda: dict(info)


def _fake_mlx(monkeypatch, info) -> None:
    mx = _FakeMx(info)
    pkg = types.ModuleType("mlx")
    pkg.core = mx
    monkeypatch.setitem(sys.modules, "mlx", pkg)
    monkeypatch.setitem(sys.modules, "mlx.core", mx)


def _fake_sysctl(monkeypatch, values: dict) -> None:
    monkeypatch.setattr(hardware, "_run_sysctl", lambda name: values.get(name, ""))


# ===========================================================================
# 1. GPU kalıcı bellek sınırı
# ===========================================================================
class TestKaliciSinir:
    def _measure(self, monkeypatch, wired: str) -> hardware.HardwareInfo:
        _fake_mlx(monkeypatch, {"memory_size": BU_MAC_36GB[0],
                                "max_recommended_working_set_size": BU_MAC_36GB[1]})
        _fake_sysctl(monkeypatch, {"machdep.cpu.brand_string": "Apple M4 Max",
                                   "iogpu.wired_limit_mb": wired})
        return REAL_MEASURE()

    def test_sinir_yoksa_metal_degeri(self, monkeypatch):
        info = self._measure(monkeypatch, "0")
        assert info.available_bytes == BU_MAC_36GB[1]
        assert info.wired_limit_bytes is None and info.problem == ""
        assert not hardware.hardware_caption(info).endswith(hardware.MSG_HW_CAPTION_WIRED_NOTE)

    def test_sinir_okunamazsa_metal_degeri(self, monkeypatch):
        info = self._measure(monkeypatch, "")
        assert info.available_bytes == BU_MAC_36GB[1] and info.wired_limit_bytes is None

    def test_dusuk_sinir_kullanilabiliri_indirir(self, monkeypatch):
        info = self._measure(monkeypatch, "20480")          # 20 GiB
        assert info.wired_limit_bytes == 20 * GIB
        assert info.available_bytes == 20 * GIB
        assert info.source == hardware.SOURCE_METAL and "iogpu.wired_limit_mb" in info.problem
        assert hardware.hardware_caption(info).endswith(hardware.MSG_HW_CAPTION_WIRED_NOTE)
        # Kapı da indirilmiş değeri kullanır (Hy-MT2 bf16 toplu iş 1: ~20,9 GB > 21,4 GB değil)
        fit = hardware.assess(HYMT2_DISK_BYTES, hardware.kv_shape_from_hf_config(HYMT2_CONFIG),
                              hw=info)
        assert fit.available_bytes == 20 * GIB

    def test_yuksek_sinir_metal_onerisini_asmaz(self, monkeypatch):
        info = self._measure(monkeypatch, "40960")          # 40 GiB > öneri
        assert info.wired_limit_bytes == 40 * GIB
        assert info.available_bytes == BU_MAC_36GB[1]
        assert not hardware.hardware_caption(info).endswith(hardware.MSG_HW_CAPTION_WIRED_NOTE)

    def test_yedek_olcumde_de_sinir(self, monkeypatch):
        monkeypatch.setitem(sys.modules, "mlx", None)
        monkeypatch.setitem(sys.modules, "mlx.core", None)
        monkeypatch.setattr(hardware, "_metal_ctypes_info", lambda: (None, "", "Metal yok"))
        _fake_sysctl(monkeypatch, {"hw.memsize": str(16 * GIB), "iogpu.wired_limit_mb": "8192"})
        info = REAL_MEASURE()
        assert info.source == hardware.SOURCE_SYSCTL
        assert info.available_bytes == 8 * GIB              # 2/3 × 16 GiB > 8 GiB

    @pytest.mark.parametrize("available, wired, expected", [
        (100, None, 100), (100, 50, 50), (100, 150, 100), (None, 50, None)])
    def test_apply_wired_limit(self, available, wired, expected):
        assert hardware.apply_wired_limit(available, wired) == expected


# ===========================================================================
# 2. config.json katman türleri (Ek 1)
# ===========================================================================
def _dense(layers: int, **extra) -> dict:
    cfg = {"model_type": "llama", "num_hidden_layers": layers, "num_attention_heads": 8,
           "num_key_value_heads": 2, "hidden_size": 512, "head_dim": 64,
           "torch_dtype": "bfloat16"}
    cfg.update(extra)
    return cfg


PER_LAYER = 2 * (64 + 64) * KV_ITEM      # 2 KV başı × (anahtar + değer) × öğe baytı


class TestKatmanTurleri:
    def test_tekduze_model_degismez(self):
        kv = hardware.kv_shape_from_hf_config(_dense(4))
        assert kv.full_bytes_per_token is None and kv.swa_bytes_per_token == 0
        assert kv.bytes_per_token == 4 * PER_LAYER

    def test_layer_types_kayan_pencere(self):
        kinds = ["sliding_attention"] * 3 + ["full_attention"]
        kv = hardware.kv_shape_from_hf_config(_dense(4, layer_types=kinds, sliding_window=1024))
        assert kv.bytes_per_token == PER_LAYER
        assert kv.swa_bytes_per_token == 3 * PER_LAYER and kv.swa_window == 1024

    def test_layer_types_dogrusal_katman_kv_tutmaz(self):
        kinds = ["linear_attention"] * 3 + ["full_attention"]
        kv = hardware.kv_shape_from_hf_config(_dense(8, layer_types=kinds * 2))
        assert kv.bytes_per_token == 2 * PER_LAYER and kv.swa_bytes_per_token == 0

    def test_tam_dikkat_araligi_qwen3_next(self):
        # mlx-lm qwen3_next / qwen3_5: (i + 1) % aralık != 0 -> doğrusal katman
        cfg = {"model_type": "qwen3_5", "text_config": _dense(8, full_attention_interval=4)}
        kv = hardware.kv_shape_from_hf_config(cfg)
        assert kv.bytes_per_token == 2 * PER_LAYER

    def test_gemma3_tamsayi_desen(self):
        # mlx-lm gemma3_text: i % desen == desen - 1 -> tam katman, öteki kayan pencere
        kv = hardware.kv_shape_from_hf_config(
            _dense(12, sliding_window_pattern=6, sliding_window=512))
        assert kv.bytes_per_token == 2 * PER_LAYER
        assert kv.swa_bytes_per_token == 10 * PER_LAYER and kv.swa_window == 512

    def test_pencere_bilinmiyorsa_tam_sayilir(self):
        kinds = ["sliding_attention"] * 3 + ["full_attention"]
        kv = hardware.kv_shape_from_hf_config(_dense(4, layer_types=kinds))
        assert kv.bytes_per_token == 4 * PER_LAYER and kv.swa_bytes_per_token == 0

    def test_dizi_boyu_uyusmazsa_tekduze(self):
        kv = hardware.kv_shape_from_hf_config(
            _dense(4, layer_types=["sliding_attention"], sliding_window=1024))
        assert kv.full_bytes_per_token is None and kv.bytes_per_token == 4 * PER_LAYER

    def test_bilinmeyen_tur_tam_sayilir(self):
        kinds = ["chunked_attention", "full_attention"]
        kv = hardware.kv_shape_from_hf_config(_dense(2, layer_types=kinds, sliding_window=8))
        assert kv.bytes_per_token == 2 * PER_LAYER

    def test_mlx_toplu_kipte_on_doldurma_payi(self):
        """Süreç içi MLX: kayan pencere önbelleği dizi başına pencere + giriş kadar
        (mlx-lm RotatingKVCache: "largest size is max_size + S - 1")."""
        kinds = ["sliding_attention"] * 3 + ["full_attention"]
        window = 256
        kv = hardware.kv_shape_from_hf_config(
            _dense(4, layer_types=kinds, sliding_window=window))
        hw = _hw(36, 10 ** 12)
        fit = hardware.assess(10 ** 9, kv, hw=hw, max_batch=4)
        tokens = hardware.batched_kv_tokens(4)
        cap = 4 * (window + defaults.MT_MAX_INPUT_TOKENS)
        expected_kv = PER_LAYER * tokens + 3 * PER_LAYER * min(tokens, cap)
        workspace = -(-10 ** 9 * defaults.HW_WORKSPACE_FRACTION // 1)
        assert fit.batch_size == 4
        assert fit.required_bytes == 10 ** 9 + int(workspace) + expected_kv

    def test_baglam_kipinde_llamacpp_payi_aynen(self):
        kinds = ["sliding_attention"] * 3 + ["full_attention"]
        kv = hardware.kv_shape_from_hf_config(_dense(4, layer_types=kinds, sliding_window=256))
        assert kv.kv_bytes(8192) == (PER_LAYER * 8192
                                     + 3 * PER_LAYER * (256 + defaults.HW_SWA_EXTRA_TOKENS))


# ===========================================================================
# 3. Ağırlık ayak izi
# ===========================================================================
class TestAyakIzi:
    def test_hymt2_parametre_sayisi_index_ile_ayni(self):
        quantizable, other = hardware.dense_parameter_counts(HYMT2_CONFIG)
        tied_total = quantizable + other
        head = HYMT2_CONFIG["vocab_size"] * HYMT2_CONFIG["hidden_size"]
        # index.json'daki toplam, diskte duran lm_head kopyasını da sayar.
        assert tied_total + head == HYMT2_INDEX_TOTAL_PARAMETERS
        assert (tied_total + head) * 2 == HYMT2_INDEX_TOTAL_SIZE
        # HY-MT 1.5 aynı mimari, kopyasız: dosya - başlıklar = bağlı toplam × 2
        assert 0 < HYMT15_DISK_BYTES - tied_total * 2 < 10 ** 5

    def test_nicemli_mlx_boyutu(self):
        assert hardware.mlx_quantized_weights_bytes(HYMT2_CONFIG, 8, 64) == 7_973_861_120
        assert hardware.mlx_quantized_weights_bytes(HYMT2_CONFIG, 4, 64) == 4_221_714_176

    @pytest.mark.parametrize("bits, group", [(0, 64), (9, 64), (8, 0), (8, 100)])
    def test_gecersiz_nicemleme(self, bits, group):
        assert hardware.mlx_quantized_weights_bytes(HYMT2_CONFIG, bits, group) is None

    @pytest.mark.parametrize("extra", [
        {"num_experts": 64}, {"num_local_experts": 8}, {"kv_lora_rank": 512},
        {"full_attention_interval": 4}, {"intermediate_size": None}])
    def test_yogun_olmayan_ya_da_eksik_hesaplanmaz(self, extra):
        cfg = {**HYMT2_CONFIG, **extra}
        assert hardware.dense_parameter_counts(cfg) is None
        assert hardware.mlx_quantized_weights_bytes(cfg, 8, 64) is None

    def test_bagli_gomme_kopyasi(self):
        names = ["model.embed_tokens.weight", "lm_head.weight", "model.norm.weight"]
        assert hardware.tied_head_duplicate_bytes(HYMT2_CONFIG, names) == 1_049_944_064
        assert HYMT2_DISK_BYTES - 1_049_944_064 - HYMT15_DISK_BYTES < 10 ** 5

    @pytest.mark.parametrize("cfg_extra, names", [
        ({"tie_word_embeddings": False}, ["lm_head.weight"]),
        ({}, ["model.embed_tokens.weight"]),
        ({"quantization": {"bits": 4, "group_size": 64}}, ["lm_head.weight"]),
        ({"torch_dtype": "int8"}, ["lm_head.weight"]),
    ])
    def test_kopya_yoksa_sifir(self, cfg_extra, names):
        cfg = {**HYMT2_CONFIG, **cfg_extra}
        assert hardware.tied_head_duplicate_bytes(cfg, names) == 0

    def test_float32_kopya_dort_bayt(self):
        cfg = {**HYMT2_CONFIG, "torch_dtype": "float32"}
        assert hardware.tied_head_duplicate_bytes(cfg, ["lm_head.weight"]) == 2 * 1_049_944_064


# ===========================================================================
# 4. Bellek sınıfı karar tablosu (Hy-MT2 ve genel profiller; temkinli 2/3 oranı)
# ===========================================================================
HYMT2_KV = hardware.kv_shape_from_hf_config(HYMT2_CONFIG)
Q8_BYTES = 7_973_861_120
Q4_BYTES = 4_221_714_176


def _batched(weights: int, memory_gib: int):
    return hardware.assess(weights, HYMT2_KV, hw=_lower_bound(memory_gib))


class TestSinifTablosu:
    @pytest.mark.parametrize("memory_gib, bf16, q8, q4", [
        (16, None, 3, 13),
        (18, None, 6, 16),
        (24, None, 15, 20),
        (32, 6, 20, 20),
        (36, 12, 20, 20),
        (48, 20, 20, 20),
        (64, 20, 20, 20),
        (96, 20, 20, 20),
        (128, 20, 20, 20),
    ])
    def test_hymt2_siniflari(self, memory_gib, bf16, q8, q4):
        """Hücre: sığan en büyük toplu iş (None: toplu iş 1 bile sığmaz)."""
        assert _batched(HYMT2_DISK_BYTES, memory_gib).batch_size == bf16
        assert _batched(Q8_BYTES, memory_gib).batch_size == q8
        assert _batched(Q4_BYTES, memory_gib).batch_size == q4

    def test_bu_mac_olculen(self):
        fit = hardware.assess(HYMT2_DISK_BYTES, HYMT2_KV, hw=_hw(36, BU_MAC_36GB[1]))
        assert fit.batch_size == 20 and fit.fits

    def test_lm_head_kopyasi_duzeltilince_24gb_hala_sigmaz(self):
        """Kopya düşülünce bf16 toplu iş 1 ~19,6 GB; 24 GB'ın temkinli değeri 17,2 GB."""
        corrected = HYMT2_DISK_BYTES - hardware.tied_head_duplicate_bytes(
            HYMT2_CONFIG, ["lm_head.weight"])
        fit = _batched(corrected, 24)
        assert fit.fits is False
        assert hardware.format_gb(fit.minimum_bytes, round_up=True) == "19,6"

    def test_genel_kapi_16gb_acik_varsayilan_model_sigmaz(self):
        """16 GB Mac: kart açık (referans 4 bit 7B sığar) ama Hy-MT2 bf16 seçilemez;
        8 bit nicemli seçenek bu boşluğu kapatır."""
        hw = _lower_bound(16)
        assert hardware.general_gate(hw).allowed
        assert hardware.blocks(hardware.assess(HYMT2_DISK_BYTES, HYMT2_KV, hw=hw))
        assert not hardware.blocks(hardware.assess(Q8_BYTES, HYMT2_KV, hw=hw))

    @pytest.mark.parametrize("memory_gib, fits", [(16, True), (24, True), (32, True)])
    def test_gguf_baglam_kipi_8_bit(self, memory_gib, fits):
        """llama.cpp (bağlam kipi, n_ctx = MT_CONTEXT_TOKENS): 8 bit 7B (~8 GB GGUF)."""
        fit = hardware.assess(Q8_BYTES, HYMT2_KV, mode=hardware.MODE_CONTEXT,
                              hw=_lower_bound(memory_gib))
        assert fit.fits is fits


# ===========================================================================
# 5. 29 Eylül'ün yanlış redleri bugünkü kodda (MT-11, MT-12)
# ===========================================================================
MT11_LAYERS = 60
MT11_KV = ([16] * 5 + [4]) * 10
MT11_PATTERN = ([True] * 5 + [False]) * 10
# gemma4:31b (Ollama /api/tags boyutu, 30 Eylül; tests/test_fix_MT11_20260930.py)
MT11_WEIGHTS = 19_868_981_791


class TestMT11MT12:
    def test_mt11_gguf_dosyasinda_mha_sanilmaz(self, tmp_path):
        """GGUF dosyasında katman başına dizi okunmuyor (keşif dizileri atlar): şekil
        bilinmiyor sayılır (oran yedeği), 29 Eylül'deki gibi MHA × 60 katman DEĞİL."""
        path = write_fake_gguf(tmp_path / "gemma4-31b.gguf", "gemma4", extra_kv={
            "gemma4.block_count": MT11_LAYERS, "gemma4.attention.head_count": 32,
            "gemma4.attention.head_count_kv": MT11_KV,
            "gemma4.attention.key_length": 512, "gemma4.attention.value_length": 512,
            "gemma4.attention.sliding_window": 1024,
            "gemma4.attention.sliding_window_pattern": MT11_PATTERN,
            "gemma4.embedding_length": 5376})
        meta = discovery.read_gguf_meta(path)
        assert meta.error == ""
        # Bugün keşif dizileri atlar: şekil bilinmiyor (oran yedeği). B5 öneri yaması
        # (oneri.patch, discovery) uygulanınca katman başına şekil okunur. İki durumda
        # da 29 Eylül'deki MHA × 60 katman tahmini YOK.
        if meta.kv is None:
            kv_source = hardware.KV_SOURCE_RATIO
        else:
            assert meta.kv.bytes_per_token == 10 * 4 * (512 + 512) * KV_ITEM
            assert meta.kv.swa_bytes_per_token > 0
            kv_source = hardware.KV_SOURCE_GGUF
        fit = hardware.assess(MT11_WEIGHTS, meta.kv, mode=hardware.MODE_CONTEXT,
                              hw=_hw(36, BU_MAC_36GB[1]))
        assert fit.kv_source == kv_source
        assert fit.fits                                    # bu Mac'te çalıştı (29 Eylül)

    def test_mt11_ollama_ayrintili_yanit_sigar(self):
        info = {"general.architecture": "gemma4", "gemma4.block_count": MT11_LAYERS,
                "gemma4.attention.head_count": 32, "gemma4.attention.head_count_kv": MT11_KV,
                "gemma4.attention.key_length": 512, "gemma4.attention.value_length": 512,
                "gemma4.attention.key_length_swa": 256, "gemma4.attention.value_length_swa": 256,
                "gemma4.attention.sliding_window": 1024,
                "gemma4.attention.sliding_window_pattern": MT11_PATTERN}
        kv = hardware.kv_shape_from_gguf_keys(info, hardware.KV_SOURCE_OLLAMA)
        fit = hardware.assess(MT11_WEIGHTS, kv, mode=hardware.MODE_CONTEXT,
                              context_tokens=hardware.ollama_context_tokens(None, 262144),
                              hw=_hw(36, BU_MAC_36GB[1]))
        assert fit.fits and fit.required_bytes < 28 * 10 ** 9

    def test_mt12_lmstudio_moe_sigmaz_engel_degil(self):
        """qwen3.5-35b-a3b (LM Studio, MoE): şekil bilinmiyor -> oran yedeği ~33,5 GB;
        hüküm UYARIDIR, model seçilebilir kalır (server_verdict)."""
        # 29 Eylül tahmininden geri hesap: ağırlık × (1 + pay + oran × bağlam) = 33,5 GB
        weights = 22_100_000_000
        fit = hardware.assess(weights, None, mode=hardware.MODE_CONTEXT,
                              hw=_hw(36, BU_MAC_36GB[1]))
        assert fit.fits is False
        assert hardware.format_gb(fit.minimum_bytes, round_up=True) == "33,5"
        fit = hardware.server_verdict(fit)
        assert fit.verdict == hardware.VERDICT_ADVISORY and not hardware.blocks(fit)
        assert hardware.fit_warning(fit).startswith("Bellek uyarısı:")
        loaded = hardware.server_verdict(
            hardware.assess(weights, None, mode=hardware.MODE_CONTEXT,
                            hw=_hw(36, BU_MAC_36GB[1])), loaded=True)
        assert loaded.fits is None and loaded.verdict == hardware.VERDICT_LOADED

    def test_mt12_mlx_moe_klasoru_dogrusal_katmanlarla(self):
        """Aynı MoE MLX klasörü olarak models/'a konursa: config.json'dan şekil okunur;
        doğrusal dikkatli katmanlar (full_attention_interval 4) KV tutmaz."""
        text = _dense(40, full_attention_interval=4, num_experts=256)
        kv = hardware.kv_shape_from_hf_config({"model_type": "qwen3_5_moe", "text_config": text})
        assert kv.bytes_per_token == 10 * PER_LAYER
