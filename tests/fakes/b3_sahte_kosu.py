"""B3 (11 Kasım 2026): kesinti, devam, iptal ve sözlük onayı testlerinin
sahte koşu altyapısı.

``translate_book.py`` GERÇEK süreç olarak koşar (sinyal, atomik yazım ve
yeniden başlatma ancak böyle sınanır); model yerine sahte Ollama sunucusu
(:class:`tests.fakes.fake_llm_server.FakeLLMServer`) yanıt verir. Hiçbir
model yüklenmez, gerçek sunucuya gidilmez.

Yalıtım: alt süreç ``KITAPCEVIR_VERI_KOKU=<geçici>/veri`` ile başlar; çeviri
belleği (``veri/data/translation_memory.db``) ve ``veri/config/mt_sources.json``
(Ollama adresi = sahte sunucu) geçici köktedir. Projenin ``data/`` ve
``config/`` klasörlerine dokunulmaz.

Kitap: geçerli zip uzantılı küçük bir ``.epub`` + önceden yazılmış çıkarım
(``full_book.md`` ve kaynak kimliği). Çıkarım bu yüzden yeniden kullanılır
(Marker ve EPUB çıkarıcısı koşmaz). Metin SENTETİKTİR (kitap metni
kopyalanmadı).

Sahte "çeviri" sözcük sözcük Türkçe karşılık verir: yankı ve "kaynak dilde
kalmış" bekçilerine takılmaz, yer tutucuları (``<<...>>``) aynen korur.
Test altyapısıdır; kullanıcıya gösterilen veri değildir.
"""

from __future__ import annotations

import json
import os
import re
import signal
import sqlite3
import subprocess
import sys
import time
import zipfile
from pathlib import Path
from typing import Dict, List, Optional, Tuple

from tests.fakes.fake_llm_server import FakeLLMServer

PROJECT_ROOT = Path(__file__).resolve().parents[2]
TRANSLATE_BOOK = PROJECT_ROOT / "translate_book.py"

#: Sahte Ollama'daki modelin adı; motor kimliği ``ollama:<ad>``.
MODEL_ADI = "sahte"
MOTOR = f"ollama:{MODEL_ADI}"
#: Kitap adı (çeviri belleği havuzu buna bağlıdır; iki koşuda aynı olmalı).
KITAP_ADI = "Sahte Gok Kitabi"

# ---------------------------------------------------------------------------
# Sentetik metin
# ---------------------------------------------------------------------------
_OZNELER = ("The satellite", "A small moon", "The outer planet", "Each comet",
            "The inner ring", "A distant asteroid")
_EYLEMLER = ("follows", "crosses", "enters", "leaves")
_NESNELER = ("a narrow path", "the bright region", "the cold zone",
             "a wide gap", "the dark belt")
_KUYRUKLAR = ("because orbital resonance changes the gravitational balance",
              "while gravitational waves remain weak",
              "after the long winter season",
              "during every slow rotation",
              "before the heavy storm arrives",
              "when orbital resonance becomes strong")

#: Sahte çevirinin sözlüğü: sentetik metnin her sözcüğü burada.
SOZCUKLER: Dict[str, str] = {
    "the": "bu", "satellite": "uydu", "a": "bir", "small": "küçük",
    "moon": "ay", "outer": "dış", "planet": "gezegen", "each": "her",
    "comet": "kuyrukluyıldız", "inner": "iç", "ring": "halka",
    "distant": "uzak", "asteroid": "göktaşı", "follows": "izler",
    "crosses": "geçer", "enters": "girer", "leaves": "ayrılır",
    "narrow": "dar", "path": "yol", "bright": "parlak", "region": "bölge",
    "cold": "soğuk", "zone": "kuşak", "wide": "geniş", "gap": "boşluk",
    "dark": "karanlık", "belt": "kemer", "because": "çünkü",
    "orbital": "yörüngesel", "resonance": "çınlama",
    "changes": "değiştirir", "gravitational": "kütleçekimsel",
    "balance": "denge", "while": "iken", "waves": "dalgalar",
    "remain": "kalır", "weak": "zayıf", "after": "sonra", "long": "uzun",
    "winter": "kış", "season": "mevsim", "during": "boyunca",
    "every": "her", "slow": "yavaş", "rotation": "dönüş",
    "before": "önce", "heavy": "ağır", "storm": "fırtına",
    "arrives": "gelir", "when": "ne zaman", "becomes": "olur",
    "strong": "güçlü", "section": "kesim", "records": "kaydeder",
    "this": "şu", "event": "olay", "motion": "hareket",
    "chapter": "bölüm", "and": "ve", "of": "ait",
}
_YER_TUTUCU_RE = re.compile(r"(<<[^<>]*>>)")
_SOZCUK_RE = re.compile(r"[A-Za-z]+")


def turkce(metin: str) -> str:
    """Sözcük sözcük sahte Türkçe; yer tutucu ve satır yapısı aynen."""
    def sozcuk(m: re.Match) -> str:
        tr = SOZCUKLER.get(m.group(0).lower(), "sözcük")
        return tr[:1].upper() + tr[1:] if m.group(0)[0].isupper() else tr

    parcalar = []
    for parca in _YER_TUTUCU_RE.split(metin):
        if _YER_TUTUCU_RE.fullmatch(parca):
            parcalar.append(parca)
        else:
            parcalar.append(_SOZCUK_RE.sub(sozcuk, parca))
    return "".join(parcalar)


def paragraflar(adet: int) -> List[str]:
    """Birbirine benzemeyen *adet* sentetik paragraf (bellek benzerlik
    eşiğine takılmasın diye bileşenler dönüşümlü, sonda paragraf no)."""
    out = []
    for k in range(adet):
        ozne = _OZNELER[k % len(_OZNELER)]
        eylem = _EYLEMLER[(k // 2) % len(_EYLEMLER)]
        nesne = _NESNELER[(k * 3) % len(_NESNELER)]
        kuyruk = _KUYRUKLAR[(k * 5 + 1) % len(_KUYRUKLAR)]
        out.append(f"{ozne} {eylem} {nesne} {kuyruk}. "
                   f"Section {k + 1} records this event.")
    return out


#: Belgenin ilk başlığı: dönüştürücü onu başlık sayfasının kitap adı yapar;
#: çevirmen kitap adını başlık yoluyla modele gönderir (başlık çağrısı
#: çeviri belleğine bakmaz, her koşuda gider: bölüm başlıkları gibi).
KITAP_BASLIGI = "Orbital Motion"


def markdown(adet: int) -> str:
    return f"# {KITAP_BASLIGI}\n\n" + "\n\n".join(paragraflar(adet)) + "\n"


# ---------------------------------------------------------------------------
# Sahte sunucunun yanıtı ve istek sınıflaması
# ---------------------------------------------------------------------------
#: Sözlük-önce terim isteği: "ilk cümle\n\nterim" (kitap_sozlugu._baglamli_metin)
#: ya da tek başına terim. Segment isteği paragraftır ("Section N" taşır);
#: terim isteğinin bağlam cümlesi de taşıyabilir, bu yüzden SON parçaya bakılır.
_SEGMENT_IZI = re.compile(r"\bSection\s+\d+\b|<<")


#: Talimatın son paragrafını tanıyan iz (genel sohbet ve HY-MT biçimleri).
_TALIMAT_IZI = re.compile(r"(?m)^(?:Translate\b|将以下|把下面)|翻译")


def istek_metni(body) -> Tuple[str, str]:
    """İstekten (talimat, çevrilecek metin).

    Sohbet: system mesajı varsa talimat odur, metin son user mesajıdır.
    System yoksa (HY-MT biçimi: "terim bloğu\n\ntalimat\n\nmetin") user
    içeriği boş satırlardan bölünür; talimat izini taşıyan SON paragrafa
    kadarki kısım talimattır, sonrası metin (metnin kendisi boş satır
    taşıyabilir: sözlüğün "cümle\n\nterim" isteği). Ham istem
    (``/api/generate``) aynı kuralla bölünür.
    """
    body = body if isinstance(body, dict) else {}
    if isinstance(body.get("prompt"), str):
        icerik, sistem = body["prompt"], ""
    else:
        mesajlar = body.get("messages") or []
        sistem = "\n".join(m.get("content") or "" for m in mesajlar
                           if isinstance(m, dict) and m.get("role") == "system")
        user = [m.get("content") or "" for m in mesajlar
                if isinstance(m, dict) and m.get("role") == "user"]
        icerik = user[-1] if user else ""
    if sistem:
        return sistem, icerik
    parcalar = icerik.split("\n\n")
    son = max((i for i, p in enumerate(parcalar) if _TALIMAT_IZI.search(p)),
              default=-1)
    if son < 0:
        return "", icerik
    return "\n\n".join(parcalar[:son + 1]), "\n\n".join(parcalar[son + 1:])


class SahteYanit:
    """Sahte sunucunun ``reply`` işlevi: her çağrıyı kaydeder (tür, talimat,
    metin) ve metni sözcük sözcük Türkçe döner."""

    def __init__(self) -> None:
        self.cagrilar: List[Tuple[str, str, str]] = []

    def __call__(self, text: str, body) -> str:
        talimat, metin = istek_metni(body)
        if _SEGMENT_IZI.search(metin.rstrip().split("\n\n")[-1]):
            tur = "segment"
        elif metin.strip() == KITAP_BASLIGI:
            tur = "baslik"          # başlık sayfasının kitap adı
        else:
            tur = "sozluk"
        self.cagrilar.append((tur, talimat, metin))
        return turkce(metin)

    def sayi(self, tur: Optional[str] = None) -> int:
        return sum(1 for c in self.cagrilar if tur is None or c[0] == tur)

    def farkli(self, tur: Optional[str] = None) -> int:
        """Modele giden FARKLI metin sayısı (aynı parçanın yeniden denemesi
        bir kez sayılır)."""
        return len({c[2] for c in self.cagrilar if tur is None or c[0] == tur})

    def talimatlar(self, metin_parcasi: str) -> List[str]:
        """Metninde *metin_parcasi* geçen isteklerin talimatları."""
        return [c[1] for c in self.cagrilar if metin_parcasi in c[2]]

    def sifirla(self) -> None:
        self.cagrilar.clear()


# ---------------------------------------------------------------------------
# Koşu ortamı
# ---------------------------------------------------------------------------
def epub_yaz(yol: Path, metin: str = "Heat flows from hot to cold.") -> Path:
    """Zip olarak geçerli, en küçük EPUB (çıkarım yeniden kullanılacağı için
    içeriği okunmaz; kaynak kimliği SHA-1'i için gerçek dosya gerekir)."""
    yol.parent.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(yol, "w") as zf:
        zf.writestr("mimetype", "application/epub+zip")
        zf.writestr("OEBPS/ch0.xhtml",
                    f"<html><body><h1>1</h1><p>{metin}</p></body></html>")
    return yol


class SahteKosu:
    """Sahte sunucu + yalıtılmış veri kökü + çıkarımı hazır kitap klasörü."""

    def __init__(self, kok: Path, *, paragraf: int = 24, gecikme: float = 0.15,
                 kitap_adi: str = KITAP_ADI, model: str = MODEL_ADI) -> None:
        self.kok = Path(kok)
        self.paragraf = paragraf
        self.kitap_adi = kitap_adi
        self.model = model
        self.motor = f"ollama:{model}"
        self.yanit = SahteYanit()
        self.sunucu = FakeLLMServer("ollama", models=[model],
                                    reply=self.yanit, delay_s=gecikme)
        self.veri = self.kok / "veri"
        (self.veri / "config").mkdir(parents=True, exist_ok=True)
        (self.veri / "config" / "mt_sources.json").write_text(
            json.dumps({"ollama": {"url": self.sunucu.url}}), encoding="utf-8")
        self.kitap = epub_yaz(self.kok / "kaynak" / "kitap.epub")
        self.cikti = self.kok / "cikti"
        self.cikti.mkdir(parents=True, exist_ok=True)
        (self.cikti / "full_book.md").write_text(markdown(paragraf),
                                                 encoding="utf-8")
        import translate_book as tb
        tb.write_extraction_info(self.cikti, self.kitap, "epub")
        self.log_yolu = self.kok / "kosu.log"

    # -- yaşam --------------------------------------------------------------
    def kapat(self) -> None:
        self.sunucu.stop()

    def __enter__(self) -> "SahteKosu":
        return self

    def __exit__(self, *exc) -> None:
        self.kapat()

    # -- komut ----------------------------------------------------------------
    def komut(self, *ek: str) -> List[str]:
        return [sys.executable, str(TRANSLATE_BOOK), str(self.kitap),
                "--name", self.kitap_adi, "--output-dir", str(self.cikti),
                "--mt-engine", self.motor, "--kaynak-dil", "en", "--skip-compile",
                "--no-epub-output", *ek]

    def ortam(self, **ek: str) -> Dict[str, str]:
        env = dict(os.environ)
        env["KITAPCEVIR_VERI_KOKU"] = str(self.veri)
        env["PYTHONUNBUFFERED"] = "1"
        env.pop("KITAPCEVIR_EVENT_LOG", None)
        env.update(ek)
        return env

    def baslat(self, *ek: str, **ortam: str) -> subprocess.Popen:
        """Koşuyu kendi süreç grubunda başlat (çıktı ``kosu.log``'a)."""
        log = open(self.log_yolu, "a", encoding="utf-8")
        try:
            return subprocess.Popen(self.komut(*ek), cwd=PROJECT_ROOT,
                                    env=self.ortam(**ortam), stdout=log,
                                    stderr=subprocess.STDOUT,
                                    start_new_session=True)
        finally:
            log.close()

    def calistir(self, *ek: str, sure: float = 180, **ortam: str) -> int:
        p = self.baslat(*ek, **ortam)
        try:
            return p.wait(timeout=sure)
        except subprocess.TimeoutExpired:
            os.killpg(p.pid, signal.SIGKILL)
            p.wait()
            raise

    def bekle(self, kosul, sure: float = 60, adim: float = 0.02) -> bool:
        son = time.monotonic() + sure
        while time.monotonic() < son:
            if kosul():
                return True
            time.sleep(adim)
        return False

    # -- gözlem -------------------------------------------------------------
    @property
    def bellek_yolu(self) -> Path:
        return self.veri / "data" / "translation_memory.db"

    def bellek_kayitlari(self) -> int:
        """Çeviri belleğindeki kayıt sayısı (yalnız okuma)."""
        if not self.bellek_yolu.exists():
            return 0
        con = sqlite3.connect(f"file:{self.bellek_yolu}?mode=ro", uri=True)
        try:
            return int(con.execute("SELECT COUNT(*) FROM translations").fetchone()[0])
        finally:
            con.close()

    @property
    def sozluk_yolu(self) -> Path:
        return self.cikti / "glossary_shared.tsv"

    @property
    def ceviri_yolu(self) -> Path:
        return self.cikti / "source" / "translated_body.tex"

    def log(self) -> str:
        try:
            return self.log_yolu.read_text(encoding="utf-8", errors="replace")
        except OSError:
            return ""

    def pipeline_log(self) -> str:
        try:
            return (self.cikti / "pipeline.log").read_text(encoding="utf-8",
                                                           errors="replace")
        except OSError:
            return ""
