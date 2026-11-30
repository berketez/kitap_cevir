"""
Placeholder Manager - Formul ve Kod Koruma Sistemi

Ceviri sirasinda korunmasi gereken icerikleri (formuller, kod bloklari,
ozel karakterler) placeholder ile degistirip, ceviri sonrasi geri koyar.

Kullanim:
    pm = PlaceholderManager()
    protected_text = pm.protect(original_text)
    # ... ceviri yap ...
    final_text = pm.restore(translated_text)
"""

import re
from typing import Dict, List, Tuple, Optional
from dataclasses import dataclass, field
from enum import Enum
import logging

logger = logging.getLogger(__name__)


class PlaceholderType(Enum):
    """Placeholder turleri"""
    FORMULA_INLINE = "formula_inline"      # $...$
    FORMULA_DISPLAY = "formula_display"    # $$...$$ veya \[...\]
    FORMULA_ENV = "formula_env"            # \begin{equation}...\end{equation}
    CODE_INLINE = "code_inline"            # `...`
    CODE_BLOCK = "code_block"              # ```...```
    REFERENCE = "reference"                # Eq. 3.4, Fig. 5, Table 2
    URL = "url"                            # http://... veya https://...
    VARIABLE = "variable"                  # Tek harfli degiskenler: x, y, z
    UNIT = "unit"                          # kg, m/s, N/m^2


@dataclass
class PlaceholderEntry:
    """Bir placeholder kaydi"""
    placeholder: str
    original: str
    ptype: PlaceholderType
    start_pos: int = 0
    end_pos: int = 0


@dataclass
class PlaceholderManager:
    """
    Ceviri sirasinda korunacak icerikleri yonetir.

    Ozellikler:
    - LaTeX formullerini korur ($, $$, \\begin{...})
    - Kod bloklarini korur (`, ```)
    - Referanslari korur (Eq., Fig., Table)
    - URL'leri korur
    - Tek harfli degiskenleri korur (opsiyonel)

    Attributes:
        placeholder_format: Placeholder formati (varsayilan: "{{v{id}}}")
        protect_variables: Tek harfli degiskenleri koru (varsayilan: False)
    """

    placeholder_format: str = "{{{{v{id}}}}}"  # {{v0}}, {{v1}}, ...
    protect_variables: bool = False
    protect_units: bool = True

    # Internal state
    _entries: Dict[str, PlaceholderEntry] = field(default_factory=dict)
    _counter: int = 0
    _original_text: str = ""

    def __post_init__(self):
        self._entries = {}
        self._counter = 0

    def reset(self):
        """State'i sifirla"""
        self._entries = {}
        self._counter = 0
        self._original_text = ""

    def _generate_placeholder(self) -> str:
        """Yeni placeholder olustur"""
        ph = self.placeholder_format.format(id=self._counter)
        self._counter += 1
        return ph

    def _add_entry(self, original: str, ptype: PlaceholderType) -> str:
        """Yeni entry ekle ve placeholder dondur"""
        placeholder = self._generate_placeholder()
        self._entries[placeholder] = PlaceholderEntry(
            placeholder=placeholder,
            original=original,
            ptype=ptype
        )
        return placeholder

    # =========================================================================
    # PATTERN TANIMLARI
    # =========================================================================

    # LaTeX formul pattern'leri
    PATTERNS = {
        # Display math: $$...$$ (cok satirli olabilir)
        'formula_display_double': (
            r'\$\$[\s\S]+?\$\$',
            PlaceholderType.FORMULA_DISPLAY
        ),

        # Display math: \[...\]
        'formula_display_bracket': (
            r'\\\[[\s\S]+?\\\]',
            PlaceholderType.FORMULA_DISPLAY
        ),

        # Inline math: $...$ (tek satir, ic ice $ yok)
        'formula_inline': (
            r'(?<!\$)\$(?!\$)(?:[^$\n]|\\\$)+?\$(?!\$)',
            PlaceholderType.FORMULA_INLINE
        ),

        # LaTeX environments: \begin{equation}...\end{equation}
        'formula_env': (
            r'\\begin\{(equation|align|gather|multline|eqnarray)\*?\}[\s\S]+?\\end\{\1\*?\}',
            PlaceholderType.FORMULA_ENV
        ),

        # Inline code: `...`
        'code_inline': (
            r'`[^`\n]+?`',
            PlaceholderType.CODE_INLINE
        ),

        # Code block: ```...```
        'code_block': (
            r'```[\s\S]+?```',
            PlaceholderType.CODE_BLOCK
        ),

        # References: Eq. 3.4, Fig. 5, Table 2, Chapter 3, Section 2.1
        'reference': (
            r'\b(?:Eq(?:uation)?|Fig(?:ure)?|Table|Chapter|Section|Appendix|Theorem|Lemma|Corollary|Definition|Proposition|Remark|Example|Algorithm)\s*\.?\s*[\d]+(?:\.[\d]+)*(?:\s*[-–]\s*[\d]+(?:\.[\d]+)*)?',
            PlaceholderType.REFERENCE
        ),

        # URLs
        'url': (
            r'https?://[^\s\)\]\}]+',
            PlaceholderType.URL
        ),
    }

    # Birim pattern'leri
    UNIT_PATTERNS = {
        'unit_with_number': (
            # Sayi + birim: 5 kg, 3.14 m/s, 100 N/m^2
            r'\b\d+(?:\.\d+)?\s*(?:kg|g|mg|km|m|cm|mm|nm|μm|s|ms|μs|ns|Hz|kHz|MHz|GHz|N|kN|Pa|kPa|MPa|GPa|J|kJ|MJ|W|kW|MW|V|mV|kV|A|mA|μA|Ω|kΩ|MΩ|F|μF|nF|pF|H|mH|μH|C|K|°C|°F|mol|rad|sr|lm|lx|Bq|Gy|Sv|kat|eV|keV|MeV|GeV|TeV|m/s|m/s²|km/h|rad/s|N/m|N/m²|kg/m³|J/K|W/m²|A/m|V/m|T|Wb|cd|mol/L|g/mol)(?:\^[0-9-]+)?(?:/(?:kg|g|m|cm|s|K|mol)(?:\^[0-9-]+)?)*\b',
            PlaceholderType.UNIT
        ),
    }

    # =========================================================================
    # KORUMA METODLARI
    # =========================================================================

    def protect(self, text: str) -> str:
        """
        Metindeki korunacak icerikleri placeholder ile degistir.

        Args:
            text: Orijinal metin

        Returns:
            Placeholder'li metin
        """
        self.reset()
        self._original_text = text
        result = text

        # Pattern'leri uygula (oncelik sirasina gore)
        # Once buyuk pattern'ler, sonra kucukler
        pattern_order = [
            'code_block',           # ``` once
            'formula_env',          # \begin{} once
            'formula_display_double',  # $$ once
            'formula_display_bracket', # \[ once
            'formula_inline',       # $ sonra
            'code_inline',          # ` sonra
            'reference',            # Eq., Fig. vs
            'url',                  # URL'ler
        ]

        for pattern_name in pattern_order:
            if pattern_name not in self.PATTERNS:
                continue

            pattern, ptype = self.PATTERNS[pattern_name]

            def replacer(match):
                original = match.group(0)
                return self._add_entry(original, ptype)

            result = re.sub(pattern, replacer, result, flags=re.IGNORECASE)

        # Birim koruma (opsiyonel)
        if self.protect_units:
            for pattern_name, (pattern, ptype) in self.UNIT_PATTERNS.items():
                def replacer(match):
                    original = match.group(0)
                    return self._add_entry(original, ptype)

                result = re.sub(pattern, replacer, result)

        logger.debug(f"Korunan element sayisi: {len(self._entries)}")

        return result

    def restore(self, text: str) -> str:
        """
        Placeholder'lari orijinal iceriklerle degistir.

        Args:
            text: Placeholder'li cevrilmis metin

        Returns:
            Restore edilmis metin
        """
        result = text

        # Placeholder'lari geri koy - guclendirilmis regex ile
        for placeholder, entry in self._entries.items():
            # Exact match. Basariliysa varyant asamasi ATLANIR: restore
            # edilen orijinalin icinde 'vN' gecmesi ($v0$ hiz degiskeni)
            # varyant regex'inin az once yerlestirilen icerigi yeniden
            # degistirip cogaltmasina yol aciyordu (#17).
            if placeholder in result:
                result = result.replace(placeholder, entry.original)
                continue

            # Bozulmus placeholder varyantlari icin regex (ceviri sırasında bozulabilir)
            # {{v0}} -> { {v0} }, {{v 0}}, {{ v0 }}, {v0}, vb.
            placeholder_id = re.search(r'v(\d+)', placeholder)
            if placeholder_id:
                vid = placeholder_id.group(1)
                # Olasi bozulma pattern'leri
                variants = [
                    rf'\{{\s*\{{\s*v\s*{vid}\s*\}}\s*\}}',  # {{ v 0 }}
                    rf'\{{\s*v\s*{vid}\s*\}}',              # { v0 }
                    rf'(?<![A-Za-z])v{vid}(?![A-Za-z0-9])',  # v0 (boundary korumali - "version", "Chapter v1" yutulmasin)
                ]
                for variant in variants:
                    # NOT: lambda sart — entry.original replacement-string
                    # olarak yorumlanirsa '\t' TAB'e donusuyor, '\1'
                    # re.error firlatiyordu (#17).
                    result = re.sub(variant, lambda m: entry.original, result)

        return result

    def protect_and_translate(
        self,
        text: str,
        translate_func: callable
    ) -> str:
        """
        Metni koru, cevir ve restore et (tek adimda).

        Args:
            text: Orijinal metin
            translate_func: Ceviri fonksiyonu (str -> str)

        Returns:
            Cevrilmis ve restore edilmis metin
        """
        protected = self.protect(text)
        translated = translate_func(protected)
        restored = self.restore(translated)
        return restored

    # =========================================================================
    # YARDIMCI METODLAR
    # =========================================================================

    def get_entries(self) -> List[PlaceholderEntry]:
        """Tum entry'leri dondur"""
        return list(self._entries.values())

    def get_entries_by_type(self, ptype: PlaceholderType) -> List[PlaceholderEntry]:
        """Belirli turdeki entry'leri dondur"""
        return [e for e in self._entries.values() if e.ptype == ptype]

    def get_stats(self) -> Dict[str, int]:
        """Istatistikleri dondur"""
        stats = {}
        for entry in self._entries.values():
            ptype_name = entry.ptype.value
            stats[ptype_name] = stats.get(ptype_name, 0) + 1
        return stats

    def has_formulas(self) -> bool:
        """Metin formul iceriyor mu?"""
        formula_types = {
            PlaceholderType.FORMULA_INLINE,
            PlaceholderType.FORMULA_DISPLAY,
            PlaceholderType.FORMULA_ENV
        }
        return any(e.ptype in formula_types for e in self._entries.values())

    def has_code(self) -> bool:
        """Metin kod iceriyor mu?"""
        code_types = {
            PlaceholderType.CODE_INLINE,
            PlaceholderType.CODE_BLOCK
        }
        return any(e.ptype in code_types for e in self._entries.values())


# =============================================================================
# OZEL PLACEHOLDER YONETICILERI
# =============================================================================

class TechnicalPlaceholderManager(PlaceholderManager):
    """Teknik kitaplar icin ozellestirilmis placeholder yoneticisi"""

    def __init__(self):
        super().__init__()
        self.protect_variables = False
        self.protect_units = True

        # Ek teknik pattern'ler
        self.PATTERNS['greek_letter'] = (
            r'\\(?:alpha|beta|gamma|delta|epsilon|zeta|eta|theta|iota|kappa|lambda|mu|nu|xi|omicron|pi|rho|sigma|tau|upsilon|phi|chi|psi|omega|Gamma|Delta|Theta|Lambda|Xi|Pi|Sigma|Upsilon|Phi|Psi|Omega)\b',
            PlaceholderType.FORMULA_INLINE
        )


class CodePlaceholderManager(PlaceholderManager):
    """Programlama kitaplari icin ozellestirilmis placeholder yoneticisi"""

    def __init__(self):
        super().__init__()

        # Ek kod pattern'leri
        self.PATTERNS['function_call'] = (
            r'\b[a-zA-Z_][a-zA-Z0-9_]*\s*\([^)]*\)',
            PlaceholderType.CODE_INLINE
        )


# =============================================================================
# B1 (2026-11-11): ÇEKİRDEK KÖŞELİ BELİRTEÇLERİ — genel geri yükleme
# =============================================================================
# core.translator metni modele vermeden önce formül, birim, LaTeX referansı ve
# sayfa ayracını [[FORMULA_n]] / [[UNIT_n]] / [[REF_n]] / [[PGREF_n]] ile
# değiştirir. Model belirtecin ADINI çevirebilir ("[[FÓRMULA_0]]",
# "[[FORMULE_0]]", "[[FORMEL 0]]", "[[ФОРМУЛА_0]]", "[[BİRİM_0]]",
# "[[UNIDAD_0]]"), ayraçları değiştirebilir ("[FORMULA_0]", "【FORMULA_0】"),
# araya boşluk sokabilir, rakamı alt simgeye çevirebilir. Eskiden yalnız
# Türkçe yazılışlar onarılıyordu; öteki dillerdeki biçim gövdeye sızıyor ya
# da üst katmanda parçayı özgün dilde bıraktırıyordu.
#
# Kural (modelden bağımsız, tahminsiz): aday belirtecin adı aile tablosunda
# tanınıyorsa o ailenin, tanınmıyorsa numarası tek bir ailede EKSİK kalan
# belirtece uyuyorsa onun kanonik biçimine yazılır. Numara listede yoksa
# (uydurma) dokunulmaz: üst katman karar verir.
BRACKET_FAMILY_NAMES: Dict[str, frozenset] = {
    # Aksansız küçük harf; Kiril adlar yazı çevirisiyle (bkz. _family_keys).
    "FORMULA": frozenset({
        "formula", "formul", "formule", "formel", "formular", "formulu",
        "equation", "denklem", "gleichung", "ecuacion", "equazione",
        "uravnenie", "math", "matematik",
    }),
    "UNIT": frozenset({
        "unit", "units", "birim", "einheit", "unite", "unidad", "unita",
        "edinitsa", "edinica", "ed",
    }),
    "REF": frozenset({
        "ref", "reference", "referans", "referenz", "referencia",
        "riferimento", "ssylka", "atif", "kaynak",
    }),
    "PGREF": frozenset({
        "pgref", "pageref", "sayfaref", "sfref", "seitenref", "stranitsa",
    }),
}
_BRACKET_CYR_TRANSLIT = str.maketrans({
    "а": "a", "б": "b", "в": "v", "г": "g", "д": "d", "е": "e", "ё": "e",
    "ж": "zh", "з": "z", "и": "i", "й": "i", "к": "k", "л": "l", "м": "m",
    "н": "n", "о": "o", "п": "p", "р": "r", "с": "s", "т": "t", "у": "u",
    "ф": "f", "х": "h", "ц": "ts", "ч": "ch", "ш": "sh", "щ": "sh",
    "ъ": "", "ы": "y", "ь": "", "э": "e", "ю": "yu", "я": "ya",
})
_BRACKET_CYR_LOOKALIKE = str.maketrans({
    "а": "a", "в": "b", "е": "e", "к": "k", "м": "m", "н": "h", "о": "o",
    "р": "p", "с": "c", "т": "t", "у": "y", "х": "x",
})
_BRACKET_DIGITS = "0-9₀-₉⁰¹²³⁴-⁹０-９"
_BRACKET_DIGIT_MAP = str.maketrans(
    "₀₁₂₃₄₅₆₇₈₉⁰¹²³⁴⁵⁶⁷⁸⁹０１２３４５６７８９",
    "012345678901234567890123456789")
# Aday: [[ ad (ayırıcı) rakam ]] — açılış / kapanış çift ya da tek köşeli,
# tam genişlik ya da CJK köşeli olabilir; ad her alfabeden 2–14 harf.
BRACKET_TOKEN_CANDIDATE_RE = re.compile(
    r"(?P<open>\[\s*\[|［\s*［|【\s*【|【|\[)\s*"
    r"(?P<name>[^\W\d_]{2,14})"
    r"(?:\\?_|[\s\-–.:#]){0,3}"
    r"(?P<no>[" + _BRACKET_DIGITS + r"]{1,5})"
    r"\s*(?:\]\s*\]|］\s*］|】\s*】|】|\])")
_BRACKET_CANONICAL_RE = re.compile(r"\[\[(FORMULA|UNIT|REF|PGREF)_(\d+)\]\]")


def _family_keys(name: str) -> Tuple[str, str]:
    """Adın aksansız küçük harf iki Latin biçimi (yazı çevirisi, ikiz harf)."""
    import unicodedata
    folded = unicodedata.normalize("NFD", name.casefold())
    folded = "".join(c for c in folded if not unicodedata.combining(c))
    folded = folded.replace("ı", "i")
    return (folded.translate(_BRACKET_CYR_TRANSLIT),
            folded.translate(_BRACKET_CYR_LOOKALIKE))


def bracket_family(name: str) -> Optional[str]:
    """Belirteç adının ailesi ("FÓRMULA" → "FORMULA", "БИРИМ"… ) ya da None."""
    keys = _family_keys(name)
    for family, names in BRACKET_FAMILY_NAMES.items():
        if any(k in names or k == family.lower() for k in keys):
            return family
    return None


def canonicalize_bracket_tokens(text: str, counts: Dict[str, int]) -> Tuple[str, int]:
    """Bozulmuş çekirdek belirteçlerini kanonik ``[[AİLE_n]]`` biçimine yaz.

    *counts*: aile → korunan öğe sayısı (``{"FORMULA": 2, "UNIT": 1}``).
    Döner ``(metin, onarılan_sayısı)``. Yalnız ``n < counts[aile]`` olan ve
    kanonik biçimi metinde EKSİK kalan belirteç onarılır (aynı belirteç iki
    kez üretilmez).
    """
    if not text or "[" not in text and "【" not in text and "［" not in text:
        return text, 0
    if not any(counts.values()):
        return text, 0
    present = set(m.group(0) for m in _BRACKET_CANONICAL_RE.finditer(text))
    fixed = 0

    def _fix(m: "re.Match[str]") -> str:
        nonlocal fixed
        whole = m.group(0)
        if _BRACKET_CANONICAL_RE.fullmatch(whole):
            return whole
        no = m.group("no").translate(_BRACKET_DIGIT_MAP)
        if not no.isdigit():
            return whole
        idx = int(no)
        family = bracket_family(m.group("name"))
        if family is None:
            # Ad tanınmadı: yalnız ÇİFT ayraçlı biçimde (düzyazıda geçmez;
            # tek köşeli "[Tablo 1]" meşru metindir) ve numara TEK bir
            # ailede eksik belirtece uyuyorsa o.
            if len(m.group("open").replace(" ", "")) < 2:
                return whole
            cands = [f for f, c in counts.items()
                     if idx < c and "[[%s_%d]]" % (f, idx) not in present]
            if len(cands) != 1:
                return whole
            family = cands[0]
        token = "[[%s_%d]]" % (family, idx)
        if idx >= counts.get(family, 0) or token in present:
            return whole
        present.add(token)
        fixed += 1
        return token

    return BRACKET_TOKEN_CANDIDATE_RE.sub(_fix, text), fixed


def bracket_token_problems(text: str, counts: Dict[str, int]) -> Tuple[List[str], List[str]]:
    """Geri yükleme ÖNCESİ denetim: ``(kayıp, sızan)``.

    kayıp: korunan ama metinde bulunmayan kanonik belirteçler (model yuttu —
    içerik geri yazılamaz). sızan: hiçbir korunan öğeye karşılık gelmeyen
    aile adlı belirteç adayları (uydurma numara; geri yüklemeden sonra
    gövdede kalırdı). İkisi de boşsa geri yükleme kayıpsızdır.
    """
    lost: List[str] = []
    for family, count in counts.items():
        for i in range(count):
            token = "[[%s_%d]]" % (family, i)
            if token not in text:
                lost.append(token)
    leaked: List[str] = []
    for m in BRACKET_TOKEN_CANDIDATE_RE.finditer(text or ""):
        family = bracket_family(m.group("name"))
        if family is None:
            continue
        no = m.group("no").translate(_BRACKET_DIGIT_MAP)
        canonical = _BRACKET_CANONICAL_RE.fullmatch(m.group(0))
        if (not no.isdigit() or int(no) >= counts.get(family, 0)
                or canonical is None):
            leaked.append(m.group(0))
    return lost, leaked


# =============================================================================
# TEST VE DEMO
# =============================================================================

if __name__ == "__main__":
    logging.basicConfig(level=logging.DEBUG)

    # Test metni (teknik kitaptan ornek)
    test_text = """
    Residual networks (ResNets) appeared in the work of He et al. (2015).
    The gradient $\\partial L / \\partial \\theta$ can become very small.

    Consider the following equation:
    $$
    y = f(x) + x
    $$

    This is known as Eq. 3.1 and is fundamental to understanding ResNets.
    The learning rate is typically set to 0.001 or 1e-3.

    See Figure 5.2 for the architecture diagram.
    The model processes data at 100 MB/s with 32 GB memory.

    Example code:
    ```python
    def forward(x):
        return self.layer(x) + x
    ```

    For inline code, use `model.train()` to enable training mode.

    Reference: https://arxiv.org/abs/1512.03385
    """

    print("=" * 60)
    print("Placeholder Manager Test")
    print("=" * 60)

    pm = PlaceholderManager()

    print("\n[ORIJINAL METIN]")
    print(test_text[:200] + "...")

    protected = pm.protect(test_text)

    print("\n[KORUNAN METIN]")
    print(protected[:200] + "...")

    print("\n[ISTATISTIKLER]")
    for ptype, count in pm.get_stats().items():
        print(f"  {ptype}: {count}")

    print("\n[KORUNAN ICERIKLER]")
    for entry in pm.get_entries()[:5]:
        print(f"  {entry.placeholder} -> {entry.original[:50]}...")

    # Simule ceviri (sadece buyuk harfe cevir)
    def fake_translate(text):
        # Placeholder'lari atla, gerisi buyuk harf
        import re
        def upper_non_placeholder(match):
            return match.group(0)

        result = text.upper()
        # Placeholder'lari geri koy (kucuk harfle kalmisti)
        for ph in pm._entries.keys():
            result = result.replace(ph.upper(), ph)
        return result

    translated = fake_translate(protected)
    restored = pm.restore(translated)

    print("\n[RESTORE EDILMIS METIN]")
    print(restored[:300] + "...")

    print("\n" + "=" * 60)
    print("Test tamamlandi!")
