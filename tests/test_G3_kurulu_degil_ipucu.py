"""Varsayılan model KURULU DEĞİLKEN gösterilen ipucu.

- Tam model bu Mac'e sığmayacaksa (16-24 GB) ipucu 8 bit sürümün önerisidir;
  hüküm model İNMEDEN, tam modelin yayımlanmış config alanlarından verilir.
  Alanlar bilinmiyorsa hüküm verilmez (bugünkü ipucu kalır). 32 GB+ Mac'te
  tam modelin dönüştürme komutu aynen kalır.
- Dönüştürme komutunda yollar kabuk için tırnaklanır ve komut çalışan
  Python'un yanındaki tam yola çevrilir (paketli kurulumda PATH'te değildir).
- Paketli kipte kartın altındaki neden "Bileşenler" yönlendirmesidir.

Model yüklenmez; bellek ölçümü sahte.
"""
from __future__ import annotations

import json
import shlex
from pathlib import Path

import pytest

from config.paths import VERI_KOKU_DEGISKENI
from core import hardware
from core.mt_engines import registry

GIB = 1024 ** 3
PROJECT_ROOT = Path(__file__).resolve().parent.parent


def _mac(monkeypatch, memory_gib: int) -> None:
    """Sınıfın temkinli kullanılabilir belleğiyle (toplam x 2/3) sahte ölçüm."""
    info = hardware.HardwareInfo(available_bytes=memory_gib * GIB * 2 // 3,
                                 memory_bytes=memory_gib * GIB, chip="Test Mac",
                                 source=hardware.SOURCE_METAL)
    monkeypatch.setattr(hardware, "_measure", lambda: info)
    monkeypatch.setattr(hardware, "_CACHE", None)


def _convert_bin(tmp_path, monkeypatch) -> Path:
    """Çalışan Python'un yanında mlx_lm.convert olan, boşluklu bir uygulama klasörü."""
    from core.mt_engines import discovery
    bin_dir = tmp_path / "Uygulama Klasoru" / "bin"
    bin_dir.mkdir(parents=True)
    (bin_dir / "mlx_lm.convert").write_text("#!/bin/sh\n", encoding="utf-8")
    monkeypatch.setattr(discovery.sys, "executable", str(bin_dir / "python"))
    return bin_dir / "mlx_lm.convert"


def _reason(engine_id: str = registry.DEFAULT_ENGINE) -> str:
    from core.mt_engines import discovery
    model = discovery.discover_all(http_timeout=0.1).model_by_id(engine_id)
    assert model is not None and not model.usable
    return model.reason


class TestKuruluDegilOneri:
    @pytest.mark.parametrize("memory_gib", [16, 24])
    def test_sigmayacak_tam_model_yerine_8_bit_onerilir(self, mt_isolation, monkeypatch,
                                                        memory_gib):
        from core.mt_engines import discovery
        _mac(monkeypatch, memory_gib)
        reason = _reason()
        assert reason.startswith("Çeviri modeli kurulu değil")
        assert "Hy-MT2 7B 8 bit önerilir" in reason
        assert "-q --q-bits 8" in reason
        assert str(mt_isolation.models_dir / "hymt2-7b-8bit") in reason
        # sığmayacak tam modelin (bf16) dönüştürme komutu önerilmez
        bf16_target = shlex.quote(str(mt_isolation.models_dir / "hymt2-7b"))
        assert f"--mlx-path {bf16_target} " not in reason + " "
        # ön kontrol de aynı ipucunu verir
        check = discovery.check_engine(registry.DEFAULT_ENGINE)
        assert not check.ok and "Hy-MT2 7B 8 bit önerilir" in check.hint

    @pytest.mark.parametrize("memory_gib", [36, 48])
    def test_buyuk_macte_tam_model_komutu_aynen(self, mt_isolation, monkeypatch, memory_gib):
        _mac(monkeypatch, memory_gib)
        reason = _reason()
        assert "8 bit" not in reason
        assert "--hf-path tencent/Hy-MT2-7B --mlx-path" in reason
        assert reason.rstrip().endswith(str(mt_isolation.models_dir / "hymt2-7b"))

    def test_config_alanlari_bilinmiyorsa_hukum_verilmez(self, mt_isolation, monkeypatch):
        _mac(monkeypatch, 16)
        monkeypatch.setattr(registry, "BUILTIN_MODEL_CONFIGS", {}, raising=False)
        reason = _reason()
        assert "8 bit" not in reason
        assert "--hf-path tencent/Hy-MT2-7B --mlx-path" in reason

    def test_kucuk_surum_kuruluysa_listeden_secin(self, mt_isolation, monkeypatch):
        from tests.fakes import write_fake_mlx_dir
        from core.mt_engines.hymt import MLX_QUANT_GROUP_SIZE
        _mac(monkeypatch, 16)
        write_fake_mlx_dir(mt_isolation.models_dir / "hymt2-7b-8bit", "hunyuan_v1_dense",
                           quantization={"group_size": MLX_QUANT_GROUP_SIZE, "bits": 8})
        reason = _reason()
        assert "Hy-MT2 7B 8 bit önerilir" in reason
        assert "model listesinden seçebilirsiniz" in reason
        assert "--q-bits" not in reason

    def test_kayitli_alanlar_kurulu_modelin_configiyle_ayni(self):
        """Yerleşik kaydın alanları modelin yayımlanmış config.json'uyla aynı
        (model bu bilgisayarda kuruluysa onunla karşılaştırılır)."""
        fields = getattr(registry, "BUILTIN_MODEL_CONFIGS", {}).get(registry.DEFAULT_ENGINE)
        assert isinstance(fields, dict) and fields
        # Kayıttan hesaplanan bellek girdileri hesaplanabilir olmalı.
        assert hardware.dense_parameter_counts(fields) is not None
        assert hardware.kv_shape_from_hf_config(fields) is not None
        installed = PROJECT_ROOT / "models" / "hymt2-7b" / "config.json"
        if not installed.is_file():
            pytest.skip("Hy-MT2 7B bu bilgisayarda kurulu değil")
        real = json.loads(installed.read_text(encoding="utf-8"))
        assert {k: real.get(k) for k in fields} == fields


class TestKomutYolu:
    def test_taban_ipucu_bosluklu_yolu_tirnaklar(self, tmp_path):
        models = tmp_path / "Application Support" / "models"
        hint = registry.create_engine("hymt-7b").convert_hint(models)
        assert f"--mlx-path {shlex.quote(str(models / 'hymt-7b-mlx'))}" in hint
        assert shlex.split(hint)[-1] == str(models / "hymt-7b-mlx")

    def test_kesif_ipucu_tam_yol_ve_tirnakli(self, mt_isolation, monkeypatch, tmp_path):
        _mac(monkeypatch, 48)
        convert = _convert_bin(tmp_path, monkeypatch)
        reason = _reason()
        hint = reason.split("İpucu: ", 1)[1]
        parts = shlex.split(hint)
        assert parts[0] == str(convert)
        assert parts[1:4] == ["--hf-path", "tencent/Hy-MT2-7B", "--mlx-path"]
        assert parts[4] == str(mt_isolation.models_dir / "hymt2-7b")


class TestPaketliKip:
    @pytest.mark.parametrize("memory_gib,sekiz_bit", [(16, True), (24, True), (36, False)])
    def test_kart_nedeni_bilesenler_yonlendirmesi(self, mt_isolation, monkeypatch, tmp_path,
                                                  memory_gib, sekiz_bit):
        from core.mt_engines import discovery
        from ui import branding, runner
        _mac(monkeypatch, memory_gib)
        monkeypatch.setenv(VERI_KOKU_DEGISKENI, str(tmp_path / "veri"))
        report = discovery.discover_all(http_timeout=0.1)
        ready, reason = runner.engine_ready(registry.DEFAULT_ENGINE, report)
        assert not ready
        assert reason.startswith("Çeviri modeli kurulu değil")
        assert branding.MODEL_INSTALL_HINT_PACKAGED in reason
        assert "mlx_lm.convert" not in reason
        assert ("8 bit önerilir" in reason) is sekiz_bit

    def test_gelistirici_kipinde_kesif_nedeni_aynen(self, mt_isolation, monkeypatch):
        from core.mt_engines import discovery
        from ui import branding, runner
        _mac(monkeypatch, 48)
        monkeypatch.delenv(VERI_KOKU_DEGISKENI, raising=False)
        monkeypatch.delenv("KITAPCEVIR_YONETICI_URL", raising=False)
        report = discovery.discover_all(http_timeout=0.1)
        ready, reason = runner.engine_ready(registry.DEFAULT_ENGINE, report)
        assert not ready
        assert reason == report.model_by_id(registry.DEFAULT_ENGINE).reason
        assert branding.MODEL_INSTALL_HINT_PACKAGED not in reason
