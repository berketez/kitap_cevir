"""B4 (2026-11-11) — tak-çıkar: genel sohbet modelleri ve biçim tespiti (Ek 1, kalem 7).

Model YÜKLENMEZ. Şablonlar ve cümleler sentetiktir.

1. Sohbet çıktısı temizliği (``ChatTemplateEngine.clean_output``): Gemma 4
   düşünme kanalı (``<|channel>thought…<channel|>``) ve sondaki tur sonu
   belirteçleri çeviriye sızmaz; kaynakta geçen işarete dokunulmaz.
2. ``discovery.model_format_hint``: ``models/`` altındaki GGUF / MLX girdisi
   HY-MT ailesi mi — ad (dosya/klasör, GGUF ``general.name``) ya da sohbet
   şablonu; genel instruct modeli sohbet biçimi.
3. Keşif kaydının ``format_guess``'i bu kuralla verilir; registry yaması
   (``oneri.patch``) uygulanınca çözülen spec aynı biçimi alır (yama yoksa
   bu sınıf atlanır).
"""

from __future__ import annotations

import pytest

from core.mt_engines import discovery, registry
from core.mt_engines.base import EngineSpec
from core.mt_engines.chat import ChatTemplateEngine
from core.mt_engines.contracts import FORMAT_CHAT, FORMAT_HYMT
from tests.fakes import write_fake_gguf, write_fake_mlx_dir

SRC = "The bridge is long."
OUT = "Köprü uzundur."
HYMT_LIKE_TEMPLATE = (
    "{% for m in messages %}{{ '<|startoftext|>' + m.content + '<|extra_0|>' }}{% endfor %}"
)
CHAT_TEMPLATE = (
    "{% for m in messages %}{{ '<|im_start|>' + m.role + '\\n' + m.content + '<|im_end|>' }}"
    "{% endfor %}"
)


def _engine() -> ChatTemplateEngine:
    return ChatTemplateEngine(EngineSpec(name="lmstudio:sahte", format="chat"))


# ---------------------------------------------------------------------------
# 1. Çıktı temizliği
# ---------------------------------------------------------------------------
class TestGemmaKanali:
    def test_kapali_kanal_silinir(self):
        raw = f"<|channel>thought\nKısaca düşündüm.\n<channel|>{OUT}"
        assert _engine().clean_output(raw, SRC) == OUT

    def test_kapanmamis_kanal_bos_cikti(self):
        # bütçe düşünmeye gitti: yarım düşünce çeviri sayılmaz (boş -> öğe hatası)
        assert _engine().clean_output("<|channel>thought\nuzun uzun", SRC) == ""

    def test_acilisi_istemde_kalan_kanal(self):
        assert _engine().clean_output(f"düşünce\n<channel|>{OUT}", SRC) == OUT

    def test_kaynakta_isaret_varsa_dokunulmaz(self):
        src = "The token <|channel> starts a block."
        raw = "Belirteç <|channel> bir blok başlatır."
        assert _engine().clean_output(raw, src) == raw

    def test_harmony_hala_calisir(self):
        raw = "<|channel|>analysis<|message|>x<|end|><|start|>assistant<|channel|>final<|message|>" + OUT
        assert _engine().clean_output(raw, SRC) == OUT


class TestTurSonu:
    @pytest.mark.parametrize("token", ["<|im_end|>", "<end_of_turn>", "<turn|>", "<|eot_id|>",
                                       "<|endoftext|>", "<|end|>", "</s>"])
    def test_sondaki_belirtec_silinir(self, token):
        assert _engine().clean_output(f"{OUT}{token}\n", SRC) == OUT

    def test_art_arda_belirtecler(self):
        assert _engine().clean_output(f"{OUT}<|im_end|>\n<|endoftext|>", SRC) == OUT

    def test_ortadaki_belirtece_dokunulmaz(self):
        raw = f"{OUT}<|im_end|> Devamı var."
        assert _engine().clean_output(raw, SRC) == raw

    def test_kaynakta_geciyorsa_dokunulmaz(self):
        src = "Each turn ends with </s>"
        raw = "Her tur </s>"
        assert _engine().clean_output(raw, src) == raw


# ---------------------------------------------------------------------------
# 2. Biçim tespiti
# ---------------------------------------------------------------------------
class TestBicimIpucu:
    def test_gguf_adi_hymt2(self, tmp_path):
        path = write_fake_gguf(tmp_path / "Hy-MT2-7B-Q4_K_M.gguf", "hunyuan-dense")
        assert discovery.model_format_hint(path) == (FORMAT_HYMT, "hymt2")

    def test_gguf_ust_veri_adi(self, tmp_path):
        path = write_fake_gguf(tmp_path / "ceviri-7b-q4_k_m.gguf", "hunyuan-dense",
                               name="Hy-MT2 7B")
        assert discovery.model_format_hint(path) == (FORMAT_HYMT, "hymt2")

    def test_gguf_yalniz_sablon(self, tmp_path):
        path = write_fake_gguf(tmp_path / "ceviri-7b-q8_0.gguf", "hunyuan-dense",
                               chat_template=HYMT_LIKE_TEMPLATE)
        assert discovery.model_format_hint(path) == (FORMAT_HYMT, "")

    def test_gguf_genel_sohbet(self, tmp_path):
        path = write_fake_gguf(tmp_path / "Genel-12B-it-Q4_0.gguf", "gemma4",
                               chat_template=CHAT_TEMPLATE)
        assert discovery.model_format_hint(path) == (FORMAT_CHAT, "")

    def test_mlx_klasoru_sablondan(self, tmp_path):
        d = write_fake_mlx_dir(tmp_path / "ceviri-mlx", "hunyuan_v1_dense",
                               chat_template=HYMT_LIKE_TEMPLATE)
        assert discovery.model_format_hint(d) == (FORMAT_HYMT, "")

    def test_mlx_genel_instruct(self, tmp_path):
        d = write_fake_mlx_dir(tmp_path / "Genel-27B-MLX", "qwen3_5",
                               chat_template=CHAT_TEMPLATE)
        assert discovery.model_format_hint(d) == (FORMAT_CHAT, "")

    def test_yok_ise_ad_kurali(self, tmp_path):
        assert discovery.model_format_hint(tmp_path / "HY-MT1.5-7B.gguf") == (FORMAT_HYMT, "")
        assert discovery.model_format_hint(tmp_path / "Baska.gguf") == (FORMAT_CHAT, "")


class TestKesifBicimi:
    def test_kesif_kaydi_sablondan_hymt(self, fake_llama, mt_isolation):
        write_fake_gguf(mt_isolation.models_dir / "ceviri-7b-q8_0.gguf", "hunyuan-dense",
                        chat_template=HYMT_LIKE_TEMPLATE)
        write_fake_gguf(mt_isolation.models_dir / "Genel-12B-it-Q4_0.gguf", "gemma4",
                        chat_template=CHAT_TEMPLATE)
        report = discovery.discover_all()
        by_label = {m.label: m for m in report.models if m.source == "gguf"}
        assert by_label["ceviri-7b-q8_0"].format_guess == FORMAT_HYMT
        assert by_label["ceviri-7b-q8_0"].thinking == "yok"
        assert by_label["Genel-12B-it-Q4_0"].format_guess == FORMAT_CHAT


# ---------------------------------------------------------------------------
# 3. Registry yönlendirmesi (B4 oneri.patch uygulanınca koşar)
# ---------------------------------------------------------------------------
_PATCHED = hasattr(registry, "_format_and_profile")


@pytest.mark.skipif(not _PATCHED, reason="B4 registry yaması (oneri.patch) henüz uygulanmadı")
class TestRegistryYonlendirme:
    def test_gguf_sablondan_hymt_spec(self, fake_llama, mt_isolation):
        write_fake_gguf(mt_isolation.models_dir / "ceviri-7b-q8_0.gguf", "hunyuan-dense",
                        name="Hy-MT2 7B")
        spec = registry.resolve_spec("gguf:ceviri-7b-q8_0.gguf")
        assert (spec.format, spec.prompt_profile) == (FORMAT_HYMT, "hymt2")

    def test_genel_gguf_sohbet_spec(self, fake_llama, mt_isolation):
        write_fake_gguf(mt_isolation.models_dir / "Genel-12B-it-Q4_0.gguf", "gemma4",
                        chat_template=CHAT_TEMPLATE)
        spec = registry.resolve_spec("gguf:Genel-12B-it-Q4_0.gguf")
        assert spec.format == FORMAT_CHAT and spec.prompt_profile == ""

    def test_mlx_sablondan_hymt_spec(self, mt_isolation):
        write_fake_mlx_dir(mt_isolation.models_dir / "ceviri-mlx", "hunyuan_v1_dense",
                           chat_template=HYMT_LIKE_TEMPLATE)
        spec = registry.resolve_spec("mlx:ceviri-mlx")
        assert spec.format == FORMAT_HYMT

    def test_kesif_ve_registry_ayni_bicim(self, fake_llama, mt_isolation):
        write_fake_gguf(mt_isolation.models_dir / "ceviri-7b-q8_0.gguf", "hunyuan-dense",
                        chat_template=HYMT_LIKE_TEMPLATE)
        model = next(m for m in discovery.discover_all().models if m.source == "gguf")
        assert registry.resolve_spec(model.engine_id).format == model.format_guess
