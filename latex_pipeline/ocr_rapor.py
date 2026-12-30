# -*- coding: utf-8 -*-
"""OCR onarım raporu (10 Kasım 2026).

Dönüştürücünün taranmış kitapta yaptığı OCR onarımlarını (``ocr_cop``,
``kiril_indis``, ``matematik_bekci``, denklem etiketi) kitap klasörüne tek
dosya olarak yazar: ``ocr_onarim.json``. Amaç: OCR'ın yanıldığı yerler
çevirmenin (insan ya da yapay zekâ asistanı) önüne liste olarak gelsin;
o yerler kaynak sayfayla karşılaştırılsın.

Dosya yalnız en az bir onarım ya da şüpheli varsa yazılır; yoksa önceki
koşudan kalan bayat dosya silinir.
"""
from __future__ import annotations

import json
import logging
from dataclasses import asdict
from pathlib import Path
from typing import Any, Dict, Optional

logger = logging.getLogger(__name__)

DOSYA_ADI = "ocr_onarim.json"
# Raporda listelenen en çok kayıt (tür başına).
KAYIT_AZAMI = 400


def _veri(cop: Any, indis: Any, bekci: Any, etiket: Optional[Dict[str, str]]
          ) -> Dict[str, Any]:
    veri: Dict[str, Any] = {
        "aciklama": (
            "Taranmış kitapta OCR onarımları. 'cop' ve 'bekci' kayıtlarındaki "
            "satırlarda OCR yanılmıştır: o yerlerdeki metin/formül kaynak "
            "sayfayla karşılaştırılmalıdır. 'indis.cozulemeyen' Kiril olması "
            "olası ama otomatik çözülemeyen formül indisleridir. 'supheli' "
            "değiştirilmemiş ama yanlış okunmuş olması olası yerlerdir. Satır "
            "numaraları full_book.md'ye göredir."),
        "ozet": {},
    }
    ozet: Dict[str, int] = veri["ozet"]
    kayitlar = list(getattr(cop, "kayitlar", []) or [])
    if kayitlar:
        veri["cop"] = [
            {"satir": k.satir, "tur": k.tur, "ornek": k.ornek, "tekrar": k.tekrar,
             "silinen_karakter": k.silinen_karakter} for k in kayitlar[:KAYIT_AZAMI]]
        ozet["cop_yer"] = len(kayitlar)
        ozet["cop_silinen_karakter"] = sum(k.silinen_karakter for k in kayitlar)
    # Kitap içi kanıtla yapılan onarımlar ve karar verilemeyen yerler
    # (matematiğe düşmüş sözcük, birim, bölüm numarası, bozuk sayı …).
    for alan, anahtar in (("onarimlar", "onarim"), ("supheliler", "supheli")):
        kayitlar = list(getattr(cop, alan, []) or [])
        if kayitlar:
            veri[anahtar] = [
                {"satir": k.satir, "tur": k.tur, "once": k.once, "sonra": k.sonra}
                for k in kayitlar[:KAYIT_AZAMI]]
            ozet[anahtar + "_yer"] = len(kayitlar)
    kayitlar = list(getattr(bekci, "kayitlar", []) or [])
    if kayitlar:
        veri["bekci"] = [
            {"satir": k.satir, "turler": k.turler, "once": k.once, "sonra": k.sonra}
            for k in kayitlar[:KAYIT_AZAMI]]
        ozet["bozuk_matematik"] = len(kayitlar)
    degisen = dict(getattr(indis, "degisen", {}) or {})
    cozulemeyen = dict(getattr(indis, "cozulemeyen", {}) or {})
    duzyazi = dict(getattr(indis, "duzyazi", {}) or {})
    sekil = int(getattr(indis, "sekil_harfi", 0) or 0)
    if degisen or cozulemeyen or duzyazi or sekil:
        sirali = sorted(degisen.items(), key=lambda kv: -kv[1])
        veri["indis"] = {
            "onarilan": [{"once": o, "sonra": s, "adet": n}
                         for (o, s), n in sirali[:KAYIT_AZAMI]],
            "cozulemeyen": [{"indis": k, "adet": n} for k, n in sorted(
                cozulemeyen.items(), key=lambda kv: -kv[1])[:KAYIT_AZAMI]],
            "duzyaziya_donen": duzyazi,
            "alt_sekil_harfi": sekil,
        }
        ozet["indis_onarilan"] = sum(degisen.values())
        ozet["indis_cozulemeyen"] = sum(cozulemeyen.values())
        ozet["duzyazi_kisaltma"] = sum(duzyazi.values())
        ozet["alt_sekil_harfi"] = sekil
    if etiket:
        veri["denklem_etiketi"] = dict(etiket)
        ozet["denklem_etiketi"] = len(etiket)
    return veri


def yaz(klasor: Optional[str], cop: Any = None, indis: Any = None,
        bekci: Any = None, etiket: Optional[Dict[str, str]] = None) -> Optional[str]:
    """Raporu kitap klasörüne yaz. Onarım yoksa bayat dosyayı siler ve
    ``None`` döner. Klasör yoksa hiçbir şey yapmaz."""
    if not klasor:
        return None
    k = Path(str(klasor))
    if not k.is_dir():
        return None
    yol = k / DOSYA_ADI
    veri = _veri(cop, indis, bekci, etiket)
    if not veri["ozet"]:
        try:
            yol.unlink()
        except OSError:
            pass
        return None
    yol.write_text(json.dumps(veri, ensure_ascii=False, indent=1), encoding="utf-8")
    return str(yol)


def ozet_oku(klasor: Optional[str]) -> Dict[str, int]:
    """Kitap klasöründeki raporun özet sayıları (dosya yoksa boş sözlük)."""
    if not klasor:
        return {}
    yol = Path(str(klasor)) / DOSYA_ADI
    try:
        veri = json.loads(yol.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    ozet = veri.get("ozet") if isinstance(veri, dict) else None
    return {str(a): int(b) for a, b in ozet.items()} if isinstance(ozet, dict) else {}


def ozet_cumlesi(ozet: Dict[str, int]) -> str:
    """Özet sayılarından tek satırlık Türkçe bildirim (boşsa ``""``)."""
    parca = []
    if ozet.get("indis_onarilan"):
        parca.append("%d Kiril formül indisi onarıldı" % ozet["indis_onarilan"])
    if ozet.get("bozuk_matematik"):
        parca.append("%d bozuk formül derlenebilir hâle getirildi" % ozet["bozuk_matematik"])
    if ozet.get("cop_yer"):
        parca.append("%d yerde OCR çöpü ayıklandı (%d karakter)" % (
            ozet["cop_yer"], ozet.get("cop_silinen_karakter", 0)))
    if ozet.get("denklem_etiketi"):
        parca.append("%d denklem numarası düzeltildi" % ozet["denklem_etiketi"])
    if ozet.get("onarim_yer"):
        parca.append("%d sözcük, birim ve numara onarıldı" % ozet["onarim_yer"])
    if ozet.get("supheli_yer"):
        parca.append("%d şüpheli yer değiştirilmeden listelendi" % ozet["supheli_yer"])
    if ozet.get("indis_cozulemeyen"):
        parca.append("%d indis çözülemedi" % ozet["indis_cozulemeyen"])
    return "; ".join(parca)


# ---------------------------------------------------------------------------
# Sayfa denetimi (taranmış kitap: çıkarım <-> sayfaların ikinci okuması)
# ---------------------------------------------------------------------------

SAYFA_DENETIMI_ADI = "sayfa_denetimi.json"
SAYFA_DENETIMI_SURUMU = 1
SAYFA_DENETIMI_YONTEMI = "macOS Vision"


def sayfa_denetimi_sil(klasor: Optional[str]) -> None:
    """Önceki koşudan kalan denetim dosyasını kaldır (denetim yapılamadıysa
    eski sonuç bu çıkarımınmış gibi görünmesin)."""
    if klasor:
        try:
            (Path(str(klasor)) / SAYFA_DENETIMI_ADI).unlink()
        except OSError:
            pass


def sayfa_denetimi_yaz(klasor: Optional[str], denetim: Any) -> Optional[str]:
    """Kayıp denetiminin sonucunu (``kayip_kurtarma.SayfaDenetimi``) kitap
    klasörüne yaz. Kayıp olmasa da yazılır: dosyanın varlığı sayfaların
    denetlendiğini gösterir."""
    if not klasor or not Path(str(klasor)).is_dir():
        return None
    kayip = list(denetim.kayip)
    veri = {
        "surum": SAYFA_DENETIMI_SURUMU,
        "aciklama": (
            "Taranmış sayfalar ikinci bir metin tanımayla okunup çıkarımla "
            "karşılaştırıldı. 'kayip': kitapta olup çıkarımda bulunmayanlar "
            "(kaynak sayfaya bakılıp eklenmeli; 'eksik' satırda düşen "
            "sözcüklerdir). 'kurtarilan': metne geri konanlar. Sayfa "
            "numaraları PDF sayfasıdır (1'den). Metinler ikinci okumadandır; "
            "formül ve simgeleri kaynaktan doğrulayın."),
        "yontem": SAYFA_DENETIMI_YONTEMI,
        "sayfa": denetim.sayfa,
        "denetlenen": denetim.denetlenen,
        "ozet": {
            "kayip": len(kayip),
            "kayip_sayfa": len({k["sayfa"] for k in kayip}),
            "kurtarilan": len(denetim.kurtarilan),
            "dondurulen_sayfa": len(denetim.dondurulen),
        },
        "kayip": kayip,
        "kurtarilan": list(denetim.kurtarilan),
        "dondurulen": list(denetim.dondurulen),
    }
    tablolar = [asdict(t) for t in getattr(denetim, "tablolar", None) or []]
    if tablolar:
        veri["aciklama"] += (
            " 'tablo': satırları tek satıra sıkışmış, sayfadaki yerlerine göre "
            "açılan tablolar. 'supheli' hücrelerinde okumalar ayrışıyor: "
            "'yazilan' tabloya konan, 'oteki' öbür okumalardır ('yazilan' boşsa "
            "hücre okunamamış, 'satir' 0 ise değerin yeri bulunamamıştır); "
            "kaynak sayfadan doğrulayın. 'silinen': sayfada bulunmayan, metin "
            "tanımanın uydurduğu ya da iki kez yazdığı parçalar.")
        veri["ozet"]["tablo"] = len(tablolar)
        for alan in ("supheli", "silinen"):
            veri["ozet"]["tablo_" + alan] = sum(len(t[alan]) for t in tablolar)
        veri["tablo"] = tablolar
    yol = Path(str(klasor)) / SAYFA_DENETIMI_ADI
    yol.write_text(json.dumps(veri, ensure_ascii=False, indent=1), encoding="utf-8")
    return str(yol)


def sayfa_denetimi_oku(klasor: Optional[str]) -> Dict[str, int]:
    """Denetimin özet sayıları (``sayfa`` ve ``denetlenen`` dahil); dosya yoksa
    ya da okunamıyorsa boş sözlük."""
    if not klasor:
        return {}
    try:
        veri = json.loads((Path(str(klasor)) / SAYFA_DENETIMI_ADI).read_text(encoding="utf-8"))
        return {"sayfa": int(veri["sayfa"]), "denetlenen": int(veri["denetlenen"]),
                **{str(a): int(b) for a, b in veri["ozet"].items()}}
    except (OSError, ValueError, KeyError, TypeError, AttributeError):
        return {}


def sayfa_denetimi_cumlesi(ozet: Dict[str, int]) -> str:
    """Özet sayılarından tek satırlık Türkçe bildirim (boşsa ``""``)."""
    if not ozet:
        return ""
    parca = ["%d/%d sayfa denetlendi" % (ozet["denetlenen"], ozet["sayfa"])]
    if ozet.get("dondurulen_sayfa"):
        parca.append("%d yan yatık sayfa dik çevrilerek okundu" % ozet["dondurulen_sayfa"])
    if ozet.get("kurtarilan"):
        parca.append("düşen %d metin parçası geri kondu" % ozet["kurtarilan"])
    if ozet.get("tablo"):
        ayrinti = [bicim % ozet[alan] for alan, bicim in (
            ("tablo_supheli", "%d şüpheli hücre"),
            ("tablo_silinen", "%d uydurma parça silindi")) if ozet.get(alan)]
        parca.append("%d tablonun sıkışmış satırları açıldı" % ozet["tablo"]
                     + (" (%s)" % ", ".join(ayrinti) if ayrinti else ""))
    if ozet.get("kayip"):
        parca.append("%d sayfada %d eksik var, kaynaktan bakılmalı" % (
            ozet["kayip_sayfa"], ozet["kayip"]))
    else:
        parca.append("eksik bulunmadı")
    return "; ".join(parca)
