"""B5 (11 Kasım 2026): nicemli Hy-MT2 seçeneği (16 ve 24 GB Mac).

- Yerleşik ``hymt2-7b-8bit`` ve ``hymt2-7b-4bit``: Hy-MT2 profili, kartın
  örneklemesi, kendi klasörü ve kendi çeviri belleği havuzu. Varsayılan model
  DEĞİŞMEZ; yalnız kuruluysa (klasörü varsa) keşifte listelenir.
- Dönüştürme ipucu ``mlx_lm.convert -q --q-bits N --q-group-size 64``; yerel
  bf16 klasörü varsa kaynak odur (yeniden indirme yok).
- Kapı ayak izi: model inmeden config.json'dan (core.hardware).
- Kullanıcının kendi bıraktığı nicemli klasör (Ek 1): ``mlx:`` kimliği, ağırlık
  diskteki gerçek boyut, istem profili addan.

Model yüklenmez; klasörler sahte (tests/fakes).
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from core import hardware
from core.mt_engines import registry
from core.mt_engines.hymt import (
    HYMT2_7B_CARD_SAMPLING,
    HYMT2_QUANT_VARIANTS,
    HYMT_PROFILE_V2,
    MLX_QUANT_GROUP_SIZE,
    quant_variant_of,
)
from tests.fakes import write_fake_mlx_dir

QUANT_IDS = ("hymt2-7b-8bit", "hymt2-7b-4bit")
HYMT2_CONFIG = {
    "num_hidden_layers": 32, "num_attention_heads": 32, "num_key_value_heads": 8,
    "hidden_size": 4096, "head_dim": 128, "intermediate_size": 14336,
    "vocab_size": 128167, "tie_word_embeddings": True, "use_qk_norm": True,
    "torch_dtype": "bfloat16",
}


@pytest.fixture
def mlx_arch(monkeypatch):
    from core.mt_engines import discovery
    monkeypatch.setattr(discovery, "_mlx_lm_layout", lambda: ("/yok/mlx_lm", ()))
    monkeypatch.setattr(discovery, "mlx_arch_supported",
                        lambda model_type: model_type in ("hunyuan_v1_dense", "qwen3"))


def _quant_dir(path: Path, bits: int) -> Path:
    return write_fake_mlx_dir(path, "hunyuan_v1_dense",
                              quantization={"group_size": MLX_QUANT_GROUP_SIZE, "bits": bits},
                              config_extra={k: v for k, v in HYMT2_CONFIG.items()
                                            if k != "torch_dtype"})


class TestKayit:
    @pytest.mark.parametrize("engine_id, bits", [("hymt2-7b-8bit", 8), ("hymt2-7b-4bit", 4)])
    def test_yerlesik_kayit(self, engine_id, bits):
        spec = registry.resolve_spec(engine_id)
        base = registry.BUILTIN_SPECS["hymt2-7b"]
        assert spec.source == "builtin" and spec.format == "hymt"
        assert spec.prompt_profile == HYMT_PROFILE_V2
        assert spec.model_id == base.model_id
        assert spec.local_dir == engine_id
        assert spec.card_sampling == HYMT2_7B_CARD_SAMPLING
        assert spec.prompt_mode == "" and spec.sampling == ""      # ölçüm seçimi açık değil
        assert quant_variant_of(spec) == (bits, MLX_QUANT_GROUP_SIZE)
        assert f"{bits} bit" in spec.description

    def test_varsayilan_degismez(self):
        assert registry.DEFAULT_ENGINE == "hymt2-7b"
        assert quant_variant_of(registry.BUILTIN_SPECS["hymt2-7b"]) is None
        assert list(registry.BUILTIN_SPECS)[0] == "hymt2-7b"

    def test_yalniz_kuruluysa_listelenir_kumesi(self):
        assert set(QUANT_IDS) <= registry.LEGACY_BUILTINS
        assert set(QUANT_IDS) == set(registry.QUANTIZED_BUILTINS)
        assert registry.DEFAULT_ENGINE not in registry.LEGACY_BUILTINS
        assert set(HYMT2_QUANT_VARIANTS) == set(QUANT_IDS)

    def test_bellek_havuzu_ayri(self):
        """Nicemli model bf16'nın çevirilerini bellekten almaz (farklı çıktı)."""
        from core.translator import _memory_pool_key
        keys = {_memory_pool_key("kitap", "en", e) for e in ("hymt2-7b",) + QUANT_IDS}
        assert len(keys) == 3 and all("@" in k for k in keys)

    def test_kullanici_kaydi_yerlesik_adi_ezemez(self, tmp_path):
        path = tmp_path / "mt_engines.json"
        path.write_text(json.dumps({"hymt2-7b-8bit": {"format": "chat", "local_dir": "x"}}),
                        encoding="utf-8")
        spec = registry.resolve_spec("hymt2-7b-8bit", user_specs_path=path)
        assert spec.source == "builtin" and spec.format == "hymt"


class TestDonusturmeIpucu:
    def test_yerel_bf16_varsa_kaynak_o(self, tmp_path):
        (tmp_path / "hymt2-7b").mkdir()
        eng = registry.create_engine("hymt2-7b-8bit")
        hint = eng.convert_hint(tmp_path)
        assert hint == (f"mlx_lm.convert --hf-path {tmp_path / 'hymt2-7b'} "
                        f"--mlx-path {tmp_path / 'hymt2-7b-8bit'} -q --q-bits 8 "
                        f"--q-group-size {MLX_QUANT_GROUP_SIZE}")

    def test_yerel_bf16_yoksa_hugging_face(self, tmp_path):
        hint = registry.create_engine("hymt2-7b-4bit").convert_hint(tmp_path)
        assert hint.startswith("mlx_lm.convert --hf-path tencent/Hy-MT2-7B ")
        assert hint.endswith(f"-q --q-bits 4 --q-group-size {MLX_QUANT_GROUP_SIZE}")

    def test_bf16_ipucu_aynen(self, tmp_path):
        hint = registry.create_engine("hymt2-7b").convert_hint(tmp_path)
        assert hint == (f"mlx_lm.convert --hf-path tencent/Hy-MT2-7B "
                        f"--mlx-path {tmp_path / 'hymt2-7b'}")


class TestKapiAyakIzi:
    @pytest.mark.parametrize("engine_id, expected", [
        ("hymt2-7b-8bit", 7_973_861_120), ("hymt2-7b-4bit", 4_221_714_176)])
    def test_inmeden_ayak_izi(self, engine_id, expected):
        bits, group = quant_variant_of(registry.BUILTIN_SPECS[engine_id])
        assert hardware.mlx_quantized_weights_bytes(HYMT2_CONFIG, bits, group) == expected


class TestKesif:
    def test_kurulu_degilse_listelenmez(self, mt_isolation, mlx_arch):
        from core.mt_engines import discovery
        report = discovery.discover_all()
        ids = [m.engine_id for m in report.models]
        assert not set(QUANT_IDS) & set(ids)
        # kimlik yine de çözülür ve denetlenir (neden + dönüştürme ipucu)
        check = discovery.check_engine("hymt2-7b-8bit")
        assert not check.ok and "hymt2-7b-8bit" in check.reason
        assert "-q --q-bits 8" in check.hint

    def test_kuruluysa_yerlesik_olarak_listelenir(self, mt_isolation, mlx_arch):
        from core.mt_engines import discovery
        _quant_dir(mt_isolation.models_dir / "hymt2-7b-8bit", 8)
        report = discovery.discover_all()
        model = report.model_by_id("hymt2-7b-8bit")
        assert model is not None and model.source == "builtin" and model.usable, model.reason
        assert model.label == "Hy-MT2 7B 8 bit"
        assert "8 bit nicemlenmiş" in model.detail
        assert "mlx:hymt2-7b-8bit" not in [m.engine_id for m in report.models]

    def test_kullanicinin_kendi_nicemli_klasoru(self, mt_isolation, mlx_arch):
        """Ek 1: kullanıcı models/ altına kendi nicemli Hy-MT2'sini bırakırsa ``mlx:``
        kimliğiyle listelenir; istem profili addan, ağırlık diskteki gerçek boyut."""
        from core.mt_engines import discovery
        _quant_dir(mt_isolation.models_dir / "Hy-MT2-7B-6bit", 6)
        report = discovery.discover_all()
        model = report.model_by_id("mlx:Hy-MT2-7B-6bit")
        assert model is not None and model.usable, model.reason
        assert registry.resolve_spec("mlx:Hy-MT2-7B-6bit").prompt_profile == HYMT_PROFILE_V2
        assert model.memory.weights_bytes == model.size_bytes
