"""B5 öneri yaması (core/mt_engines/discovery.py, B4'ün dosyası) için testler.

- GGUF dosyasında katman başına KV dizileri ve kayan pencere anahtarları okunur:
  gemma4 benzeri dosya MHA sanılmaz, oran yedeğine de düşmez (MT-11'in dosya yolu).
- MLX klasöründe bağlı gömmenin lm_head kopyası kapının ağırlığından düşülür;
  görünen boyut diskteki toplamdır.
Sayılar sentetik ya da tests/test_B5_donanim.py'deki kaynaklı ölçümlerdir.
"""

from __future__ import annotations

import json

from core import hardware
from core.mt_engines import discovery
from tests.fakes import write_fake_gguf, write_fake_mlx_dir

KV_LIST = ([16] * 5 + [4]) * 10
PATTERN = ([True] * 5 + [False]) * 10


def test_gguf_katman_basina_kv_ve_kayan_pencere(tmp_path):
    path = write_fake_gguf(tmp_path / "gemma4-31b.gguf", "gemma4", extra_kv={
        "gemma4.block_count": 60, "gemma4.attention.head_count": 32,
        "gemma4.attention.head_count_kv": KV_LIST,
        "gemma4.attention.key_length": 512, "gemma4.attention.value_length": 512,
        "gemma4.attention.key_length_swa": 256, "gemma4.attention.value_length_swa": 256,
        "gemma4.attention.sliding_window": 1024,
        "gemma4.attention.sliding_window_pattern": PATTERN,
        "gemma4.embedding_length": 5376})
    meta = discovery.read_gguf_meta(path)
    assert meta.error == "" and meta.kv is not None
    assert meta.kv.bytes_per_token == 10 * 4 * 1024 * 2
    assert meta.kv.swa_bytes_per_token == 50 * 16 * 512 * 2 and meta.kv.swa_window == 1024


def test_gguf_uzun_dizi_tutulmaz(tmp_path):
    uzun = [8] * (discovery._GGUF_KV_ARRAY_MAX + 1)
    path = write_fake_gguf(tmp_path / "x.gguf", "llama", extra_kv={
        "llama.block_count": len(uzun), "llama.attention.head_count": 32,
        "llama.attention.head_count_kv": uzun, "llama.embedding_length": 4096})
    meta = discovery.read_gguf_meta(path)
    assert meta.error == "" and meta.kv is None          # şekil bilinmiyor: oran yedeği


def test_mlx_bagli_gomme_kopyasi_kapidan_dusulur(tmp_path):
    cfg = {"num_hidden_layers": 2, "num_attention_heads": 4, "num_key_value_heads": 2,
           "hidden_size": 64, "head_dim": 16, "vocab_size": 1000,
           "tie_word_embeddings": True, "torch_dtype": "bfloat16"}
    path = write_fake_mlx_dir(tmp_path / "bagli", "llama", config_extra=cfg)
    (path / "model.safetensors.index.json").write_text(json.dumps(
        {"weight_map": {"model.embed_tokens.weight": "model.safetensors",
                        "lm_head.weight": "model.safetensors"}}), encoding="utf-8")
    disk = (path / "model.safetensors").stat().st_size
    with open(path / "model.safetensors", "r+b") as f:     # kopya kadar büyüt (seyrek)
        f.truncate(disk + 1000 * 64 * 2)
    info = discovery.inspect_mlx_dir(path)
    assert info.unloaded_bytes == 1000 * 64 * 2
    assert info.size_bytes == disk + 1000 * 64 * 2               # görünen: diskteki toplam
    assert discovery._mlx_mem(info).weights == disk


def test_mlx_dizinsiz_ya_da_bagsiz_duzeltme_yok(tmp_path):
    path = write_fake_mlx_dir(tmp_path / "duz", "llama",
                              config_extra={"tie_word_embeddings": False})
    info = discovery.inspect_mlx_dir(path)
    assert info.unloaded_bytes == 0
    assert discovery._mlx_mem(info).weights == info.size_bytes
