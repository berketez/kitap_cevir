"""``mlx_nicemle`` adımı: bf16 modeli bu Mac'te mlx-lm ile nicemle (B5, 11 Kasım 2026).

Nicemli Hy-MT2 seçeneği (16 ve 24 GB Mac; bf16 ağırlıklar indirilir, bu Mac'te
nicemlenir, kaynak dosyalar silinir). Sürüm bayrağı
``surum_ayarlari.HYMT_NICEMLI_ACIK`` kapalıyken manifestte bu adımı taşıyan
bileşen YOKTUR; adım kodu hazırdır ve sınanmıştır (packaging/testler/test_nicemleme.py).

Akış (idempotent; yarıda kalınca sürdürülebilir):

1. Kayıt geçerliyse ve hedef klasör hâlâ sağlamsa (config.json
   ``quantization`` bit/grup doğru, ağırlık dosyası var) iş yapılmadan atlanır.
2. Kaynak öğeler (bileşenin ``indirilen/`` altındaki bf16 dosyaları; bf16
   kuruluysa indirici onları APFS klonuyla yeniden kullanır) ``b.indir`` ile
   SHA-256 doğrulamasıyla iner.
3. ``<venv>/bin/python -m mlx_lm convert --hf-path <kaynak> --mlx-path
   <hedef>.yapim -q --q-bits N --q-group-size G``. Ağ kapalıdır
   (``HF_HUB_OFFLINE``): kaynak yereldir. mlx-lm var olan hedefe yazmaz; bu
   yüzden önce geçici klasöre yazılır.
4. Sonuç denetlenir: config.json'da ``quantization`` = {bits, group_size}
   istenenle aynı, en az bir ``*.safetensors``.
5. Lisans metni (Apache-2.0 §4(a): alıcıya lisansın bir kopyası) ve kaynak
   notu (depo, revizyon, nicemleme; §4(b): değiştirildiği belirtilir) klasöre
   yazılır; geçici klasör ``os.replace`` ile hedefe taşınır.
6. Kaynak öğeler tüketilmiş sayılır (``indirilen/`` altındakiler silinir).

Hata ve iptalde geçici klasör silinir; hedefe yarım klasör konmaz.
Bellek: dönüştürme modeli tembel yükler ve 5 GiB'lık parçalar hâlinde yazar
(mlx_lm.utils.save_model / make_shards); tepe bellek ÖLÇÜLMEDİ (KARAR_NOTU).
"""

from __future__ import annotations

import json
import os
import shutil
from pathlib import Path, PurePosixPath
from typing import Any, Dict, List, Mapping, Optional

try:
    from ..durum import simdi
except ImportError:  # düz betik olarak yüklendi
    from durum import simdi  # type: ignore[no-redef]

from .ortak import KOD_MANIFEST, AdimHatasi, AdimSonucu, Baglam

# ---------------------------------------------------------------------------
# Sabitler (yalnız bu modülde)
# ---------------------------------------------------------------------------
KOD_NICEMLEME = "nicemleme"
# mlx-lm "affine" kipinin desteklediği bit ve grup boyları (core/hardware.py
# _MLX_AFFINE_BITS / _MLX_AFFINE_GROUP_SIZES ile aynı; sihirbaz core'u
# içe aktarmadan da adımı doğrulayabilsin diye burada da yazılı, test
# ikisinin aynı olduğunu denetler).
MLX_AFFINE_BITLER = (2, 3, 4, 5, 6, 8)
MLX_AFFINE_GRUPLAR = (32, 64, 128)
GECICI_EKI = ".yapim"
KAYNAK_NOTU_ADI = "KAYNAK.txt"
AGIRLIK_DESENI = "*.safetensors"
CONFIG_ADI = "config.json"
# mlx-lm'in giriş noktası (mlx_lm/__main__.py: "python -m mlx_lm convert ...";
# kurulu 0.30.7'de "python -m mlx_lm.convert" kullanımdan kalkmış uyarısı verir).
MLX_LM_MODULU = "mlx_lm"
MLX_LM_ALT_KOMUT = "convert"
# Kaynak yereldir: dönüştürme ağa çıkmasın (Hugging Face önbelleği/indirme yok).
CEVRIMDISI_ORTAM = {"HF_HUB_OFFLINE": "1", "TRANSFORMERS_OFFLINE": "1"}

MSG_NICEMLI_HAZIR_DEGIL = ("Nicemleme tamamlanmadı: {neden}. Kaynak dosyalar duruyor; "
                           "kurulumu yeniden başlatınca adım baştan koşar.")
MSG_KOMUT_BASARISIZ = "Model nicemlenemedi (mlx-lm çıkış kodu {rc})."
MSG_KAYNAK_NOTU = (
    "Bu klasördeki ağırlıklar {depo} deposunun {revizyon} revizyonundaki özgün bf16\n"
    "ağırlıklarından, bu bilgisayarda mlx-lm ile {bit} bit (grup boyu {grup}) nicemlenerek\n"
    "üretildi ({tarih}). Özgün dosyalar değiştirildi (nicemleme); lisans: {lisans}\n"
    "(aynı klasördeki {lisans_dosyasi}).\n")


# ---------------------------------------------------------------------------
# Yardımcılar
# ---------------------------------------------------------------------------
def _alan(adim: Mapping[str, Any], ad: str) -> Any:
    deger = adim.get(ad)
    if deger in (None, "", []):
        raise AdimHatasi(KOD_MANIFEST, f"mlx_nicemle adımında '{ad}' alanı yok.")
    return deger


def _kok_yolu(b: Baglam, goreli: str, ad: str) -> Path:
    try:
        return b.duzen.kok_yolu(str(goreli))
    except ValueError as exc:
        raise AdimHatasi(KOD_MANIFEST, f"mlx_nicemle '{ad}' yolu geçersiz: {exc}") from exc


def nicemli_sorunu(klasor: Path, bit: int, grup: int) -> Optional[str]:
    """Klasör istenen nicemli model mi? Değilse Türkçe neden, öyleyse None."""
    try:
        config = json.loads((klasor / CONFIG_ADI).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return f"{CONFIG_ADI} okunamadı"
    nicem = config.get("quantization") if isinstance(config, dict) else None
    if not isinstance(nicem, dict):
        return f"{CONFIG_ADI} nicemleme bilgisi taşımıyor"
    if nicem.get("bits") != bit or nicem.get("group_size") != grup:
        return (f"nicemleme {nicem.get('bits')} bit / grup {nicem.get('group_size')}, "
                f"beklenen {bit} bit / grup {grup}")
    if not any(klasor.glob(AGIRLIK_DESENI)):
        return "ağırlık dosyası (*.safetensors) yok"
    return None


def _sil(yol: Path) -> None:
    if yol.is_symlink() or yol.is_file():
        yol.unlink()
    elif yol.exists():
        shutil.rmtree(yol)


def _klasor_dosyalari(kok: Path, klasor: Path) -> List[str]:
    return sorted(PurePosixPath(p.relative_to(kok)).as_posix()
                  for p in klasor.rglob("*") if p.is_file())


# ---------------------------------------------------------------------------
# Adım
# ---------------------------------------------------------------------------
def mlx_nicemle(b: Baglam, adim: Mapping[str, Any], kayit: Optional[dict]) -> AdimSonucu:
    """bf16 kaynak klasörünü mlx-lm ile nicemleyip ``hedef``'e koyar (modül belgesi)."""
    bit, grup = adim.get("bit"), adim.get("grup")
    if bit not in MLX_AFFINE_BITLER or grup not in MLX_AFFINE_GRUPLAR:
        raise AdimHatasi(KOD_MANIFEST, f"mlx_nicemle: desteklenmeyen nicemleme {bit} bit / "
                                       f"grup {grup}.")
    ogeler = [str(k) for k in _alan(adim, "ogeler")]
    kaynak = _kok_yolu(b, _alan(adim, "kaynak"), "kaynak")
    hedef_goreli = str(_alan(adim, "hedef"))
    hedef = _kok_yolu(b, hedef_goreli, "hedef")
    gecici = hedef.with_name(hedef.name + GECICI_EKI)

    if kayit and not b.yeniden and nicemli_sorunu(hedef, bit, grup) is None:
        return AdimSonucu.kayittan(kayit)

    b.indir([b.oge(k) for k in ogeler])
    b.iptal_denetle()
    _sil(gecici)
    argv: List[Any] = [b.duzen.venv_python, "-m", MLX_LM_MODULU, MLX_LM_ALT_KOMUT,
                       "--hf-path", kaynak, "--mlx-path", gecici,
                       "-q", "--q-bits", str(bit), "--q-group-size", str(grup)]
    try:
        sonuc = b.komut(argv, ortam=CEVRIMDISI_ORTAM, cwd=b.duzen.kok)
        if sonuc.rc != 0:
            raise AdimHatasi(KOD_NICEMLEME, MSG_KOMUT_BASARISIZ.format(rc=sonuc.rc),
                             sonuc.ayrinti)
        sorun = nicemli_sorunu(gecici, bit, grup)
        if sorun:
            raise AdimHatasi(KOD_NICEMLEME, MSG_NICEMLI_HAZIR_DEGIL.format(neden=sorun),
                             sonuc.ayrinti)
        lisans_adi = str(adim.get("lisans_dosyasi") or "")
        if lisans_adi:
            lisans = kaynak / lisans_adi
            if not lisans.is_file():
                raise AdimHatasi(KOD_NICEMLEME, MSG_NICEMLI_HAZIR_DEGIL.format(
                    neden=f"kaynakta lisans metni ({lisans_adi}) yok"))
            shutil.copyfile(lisans, gecici / lisans_adi)
        (gecici / KAYNAK_NOTU_ADI).write_text(MSG_KAYNAK_NOTU.format(
            depo=adim.get("depo") or "?", revizyon=adim.get("revizyon") or "?", bit=bit,
            grup=grup, tarih=simdi(), lisans=adim.get("lisans_spdx") or "Apache-2.0",
            lisans_dosyasi=lisans_adi or "-"), encoding="utf-8")
        _sil(hedef)
        os.replace(gecici, hedef)
    finally:
        _sil(gecici)
    kayit_ek: Dict[str, Any] = {"bit": bit, "grup": grup, "hedef": hedef_goreli}
    return AdimSonucu(dosyalar=_klasor_dosyalari(b.duzen.kok, hedef), yollar=[hedef_goreli],
                      tuketilen=ogeler, kayit=kayit_ek)
