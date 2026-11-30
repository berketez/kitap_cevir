"""Yerel model yolunun deneme etiketi kalktı; belgeler bugünkü koda eşit (16 Kasım 2026).

Kapsanan:

- Arayüz, sürüm betiği ve kullanıcı belgelerinde "beta" sözcüğü yok (matematikteki
  ``\\beta`` hariç). Kartın dürüst notu kalır: kalite modele bağlı, gözden
  geçirilmemiş makine çevirisi, en iyi sonuç TeX yolunda.
- Önerilen modelin ekrandaki adı, Hugging Face deposu, revizyonu ve klasörü
  belgelerde koddakiyle aynı; eski modelin klasörü ve deposu kurulum
  komutlarında yok.
- Donanım beyanı kapının hesabıyla tutarlı: tam sürüm 24 GB'ta sığmaz, 32 GB'ta
  sığar; 8 bit sürüm 16 GB'ta sığar; 8 GB'ta genel kapı kapalı. Belgedeki
  "~19,6 / ~20,9 / ~10,8 GB" sayıları kapının biçimlendirdiği değerlerdir.
- Küçük bellekli Mac için 8 bit sürümün kurulum komutu (klasör, bit, grup)
  belgelerde koddaki kayıtla aynı; alt bölüm adı sihirbazın yönlendirdiği adla
  birebir.
- Çıkış kodu 6, devam / baştan çeviri / sözlük hazırlama düğmeleri, Terimler
  sekmesinin kaydetme düğmesi, kayıpsızlık bölümünün başlığı ve kitap
  klasöründeki rapor dosyaları belgelerde koddaki adlarla geçer.
- Belgelerdeki sürüm numarası her yerde aynı.

Testler model yüklemez, ağa çıkmaz; sayılar modelin üst verisinden (config.json
alanları, ölçülmüş disk boyutu) ve kapının formülünden gelir.
"""

from __future__ import annotations

import ast
import importlib.util
import re
from pathlib import Path

import pytest

import translate_book as tb
from core import hardware
from core.mt_engines import discovery, hymt, registry
from latex_pipeline import ocr_rapor
from latex_pipeline.kitap_sozlugu import SOZLUK_RAPOR_ADI
from latex_pipeline.qc_engine import QCReport
from tests.test_B5_donanim import HYMT2_CONFIG, HYMT2_DISK_BYTES, _lower_bound
from tests.test_docs_mt_20260925 import MODEL_DOC, README, SETUP_DOC, _tex_plain
from tests.test_docs_mt_20260925 import TEX_DOC as GUIDE_TEX
from ui import branding

PROJECT_ROOT = Path(__file__).resolve().parent.parent

HARDWARE_DOC = "docs/DONANIM_VARSAYIMLARI.md"
PROJECT_NOTES = "CLAUDE.md"
DIRECTIVE = "CEVIRI_TALIMATI.md"

# Kullanıcının okuduğu belgeler (açık depoya giden).
PUBLIC_DOCS = (README, SETUP_DOC, GUIDE_TEX, MODEL_DOC, HARDWARE_DOC, PROJECT_NOTES, DIRECTIVE)
# Kullanıcıya görünen dizgileri taşıyan kod dosyaları.
USER_FACING_CODE = ("ui/branding.py", "app.py", "packaging/surum/surum_cikar.py")
# Kurulum komutunu ve donanım beyanını taşıyan belgeler.
INSTALL_DOCS = (README, SETUP_DOC, GUIDE_TEX)

# Matematikteki \beta (TeX komutu) sözcük sayılmaz.
BETA_WORD_RE = re.compile(r"(?<!\\)\bbeta\b", re.IGNORECASE)
DMG_NAME_RE = re.compile(r"Kitapcevir-(\d+\.\d+\.\d+)\.dmg")
# Kurulum sihirbazı küçük bellekli Mac'i kılavuzdaki bu alt bölüme yönlendirir.
SMALL_MAC_SECTION = "16–24 GB Mac'te Hy-MT2 7B (8 bit sürüm)"
# Paketli kurulumun kökü (packaging/surum/surum_ayarlari.HYMT_KURULU_KLASORU_YENIDEN ile aynı).
PACKAGED_ROOT = "Library/Application Support/Kitapçevir"


def _raw(relpath: str) -> str:
    return (PROJECT_ROOT / relpath).read_text(encoding="utf-8")


def _plain(relpath: str) -> str:
    """Karşılaştırılabilir düz metin: TeX sadeleştirilir, satır sonları düzleşir.

    Komut kutusundaki kabuk satır devamı (``\\textbackslash\\\\``) kaldırılır:
    kutu bir komutu birkaç satıra böler, karşılaştırma tek satır üzerinden yapılır.
    """
    raw = _raw(relpath)
    if relpath.endswith(".tex"):
        return _tex_plain(raw.replace("\\textbackslash\\\\", " "))
    return " ".join(raw.split())


def _release_settings():
    path = PROJECT_ROOT / "packaging" / "surum" / "surum_ayarlari.py"
    spec = importlib.util.spec_from_file_location("surum_ayarlari_d4", path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _string_constants(relpath: str) -> list[str]:
    tree = ast.parse(_raw(relpath))
    return [node.value for node in ast.walk(tree)
            if isinstance(node, ast.Constant) and isinstance(node.value, str)]


def _default_spec():
    return registry.BUILTIN_SPECS[registry.DEFAULT_ENGINE]


def _shown_name(spec) -> str:
    """Ekrandaki ad, kaynak eki olmadan: "Hy-MT2 7B (MLX)" -> "Hy-MT2 7B"."""
    return discovery.engine_label(spec).rsplit(" (", 1)[0]


def _small_variant():
    name = registry.SMALLER_VARIANT[registry.DEFAULT_ENGINE]
    spec = registry.BUILTIN_SPECS[name]
    bits, group = hymt.HYMT2_QUANT_VARIANTS[name]
    return spec, bits, group


def _hymt2_kv():
    return hardware.kv_shape_from_hf_config(HYMT2_CONFIG)


# ===========================================================================
# 1. Deneme etiketi yok; dürüst not kalır
# ===========================================================================
class TestEtiketYok:
    def test_branding_eski_sabitler_yok(self):
        assert not hasattr(branding, "MODEL_BETA_LABEL")
        assert not hasattr(branding, "MODEL_BETA_NOTE")

    def test_kart_notu_durust(self):
        note = branding.MODEL_NOTE
        assert "seçilen modele bağlıdır" in note
        assert "gözden geçirmediği makine çevirisidir" in note
        assert branding.quoted(branding.TEX_TITLE) in note
        assert not BETA_WORD_RE.search(note)

    @pytest.mark.parametrize("relpath", USER_FACING_CODE)
    def test_kod_dizgilerinde_beta_yok(self, relpath):
        hits = [s for s in _string_constants(relpath)
                if "beta" in s.replace("\\beta", "").casefold()]
        assert hits == [], hits

    @pytest.mark.parametrize("relpath", PUBLIC_DOCS)
    def test_belgede_beta_yok(self, relpath):
        hits = [f"{n}: {line.strip()}"
                for n, line in enumerate(_raw(relpath).splitlines(), 1)
                if BETA_WORD_RE.search(line)]
        assert hits == [], hits

    def test_sablon_durumu_beta_sozcugunu_yakalar(self):
        assert BETA_WORD_RE.search("Yerel model ile çevir (Beta)")
        assert BETA_WORD_RE.search("beta düzeyindedir")
        assert not BETA_WORD_RE.search(r"$\alpha\beta\gamma$")
        assert not BETA_WORD_RE.search("alfabetik")


# ===========================================================================
# 2. Önerilen model: ad, depo, revizyon, klasör
# ===========================================================================
class TestOnerilenModel:
    @pytest.mark.parametrize("relpath", (README, SETUP_DOC, GUIDE_TEX, MODEL_DOC, PROJECT_NOTES))
    def test_ekrandaki_ad_belgede(self, relpath):
        assert _shown_name(_default_spec()) in _plain(relpath)

    @pytest.mark.parametrize("relpath", INSTALL_DOCS)
    def test_indirme_komutu_koddaki_depo_ve_revizyonla(self, relpath):
        spec = _default_spec()
        revision = _release_settings().HYMT_COMMIT
        text = _plain(relpath)
        assert (f"hf download {spec.model_id} --revision {revision} "
                f"--local-dir models/{spec.local_dir}") in text

    @pytest.mark.parametrize("relpath", (README, SETUP_DOC, GUIDE_TEX, PROJECT_NOTES))
    def test_eski_model_kurulum_komutunda_yok(self, relpath):
        legacy = registry.BUILTIN_SPECS[registry.MEMORY_LEGACY_ENGINE]
        text = _plain(relpath)
        assert legacy.model_id not in text
        assert legacy.local_dir not in text

    def test_proje_notu_varsayilan_klasor(self):
        assert f"models/{_default_spec().local_dir}" in _plain(PROJECT_NOTES)

    @pytest.mark.parametrize("relpath", (SETUP_DOC, GUIDE_TEX, MODEL_DOC))
    def test_varsayilan_kimlik_belgede(self, relpath):
        assert registry.DEFAULT_ENGINE in _plain(relpath)


# ===========================================================================
# 3. Donanım beyanı kapının hesabıyla tutarlı
# ===========================================================================
class TestDonanimBeyani:
    def test_tam_surum_32_gbta_sigar_24_gbta_sigmaz(self):
        kv = _hymt2_kv()
        assert hardware.assess(HYMT2_DISK_BYTES, kv, hw=_lower_bound(24)).fits is False
        assert hardware.assess(HYMT2_DISK_BYTES, kv, hw=_lower_bound(32)).fits is True

    def test_8_bit_16_gbta_sigar_8_gbta_genel_kapi_kapali(self):
        spec, bits, group = _small_variant()
        weights = hardware.mlx_quantized_weights_bytes(HYMT2_CONFIG, bits, group)
        assert hardware.assess(weights, _hymt2_kv(), hw=_lower_bound(16)).fits is True
        assert hardware.general_gate(_lower_bound(8)).allowed is False

    @pytest.mark.parametrize("relpath", (SETUP_DOC, GUIDE_TEX))
    def test_belgedeki_bellek_sayilari_kapinin_degerleri(self, relpath):
        kv = _hymt2_kv()
        loaded = HYMT2_DISK_BYTES - hardware.tied_head_duplicate_bytes(
            HYMT2_CONFIG, ["lm_head.weight"])
        _spec, bits, group = _small_variant()
        weights8 = hardware.mlx_quantized_weights_bytes(HYMT2_CONFIG, bits, group)
        text = _plain(relpath)
        for weights in (loaded, HYMT2_DISK_BYTES, weights8):
            fit = hardware.assess(weights, kv, hw=_lower_bound(32))
            shown = hardware.format_gb(fit.minimum_bytes, round_up=True)
            assert f"~{shown} GB" in text, shown

    @pytest.mark.parametrize("relpath", INSTALL_DOCS + (HARDWARE_DOC, PROJECT_NOTES))
    def test_beyan_cumleleri(self, relpath):
        text = _plain(relpath)
        assert "32 GB" in text
        assert "16–24 GB" in text or "16--24 GB" in _raw(relpath)


# ===========================================================================
# 4. 16–24 GB Mac için 8 bit sürüm
# ===========================================================================
class TestSekizBit:
    @pytest.mark.parametrize("relpath", (SETUP_DOC, GUIDE_TEX))
    def test_alt_bolum_adi(self, relpath):
        assert SMALL_MAC_SECTION in _plain(relpath)

    @pytest.mark.parametrize("relpath", (SETUP_DOC, GUIDE_TEX))
    def test_kaynak_koddan_komut_koddaki_kayitla(self, relpath):
        spec, bits, group = _small_variant()
        text = _plain(relpath)
        assert (f"--hf-path {spec.model_id}") in text
        assert (f"--mlx-path models/{spec.local_dir} -q --q-bits {bits} "
                f"--q-group-size {group}") in text

    @pytest.mark.parametrize("relpath", (SETUP_DOC, GUIDE_TEX))
    def test_paketli_komut_veri_kokunde(self, relpath):
        spec, _bits, _group = _small_variant()
        text = _plain(relpath)
        assert f"$HOME/{PACKAGED_ROOT}/venv/bin/mlx_lm.convert" in text
        assert f"$HOME/{PACKAGED_ROOT}/veri/models/{spec.local_dir}" in text

    def test_paket_koku_surum_ayarlariyla_ayni(self):
        assert _release_settings().HYMT_KURULU_KLASORU_YENIDEN.startswith(f"~/{PACKAGED_ROOT}/")

    @pytest.mark.parametrize("relpath", (SETUP_DOC, GUIDE_TEX))
    def test_listede_gorunen_ad(self, relpath):
        spec, _bits, _group = _small_variant()
        assert _shown_name(spec) in _plain(relpath)

    @pytest.mark.parametrize("relpath", (SETUP_DOC, GUIDE_TEX))
    def test_olculmedi_notu(self, relpath):
        assert "ölçülmedi" in _plain(relpath)

    def test_sihirbaz_kilavuza_yonlendirir(self):
        assert "Kullanma Kılavuzu" in discovery.MSG_SMALLER_VARIANT_GUIDE


# ===========================================================================
# 5. 11 Kasım'dan beri eklenen davranışlar belgede
# ===========================================================================
class TestYeniDavranislar:
    def test_proje_notunda_cikis_kodlari(self):
        text = _plain(PROJECT_NOTES)
        for code in (tb.EXIT_SOURCE_UNSUPPORTED, tb.EXIT_MODEL_UNAVAILABLE,
                     tb.EXIT_RESUME_ENGINE_MISMATCH):
            assert f"{code} = " in text, code
        assert f"{tb.EXIT_RESUME_ENGINE_MISMATCH} = `--resume`" in text

    @pytest.mark.parametrize("relpath", (SETUP_DOC, GUIDE_TEX))
    def test_arayuz_dugmeleri(self, relpath):
        text = _plain(relpath)
        for label in (branding.RESUME_BUTTON, branding.RESTART_BUTTON,
                      branding.GLOSSARY_BUTTON, branding.TERMS_SAVE_BUTTON):
            assert label in text, label
        assert branding.RESUME_ENGINE_MISMATCH_MESSAGE.split(" Hiçbir")[0] in text

    @pytest.mark.parametrize("relpath", (SETUP_DOC, GUIDE_TEX))
    def test_komut_satiri_bayraklari(self, relpath):
        text = _plain(relpath)
        for flag in ("--resume", "--bastan", "--sozluk-hazirla"):
            assert flag in text, flag
        assert f"çıkış kodu {tb.EXIT_RESUME_ENGINE_MISMATCH}" in text

    def test_kurulum_secenek_tablosu(self):
        section = _raw(SETUP_DOC).split("### 9.2.", 1)[1].split("## 10.", 1)[0]
        for flag in ("--resume", "--bastan", "--sozluk-hazirla"):
            assert re.search(rf"(?m)^\| `{flag}` \|", section), flag
        assert f"`--mt-engine KİMLİK` | Çeviri modelini seçer (varsayılan `{registry.DEFAULT_ENGINE}`" \
            in section

    @pytest.mark.parametrize("relpath", (SETUP_DOC, GUIDE_TEX))
    def test_rapor_dosyalari_ve_kayipsizlik_bolumu(self, relpath):
        text = _plain(relpath)
        assert QCReport.LOSS_SECTION_HEAD in text
        assert SOZLUK_RAPOR_ADI in text
        assert ocr_rapor.DOSYA_ADI in text


# ===========================================================================
# 6. Sürüm numarası her yerde aynı
# ===========================================================================
class TestSurum:
    def test_belgelerde_tek_surum(self):
        readme = _raw(README)
        versions = set(DMG_NAME_RE.findall(readme))
        assert len(versions) == 1, versions
        version = versions.pop()
        assert f"Sürüm {version}" in readme
        assert f"Sürüm {version}" in _plain(GUIDE_TEX)
        for relpath in PUBLIC_DOCS:
            others = set(DMG_NAME_RE.findall(_raw(relpath))) - {version}
            assert others == set(), (relpath, others)


# ===========================================================================
# 7. Sürüm betiğinin ürettiği metinler (bileşen açıklaması, sürüm notu)
# ===========================================================================
@pytest.fixture
def surum_betigi(monkeypatch):
    """packaging/surum modülleri kardeşlerini düz adla içe aktarır (test_surum.py ile aynı düzen)."""
    monkeypatch.syspath_prepend(str(PROJECT_ROOT / "packaging" / "surum"))
    import surum_cikar
    import test_surum
    return surum_cikar, test_surum


class TestSurumBetigi:
    def test_bilesen_aciklamasi_ve_surum_notu(self, surum_betigi):
        S, TS = surum_betigi
        m = S.yonetici_modulleri(PROJECT_ROOT)
        veri = TS._sentetik_manifest(m)
        marka = {"model_tirnakli": branding.quoted(branding.MODEL_TITLE),
                 "MODEL_TITLE": branding.MODEL_TITLE, "APP_NAME": branding.APP_NAME}
        hymt2 = next(b for b in veri["bilesenler"] if b["kimlik"] == TS.SA.HYMT_BILESEN)
        assert "beta" not in hymt2["aciklama"].casefold()
        # Sentetik rapor: yalnız biçim sınanır (gerçek değerleri sürüm betiği ölçer).
        rapor = {"dmg": {"dmg": "/sinama/Kitapcevir-0.0.0.dmg", "bayt": 1, "sha256": "a" * 64},
                 "gguf_tekerlegi": {"ad": "sinama.whl", "sha256": "b" * 64}}
        notlar = S.notlar_metni("0.0.0", rapor, m, veri, marka)
        assert "beta" not in notlar.casefold()
        assert f"{marka['model_tirnakli']} için önerilen model" in notlar

    def test_branding_okuyucusu_eski_anahtari_istemez(self, surum_betigi):
        S, _TS = surum_betigi
        marka = S.branding_oku(PROJECT_ROOT)
        assert set(marka) == {"MODEL_TITLE", "model_tirnakli", "APP_NAME"}
        assert marka["model_tirnakli"] == branding.quoted(branding.MODEL_TITLE)
