"""A3 (17 Ekim 2026) — "Yerel model ile çevir" zincirinin LaTeX katmanı.

Kalemler:
  1  Display matematikten sonra kayan parça: çeviride display'in hemen
     ardından gelen noktalama (".", ";", ",", ":") display'in sonuna alınır;
     kesme işaretli ekle başlayan parça ("’ın alanı") display'e boş satırsız
     bitişir (yeni paragraf girintisi yok).
  2  Vurgu kapanışından sonra boşluk kaybı ("\\textit{…}her").
  3  Son bekçi: yer tutucuya benzeyen kalıntı (6 dilde) o parçayı özgün
     diline döndürür ve işaretler.
  4  Yer tutucu biçimi ayarlanabilir (model sınırında tel biçimi).
  5  Bağlam grubu: uzun giriş cümlesi + display + küçük harfle başlayan devam.
  6  Matematik içindeki düzyazı (\\text{…}).

Bütün metinler SENTETİKTİR (ORTAK_KURALLAR 9, KARAR 26): kitap cümlesi
kopyalanmadı; olgunun LaTeX yapısı kendi cümlelerimle kuruldu. Model yok:
MagicMock çevirmen (test altyapısı).
"""
from __future__ import annotations

import re
import zlib
from unittest.mock import MagicMock

from latex_pipeline.config import PipelineConfig
from latex_pipeline.translator import LatexTranslator

# ---------------------------------------------------------------------------
# Sahte model (yalnız test altyapısı)
# ---------------------------------------------------------------------------
_TR = ("çalışma", "değer", "ışık", "yörünge", "şekil", "güneş", "ağırlık",
       "kütle", "hız", "yüzey", "dönüş", "öğrenci", "kuvvet", "enerji",
       "sıcaklık", "basınç", "akış", "düzlem", "eğri", "açı")
# Yer tutucu biçimleri (tel biçimleri dahil, kalem 4): sahte model aynen taşır.
_TOKEN = re.compile(r"(<<[A-Z]+_\d+>>|\[\[[A-Za-z]+_\d+\]\]|@@[A-Za-z]+\d+@@"
                    r"|\{\{\d+\}\}|<ph id=\"\d+\"/>|【\d+】)")
_WORDISH = re.compile(r"[^\W\d_]+(?:_[A-Za-z0-9]+)?")


def _tr_words(text: str) -> str:
    """Sözcük başına kararlı Türkçe sözcük; yer tutucu, sayı, noktalama ve
    LaTeX komut adları aynen kalır."""
    def word(m: re.Match) -> str:
        w = m.group(0)
        if m.start() > 0 and m.string[m.start() - 1] == "\\":
            return w
        if len(w) == 1 or "_" in w:
            return w
        tr = _TR[zlib.crc32(w.lower().encode("utf-8")) % len(_TR)]
        return tr[:1].upper() + tr[1:] if w[:1].isupper() else tr
    return "".join(p if _TOKEN.fullmatch(p) else _WORDISH.sub(word, p)
                   for p in _TOKEN.split(text))


def _mock_lt(batch_fn=None, single_fn=None, source_lang="en",
             calls=None) -> LatexTranslator:
    """MagicMock çevirmenli LatexTranslator; *calls* listesine modele giden
    her metin eklenir."""
    lt = LatexTranslator(
        pipeline_config=PipelineConfig(translate=True, segment_timeout=60),
        mt_engine="hymt-7b", source_lang=source_lang, target_lang="tr",
    )
    sent = calls if calls is not None else []
    b_fn = batch_fn or (lambda texts: [_tr_words(t) for t in texts])
    s_fn = single_fn or (lambda t, *a, **k: _tr_words(t))

    def batch(texts):
        sent.extend(texts)
        return b_fn(texts)

    def single(text, *a, **k):
        sent.append(text)
        return s_fn(text, *a, **k)

    bt = MagicMock()
    bt.translate_batch_protected = batch
    bt.translate_text = single
    lt._translator = bt
    return lt


def _paras(text):
    return [p for p in re.split(r"\n\s*\n", text) if p.strip()]


def _rule_model(rules):
    """*rules*: [(desen, şablon)] — desen modele giden metne tam uyarsa
    şablon (grup adlarıyla) döner; yoksa _tr_words."""
    compiled = [(re.compile(p), t) for p, t in rules]

    def one(text):
        for pat, tmpl in compiled:
            m = pat.fullmatch(text)
            if m:
                return m.expand(tmpl)
        return _tr_words(text)

    return (lambda texts: [one(t) for t in texts],
            lambda t, *a, **k: one(t))


def _run(body, rules, calls=None):
    b, s = _rule_model(rules)
    lt = _mock_lt(batch_fn=b, single_fn=s, calls=calls)
    return lt, lt.translate(body)


EQ_A = "\\[\nx = y + z\n\\]"
EQ_B = "\\[\nu = v\\,w\n\\]"
PH = r"(<<LATEX_\d+>>)"


def _doc(*parts):
    return "\\section{Sums}\n\n" + "\n\n".join(parts) + "\n\n\\section{Next part}\n"


# ===========================================================================
# Kalem 1 — display matematikten sonra kayan noktalama ve ek
# ===========================================================================
class TestDisplaySonrasiKayanParca:
    def test_noktali_virgul_display_sonuna_alinir(self):
        body = _doc("that is,", EQ_A, "where the two parts are defined as follows.")
        lt, out = _run(body, [(
            r"that is, " + PH + r" where the two parts are defined as follows\.",
            r"yani, \1; burada iki parça şöyle tanımlanır.")])
        assert "\\[\nx = y + z;\n\\]" in out, out
        ps = _paras(out)
        assert not any(p.lstrip().startswith((";", ".", ",")) for p in ps), ps
        assert "burada iki parça şöyle tanımlanır." in ps
        # Kaynakta devam paragrafı vardı: paragraf sayısı değişmez.
        assert len(ps) == len(_paras(body))
        assert lt.stats.display_punct_moved == 1

    def test_nokta_display_sonuna_alinir_cumle_ayri_kalir(self):
        body = _doc("that is,", EQ_A, "Some care is needed when the loop runs twice.")
        lt, out = _run(body, [(
            r"that is, " + PH + r" Some care is needed when the loop runs twice\.",
            r"yani, \1. Döngü iki kez dönerse dikkat gerekir.")])
        assert "\\[\nx = y + z.\n\\]" in out, out
        ps = _paras(out)
        assert "Döngü iki kez dönerse dikkat gerekir." in ps
        assert not any(p.lstrip().startswith(".") for p in ps), ps

    def test_yalniz_noktalama_kalan_devam_yuvasi_duser(self):
        """Kaynakta devam paragrafı yok; model display'den sonra yalnız
        nokta koydu: nokta display'e girer, tek başına "." satırı kalmaz."""
        body = _doc("that is,", EQ_A)
        lt, out = _run(body, [(r"that is, " + PH, r"yani, \1.")])
        assert "\\[\nx = y + z.\n\\]" in out, out
        assert "\\]\n." not in out
        assert len(_paras(out)) == len(_paras(body))

    def test_ara_yuvada_kesme_ekli_parca_display_e_bitisir(self):
        body = _doc("As a result, the area of the disk", EQ_A,
                    "can be rewritten as", EQ_B)
        lt, out = _run(body, [(
            r"As a result, the area of the disk " + PH
            + r" can be rewritten as " + PH,
            r"Sonuç olarak, disk \1’ın alanı \2 şeklinde yeniden yazılabilir.")])
        # C1 (2026-11-11, dalga C; okuma bulgusu B-1): "boş satırsız
        # bitişik" ek dizgide yine satır başına düşüyordu; ek artık
        # display'in sonuna metin kipinde alınır, kalan sözcük harfle başlar.
        assert "\\[\nx = y + z\\text{’ın}\n\\]\nalanı" in out, out
        assert not re.search(r"^[ \t]*’", out, re.M), out
        assert EQ_B + "\nşeklinde yeniden yazılabilir." in out
        assert lt.stats.display_suffix_attached == 1
        assert lt.stats.display_suffix_moved == 1

    def test_devam_yuvasinda_kesme_ekli_parca_bitisir(self):
        body = _doc("Recalling that", EQ_A, "the speed stays the same everywhere.")
        lt, out = _run(body, [(
            r"Recalling that " + PH + r" the speed stays the same everywhere\.",
            r"\1’ı hatırlayarak hızın her yerde aynı kaldığı görülür.")])
        # C1 (2026-11-11, B-1): ek display'in sonuna alınır (eskiden satır
        # "’ı hatırlayarak …" diye başlıyordu).
        assert ("\\[\nx = y + z\\text{’ı}\n\\]\nhatırlayarak hızın her yerde "
                "aynı kaldığı görülür.") in out, out

    def test_display_ayni_noktalamayla_bitiyorsa_tekrar_eklenmez(self):
        eq = "\\[\nx = y + z.\n\\]"
        body = _doc("that is,", eq, "Some care is needed when the loop runs twice.")
        lt, out = _run(body, [(
            r"that is, " + PH + r" Some care is needed when the loop runs twice\.",
            r"yani, \1. Döngü iki kez dönerse dikkat gerekir.")])
        assert eq in out and "z.." not in out, out
        assert "Döngü iki kez dönerse dikkat gerekir." in _paras(out)

    def test_display_baska_noktalamayla_bitiyorsa_cevirinin_noktalamasi_yazilir(self):
        """C1 (2026-11-11, dalga C; okuma bulgusu B-1): eskiden modelin
        noktalaması display'e bitişik satırın BAŞINDA kalıyordu ("; burada
        …"; 11 Kasım ölçümünde görüldü). Display'in sonundaki noktalama
        cümlenin noktalamasıdır; cümle artık Türkçe olduğundan çevirinin
        noktalaması yazılır, satır harfle başlar."""
        eq = "\\[\nx = y + z,\n\\]"
        body = _doc("that is,", eq, "where the two parts are defined as follows.")
        lt, out = _run(body, [(
            r"that is, " + PH + r" where the two parts are defined as follows\.",
            r"yani, \1; burada iki parça şöyle tanımlanır.")])
        assert "\\[\nx = y + z;\n\\]\nburada iki parça şöyle tanımlanır." in out, out
        assert lt.stats.display_punct_replaced == 1

    def test_equation_ortaminda_label_oncesine_eklenir(self):
        eq = "\\begin{equation}\nx = y + z\n\\label{eq:sum}\n\\end{equation}"
        body = _doc("that is,", eq, "where the two parts are defined as follows.")
        lt, out = _run(body, [(
            r"that is, " + PH + r" where the two parts are defined as follows\.",
            r"yani, \1, burada iki parça şöyle tanımlanır.")])
        assert "x = y + z,\n\\label{eq:sum}\n\\end{equation}" in out, out

    def test_align_son_satir_sonuna_eklenir(self):
        eq = "\\begin{align*}\na &= b \\\\\nc &= d \\\\\n\\end{align*}"
        body = _doc("that is,", eq, "where both rows hold together.")
        lt, out = _run(body, [(
            r"that is, " + PH + r" where both rows hold together\.",
            r"yani, \1; burada iki satır birlikte geçerlidir.")])
        assert "c &= d; \\\\\n\\end{align*}" in out, out

    def test_iki_nokta_matematikte_bagimsiz_atom_olarak(self):
        """':' matematikte ilişki simgesidir (önüne kalın boşluk girer);
        '{:}' sıradan atomdur."""
        body = _doc("that is,", EQ_A, "where the parts are as follows.")
        lt, out = _run(body, [(
            r"that is, " + PH + r" where the parts are as follows\.",
            r"yani, \1: parçalar şöyledir.")])
        assert "\\[\nx = y + z{:}\n\\]" in out, out

    def test_yorum_satirli_display_de_noktalama_yeni_satira_yazilir(self):
        """C1 (2026-11-11, B-1): son satırı yorumla biten display'de
        noktalama eskiden satır başında kalıyordu; artık display'in içinde
        yorumdan SONRAKİ satıra yazılır (yorum bozulmaz)."""
        eq = "\\[\nx = y + z % toplam\n\\]"
        body = _doc("that is,", eq, "where the two parts are defined as follows.")
        lt, out = _run(body, [(
            r"that is, " + PH + r" where the two parts are defined as follows\.",
            r"yani, \1; burada iki parça şöyle tanımlanır.")])
        assert ("\\[\nx = y + z % toplam\n;\n\\]\nburada iki parça şöyle "
                "tanımlanır.") in out, out

    def test_ucnokta_ve_ondalik_noktalama_sayilmaz(self):
        body = _doc("that is,", EQ_A, "and so on for the next terms.")
        lt, out = _run(body, [(
            r"that is, " + PH + r" and so on for the next terms\.",
            r"yani, \1... ve sonraki terimler için böyle devam eder.")])
        assert "\\[\nx = y + z\n\\]" in out, out
        assert lt.stats.display_punct_moved == 0


# ===========================================================================
# Kalem 2 — vurgu kapanışından sonra boşluk kaybı
# ===========================================================================
class TestVurguSonrasiBosluk:
    def test_kisa_italik_kapanisi_virgul_dusunce_bosluk_konur(self):
        """Kaynakta '}' sonrası ", " vardı; model virgülü düşürüp sonraki
        sözcüğü kabuğa yapıştırdı ("\\textit{…}her")."""
        body = "The sum of the distances from the two \\textit{foci}, is the same everywhere.\n"
        lt, out = _run(body, [(
            r"The sum of the distances from the two " + PH + r"foci" + PH
            + r", is the same everywhere\.",
            r"İki \1odak noktasından\2her birine olan uzaklıkların toplamı aynıdır.")])
        assert "\\textit{odak noktasından} her birine" in out, out

    def test_kisa_italik_kaynakta_bosluk_varsa_geri_konur(self):
        body = "The two \\textit{foci} are fixed points of the curve.\n"
        lt, out = _run(body, [(
            r"The two " + PH + r"foci" + PH + r" are fixed points of the curve\.",
            r"İki \1odak\2noktası eğrinin sabit noktalarıdır.")])
        assert "\\textit{odak} noktası" in out, out

    def test_turkce_ek_kabuga_bitisik_kalir(self):
        body = "The \\textit{book} is on the table now.\n"
        lt, out = _run(body, [(
            r"The " + PH + r"book" + PH + r" is on the table now\.",
            r"\1Kitap\2lar şimdi masada.")])
        assert "\\textit{Kitap}lar şimdi" in out, out

    def test_bulunma_ve_ayrilma_ekleri_bitisik_kalir(self):
        body = "Light leaves the \\textit{focus} and returns to the \\textit{focus} again.\n"
        lt, out = _run(body, [(
            r"Light leaves the " + PH + r"focus" + PH + r" and returns to the "
            + PH + r"focus" + PH + r" again\.",
            r"Işık \1odak\2tan çıkar ve yeniden \3odak\4a döner.")])
        assert "\\textit{odak}tan çıkar" in out and "\\textit{odak}a döner" in out, out

    def test_kaynakta_bitisik_kabuk_bitisik_kalir(self):
        body = "Take the \\textit{n}th term of the series now.\n"
        lt, out = _run(body, [(
            r"Take the " + PH + r"th term of the series now\.",
            r"Serinin \1inci terimini şimdi alın.")])
        assert "\\textit{n}inci" in out, out

    def test_uzun_italik_ogeye_bitisik_ek_ayrilmaz(self):
        body = ("We now apply the \\textit{principle of least action in mechanics} "
                "to the orbit.\n")
        lt, out = _run(body, [(
            r"We now apply the " + PH + r" to the orbit\.",
            r"Şimdi \1ni yörüngeye uygularız.")])
        assert re.search(r"\\textit\{[^{}]+\}ni yörüngeye", out), out

    def test_uzun_italik_ogeden_sonra_sozcuge_bosluk(self):
        body = ("This is called the \\textit{principle of least action in mechanics} "
                "and it holds widely.\n")
        lt, out = _run(body, [(
            r"This is called the " + PH + r" and it holds widely\.",
            r"Buna \1denir ve geniş ölçüde geçerlidir.")])
        assert re.search(r"\\textit\{[^{}]+\} denir", out), out

    def test_formulden_sonra_tipografik_kesme_isareti_bitisik(self):
        """Model tipografik kesme işareti (U+2019) üretirse ek formülden
        ayrılmamalı ("$x$ ’in" basılıyordu)."""
        body = "The value of $x$ is large in this region.\n"
        lt, out = _run(body, [(
            r"The value of " + PH + r" is large in this region\.",
            r"Bu bölgede \1’in değeri büyüktür.")])
        assert "$x$’in değeri" in out, out


# ===========================================================================
# Kalem 3 — son bekçi: yer tutucuya benzeyen kalıntı (6 dil) parçayı özgün
# diline döndürür ve işaretler
# ===========================================================================
import pytest  # noqa: E402

from latex_pipeline.translator import placeholder_remnants  # noqa: E402

_ORIG = "The angle <<LATEX_3>> grows slowly near the edge."


class TestYerTutucuKalintisi:
    @pytest.mark.parametrize("remnant", [
        "[[FORMÜLA_0]]", "[[FÓRMULA_0]]", "[[FORMULE_0]]", "[[ФОРМУЛА_0]]",
        "[[FORMEL 1]]", "[[Formüla_2]]", "[[ 4 ]]", "<<LATEKS_3>>",
        "<<ФОРМУЛА_2>>", "<<FORMÜL 1>>", "«LATEX_3»", "‹‹LATEX_3››",
        "<LATEX_3>", "LATEX_3", "FORMÜLA_0", "ФОРМУЛА_1", "Formüla_0",
        "{{2}}", '<ph id="2"/>', "【2】",
    ])
    def test_kalinti_taninir(self, remnant):
        tr = f"Açı <<LATEX_3>> kenarda {remnant} yavaşça büyür."
        assert sum(placeholder_remnants(tr, _ORIG).values()) == 1, remnant

    @pytest.mark.parametrize("clean", [
        "Açı <<LATEX_3>> kenarda yavaşça büyür.",
        "Açı <<LATEX_3>> <<CMD_0>> kenarda yavaşça büyür.",
        "MAX\\_2 değeri <<LATEX_3>> kenarda büyür.",
        "CO_2 ile <<LATEX_3>> x_1 kenarda büyür.",
        "Söz «alıntı» <<LATEX_3>> kenarda büyür.",
    ])
    def test_temiz_ceviri_kalinti_sayilmaz(self, clean):
        assert not placeholder_remnants(clean, _ORIG + " CO_2 x_1"), clean

    def test_kaynakta_gecen_bicim_kalinti_sayilmaz(self):
        orig = "See item [[7]] and the angle <<LATEX_3>>."
        assert not placeholder_remnants("[[7]] öğesine ve <<LATEX_3>> açısına bakın.", orig)
        # Kaynakta bir tane varken çeviride iki tane: fazlası kalıntı.
        assert sum(placeholder_remnants(
            "[[7]] öğesi [[7]] ve <<LATEX_3>> açısı.", orig).values()) == 1

    def test_islem_sonrasi_parcayi_ozgun_diline_dondurur(self):
        lt = _mock_lt()
        out = lt._post_process_translation(
            "Açı <<LATEX_3>> kenarda [[FÓRMULA_0]] yavaşça büyür.", _ORIG)
        assert out == _ORIG
        assert lt.stats.remnant_reverts == 1

    def test_yer_tutucu_kume_bekcisi_kalintiyi_fazlalik_sayar(self):
        lt = _mock_lt()
        out = lt._revert_on_placeholder_loss(
            "Açı <<LATEX_3>> kenarda ФОРМУЛА_1 yavaşça büyür.", _ORIG)
        assert out == _ORIG
        assert lt.stats.placeholders_extra == 1

    def test_uctan_uca_kalinti_her_denemede_parca_isaretli_ozgun_kalir(self):
        """Model her denemede kalıntı üretir: parça özgün dilde kalır,
        işaretlenir (QC çevrilmemiş satır görür), kalıntı çıktıya geçmez,
        '_' paragrafı matematik kipine düşüremez."""
        body = ("\\section{Edge}\n\nThe angle $\\theta$ grows slowly near the edge.\n\n"
                "Another plain sentence follows here.\n")

        def one(t):
            if "angle" in t:
                return "Açı [[FÓRMULA_0]] kenarda yavaşça büyür."
            return _tr_words(t)
        calls = []
        lt = _mock_lt(batch_fn=lambda ts: [one(t) for t in ts],
                      single_fn=lambda t, *a, **k: one(t), calls=calls)
        out = lt.translate(body)
        assert "FÓRMULA" not in out and "[[" not in out, out
        assert "The angle $\\theta$ grows slowly near the edge." in out
        assert lt.stats.kept_source_segments >= 1
        assert any("angle" in item["kaynak"] for item in lt.stats.kept_source_list)

    def test_paragraf_bekcisi_kalintili_paragrafi_kaynaga_dondurur(self):
        lt = _mock_lt()
        src = "The angle <<LATEX_3>> grows slowly."
        out = lt._guard_remnants("Açı <<LATEX_3>> yavaşça LATEKS_9 büyür.", src)
        assert out == src
        assert lt.stats.kept_source_segments == 1
        assert lt.stats.placeholder_remnant_reverts == 1
        assert lt.stats.kept_source_list[-1]["neden"] == "yer tutucu kalıntısı"
        # Temiz paragraf aynen geçer.
        ok = "Açı <<LATEX_3>> yavaşça büyür."
        assert lt._guard_remnants(ok, src) == ok

    def test_son_govde_bekcisi_alt_cizgiyi_etkisizlestirir(self):
        """Hiçbir bekçinin görmediği kalıntı (gövde sonunda) paragrafı
        matematik kipine düşürmesin: kalıntı aynen görünür (QC görür) ama
        '_' dizgiyi bozmaz."""
        lt = _mock_lt()
        src = "Some text here.\n"
        out = lt._final_remnant_guard("Bir metin [[FORMÜLA_0]] burada.\n", src)
        assert "\\detokenize{[[FORMÜLA_0]]}" in out
        assert lt.stats.placeholder_remnants_final == 1
        assert lt._final_remnant_guard("Temiz metin.\n", src) == "Temiz metin.\n"


# ===========================================================================
# Kalem 5 — bağlam grubu: uzun giriş cümlesi + display + küçük harfli devam
# ===========================================================================
LEAD10 = "The cross product of $\\vec{a}$ with the governing equation of balance gives"
CONT = "where the identity (2.4) was used."
GROUP_RE = (r"The cross product of " + PH + r" with the governing equation of "
            r"balance gives " + PH + r" where the identity " + PH + r" was used\.")
GROUP_TR = r"Denge denkleminin \1 ile vektörel çarpımı şunu verir \2; burada \3 özdeşliği kullanılmıştır."


class TestBaglamGrubuUzunGiris:
    def test_uzun_tek_cumle_giris_kucuk_harfli_devamla_gruplanir(self):
        calls = []
        body = _doc(LEAD10, EQ_A, CONT)
        lt, out = _run(body, [(GROUP_RE, GROUP_TR)], calls=calls)
        assert lt.stats.context_groups == 1, calls
        # Devam paragrafı modele TEK BAŞINA gitmedi (askıda bağlaç).
        assert not any(c.startswith("where the identity") for c in calls), calls
        ps = _paras(out)
        i_a = ps.index("\\[\nx = y + z;\n\\]")
        assert ps[i_a - 1] == "Denge denkleminin $\\vec{a}$ ile vektörel çarpımı şunu verir"
        assert ps[i_a + 1] == "burada (2.4) özdeşliği kullanılmıştır."
        assert len(ps) == len(_paras(body))

    def test_cok_cumleli_paragrafin_son_cumlesi_giris_olur(self):
        calls = []
        head = "The first rule is stated in the previous part."
        body = _doc(head + " " + LEAD10, EQ_A, CONT)
        lt, out = _run(body, [(GROUP_RE, GROUP_TR)], calls=calls)
        assert lt.stats.context_groups == 1, calls
        assert any(re.fullmatch(GROUP_RE, c) for c in calls), calls
        assert head in calls, calls
        ps = _paras(out)
        i_a = ps.index("\\[\nx = y + z;\n\\]")
        # Baş cümlenin çevirisi + boşluk + giriş cümlesinin çevirisi tek paragraf.
        assert ps[i_a - 1] == (_tr_words(head) + " "
                               + "Denge denkleminin $\\vec{a}$ ile vektörel çarpımı şunu verir"), ps
        assert len(ps) == len(_paras(body))

    def test_ilk_yuva_bossa_bas_cumleler_kendi_paragrafinda(self):
        head = "The first rule is stated in the previous part."
        body = _doc(head + " " + LEAD10, EQ_A, CONT)
        lt, out = _run(body, [(GROUP_RE,
                               r"\2 bulunur; burada \3 kullanılmış ve \1 alınmıştır.")])
        ps = _paras(out)
        i_a = [k for k, p in enumerate(ps) if p.startswith("\\[")][0]
        assert ps[i_a - 1] == _tr_words(head), ps
        assert "bulunur" not in ps[i_a - 1]

    def test_buyuk_harfli_devamda_uzun_giris_gruplanmaz(self):
        calls = []
        body = _doc(LEAD10, EQ_A, "Then the next idea starts in this part.")
        lt, out = _run(body, [], calls=calls)
        assert lt.stats.context_groups == 0
        assert "Then the next idea starts in this part." in calls

    def test_sinirdan_uzun_giris_gruplanmaz(self):
        from latex_pipeline.translator import CONTEXT_LEAD_MAX_WORDS
        lead = " ".join(["word"] * (CONTEXT_LEAD_MAX_WORDS + 1))
        body = _doc(lead, EQ_A, CONT)
        lt, out = _run(body, [])
        assert lt.stats.context_groups == 0

    def test_grup_tutmazsa_ilk_paragraf_eskisi_gibi_butun_cevrilir(self):
        """Kayıpsız geri dönüş: bağlamlı çeviri tutmazsa (model display'i
        yutuyor) ilk paragraf baş + giriş cümlesiyle BİRLİKTE eskisi gibi
        çevrilir."""
        calls = []
        head = "The first rule is stated in the previous part."
        first = head + " " + LEAD10
        body = _doc(first, EQ_A, CONT)

        def one(t):
            out = _tr_words(t)
            if "<<LATEX_" in t and "governing" in t and "where" in t:
                out = re.sub(r"<<LATEX_\d+>>", "", out)
            return out
        lt = _mock_lt(batch_fn=lambda ts: [one(t) for t in ts],
                      single_fn=lambda t, *a, **k: one(t), calls=calls)
        out = lt.translate(body)
        assert lt.stats.context_group_fallbacks == 1
        assert any(c.startswith("The first rule") and "governing" in c for c in calls), calls
        assert out.count(EQ_A) == 1


# ===========================================================================
# Kalem 4 — yer tutucu tel biçimi ayarlanabilir (varsayılan değişmez)
# ===========================================================================
from latex_pipeline.translator import (  # noqa: E402
    PLACEHOLDER_WIRE_FORMATS,
    YER_TUTUCU_BICIMI_VARSAYILAN,
    YER_TUTUCU_ORTAM_DEGISKENI,
    _PlaceholderWire,
    decode_placeholder_wire,
    encode_placeholder_wire,
    placeholder_wire_format_name,
)

WIRE_BODY = ("\\section{Orbit}\n\nThe speed $v$ of the body and the radius $r$ "
             "are related by Eq. (2.1) everywhere.\n\nThe \\textit{focus} is fixed "
             "at all times.\n")
WIRE_SAMPLES = [("suslu", "{{1}}"), ("xliff", '<ph id="1"/>'), ("kose", "【1】")]


class TestYerTutucuTelBicimi:
    def test_varsayilan_bicim_latex_ve_kodlama_yok(self, monkeypatch):
        monkeypatch.delenv(YER_TUTUCU_ORTAM_DEGISKENI, raising=False)
        assert YER_TUTUCU_BICIMI_VARSAYILAN == "latex"
        assert PLACEHOLDER_WIRE_FORMATS["latex"] is None
        calls = []
        lt = _mock_lt(calls=calls)
        lt.translate(WIRE_BODY)
        assert any("<<LATEX_" in c for c in calls), calls
        assert not isinstance(lt._translator, _PlaceholderWire)

    @pytest.mark.parametrize("name,sample", WIRE_SAMPLES)
    def test_bicim_model_sinirinda_uygulanir_cikti_ayni(self, name, sample, monkeypatch):
        monkeypatch.delenv(YER_TUTUCU_ORTAM_DEGISKENI, raising=False)
        base = _mock_lt().translate(WIRE_BODY)
        calls = []
        lt = _mock_lt(calls=calls)
        lt.placeholder_format = name
        out = lt.translate(WIRE_BODY)
        sent = [c for c in calls if "speed" in c or "focus" in c]
        assert sent and all("<<LATEX_" not in c and "<<CMD_" not in c for c in sent), sent
        assert any(sample in c for c in sent), sent
        # Sahte model belirteci aynen taşıyor: çıktı varsayılanla BİREBİR.
        assert out == base
        assert isinstance(lt._translator, _PlaceholderWire)

    def test_ortam_degiskeni_bicimi_secer(self, monkeypatch):
        monkeypatch.setenv(YER_TUTUCU_ORTAM_DEGISKENI, "kose")
        calls = []
        lt = _mock_lt(calls=calls)
        lt.translate(WIRE_BODY)
        assert any("【1】" in c for c in calls), calls

    def test_bilinmeyen_bicim_varsayilana_doner(self, monkeypatch):
        monkeypatch.delenv(YER_TUTUCU_ORTAM_DEGISKENI, raising=False)
        assert placeholder_wire_format_name("yok-boyle") == "latex"
        assert placeholder_wire_format_name(" Suslu ") == "suslu"

    def test_kodlama_yerel_numara_ve_geri_donus(self):
        fmt = PLACEHOLDER_WIRE_FORMATS["suslu"]
        enc, table = encode_placeholder_wire(
            "a <<LATEX_41>> b <<CMD_2>> c <<LATEX_41>>", fmt)
        assert enc == "a {{1}} b {{2}} c {{1}}"
        assert decode_placeholder_wire("x {{ 2 }} y {{1}} z {{1}}", fmt, table) == \
            "x <<CMD_2>> y <<LATEX_41>> z <<LATEX_41>>"

    def test_metin_bicimi_zaten_iceriyorsa_kodlanmaz(self):
        fmt = PLACEHOLDER_WIRE_FORMATS["suslu"]
        text = "keep {{1}} as is <<LATEX_3>>"
        assert encode_placeholder_wire(text, fmt) == (text, None)

    def test_tabloda_olmayan_numara_kalinti_parca_ozgun_kalir(self, monkeypatch):
        monkeypatch.delenv(YER_TUTUCU_ORTAM_DEGISKENI, raising=False)
        body = "The speed $v$ of the body is constant everywhere.\n"

        def one(t):
            return "Cismin hızı {{1}} {{7}} her yerde sabittir." if "speed" in t else t
        lt = _mock_lt(batch_fn=lambda ts: [one(t) for t in ts],
                      single_fn=lambda t, *a, **k: one(t))
        lt.placeholder_format = "suslu"
        out = lt.translate(body)
        assert "{{7}}" not in out and "{{" not in out, out
        assert "The speed $v$ of the body is constant everywhere." in out
        assert lt.stats.kept_source_segments >= 1

    def test_bellek_ve_cevapsizlik_anahtari_ayni_kodlamayla(self):
        inner = MagicMock()
        wire = _PlaceholderWire(inner, PLACEHOLDER_WIRE_FORMATS["xliff"])
        wire.memory_commit("a <<LATEX_9>> b")
        inner.memory_commit.assert_called_once_with('a <ph id="1"/> b')
        wire.no_answer_for("c <<CMD_0>>")
        inner.no_answer_for.assert_called_once_with('c <ph id="1"/>')
        wire.kitap_sozlugu = "sözlük"
        assert inner.kitap_sozlugu == "sözlük"

    def test_toplu_yol_kodlar_ve_cozer(self):
        class Core:
            def translate_batch_protected(self, texts):
                return [t.replace("speed", "hız") for t in texts]
        wire = _PlaceholderWire(Core(), PLACEHOLDER_WIRE_FORMATS["kose"])
        assert wire.translate_batch_protected(["speed <<LATEX_5>>", "no ph"]) == \
            ["hız <<LATEX_5>>", "no ph"]
        assert not hasattr(wire, "_translate_batch_hymt")
