"""C1 (11 Kasım 2026, dalga C; okuma bulgusu B-1): display matematikten SONRA
gelen satırın başı.

Olgu (11 Kasım ölçümü, 20 sayfada 9 kez): Türkçe söz dizimi cümlenin sonunu
display'in arkasına taşıyor; model eki ya da noktalamayı display yer
tutucusuna bağlıyor ("… olan <display>'tür. Değişken kütleli …",
"<display>'nin skaler çarpımını alarak …", "<display>; burada α …"). Dizgide
display'den sonraki satır kesme işaretli ekle ya da noktalamayla BAŞLIYOR;
sayfa sonuna denk gelince ek yeni sayfanın ilk satırına düşüyor.

A3 (17 Ekim) kuralı eki display'e "boş satırsız bitiştiriyordu": yeni
paragraf açılmıyor ama satır yine ekle başlıyordu. Başka noktalamayla biten
display'de ("… , \\tag{2.1}" + "; burada") noktalama da satır başında
kalıyordu.

İlk çözüm eki display'in SONUNA, metin kipinde yazıyordu
(``\\vec{F} = m\\vec{a}\\text{'tür.}``): kayıpsız ama ayrı satır denkleminin
sonunda asılı duran ek Türkçe dizgide yadırganıyor.

Karar (24 Aralık 2026): çıplak ek yerine Türkçe kitaplardaki kurulum.

* Durum eki taşıyıcı ada geçer ve satır onunla başlar: "'ü verir" →
  "ifadesini verir", "'nin skaler çarpımı" → "ifadesinin skaler çarpımı",
  "'daki denklemler" → "ifadesindeki denklemler" (:data:`TASIYICI_EKLER`).
  Denklemin kendi sonundaki noktalama düşer: cümle denklemden sonra sürer.
* Yalnız bildirme eki ("'dir.", "'tür;") düşer, noktalaması display'in
  sonuna gelir: ayrı satır denklemi yüklemi kendisi taşır.
* Tabloda olmayan ek dizisi ("'ydı", "'dedir", "'ninki") emin olunmayan
  parçadır: eski biçim, display'in sonunda metin kipinde ek.
* Deterministik ve modelden bağımsız: model çağrısı yok. Ekle gelen
  sözcükler yerinde kalır.

Noktalama: tek başına gelen noktalama display'in sonuna matematik atomu
olarak alınır (A3 ile aynı biçim: ":" için "{:}"). Display başka
noktalamayla bitiyorsa ÇEVİRİNİN noktalaması yazılır (display'in sonundaki
noktalama cümlenin noktalamasıdır; cümle artık Türkçedir); aynısıyla
bitiyorsa tekrar yazılmaz.

Hepsi düz LaTeX metni üzerinde çalışır (yer tutucu geri yazıldıktan sonra):
çevirmenin her yolundan (bağlam grubu, tekli yol, kurtarma) gelen çıktıyı
ve saklı bir çeviriyi aynı işlev onarır.
"""
from __future__ import annotations

import re
from typing import Callable, Dict, List, Optional, Tuple

# Display matematik ortamları (latex_pipeline.translator._DISPLAY_STASH_RE ile
# aynı küme; iki liste birlikte değişmeli).
DISPLAY_ORTAMLARI = ("equation", "align", "gather", "multline", "flalign",
                     "alignat", "eqnarray", "displaymath")
# İçeriği LaTeX olarak okunmayan ortamlar (içlerinde display aranmaz).
HAM_ORTAMLAR = ("verbatim", "lstlisting", "minted")
# Display'in sonuna alınan noktalamanın matematik kipindeki biçimi (A3,
# 2026-10-17): ':' ilişki simgesidir (önüne kalın boşluk girer), '{:}'
# sıradan atom olarak dizilir.
NOKTALAMA_BICIMI = {".": ".", ",": ",", ";": ";", ":": "{:}"}
# Kesme işareti sayılan karakterler (düz, tipografik, ters, harf kesmesi).
KESME_ISARETLERI = "’'‘ʼ"
# Ekin yazıldığı metin kipi komutu (amsmath; şablon yükler).
METIN_KOMUTU = "\\text"

_ORTAM = "|".join(DISPLAY_ORTAMLARI)
_BELIRTEC_RE = re.compile(
    r"\\\\"                                     # satır sonu: '\\[2pt]' açılış değildir
    r"|\\begin\{(?P<ham>" + "|".join(HAM_ORTAMLAR) + r")\*?\}"
    r"|\\(?P<yon>begin|end)\{(?P<ortam>" + _ORTAM + r")(?P<yildiz>\*?)\}"
    r"|\\[\[\]]"
    r"|\\[$%]"                                  # kaçışlı işaret
    r"|(?<!\\)%[^\n]*"                          # yorum
    r"|\$\$")
# Display'in kapanış ayracı ve gövde sonunda eklenen metnin ÖNÜNDE kalacak
# kuyruk (boşluk, satır sonu, \label, \tag, \nonumber / \notag).
_KAPANIS_RE = re.compile(r"(?:\\\]|\$\$|\\end\{[A-Za-z]+\*?\})\s*\Z")
_KUYRUK_RE = re.compile(
    r"(?:\s+|\\\\(?:\[[^\]\n]*\])?|\\label\{[^{}]*\}|\\tag\*?\{[^{}]*\}"
    r"|\\nonumber|\\notag)\Z")
_ACILIS_RE = re.compile(
    r"\s*(?:\\\[|\$\$|\\begin\{(?:" + _ORTAM + r")\*?\}(?:\{[^{}]*\})?)")
# Satırları hizalayan iç ortam: ek son SATIRIN sonuna yazılır (ortamın
# dışına yazılan metin bloğun düşey ortasına düşer).
_IC_ORTAM_SONU_RE = re.compile(r"\\end\{(?:aligned|alignedat|split|gathered)\}\Z")
# Komut adına bitişik işaret noktalama değildir: '\right.' görünmez ayraç,
# '\,' '\;' '\:' boşluk komutu.
_KOMUT_ISARETI_RE = re.compile(r"\\(?:[A-Za-z]+)?[.,;:]\Z")
_YORUM_RE = re.compile(r"(?<!\\)%")

# Durum eki → taşıyıcı adın çekimi. Ünlü uyumunun bütün biçimleri ve
# kaynaştırma harfleri (y, n) kapsanır; bütün dizi eşleşmelidir.
TASIYICI_EKLER: Tuple[Tuple["re.Pattern[str]", str], ...] = tuple(
    (re.compile(desen), ad) for desen, ad in (
        (r"[yn]?[ıiuü]", "ifadesini"),
        (r"[yn]?[ae]", "ifadesine"),
        (r"n?[dt][ae]", "ifadesinde"),
        (r"n?[dt][ae]n", "ifadesinden"),
        (r"[yn]?[ıiuü]n", "ifadesinin"),
        (r"y?l[ae]", "ifadesiyle"),
        (r"n?[dt][ae]ki", "ifadesindeki"),
    ))
# Bildirme eki: denklemden sonra tek başına anlam taşımaz.
_BILDIRME_RE = re.compile(r"[dt][ıiuü]r")

_BOSLUK_RE = re.compile(r"[ \t]*(?:\n[ \t]*)*")
# Parçanın başındaki TEK noktalama (üç nokta ve ".5" gibi ondalık değil).
_BAS_NOKTALAMA_RE = re.compile(r"([.,;:])(?![.,;:\d])")
# Kesme işaretli ek: küçük harf dizisi, isteğe bağlı tek noktalama; ardından
# boşluk, kapanış ayracı ya da metin sonu.
_BAS_EK_RE = re.compile(
    r"(?P<isaret>[" + KESME_ISARETLERI + r"])(?P<ek>[a-zçğıöşüâîû]+)"
    r"(?P<nokta>[.,;:](?![.,;:\d]))?(?=[\s)\]}]|\Z)")
_TIRNAK_RE = re.compile(r"[" + KESME_ISARETLERI + r"\"”“]")


def display_bloklari(text: str) -> List[Tuple[int, int]]:
    """*text* içindeki display matematik bloklarının ``(baş, son)`` aralıkları
    (``\\[…\\]``, satır başındaki ``$$…$$``, DISPLAY_ORTAMLARI). Yorum ve ham
    ortam (verbatim …) içi taranmaz; kapanmayan açılış blok sayılmaz."""
    out: List[Tuple[int, int]] = []
    if not text or "\\" not in text and "$$" not in text:
        return out
    open_kind: Optional[str] = None
    open_at = 0
    skip_until = 0
    for m in _BELIRTEC_RE.finditer(text):
        if m.start() < skip_until:
            continue
        tok = m.group(0)
        if m.group("ham"):
            if open_kind is None:
                end = text.find("\\end{" + m.group("ham"), m.end())
                skip_until = len(text) if end < 0 else end
            continue
        if tok[0] == "%" or tok in ("\\\\", "\\$", "\\%"):
            continue
        if open_kind is None:
            if tok == "\\[":
                open_kind, open_at = "\\]", m.start()
            elif m.group("yon") == "begin":
                open_kind = m.group("ortam") + m.group("yildiz")
                open_at = m.start()
            elif tok == "$$":
                line_start = text.rfind("\n", 0, m.start()) + 1
                if not text[line_start:m.start()].strip():
                    open_kind, open_at = "$$", m.start()
        elif (tok == open_kind
              or (m.group("yon") == "end"
                  and m.group("ortam") + m.group("yildiz") == open_kind)):
            out.append((open_at, m.end()))
            open_kind = None
    return out


def display_sonuna_al(display: str, ek: str = "",
                      noktalama: str = "") -> Tuple[str, Optional[str]]:
    """Display matematiğin sonuna *ek* (kesme işaretli Türkçe ek, metin
    kipinde) ve / veya *noktalama* yaz.

    Döner ``(durum, yeni_display)``:

    * ``"moved"`` — yazıldı;
    * ``"replaced"`` — display başka noktalamayla bitiyordu, çevirinin
      noktalaması onun yerine yazıldı;
    * ``"duplicate"`` — yalnız noktalama istendi ve display zaten onunla
      bitiyor (değişmez, yeni metin None);
    * ``"unsupported"`` — kapanış ayracı yok ya da gövde boş (None).

    Yazılan yer: kapanış ayracından ve ``\\label`` / ``\\tag`` / ``\\\\``
    kuyruğundan önce; satır hizalayan iç ortamda (aligned, split …) son
    satırın sonu. Son satır yorumla bitiyorsa metin yeni satıra yazılır.
    """
    form = NOKTALAMA_BICIMI.get(noktalama) if noktalama else ""
    if (not ek and not noktalama) or form is None:
        return "unsupported", None
    close = _KAPANIS_RE.search(display or "")
    if close is None:
        return "unsupported", None
    end = _kuyrugu_soy(display, close.start())
    inner = _IC_ORTAM_SONU_RE.search(display, 0, end)
    if inner is not None:
        end = _kuyrugu_soy(display, inner.start())
    head = display[:end]
    opening = _ACILIS_RE.match(head)
    if not head.strip() or (opening is not None and opening.end() >= len(head)):
        return "unsupported", None
    last_line = head.rsplit("\n", 1)[-1]
    commented = _YORUM_RE.search(last_line) is not None
    sep = "\n" if commented else ""
    existing, cut = "", 0
    if not commented and not _KOMUT_ISARETI_RE.search(head):
        if head.endswith("{:}"):
            existing, cut = ":", 3
        elif head[-1] in NOKTALAMA_BICIMI and not head.endswith(".."):
            existing, cut = head[-1], 1
    if not ek:
        if existing == noktalama:
            return "duplicate", None
        if existing:
            return "replaced", head[:-cut] + form + display[end:]
        return "moved", head + sep + form + display[end:]
    if existing and noktalama:
        status = "moved" if existing == noktalama else "replaced"
        body = head[:-cut] + METIN_KOMUTU + "{" + ek + noktalama + "}"
        return status, body + display[end:]
    if existing:
        # Display'in kendi noktalaması ekten SONRA kalır ("… = y'dir,").
        body = (head[:-cut] + METIN_KOMUTU + "{" + ek + "}"
                + NOKTALAMA_BICIMI[existing])
        return "moved", body + display[end:]
    return "moved", (head + sep + METIN_KOMUTU + "{" + ek + noktalama + "}"
                     + display[end:])


def _kuyrugu_soy(display: str, end: int) -> int:
    while True:
        tail = _KUYRUK_RE.search(display, 0, end)
        if tail is None or tail.start() == end:
            return end
        end = tail.start()


def _acilis_tirnagi(text: str, pos: int) -> bool:
    """*pos*'taki kesme işareti alıntı AÇAN tırnak mı ("'tek cisim' …")?
    Ölçüt: aynı satırda bir sonraki tırnak işareti kapanış konumundadır
    (önünde harf / noktalama, ardında harf yok)."""
    line_end = text.find("\n", pos)
    line = text[pos + 1: len(text) if line_end < 0 else line_end]
    m = _TIRNAK_RE.search(line)
    if m is None:
        return False
    before = line[m.start() - 1: m.start()]
    after = line[m.end(): m.end() + 1]
    return bool(before.strip()) and not after.isalpha()


def bas_parcasi(text: str, pos: int = 0,
                ek_mi: Optional[Callable[[str, int], bool]] = None,
                ) -> Optional[Tuple[str, str, int]]:
    """*text*'in *pos* konumu display'den sonra satır başında KALMAMASI
    gereken bir parçayla mı başlıyor? Döner ``(ek, noktalama, bitiş)`` ya da
    None. *ek*: kesme işaretiyle birlikte ("'tür"); yalnız noktalamada "".

    *ek_mi(metin, konum)*: konumdaki harf dizisi Türkçe çekim eki mi
    (``translator.glued_turkish_suffix``); verilirse ek dizisi olan parça
    tırnak sınamasına girmez."""
    m = _BAS_NOKTALAMA_RE.match(text, pos)
    if m is not None:
        return "", m.group(1), m.end()
    m = _BAS_EK_RE.match(text, pos)
    if m is None:
        return None
    is_suffix = ek_mi is not None and ek_mi(text, m.start("ek"))
    if not is_suffix and _acilis_tirnagi(text, pos):
        return None
    return m.group("isaret") + m.group("ek"), m.group("nokta") or "", m.end()


def tasiyici_ad(ek: str) -> Optional[str]:
    """Kesme işaretli durum ekinin ("'ü", "’nin") taşıyıcı adla yazılışı
    ("ifadesini", "ifadesinin"); bildirme ekinde "" (ek düşer); emin
    olunmayan ek dizisinde None."""
    govde = ek.lstrip(KESME_ISARETLERI)
    if _BILDIRME_RE.fullmatch(govde):
        return ""
    for desen, ad in TASIYICI_EKLER:
        if desen.fullmatch(govde):
            return ad
    return None


def _son_noktalamayi_dusur(display: str,
                           isaretler: str = "".join(NOKTALAMA_BICIMI),
                           ) -> Optional[str]:
    """Display gövdesinin sonundaki tek noktalama (*isaretler*'den biri)
    olmadan display; sonda öyle bir noktalama yoksa None."""
    for isaret in isaretler:
        bicim = NOKTALAMA_BICIMI[isaret]
        # Aynı noktalamayla biten display "duplicate" döner: yer ve biçim
        # çözümlemesi (kuyruk, iç ortam, '\\right.') tek yerde kalır.
        if display_sonuna_al(display, "", isaret)[0] != "duplicate":
            continue
        end = _kuyrugu_soy(display, _KAPANIS_RE.search(display).start())
        inner = _IC_ORTAM_SONU_RE.search(display, 0, end)
        if inner is not None:
            end = _kuyrugu_soy(display, inner.start())
        cut = len(bicim) if display[:end].endswith(bicim) else 1
        return display[:end - cut] + display[end:]
    return None


def display_sonrasi_say(text: str,
                        ek_mi: Optional[Callable[[str, int], bool]] = None,
                        ) -> int:
    """Display'den sonra ekle ya da noktalamayla başlayan satır sayısı
    (ölçüm; hedef 0)."""
    n = 0
    for _start, end in display_bloklari(text or ""):
        p = _BOSLUK_RE.match(text, end).end()
        if bas_parcasi(text, p, ek_mi) is not None:
            n += 1
    return n


def display_sonrasi_onar(text: str,
                         ek_mi: Optional[Callable[[str, int], bool]] = None,
                         ek_tasinsin: bool = True,
                         ) -> Tuple[str, Dict[str, int]]:
    """Display'den sonra satır başında kalan eki taşıyıcı ada çevir
    ("'ü verir" → "ifadesini verir"), noktalamayı display'in sonuna al.
    Döner ``(metin, sayım)``; sayım anahtarları:

    * ``tasiyici`` — taşıyıcı adla yazılan durum eki;
    * ``bildirme`` — düşen bildirme eki ("'dir."; noktalaması display'de);
    * ``ek`` — eski biçimle (metin kipinde) display'e alınan ek;
    * ``noktalama`` — display'e alınan (ya da zaten orada olduğu için
      tekrar yazılmayan) tek başına noktalama;
    * ``noktalama_degisti`` — display'in başka noktalaması çevirininkiyle
      değişti (``ek`` / ``noktalama`` sayımlarına ek olarak);
    * ``kalan`` — alınamayan (kapanışı bulunamayan display) parça.

    *ek_tasinsin* False ise yalnız noktalama taşınır (hedef dil Türkçe
    değilken). Modelin yazdığı sözcüklerin hepsi yerinde kalır.
    """
    counts = {"ek": 0, "tasiyici": 0, "bildirme": 0, "noktalama": 0,
              "noktalama_degisti": 0, "kalan": 0}
    if not text:
        return text, counts
    for start, end in reversed(display_bloklari(text)):
        gap = _BOSLUK_RE.match(text, end)
        p = gap.end()
        found = bas_parcasi(text, p, ek_mi)
        if found is None:
            continue
        ek, punct, stop = found
        if ek and not ek_tasinsin:
            continue
        rest = text[stop:]
        rest = rest[len(rest) - len(rest.lstrip(" \t")):]
        carrier = tasiyici_ad(ek) if ek else None
        if carrier:
            new = _son_noktalamayi_dusur(text[start:end])
            counts["tasiyici"] += 1
            if new is not None:
                counts["noktalama_degisti"] += 1
            sep = " " if rest and rest[0] not in "\n)]}" else ""
            text = (text[:start] + (new if new is not None else text[start:end])
                    + text[end:p] + carrier + punct + sep + rest)
            continue
        if carrier == "" and not punct:
            # Yalnız ek düşer; cümle sürüyorsa ("'dir ve burada …")
            # denklemin sonundaki nokta da.
            new = (_son_noktalamayi_dusur(text[start:end], ".")
                   if rest[:1].islower() else None)
            status = "duplicate" if new is None else "replaced"
        else:
            status, new = display_sonuna_al(
                text[start:end], "" if carrier == "" else ek, punct)
        if status == "unsupported":
            counts["kalan"] += 1
            continue
        counts["bildirme" if carrier == "" else "ek" if ek
               else "noktalama"] += 1
        if status == "replaced":
            counts["noktalama_degisti"] += 1
        between = text[end:p]
        if not rest or rest[0] == "\n":
            between = ""                    # satırda başka şey kalmadı
        text = (text[:start] + (new if new is not None else text[start:end])
                + between + rest)
    return text, counts


__all__ = [
    "DISPLAY_ORTAMLARI", "KESME_ISARETLERI", "NOKTALAMA_BICIMI",
    "TASIYICI_EKLER", "tasiyici_ad",
    "bas_parcasi", "display_bloklari", "display_sonrasi_onar",
    "display_sonrasi_say", "display_sonuna_al",
]
