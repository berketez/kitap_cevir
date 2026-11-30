"""Tam model bu Mac'e sığmadığında küçük sürüm önerisi (16 Kasım 2026).

Hy-MT2 7B'nin tam sürümü en az 32 GB bellekli Mac ister. 16-24 GB Mac'te
"bu Mac'e sığmaz" hükmünün yanına 8 bit nicemlenmiş sürüm öneri olarak yazılır:

- öneri yalnız küçük sürüm bu Mac'e sığıyorsa verilir;
- küçük sürüm kuruluysa "listeden seçin", değilse dönüştürme komutu eklenir;
- tam model sığıyorsa ya da motorun küçük sürümü yoksa ileti değişmez.

Model yüklenmez; klasörler sahte (tests/fakes), bellek ölçümü sahte.
"""

from __future__ import annotations

from pathlib import Path

import pytest

from core import hardware
from core.mt_engines import registry
from core.mt_engines.hymt import MLX_QUANT_GROUP_SIZE
from tests.fakes import write_fake_mlx_dir

GIB = 1024 ** 3
# Hy-MT2 7B bf16: dört safetensors parçasının diskteki toplamı (ölçülen).
HYMT2_DISK_BYTES = 16_059_122_256
HYMT2_CONFIG = {
    "num_hidden_layers": 32, "num_attention_heads": 32, "num_key_value_heads": 8,
    "hidden_size": 4096, "head_dim": 128, "intermediate_size": 14336,
    "vocab_size": 128167, "tie_word_embeddings": True, "use_qk_norm": True,
}


def _mac(monkeypatch, memory_gib: int) -> hardware.HardwareInfo:
    """Sınıfın temkinli kullanılabilir belleğiyle (toplam x 2/3) sahte ölçüm."""
    info = hardware.HardwareInfo(available_bytes=memory_gib * GIB * 2 // 3,
                                 memory_bytes=memory_gib * GIB, chip="Test Mac",
                                 source=hardware.SOURCE_METAL)
    monkeypatch.setattr(hardware, "_measure", lambda: info)
    monkeypatch.setattr(hardware, "_CACHE", None)
    return info


@pytest.fixture
def mlx_arch(monkeypatch):
    from core.mt_engines import discovery
    monkeypatch.setattr(discovery, "_mlx_lm_layout", lambda: ("/yok/mlx_lm", ()))
    monkeypatch.setattr(discovery, "mlx_arch_supported",
                        lambda model_type: model_type in ("hunyuan_v1_dense",))


def _bf16_dir(models_dir: Path) -> Path:
    path = write_fake_mlx_dir(models_dir / "hymt2-7b", "hunyuan_v1_dense",
                              config_extra=dict(HYMT2_CONFIG, torch_dtype="bfloat16"))
    with open(path / "model.safetensors", "r+b") as handle:   # seyrek dosya: disk harcamaz
        handle.truncate(HYMT2_DISK_BYTES)
    return path


def _quant_dir(models_dir: Path, bits: int = 8) -> Path:
    path = write_fake_mlx_dir(models_dir / f"hymt2-7b-{bits}bit", "hunyuan_v1_dense",
                              quantization={"group_size": MLX_QUANT_GROUP_SIZE, "bits": bits},
                              config_extra=dict(HYMT2_CONFIG))
    weights = hardware.mlx_quantized_weights_bytes(
        dict(HYMT2_CONFIG, torch_dtype="bfloat16"), bits, MLX_QUANT_GROUP_SIZE)
    with open(path / "model.safetensors", "r+b") as handle:
        handle.truncate(weights)
    return path


class TestKayit:
    def test_onerilen_kucuk_surum_yerlesik_ve_nicemli(self):
        for base, variant in registry.SMALLER_VARIANT.items():
            assert base in registry.BUILTIN_SPECS and variant in registry.QUANTIZED_BUILTINS
        assert registry.SMALLER_VARIANT[registry.DEFAULT_ENGINE] == "hymt2-7b-8bit"


class TestOneri:
    @pytest.mark.parametrize("memory_gib", [16, 24])
    def test_sigmayan_tam_modelde_8_bit_onerilir(self, mt_isolation, mlx_arch, monkeypatch,
                                                 memory_gib):
        from core.mt_engines import discovery
        _mac(monkeypatch, memory_gib)
        _bf16_dir(mt_isolation.models_dir)
        check = discovery.hardware_check("hymt2-7b")
        assert not check.ok
        assert "sığmaz" in check.reason
        assert "Hy-MT2 7B 8 bit önerilir" in check.reason
        assert "-q --q-bits 8" in check.reason            # kurulu değil: dönüştürme komutu
        assert str(mt_isolation.models_dir / "hymt2-7b-8bit") in check.reason
        # ön kontrol ve model listesi aynı metni verir
        assert discovery.check_engine("hymt2-7b").reason == check.reason
        model = discovery.discover_all().model_by_id("hymt2-7b")
        assert model is not None and not model.usable and model.reason == check.reason

    def test_kucuk_surum_kuruluysa_listeden_secin(self, mt_isolation, mlx_arch, monkeypatch):
        from core.mt_engines import discovery
        _mac(monkeypatch, 24)
        _bf16_dir(mt_isolation.models_dir)
        _quant_dir(mt_isolation.models_dir, 8)
        reason = discovery.hardware_check("hymt2-7b").reason
        assert "Hy-MT2 7B 8 bit önerilir" in reason
        assert "model listesinden seçebilirsiniz" in reason
        assert "--q-bits" not in reason
        # önerilen sürüm gerçekten kullanılabilir
        assert discovery.hardware_check("hymt2-7b-8bit").ok

    def test_tam_model_sigiyorsa_oneri_yok(self, mt_isolation, mlx_arch, monkeypatch):
        from core.mt_engines import discovery
        _mac(monkeypatch, 48)
        _bf16_dir(mt_isolation.models_dir)
        check = discovery.hardware_check("hymt2-7b")
        assert check.ok and check.reason == ""

    def test_kucuk_surum_de_sigmiyorsa_oneri_yok(self, mt_isolation, mlx_arch, monkeypatch):
        """Sığmayan bir modeli önermek kullanıcıyı boşa uğraştırır."""
        from core.mt_engines import discovery
        info = _mac(monkeypatch, 16)
        _bf16_dir(mt_isolation.models_dir)
        fit = discovery.local_memory_fit("hymt2-7b")
        dar = hardware.HardwareInfo(available_bytes=9 * GIB, memory_bytes=info.memory_bytes,
                                    chip="Test Mac", source=hardware.SOURCE_METAL)
        assert discovery.smaller_variant_advice("hymt2-7b", dar) == ""
        assert discovery.too_big_reason("hymt2-7b", fit, dar) == hardware.too_big_message(fit)

    def test_kucuk_surumu_olmayan_motorda_ileti_aynen(self, mt_isolation, mlx_arch, monkeypatch):
        from core.mt_engines import discovery
        _mac(monkeypatch, 24)
        assert discovery.smaller_variant_advice("hymt2-7b-8bit") == ""
        assert discovery.smaller_variant_advice("hymt-7b") == ""
        assert discovery.smaller_variant_advice("mlx:baska-model") == ""

    def test_tam_model_kurulu_degilse_oneri_yok(self, mt_isolation, mlx_arch, monkeypatch):
        """Tam modelin config.json'ı yokken küçük sürümün boyutu hesaplanamaz: hüküm uydurulmaz."""
        from core.mt_engines import discovery
        _mac(monkeypatch, 24)
        assert discovery.smaller_variant_advice("hymt2-7b") == ""


class TestKomut:
    def test_bosluklu_yol_tirnaklanir(self, tmp_path):
        models = tmp_path / "Application Support" / "models"
        (models / "hymt2-7b").mkdir(parents=True)
        hint = registry.create_engine("hymt2-7b-8bit").convert_hint(models)
        assert f"--hf-path '{models / 'hymt2-7b'}'" in hint
        assert f"--mlx-path '{models / 'hymt2-7b-8bit'}'" in hint

    def test_komut_calisan_pythonun_yanindaki_tam_yola_cevrilir(self, tmp_path, monkeypatch):
        from core.mt_engines import discovery
        bin_dir = tmp_path / "Uygulama Klasoru" / "bin"
        bin_dir.mkdir(parents=True)
        (bin_dir / "mlx_lm.convert").write_text("#!/bin/sh\n", encoding="utf-8")
        monkeypatch.setattr(discovery.sys, "executable", str(bin_dir / "python"))
        out = discovery._convert_command_path("mlx_lm.convert --hf-path a --mlx-path b")
        assert out == f"'{bin_dir / 'mlx_lm.convert'}' --hf-path a --mlx-path b"
        # yanında komut yoksa ve başka komutta dokunulmaz
        monkeypatch.setattr(discovery.sys, "executable", str(tmp_path / "python"))
        assert discovery._convert_command_path("mlx_lm.convert --hf-path a") == \
            "mlx_lm.convert --hf-path a"
        assert discovery._convert_command_path("ollama pull x") == "ollama pull x"
