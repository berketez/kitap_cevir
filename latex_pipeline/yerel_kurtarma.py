"""B1 (11 Kasım 2026): yerel çeviri zincirinin MODELDEN BAĞIMSIZ yardımcıları.

"Yerel model ile çevir" yolunda (kodda Yol B) model bir parçayı çeviremediğinde
boru hattının bunu görmesi, sınırlı bir yeniden denemeyle kurtarması,
kurtaramazsa kaynak metni koruyup sayması gerekir (kabul ölçütü K3: özgün
dilde kalan paragraf 0; K4: boru hattı kusuru 0). Bu modül o işin model
ÇAĞIRMAYAN parçalarını toplar; çağrıları ``latex_pipeline.translator``
yapar.

* :func:`kaynak_dilde_kalan` — çeviri sonucu kaynak dilde mi kaldı
  (yankı ya da çevrilmemiş cümle); yanlış alarm bekçileriyle.
* :func:`kenar_soy` — parçanın başındaki / sonundaki yer tutucuları ayır
  (model kenardaki yer tutucuyu yutuyorsa çekirdek tek başına çevrilir,
  kenarlar DETERMİNİSTİK geri takılır).
* :func:`yer_tutuculari_onar` — modelin çevirdiği / büktüğü ``<<LATEX_n>>``
  / ``<<CMD_n>>`` yer tutucusunu kanonik biçime geri yazar (yalnız kaynakta
  olup çeviride EKSİK kalan belirtece; tahmin yok).
* :func:`kurtarma_sirasi` — yeniden deneme stratejilerinin sırası
  (ayarlanabilir; varsayılan sabit).

Hiçbir kural belirli bir modele göre ayarlı değildir (ORTAK_KURALLAR Ek 1):
ölçütler kaynak / çeviri çiftine bakar, modelin kimliğine değil. Modele özgü
çıktı temizliği (ön söz, not, kod çiti, düşünme bloğu) motor biçim
sınıfındadır (``core/mt_engines/chat.py``, ``hymt.py``).
"""
from __future__ import annotations

import os
import re
import unicodedata
from collections import Counter
from typing import Callable, List, Optional, Tuple

# ---------------------------------------------------------------------------
# Yeniden deneme (kurtarma) sırası
# ---------------------------------------------------------------------------
# Bir parçanın kurtarma sırasında modele giden EN ÇOK deneme sayısı (her
# strateji bir ya da birkaç deneme harcar; bütçe bitince kalan stratejiler
# koşmaz). Gerekçe: en kötü durumda parça başına süre sınırlı kalsın — bir
# model denemesinde iki display'li tek grup 6 denemede ~35 sn harcadı;
# ölçülen kurtarmalar ilk 1–2 denemede tutuyor (5 Ekim: 13 kurtarmanın 3'ü
# tekrarda, 10'u sade biçimde). Sonsuz döngü yok: her strateji en çok bir
# kez koşar, cümle stratejisi cümle başına en çok iki deneme harcar.
KURTARMA_DENEME_BUTCESI = 6
# Strateji adları (sıra = deneme sırası):
#   tekrar  aynı metin bir kez daha (tekli yol; toplu yoldan farklı çözme);
#   sade    kısa değişkenler düz metin, ham komut kabukları yer tutucu;
#   kenar   baştaki / sondaki yer tutucular ayrılır, çekirdek çevrilir;
#   acik    (C1, dalga C; okuma bulgusu B-2) modelin DÜŞÜRDÜĞÜ yer tutucunun
#           içeriği modele açık gösterilir (ham satır içi matematik / düz
#           metin); çıktıda aynen duran içerik yer tutucuya geri çevrilir.
#           Yalnız yer tutucu kaybı kaydı olan parçada koşar (yoksa istek
#           harcamaz). Kenar soymadan SONRA: kenardaki yer tutucu için kenar
#           soyma kesin çözümdür (model onu hiç görmez);
#   cumle   parça cümlelere bölünür, her cümle ayrı çevrilir (tutmayan cümle
#           özgün dilde kalır, parça "kısmi" işaretlenir).
KURTARMA_STRATEJILERI = ("tekrar", "sade", "kenar", "acik", "cumle")
KURTARMA_SIRASI_VARSAYILAN = KURTARMA_STRATEJILERI
# Gerçek modelle seçilecek ayar (hangi strateji işe yarıyor, hangisi boşa
# istek harcıyor): ortam değişkeniyle koşu başına değiştirilir, virgülle
# ayrılmış adlar; bilinmeyen ad atlanır, boş liste varsayılana döner.
KURTARMA_ORTAM_DEGISKENI = "KITAPCEVIR_KURTARMA_SIRASI"
# Bütçe de koşu başına ayarlanabilir (0 = kurtarma yok, yalnız işaret).
KURTARMA_BUTCE_ORTAM_DEGISKENI = "KITAPCEVIR_KURTARMA_BUTCESI"
# Bütçe üst sınırı: yanlış yazılmış değer (ör. 600) koşuyu kilitlemesin.
KURTARMA_BUTCE_UST_SINIRI = 24


def kurtarma_sirasi(value: Optional[str] = None) -> Tuple[str, ...]:
    """Kurtarma stratejilerinin sırası (ortam değişkeni ya da *value*)."""
    raw = value if value is not None else os.environ.get(
        KURTARMA_ORTAM_DEGISKENI, "")
    names = tuple(n for n in (p.strip().lower() for p in raw.split(","))
                  if n in KURTARMA_STRATEJILERI)
    seen: List[str] = []
    for n in names:
        if n not in seen:
            seen.append(n)
    return tuple(seen) or KURTARMA_SIRASI_VARSAYILAN


def kurtarma_butcesi(value: Optional[str] = None) -> int:
    """Parça başına kurtarma denemesi bütçesi (ortam değişkeni ya da *value*)."""
    raw = value if value is not None else os.environ.get(
        KURTARMA_BUTCE_ORTAM_DEGISKENI, "")
    try:
        n = int(raw.strip())
    except (AttributeError, ValueError):
        return KURTARMA_DENEME_BUTCESI
    return max(0, min(n, KURTARMA_BUTCE_UST_SINIRI))


# ---------------------------------------------------------------------------
# Çevrilmemiş parça tespiti
# ---------------------------------------------------------------------------
# Parçanın özgün dilde kalma nedeni (kept_source_list "neden" alanı, günlük).
CEVRILMEMIS_NEDENI = "kaynak dilde kaldı"
# Yankı (çıktı = kaynak) ancak bu kadar 2+ harfli sözcük taşıyan düzyazıda
# hatadır; daha kısası (sayı / simge satırı, tek sözcük, iki sözcüklü özel
# ad) iki dilde aynı yazılabilir. latex_pipeline.translator.ECHO_PROSE_MIN_WORDS
# ile AYNI değer (B-11, 2026-07-27); iki sabit birlikte değişmeli.
YANKI_EN_AZ_SOZCUK = 3
# Yankıda kaynak dilin en az bu kadar işlev sözcüğü ("the", "of", "der",
# "и") aranır: işlev sözcüğü taşımayan satır özel ad / terim dizisidir
# ("Tycho Brahe Institute"), aynen kalması doğrudur.
YANKI_EN_AZ_ISLEV_SOZCUGU = 1
# Harf payı bu oranın altındaysa satır formül / sayı ağırlıklıdır (düz
# metin karakterlerinin içinde harf): yankısı meşrudur.
YANKI_EN_AZ_HARF_PAYI = 0.5

_YER_TUTUCU_RE = re.compile(r"<<[A-Z]+_\d+>>")
_MATEMATIK_RE = re.compile(r"\$[^$\n]*\$|\\\([^\n]*?\\\)")
_KOMUT_RE = re.compile(r"\\[A-Za-z@]+\*?|\\.")
_SOZCUK_RE = re.compile(r"[^\W\d_]{2,}")
_HERHANGI_SOZCUK_RE = re.compile(r"[^\W\d_]+")
# Türkçe çıktıyı cümlelere bölen desen (kaba; tespit için yeterli): cümle
# sonu noktalaması + boşluk + büyük harf / tırnak / yer tutucu.
_CUMLE_BOL_RE = re.compile(
    r"(?<=[.!?…])[\"'”’)»\]]*\s+(?=[\"'“‘(«<]*[A-ZÇĞİÖŞÜА-ЯЁ0-9<])")


def duz_metin(text: str) -> str:
    """Karşılaştırma biçimi: yer tutucu, satır içi matematik ve komut adları
    atılmış, boşluk tekleştirilmiş, küçük harf (casefold)."""
    s = _YER_TUTUCU_RE.sub(" ", text or "")
    s = _MATEMATIK_RE.sub(" ", s)
    s = _KOMUT_RE.sub(" ", s)
    s = s.replace("{", " ").replace("}", " ")
    return " ".join(s.split()).casefold()


def _islev_sozcukleri(lang: str) -> frozenset:
    try:
        from core.lang_detect import frequent_words
        return frozenset(frequent_words(lang))
    except Exception:  # dil profili yoksa bekçi devre dışı (yankı sayılmaz)
        return frozenset()


def _duzyazi_yankisi(duz: str, source_lang: str) -> bool:
    """*duz* (:func:`duz_metin` çıktısı) çevrilmesi beklenen düzyazı mı?

    Kısa satır, özel ad dizisi, formül / sayı ağırlıklı satır ve kaynak dilin
    işlev sözcüğünü taşımayan satır düzyazı SAYILMAZ (yanlış alarm bekçisi).
    """
    words = _SOZCUK_RE.findall(duz)
    if len(words) < YANKI_EN_AZ_SOZCUK:
        return False
    letters = sum(len(w) for w in _HERHANGI_SOZCUK_RE.findall(duz))
    visible = len(duz.replace(" ", ""))
    if not visible or letters / visible < YANKI_EN_AZ_HARF_PAYI:
        return False
    marks = _islev_sozcukleri(source_lang)
    # Türkçede de sözcük olan işlev sözcüğü ("an", "de", "en", "bu" …) kanıt
    # değildir: Türkçe satır kaynakla aynı diye çevrilmemiş sayılmasın.
    marks = marks - _islev_sozcukleri("tr")
    hits = sum(1 for w in words if w in marks)
    return hits >= YANKI_EN_AZ_ISLEV_SOZCUGU


def kaynak_dilde_kalan(result: str, source: str, source_lang: str = "en", *,
                       cumle_dedektoru: Optional[Callable[[str], bool]] = None,
                       yabanci_mi: Optional[Callable[[str], bool]] = None,
                       ) -> Optional[str]:
    """Çeviri *result*, *source* parçasının kaynak dilinde mi kaldı?

    Kalmışsa kısa neden ("yankı" ya da "çevrilmemiş cümle: …"), yoksa None.
    Modelden bağımsızdır: yalnız kaynak / çeviri çiftine bakar.

    1. Yankı: çıktı kaynağın (boşluk, harf büyüklüğü, yer tutucu farkı
       dışında) aynısıysa ve kaynak çevrilmesi beklenen düzyazıysa
       (:func:`_duzyazi_yankisi`).
    2. Çevrilmemiş cümle: çıktının bir cümlesi kaynakta AYNEN geçiyorsa ve
       düzyazıysa, ya da *cumle_dedektoru* (zincirin ortak satır dedektörü:
       ``retranslator.is_untranslated_line``; QC ile aynı sınıflandırıcılar)
       onu kaynak dilde buluyorsa.

    Yanlış alarm vermeyenler: kısa satır (< ``YANKI_EN_AZ_SOZCUK`` sözcük),
    özel ad dizisi, formül / sayı ağırlıklı satır, kaynakla aynı yazılan tek
    sözcük, kaynak dilden başka dilde alıntı (*yabanci_mi*: çevirmenin
    segment kapısı, ``core.lang_detect.classify_foreign_segment``; kapının
    bilerek çevirmeden bıraktığı Latince / üçüncü dil cümlesi sayılmaz).
    """
    if not result or not result.strip() or not source or not source.strip():
        return None
    res, src = duz_metin(result), duz_metin(source)
    if not res:
        return None
    def _yabanci(parca: str) -> bool:
        if yabanci_mi is None:
            return False
        try:
            return bool(yabanci_mi(parca))
        except Exception:
            return False

    if res == src:
        if not _duzyazi_yankisi(src, source_lang) or _yabanci(source):
            return None
        return "yankı"
    for sentence in _CUMLE_BOL_RE.split(result.strip()):
        duz = duz_metin(sentence)
        if not duz or _yabanci(sentence):
            continue
        if duz in src and _duzyazi_yankisi(duz, source_lang):
            return "çevrilmemiş cümle: %.50s" % sentence.strip()
        if cumle_dedektoru is not None:
            try:
                kaldi = bool(cumle_dedektoru(sentence))
            except Exception:
                kaldi = False
            # Dedektör Türkçe cümleyi de (kaynakla ortak sözcükler yüzünden)
            # nadiren işaretleyebilir; cümle kaynakta hiç geçmiyorsa ve
            # sözcüklerinin çoğu kaynakta yoksa model onu yeniden yazmıştır,
            # yine de kaynak dilde olabilir (İngilizce üretmiş model) —
            # dedektörün kararı geçerlidir.
            if kaldi:
                return "çevrilmemiş cümle: %.50s" % sentence.strip()
    return None


# ---------------------------------------------------------------------------
# Uzunluk bekçisi (kısalan / şişen çeviri)
# ---------------------------------------------------------------------------
# Model parçayı çevirmek yerine KESEBİLİR (üretim yarıda kaldı), REDDEDEBİLİR
# ("Üzgünüm, bu metni çeviremem." — Türkçe olduğu için dil dedektörü görmez)
# ya da çeviriye uydurma metin EKLEYEBİLİR (açıklama, yineleme döngüsü).
# Üçü de kayıpsızlığı bozar ve modelden bağımsız tek ölçütle görülür: düzyazı
# uzunluğunun kaynağa oranı. Türkçe çeviri kaynağın 0,7–1,3 katıdır (ölçüm:
# 5 Ekim ve 30 Eylül'ün iki Almanca çıktısında 40 paragraf, oran 0,69–1,29;
# B1/is/uzunluk_orani.py). Eşikler bu aralığın çok dışında tutuldu: yanlış
# alarm vermesin, yalnız açık kayıp / şişmeyi yakalasın.
KISALMA_NEDENI = "çeviri kısaldı (içerik eksik)"
UZAMA_NEDENI = "çeviri şişti (kaynakta olmayan metin)"
# Çeviri düzyazısı kaynağın bu oranının altındaysa kısalmıştır.
KISALMA_ORANI = 0.3
# Kaynak düzyazısı bu kadar karakterden kısaysa oran güvenilmez (kısa
# başlık, altyazı, hücre): bekçi susar. 60 karakter ≈ 10 sözcüklük cümle;
# onun 0,3'ü (18 karakter) hiçbir dürüst çeviride görülmez.
KISALMA_EN_AZ_KAYNAK = 60
# Çeviri düzyazısı kaynağın bu katını aşıyorsa şişmiştir.
UZAMA_ORANI = 3.0
UZAMA_EN_AZ_KAYNAK = 40


def uzunluk_sorunu(result: str, source: str) -> Optional[str]:
    """Çeviri kaynağa göre açıkça kısaldı mı / şişti mi? Neden ya da None.

    Yalnız düzyazı ölçülür (:func:`duz_metin`: yer tutucu, satır içi
    matematik ve komut adları sayılmaz)."""
    if not result or not source:
        return None
    src, res = len(duz_metin(source)), len(duz_metin(result))
    if src >= KISALMA_EN_AZ_KAYNAK and res < KISALMA_ORANI * src:
        return KISALMA_NEDENI
    if src >= UZAMA_EN_AZ_KAYNAK and res > UZAMA_ORANI * src:
        return UZAMA_NEDENI
    return None


# Kurtarma nedeni → koşu istatistiğindeki sayaç (TranslationStats alanı).
NEDEN_SAYACI = {
    CEVRILMEMIS_NEDENI: "untranslated_detected",
    KISALMA_NEDENI: "shrunk_detected",
    UZAMA_NEDENI: "bloated_detected",
}


def kaynakta_aynen_kalan(result: str, source: str) -> int:
    """*result*'ın cümlelerinden *source*'ta AYNEN geçenlerin toplam uzunluğu
    (karşılaştırma biçiminde karakter). Kısmi sonuçları kıyaslamak için:
    küçük olan daha çok çevrilmiştir."""
    if not result or not source:
        return 0
    src = duz_metin(source)
    total = 0
    for sentence in _CUMLE_BOL_RE.split(result.strip()):
        duz = duz_metin(sentence)
        if duz and len(_SOZCUK_RE.findall(duz)) >= YANKI_EN_AZ_SOZCUK \
                and duz in src:
            total += len(duz)
    return total


def kaynak_kalan_yer_tutuculari(result: str, source: str) -> set:
    """Kısmi sonuçta (*result*) kaynakta AYNEN duran cümlelerin içindeki yer
    tutucular (C1, dalga C; kalem 6). Çağıran bu yer tutucuların ayrı
    çevrilmiş vurgulu terimlerini özgün hâline döndürür: özgün dilde
    bırakılan cümle kaynakla birebir kalır (melez cümle basılmaz)."""
    if not result or not source:
        return set()
    flat = " ".join(source.split())
    found: set = set()
    for sentence in _CUMLE_BOL_RE.split(result.strip()):
        s = " ".join(sentence.split())
        if (s and s in flat
                and len(_SOZCUK_RE.findall(duz_metin(s))) >= YANKI_EN_AZ_SOZCUK):
            found.update(_YER_TUTUCU_RE.findall(s))
    return found


# ---------------------------------------------------------------------------
# Açık içerik (C1, dalga C; okuma bulgusu B-2)
# ---------------------------------------------------------------------------
# Olgu (11 Kasım ölçümü): tek cümlelik, beş yer tutuculu paragrafta model
# dört denemenin dördünde de AYNI yer tutucuyu düşürdü; paragraf özgün dilde
# kaldı. Sade biçim yalnız kısa değişkeni düz yazar; kenarda yer tutucu yok;
# paragraf tek cümle. Model anlamını göremediği belirteci cümlenin öğesi
# saymıyor. Strateji: yalnız DÜŞEN yer tutucunun içeriği modele açık
# gösterilir; çıktıda içerik AYNEN (boşluk farkı dışında) ve tam bir kez
# duruyorsa yer tutucuya geri çevrilir. Doğrulama deterministik olduğu için
# kayıpsızdır: model içeriği değiştirir, düşürür ya da çoğaltırsa deneme
# tutmamış sayılır.
#
# Açık gösterilecek içeriğin en çok uzunluğu: uzun formülü modelin aynen
# kopyalaması beklenmez, istem de şişer. 80 karakter ≈ bir satırlık satır içi
# formül (11 Kasım kaynağında satır içi matematiğin en uzunu 62 karakter).
ACIK_ICERIK_EN_COK_KARAKTER = 80
# Düz metin sayılan içerikte bulunmayacak LaTeX özel karakterleri.
_ACIK_OZEL_RE = re.compile(r"[\\{}$%&#_^~]")
_ACIK_VURGU_RE = re.compile(r"\\(?:textit|textbf|emph)\{[^{}\\$%&#_^~]+\}")
_ACIK_SATIR_ICI_RE = re.compile(r"\$[^$]+\$|\\\(.+\\\)", re.S)
_ACIK_YER_TUTUCU_RE = re.compile(r"<<LATEX_(\d+)>>")


def acik_bicim(item: str) -> Optional[str]:
    """Stash öğesinin modele AÇIK gösterilecek biçimi; gösterilemezse None.

    Gösterilebilen: satır içi matematik (``$…$``, ``\\(…\\)``), LaTeX özel
    karakteri taşımayan düz metin (çevrilmiş atıf etiketi "Şek. 2.3", sayfa
    göndermesi) ve düz metinli vurgu kabuğu (``\\textit{…}``). Display
    matematik, ortam, dipnot, görsel, iç içe yer tutucu ve
    ``ACIK_ICERIK_EN_COK_KARAKTER``'den uzun öğe gösterilmez."""
    s = (item or "").strip()
    if (not s or "\n" in s or "<<" in s
            or len(s) > ACIK_ICERIK_EN_COK_KARAKTER):
        return None
    if s.startswith("$$"):
        return None
    if _ACIK_SATIR_ICI_RE.fullmatch(s):
        return s
    if not _ACIK_OZEL_RE.search(s) or _ACIK_VURGU_RE.fullmatch(s):
        return s
    return None


def _acik_desen(form: str) -> "re.Pattern[str]":
    """İçeriğin çıktıda aranacak deseni: boşluk dizileri (bölünemez boşluk
    dahil) esnek, geri kalanı birebir."""
    parts = [re.escape(p) for p in re.split(r"[\s\u00a0]+", form) if p]
    return re.compile(r"[\s\u00a0]+".join(parts))


def acik_icerik_plani(text: str, tokens: List[str], stash: List[str],
                      ) -> Optional[Tuple[str, List[Tuple[str, str]]]]:
    """*tokens* (modelin düşürdüğü yer tutucular) açık içerikle değiştirilmiş
    metin ve ``[(yer_tutucu, içerik)]`` listesi; plan kurulamıyorsa None.

    Plan kurulmaz: bir öğe açık gösterilemiyorsa, yer tutucu metinde tam bir
    kez geçmiyorsa ya da açık içerik gönderilecek metinde tek anlamlı
    değilse (başka yerde de geçiyor: geri eşleme belirsiz olurdu)."""
    opened: List[Tuple[str, str]] = []
    for tok in dict.fromkeys(tokens):
        m = _ACIK_YER_TUTUCU_RE.fullmatch(tok)
        if m is None or text.count(tok) != 1:
            return None
        idx = int(m.group(1))
        if idx >= len(stash) or not isinstance(stash[idx], str):
            return None
        form = acik_bicim(stash[idx])
        if form is None:
            return None
        opened.append((tok, form))
    if not opened:
        return None
    sent = text
    for tok, form in opened:
        sent = sent.replace(tok, form)
    for _tok, form in opened:
        if len(_acik_desen(form).findall(sent)) != 1:
            return None
    return sent, opened


def acik_icerigi_kapat(out: str, opened: List[Tuple[str, str]]) -> Optional[str]:
    """Çeviri çıktısındaki açık içerikleri yer tutucularına geri çevir.
    Her içerik çıktıda AYNEN (boşluk farkı dışında) ve tam bir kez
    duruyorsa yeni metin; değilse None (deneme tutmadı)."""
    if not isinstance(out, str) or not out.strip():
        return None
    patterns = [(tok, _acik_desen(form)) for tok, form in opened]
    for _tok, rx in patterns:
        if len(rx.findall(out)) != 1:
            return None
    for tok, rx in patterns:
        out = rx.sub(lambda _m, _t=tok: _t, out, count=1)
    return out


# ---------------------------------------------------------------------------
# Kenar soyma
# ---------------------------------------------------------------------------
# Parçanın başında / sonunda yer tutucuya eşlik edebilen noktalama ve boşluk
# ("<<LATEX_3>>: metin", "metin (<<LATEX_4>>).").
_KENAR_ON_RE = re.compile(
    r"(?:[\s(\[«“\"'‘]*<<(?:LATEX|CMD)_\d+>>[\s)\]»”\"'’.,;:–—-]*)+")
_KENAR_ART_RE = re.compile(
    r"(?:[\s(\[«“\"'‘.,;:–—-]*<<(?:LATEX|CMD)_\d+>>[\s)\]»”\"'’]*[.!?…]?)+\Z")


def kenar_soy(text: str) -> Optional[Tuple[str, str, str]]:
    """*text*'in başındaki ve sonundaki yer tutucu öbeklerini ayır.

    Döner ``(ön, çekirdek, art)`` — ``ön + çekirdek + art == text`` BİREBİR;
    ayrılacak kenar yoksa ya da çekirdekte düzyazı kalmıyorsa None. Kenardaki
    yer tutucu cümlenin öğesi değildir ("Şekil 1.3: …" etiketi, sondaki atıf);
    model onu görmeden çekirdeği çevirir, kenar deterministik geri takılır.
    Çekirdeğin içindeki yer tutuculara dokunulmaz.
    """
    if not text or "<<" not in text:
        return None
    on = _KENAR_ON_RE.match(text)
    start = on.end() if on else 0
    art = _KENAR_ART_RE.search(text, start)
    end = art.start() if art else len(text)
    if start == 0 and end == len(text):
        return None
    core = text[start:end]
    if len(_SOZCUK_RE.findall(_YER_TUTUCU_RE.sub(" ", core))) < 1:
        return None
    if not core.strip():
        return None
    # Çekirdeğin kenar boşluğu kenarlara aittir (model boşluğu korumaz).
    lead = len(core) - len(core.lstrip())
    trail = len(core) - len(core.rstrip())
    start += lead
    end -= trail
    return text[:start], text[start:end], text[end:]


# ---------------------------------------------------------------------------
# Yer tutucu onarımı (<<LATEX_n>> / <<CMD_n>> ailesi)
# ---------------------------------------------------------------------------
# Model yer tutucunun ADINI çevirebilir ya da çekimleyebilir, AYRAÇLARINI
# değiştirebilir, araya boşluk / ek sokabilir, rakamı alt simgeye çevirebilir.
# Onarım kuralı (tahmin yok): bozuk biçim, kaynakta bulunan ve çeviride EKSİK
# kalan TEK bir kanonik belirtece numarasıyla (ve biliniyorsa adıyla)
# eşleniyorsa kanonik biçime yazılır. Eşlenemeyen biçim olduğu gibi kalır;
# üst bekçiler (yer tutucu kümesi, kalıntı) parçayı geri alır, kurtarma
# sırası çalışır, o da tutmazsa kaynak korunur ve sayılır.
_GECERLI_RE = re.compile(r"<<(?:LATEX|CMD)_[0-9]+>>")
# Aile adları: altı kaynak dil + Türkçe + İngilizce; aksansız küçük harf
# (bkz. _ad_anahtari). Kiril yazılışlar Latin karşılığına indirgenir.
_AILE_ADLARI = {
    "LATEX": frozenset({"latex", "lateks", "lateh", "lateks"}),
    "CMD": frozenset({"cmd", "kmd", "smd", "komut", "command", "commande",
                      "comando", "befehl", "komanda", "kom"}),
}
# Kiril harfleri iki yoldan Latin'e iner: yazı çevirisi ("ЛАТЕКС" →
# "lateks") ve görünüş benzerliği (model Latin harfi Kiril ikiziyle
# değiştirir: "LАТЕХ" → "latex", "СМD" → "cmd").
_KIRIL_CEVIRI = str.maketrans({
    "а": "a", "б": "b", "в": "v", "г": "g", "д": "d", "е": "e", "ё": "e",
    "ж": "zh", "з": "z", "и": "i", "й": "i", "к": "k", "л": "l", "м": "m",
    "н": "n", "о": "o", "п": "p", "р": "r", "с": "s", "т": "t", "у": "u",
    "ф": "f", "х": "h", "ц": "ts", "ч": "ch", "ш": "sh", "щ": "sh",
    "ъ": "", "ы": "y", "ь": "", "э": "e", "ю": "yu", "я": "ya",
})
_KIRIL_IKIZ = str.maketrans({
    "а": "a", "в": "b", "е": "e", "к": "k", "м": "m", "н": "h", "о": "o",
    "р": "p", "с": "c", "т": "t", "у": "y", "х": "x",
})
_RAKAM_CEVIR = str.maketrans(
    "₀₁₂₃₄₅₆₇₈₉⁰¹²³⁴⁵⁶⁷⁸⁹０１２３４５６７８９",
    "012345678901234567890123456789")
_RAKAM_SINIFI = r"0-9₀-₉⁰¹²³⁴-⁹０-９"
# Bozuk belirteç adayı: [açılış ayracı] ad [ayırıcı] rakam [bitişik ek]
# [kapanış ayracı]. Ayraçlı biçimde ad her alfabeden 2–12 harf; ayraçsız
# biçim yalnız bilinen aile adıyla kabul edilir (aşağıda süzülür).
_ADAY_RE = re.compile(
    r"(?P<ac>(?:<\s*<|«|‹|《|〈|⟨|\[\s*\[|\{\s*\{|<|\[)\s*)?"
    r"(?P<ad>[^\W\d_]{2,12})"
    r"(?P<ayr>\\?_|[ \t]*[-–][ \t]*|[ \t]+|)"
    r"(?P<no>[" + _RAKAM_SINIFI + r"]{1,6})"
    r"(?P<ek>['’][^\W\d_]{1,6})?"
    r"(?P<kapa>\s*(?:>\s*>|»|›|》|〉|⟩|\]\s*\]|\}\s*\}|>|\]))?")


def _ad_anahtarlari(name: str) -> Tuple[str, str]:
    """Aksansız küçük harf adın iki Latin biçimi: (yazı çevirisi, görünüş
    ikizi). "ЛАТЕКС" → ("lateks", "лateкc"…); "LАТЕХ" → (…, "latex")."""
    folded = unicodedata.normalize("NFD", name.casefold())
    folded = "".join(c for c in folded if not unicodedata.combining(c))
    folded = folded.replace("ı", "i")
    return folded.translate(_KIRIL_CEVIRI), folded.translate(_KIRIL_IKIZ)


def _aile(name: str) -> Optional[str]:
    keys = _ad_anahtarlari(name)
    for family, names in _AILE_ADLARI.items():
        if any(k in names or k == family.lower() for k in keys):
            return family
    return None


def _cekirdek_ailesi(name: str) -> bool:
    try:
        from core.placeholder import bracket_family
        return bracket_family(name) is not None
    except Exception:
        return False


def yer_tutuculari_onar(translated: str, original: str) -> Tuple[str, int]:
    """Bozulmuş ``<<LATEX_n>>`` / ``<<CMD_n>>`` belirteçlerini kanonik yaz.

    Döner ``(metin, onarılan_sayısı)``. Yalnız *original*'da bulunup
    *translated*'da EKSİK kalan belirteçler onarılır; her eksik belirteç en
    çok bir adayla eşlenir. Ayrıca kaynakta bitişik olmayan, çeviride peş
    peşe yinelenen AYNI belirteç ("<<LATEX_3>> <<LATEX_3>>") teke iner
    (konum belirsizliği yok). Onarılamayan her şey olduğu gibi kalır.
    """
    if not translated or not original:
        return translated, 0
    expected = Counter(_GECERLI_RE.findall(original))
    if not expected:
        return translated, 0
    fixed = 0
    # 1) Peş peşe yinelenen aynı belirteç.
    def _tekle(m: "re.Match[str]") -> str:
        nonlocal fixed
        tok = m.group(1)
        if expected[tok] and not re.search(
                re.escape(tok) + r"\s*" + re.escape(tok), original):
            fixed += 1
            return tok
        return m.group(0)
    translated = re.sub(r"(<<(?:LATEX|CMD)_\d+>>)(?:\s*\1)+", _tekle, translated)

    missing = expected - Counter(_GECERLI_RE.findall(translated))
    if not missing:
        return translated, fixed
    by_no: dict = {}
    for tok in missing:
        by_no.setdefault(tok[tok.index("_") + 1:-2], []).append(tok)

    # Geçerli belirteçler maskelenir (içlerinden aday çıkmasın).
    masked = _GECERLI_RE.sub(lambda m: "\x00" * len(m.group(0)), translated)
    out: List[str] = []
    pos = 0
    for m in _ADAY_RE.finditer(masked):
        ac, kapa = m.group("ac") or "", m.group("kapa") or ""
        family = _aile(m.group("ad"))
        if family is None and _cekirdek_ailesi(m.group("ad")):
            # "[[FÓRMULA_3]]", "[[BİRİM_0]]": ÇEKİRDEĞİN belirteç ailesi
            # (core.placeholder); LaTeX katmanının belirtecine eşlenmez.
            continue
        if not ac and not kapa and family is None:
            continue                      # ayraçsız, bilinmeyen ad: düzyazı
        if not ac and not kapa and m.group("ayr") in ("", " ", "\t"):
            # "Latex 3" / "cmd2" düzyazıda geçebilir; ayraçsız biçim yalnız
            # alt çizgili ("LATEX_3", "LATEKS\_3") kabul edilir.
            continue
        no = m.group("no").translate(_RAKAM_CEVIR)
        no = str(int(no)) if no.isdigit() else no
        adaylar = [t for t in by_no.get(no, ()) if missing[t] > 0]
        if family is not None:
            adaylar = [t for t in adaylar if t.startswith("<<" + family + "_")]
        if len(adaylar) != 1:
            continue                      # eşleşme yok ya da belirsiz
        tok = adaylar[0]
        missing[tok] -= 1
        fixed += 1
        out.append(translated[pos:m.start()])
        # Ayraç içine girmiş ek belirtecin DIŞINA alınır ("<<LATEX_3’ün>>").
        out.append(tok + (m.group("ek") or ""))
        pos = m.end()
    if pos == 0:
        return translated, fixed
    out.append(translated[pos:])
    return "".join(out), fixed


# ---------------------------------------------------------------------------
# Özgün dilde kalan parçaların kaydı
# ---------------------------------------------------------------------------
# Kitap klasörüne yazılan kayıt dosyası (kesinti raporuyla aynı düzen:
# translate_book.TRUNCATION_REPORT_NAME). QC ve arayüz buradan okuyabilir.
OZGUN_KALAN_RAPORU_ADI = "ozgun_dilde_kalanlar.json"


def ozgun_kalan_raporu(stats) -> dict:
    """Koşu istatistiğinden özgün dilde kalan parçaların özeti:
    ``{"toplam", "nedenler": {neden: sayı}, "parcalar": [{neden, kismi,
    kaynak}], "kurtarilan": {tekrar, sade, acik, kenar, cumle}, "tespit":
    {…}}``.
    Yalnız gerçek sayaçlar (uydurma değer yok); alan yoksa 0."""
    items = getattr(stats, "kept_source_list", None)
    items = [dict(i) for i in items if isinstance(i, dict)] \
        if isinstance(items, list) else []
    reasons = Counter(str(i.get("neden") or "") for i in items)

    def _n(name: str) -> int:
        value = getattr(stats, name, 0)
        return value if isinstance(value, int) else 0

    return {
        "toplam": len(items),
        "nedenler": dict(sorted(reasons.items())),
        "parcalar": items,
        "kurtarilan": {"tekrar": _n("recovered_by_retry"),
                       "sade": _n("recovered_by_simplified"),
                       "acik": _n("recovered_by_open"),
                       "kenar": _n("recovered_by_peel"),
                       "cumle": _n("recovered_by_sentences")},
        "tespit": {"cevrilmemis": _n("untranslated_detected"),
                   "kisalan": _n("shrunk_detected"),
                   "sisen": _n("bloated_detected"),
                   "cevapsiz": _n("no_answer_segments")},
    }


def ozgun_kalan_raporu_yaz(klasor, stats):
    """Raporu *klasor*/``OZGUN_KALAN_RAPORU_ADI`` dosyasına yaz (her koşuda
    yeniden; kalan parça yoksa da yazılır: "toplam": 0). Yolu döndürür."""
    import json
    from pathlib import Path

    path = Path(klasor) / OZGUN_KALAN_RAPORU_ADI
    path.write_text(json.dumps(ozgun_kalan_raporu(stats), ensure_ascii=False,
                               indent=1) + "\n", encoding="utf-8")
    return path


__all__ = [
    "CEVRILMEMIS_NEDENI", "KURTARMA_DENEME_BUTCESI", "KURTARMA_ORTAM_DEGISKENI",
    "KURTARMA_BUTCE_ORTAM_DEGISKENI", "KURTARMA_SIRASI_VARSAYILAN",
    "KURTARMA_STRATEJILERI", "duz_metin", "kaynak_dilde_kalan",
    "kaynakta_aynen_kalan", "kenar_soy", "uzunluk_sorunu", "KISALMA_NEDENI",
    "UZAMA_NEDENI", "NEDEN_SAYACI", "OZGUN_KALAN_RAPORU_ADI",
    "ozgun_kalan_raporu", "ozgun_kalan_raporu_yaz",
    "kurtarma_butcesi", "kurtarma_sirasi", "yer_tutuculari_onar",
    "ACIK_ICERIK_EN_COK_KARAKTER", "acik_bicim", "acik_icerik_plani",
    "acik_icerigi_kapat", "kaynak_kalan_yer_tutuculari",
]
