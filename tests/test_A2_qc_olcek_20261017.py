"""Kulvar A2 (17 Ekim 2026): QC puanının uzunluk ölçeği, bütünlük tavanları,
29a hizalama doğrulaması ve kör noktalar (kaynak dilde kalan öbek, yer
tutucu kalıntısı, Türkçe yüzde yazımı).

Bütün metinler SENTETİKTİR (kitap metni kopyalanmadı).
"""
from __future__ import annotations

import pytest

from latex_pipeline import qc_engine as qe
from latex_pipeline.qc_engine import QCEngine, QCReport, parse_qc_report_summary


# ---------------------------------------------------------------------------
# Sentetik belge üreticileri
# ---------------------------------------------------------------------------

_TR_KALIP = ("Deney {i} kapsamında ölçülen sıcaklık değerleri dikkatle "
             "kaydedildi ve önceki gözlemlerle karşılaştırıldı; sonuçlar "
             "ölçüm düzeneğinin {i} numaralı ayarında kararlı kaldı.")
_EN_KALIP = ("In experiment {i} the measured temperature values were recorded "
             "carefully and compared with earlier observations; the results "
             "remained stable at setting {i} of the measuring apparatus.")


def _belge(n: int, ingilizce=frozenset(), ek_tr=None):
    """n paragraflık hizalı kaynak/çeviri çifti. *ingilizce* içindeki
    paragraflar çeviride kaynak dilde kalır; *ek_tr* {i: metin} paragrafın
    sonuna eklenir."""
    ek_tr = ek_tr or {}
    en = "\n\n".join(_EN_KALIP.format(i=i) for i in range(1, n + 1))
    tr_par = []
    for i in range(1, n + 1):
        p = _EN_KALIP.format(i=i) if i in ingilizce else _TR_KALIP.format(i=i)
        if i in ek_tr:
            p = p + " " + ek_tr[i]
        tr_par.append(p)
    return "\n\n".join(tr_par), en


def _kaynak_soz(en: str) -> int:
    return QCEngine()._source_context(en).word_count


def _uzun_n(kat: int = 4) -> int:
    """Kaynak sözcüğü referans uzunluğun ~*kat* katı olan paragraf sayısı."""
    per = _kaynak_soz(_EN_KALIP.format(i=1))
    return max(10, (kat * qe.SCORE_REFERENCE_WORDS) // per + 1)


def _dusum(issues, olcekli=None):
    tot = 0.0
    for i in issues:
        if olcekli is None or olcekli(i):
            tot += qe.SCORE_DEDUCTION[i.severity]
    return tot


# ---------------------------------------------------------------------------
# Kalem 1: uzunluk ölçeği
# ---------------------------------------------------------------------------

class TestUzunlukOlcegi:
    def test_kisa_belgede_puan_eski_formulle_ayni(self):
        tr, en = _belge(3, ek_tr={2: "Bu cümlede **kalın** artığı var."})
        rep = QCEngine().analyze(tr, en)
        eski = max(0.0, 100.0 - _dusum(rep.issues))
        assert rep.issues, "sentetik belgede en az bir bulgu beklenir"
        assert rep.length_scale == 1.0
        assert rep.raw_score == eski
        assert rep.score == eski

    def test_eski_formul_agirliklari_degismedi(self):
        assert qe.SCORE_DEDUCTION == {"critical": 15.0, "high": 8.0,
                                      "medium": 3.0, "low": 1.0}

    def test_uzun_belgede_dusumler_orantili_kuculur(self):
        n = _uzun_n()
        ek = {k: "Bu cümlede **kalın** artığı var." for k in (5, n // 2)}
        tr, en = _belge(n, ek_tr=ek)
        rep = QCEngine().analyze(tr, en)
        L = _kaynak_soz(en)
        assert rep.length_words == L
        f = qe.SCORE_REFERENCE_WORDS / L
        assert rep.length_scale == pytest.approx(f)
        assert rep.issues
        # Ölçeklenmeyen bulgu yok: puan = 100 - f * D
        assert not any(qe._is_unscaled_issue(i) for i in rep.issues)
        assert rep.raw_score == max(0.0, 100.0 - _dusum(rep.issues))
        assert rep.score == pytest.approx(100.0 - f * _dusum(rep.issues))
        assert rep.score > rep.raw_score

    def test_bulgu_listesi_olcekten_etkilenmez(self):
        n = _uzun_n()
        tr, en = _belge(n, ek_tr={7: "Bu cümlede **kalın** artığı var."})
        a = QCEngine().analyze(tr, en)
        b = QCEngine().analyze(tr, en)
        assert [(i.check_name, i.severity, i.line_num) for i in a.issues] == \
            [(i.check_name, i.severity, i.line_num) for i in b.issues]
        assert a.raw_score == max(0.0, 100.0 - _dusum(a.issues))

    def test_kaynak_yoksa_ceviri_uzunlugu_kullanilir(self):
        n = _uzun_n()
        tr, _en = _belge(n)
        rep = QCEngine().analyze(tr, "")
        assert rep.length_words > qe.SCORE_REFERENCE_WORDS
        assert rep.length_scale < 1.0

    def test_yer_tutucu_kalintisi_olceklenmez(self):
        n = _uzun_n()
        tr, en = _belge(n, ek_tr={9: "Sonuç [[FORMULA_3]] ile verilir."})
        rep = QCEngine().analyze(tr, en)
        ph = [i for i in rep.issues if i.check_name == "placeholder_orphans"]
        assert ph and all(qe._is_unscaled_issue(i) for i in ph)
        # Yer tutucunun düşümü tam uygulanır.
        assert rep.score <= 100.0 - _dusum(ph) + 1e-9

    def test_yarisi_cevrilmemis_bolum_esigi_gecemez(self):
        # Uzun belgede ardışık paragrafların ~%10'u kaynak dilde (bir
        # bölümün yarısı): ölçekli düşüm küçük kalsa da tavan düşürür.
        n = _uzun_n()
        bas = n // 3
        ing = frozenset(range(bas, bas + max(3, n // 10)))
        tr, en = _belge(n, ingilizce=ing)
        rep = QCEngine().analyze(tr, en)
        assert rep.untranslated_share > 0.05
        assert rep.score < 90.0
        assert rep.score_ceiling is not None
        assert rep.score == pytest.approx(rep.score_ceiling)

    def test_tek_cevrilmemis_paragraf_uzun_belgede_tavana_takilmaz(self):
        # Kitap boyu (~40 referans uzunluğu): tek paragraf payı binde birkaç.
        n = _uzun_n(40)
        tr, en = _belge(n, ingilizce=frozenset({n // 2}))
        rep = QCEngine().analyze(tr, en)
        assert 0 < rep.untranslated_share < 0.01
        assert rep.score_ceiling is None or rep.score_ceiling >= 90.0

    def test_ozet_ham_ve_olcekli_puani_birlikte_yazar(self, capsys):
        n = _uzun_n()
        tr, en = _belge(n, ek_tr={5: "Bu cümlede **kalın** artığı var."})
        rep = QCEngine().analyze(tr, en)
        rep.print_summary()
        out = capsys.readouterr().out
        parsed = parse_qc_report_summary(out)
        assert parsed["score"] == pytest.approx(round(rep.score), abs=0.5)
        assert "Ham puan" in out
        assert f"{rep.raw_score:.0f}/100" in out


# ---------------------------------------------------------------------------
# Kalibrasyon için 29a: küresel paragraf hizalaması (yalnız bulgu düşürür)
# ---------------------------------------------------------------------------

def _p(n: int, ch: str = "a") -> str:
    """n karakterlik sentetik paragraf (yalnız uzunluk önemli)."""
    return ch * (n - 1) + "."


def _p29a(tr: str, en: str):
    rep = QCEngine().analyze(tr, en)
    return [i for i in rep.issues
            if i.check_name == "hallucination" and "paragraph" in i.message]


# Kaynakta çevirmenin sildiği yalnız numaralı bölüm başlıkları var
# ("Chapter N"); çeviride yoklar. Paragraf boyları çok farklı: yerel yürüyüş
# bir kayınca her çift "bilgi kaybı"/"şişkinlik" görünür.
_BOYLAR_1 = [400, 100, 500, 90, 450]
_BOYLAR_2 = [380, 110, 520, 95, 470]


def _kayan_belge(tr_degis=None):
    en = (["\\chapter{Chapter 1}", "\\chapter{Ilk}"]
          + [_p(n) for n in _BOYLAR_1]
          + ["\\chapter{Chapter 2}", "\\chapter{Ikinci}"]
          + [_p(n) for n in _BOYLAR_2])
    tr = (["\\chapter{Birinci}"] + [_p(n, "b") for n in _BOYLAR_1]
          + ["\\chapter{İkinci}"] + [_p(n, "b") for n in _BOYLAR_2])
    for k, v in (tr_degis or {}).items():
        tr[k] = v
    return "\n\n".join(tr), "\n\n".join(en)


class TestHizalamaDogrulamasi:
    def test_silinen_numarali_baslik_zincirleme_bulgu_uretmez(self):
        tr, en = _kayan_belge()
        assert _p29a(tr, en) == []

    def test_kaymis_belgede_gercek_kayip_yakalanir(self):
        # TR'de 5. paragraf (450 -> 40) kesilmiş: gerçek kayıp.
        tr, en = _kayan_belge({5: _p(40, "b")})
        found = _p29a(tr, en)
        assert len(found) == 1, [i.message for i in found]
        assert "Information loss" in found[0].message

    def test_kaymis_belgede_gercek_siskinlik_yakalanir(self):
        # Şişkinlik komşu paragrafların birleşmesiyle açıklanamayacak boyda
        # (yürüyüşün birleşme hipotezi 1-3 komşuya kadar bakar).
        tr, en = _kayan_belge({8: _p(110 * 15, "b")})
        found = _p29a(tr, en)
        assert len(found) == 1, [i.message for i in found]
        assert "hallucination/repetition" in found[0].message

    def test_hizalama_bandi_buyuk_belgede_hizli(self):
        import time
        boy = [400, 100, 500, 90, 450, 60, 300]
        en, tr = [], []
        for k in range(150):                      # ~1200 paragraf
            en.append("\\chapter{Chapter %d}" % k)
            en += [_p(n) for n in boy]
            tr += [_p(n, "b") for n in boy]
        t = time.time()
        assert _p29a("\n\n".join(tr), "\n\n".join(en)) == []
        assert time.time() - t < 10.0


# ---------------------------------------------------------------------------
# Kalibrasyon için: bağlantısız "Soyadı Baş harf (Yıl)" künyesi
# ---------------------------------------------------------------------------

_TR_GOVDE = ("Bu bölümde sayma yöntemlerinin temel özellikleri ayrıntılı "
             "biçimde ele alınmaktadır ve örneklerle açıklanmaktadır.")


def _untranslated(tr: str):
    rep = QCEngine().analyze(tr, "")
    return [i for i in rep.issues if i.check_name == "untranslated"]


class TestKunyeSatiri:
    @pytest.mark.parametrize("kunye", [
        "Doe JQ, Roe AB (2011) A practical survey of counting methods and "
        "their limits for small samples. Example Press, Springfield",
        "\\item Poe CD, de Moe EF, Lo Y-F (2019) Reachability problems for "
        "simple counting machines in noisy environments. Inf Proc Lett 1:1-9.",
        "Zed K (2018). The careful counter: what you need to know to make "
        "counts work for you. Example Books, Springfield",
        "\\item Vale AB Jr, van der Berg CD (2018 Nov 3) Long-term effects of "
        "counting programs on small towns. J Count Stud 12(3):45-67",
        "\\item Counting Machines: A Very Short Tour (Jane Roe, Example "
        "Press, 2016)",
    ])
    def test_yazar_bas_harf_yil_kunyesi_cevrilmemis_sayilmaz(self, kunye):
        tr = _TR_GOVDE + "\n\n" + kunye + "\n\n" + _TR_GOVDE
        assert _untranslated(tr) == []

    def test_tek_virgullu_atifli_ingilizce_madde_hala_yakalanir(self):
        madde = ("\\item This result was shown by earlier counting studies "
                 "on very large samples (Roe, 2016).")
        tr = _TR_GOVDE + "\n\n" + madde + "\n\n" + _TR_GOVDE
        assert len(_untranslated(tr)) == 1

    def test_duzyazi_yazar_yil_cumlesi_hala_yakalanir(self):
        cumle = ("Smith and Jones (2019) showed that the counting method "
                 "fails when the sample is small and the measurements are "
                 "noisy, which motivates the corrections described here.")
        tr = _TR_GOVDE + "\n\n" + cumle + "\n\n" + _TR_GOVDE
        assert len(_untranslated(tr)) == 1


# ---------------------------------------------------------------------------
# Kalem 4: yer tutucu kalıntısının genel deseni
# ---------------------------------------------------------------------------

def _yt(tr_cumle: str):
    tr = _TR_GOVDE + "\n\n" + tr_cumle + "\n\n" + _TR_GOVDE
    rep = QCEngine().analyze(tr, "")
    return [i for i in rep.issues if i.check_name in (
        "placeholder_orphans", "stash_placeholder_orphan")]


class TestYerTutucuKalintisi:
    @pytest.mark.parametrize("kalinti", [
        "FORMÜLA_0",            # ayraçsız, Türkçeleşmiş ad
        "ФОРМУЛА_2",            # Rusça ad
        "FORMEL_2",             # Almanca ad
        "[[ FÓRMULA 1 ]]",      # boşluklu, İspanyolca ad
        "[[formül 2]]",         # küçük harfli Türkçe ad
        "«FORMULE_4»",          # açılı tırnak, Fransızca ad
        "<<FORMÜL_3>>",         # açılı ayraç, ASCII dışı ad
        "<< EINHEIT 5 >>",      # boşluklu açılı ayraç
        "[UNITÀ_1]",            # tek köşeli ayraç
    ])
    def test_bozuk_yer_tutucu_yakalanir(self, kalinti):
        cumle = f"Elde edilen değer {kalinti} ile karşılaştırılarak doğrulandı."
        found = _yt(cumle)
        assert len(found) == 1, (kalinti, [i.message for i in found])
        assert found[0].severity in ("high", "critical")
        assert kalinti.strip() in found[0].message

    @pytest.mark.parametrize("temiz", [
        "Salgın COVID-19 döneminde ISO 9001 belgesi yenilendi.",
        "Tepkimede $CO_2$ ve $NH_3$ oluşur; $\\mathrm{ABC}_1$ sabittir.",
        "Formula 1 yarışlarında aerodinamik çok önemlidir.",
        "Şekil~\\ref{FIG_1} ve \\texttt{MAX_ITER_100} ayarı incelendi.",
        "Değer %37 oranında arttı ve BÖLÜM 3 bunu tartışır.",
        "Girdi x = [nabız, sıcaklık, SPO_2, prokalsitonin] vektörüdür.",
    ])
    def test_mesru_buyuk_harfli_dizgi_yer_tutucu_sayilmaz(self, temiz):
        assert _yt(temiz) == []

    def test_kanonik_bicim_tek_bulgu_uretir(self):
        # [[FORMULA_3]] eski desenle yakalanıyordu; yeni desen ikinci kez
        # saymaz.
        found = _yt("Sonuç [[FORMULA_3]] ile verilir.")
        assert len(found) == 1


# ---------------------------------------------------------------------------
# Kalem 5: Türkçe yüzde yazımı ("37 %" -> "%37")
# ---------------------------------------------------------------------------

def _yuzde(tr_cumle: str):
    tr = _TR_GOVDE + "\n\n" + tr_cumle + "\n\n" + _TR_GOVDE
    rep = QCEngine().analyze(tr, "")
    return [i for i in rep.issues if i.check_name == "turkish_naturalness"
            and "yüzde" in i.message]


class TestTurkceYuzde:
    @pytest.mark.parametrize("cumle, parca", [
        ("Sıcaklık farkı yaklaşık 37 \\% seviyesine düştü.", "37 \\%"),
        ("Verim 37\\% oldu.", "37\\%"),
        ("Kayıp 37,5~\\% kadardı.", "37,5~\\%"),
        ("Oran 10-20 \\% aralığında kaldı.", "10-20 \\%"),
    ])
    def test_sayidan_sonra_yuzde_isareti_dusuk_bulgu(self, cumle, parca):
        found = _yuzde(cumle)
        assert len(found) == 1, [i.message for i in found]
        assert found[0].severity == "low"
        assert parca in found[0].message
        assert "\\%" + parca.split("~")[0].split(" ")[0].rstrip("\\%") \
            in found[0].message

    @pytest.mark.parametrize("cumle", [
        "Verim \\%37 oldu ve kayıp \\%10-20 aralığında kaldı.",
        "Verim yüzde 37 oldu.",
        "Bağıntı $p = 37\\%$ biçimindedir.",
        "\\texttt{oran = 37\\%} satırı kodda kalır.",
    ])
    def test_turkce_yazim_ve_matematik_bulgu_degil(self, cumle):
        assert _yuzde(cumle) == []

    def test_satirda_birden_cok_yuzde_tek_bulgu(self):
        found = _yuzde("Önce 37 \\% sonra 5 \\% seviyesine indi.")
        assert len(found) == 1
        assert "2" in found[0].message


# ---------------------------------------------------------------------------
# Kalem 3: Türkçe cümle içinde kaynak dilde kalmış öbek
# ---------------------------------------------------------------------------

def _obek(tr_cumle: str, kaynak: str, sozluk=None):
    eng = QCEngine(kitap_sozlugu=sozluk, tutarlilik_denetimi=False)
    tr = _TR_GOVDE + "\n\n" + tr_cumle + "\n\n" + _TR_GOVDE
    rep = eng.analyze(tr, kaynak)
    return [i for i in rep.issues if i.check_name == "mixed_language_line"
            and "öbek" in i.message]


_DE_KAYNAK = (
    "Die Wärme fließt immer vom wärmeren zum kälteren Körper, und dieser "
    "Vorgang wird in diesem Kapitel ausführlich behandelt.\n\n"
    "Gl. (1.3) legt eine Analogie zum Ohm'schen Gesetz nahe, wenn man die "
    "Temperaturdifferenz an die Stelle der Spannung setzt.\n\n"
    "Werkstoff & ρ in kg/$m^{3}$ & λ in W/(m K) \\\\\n\n"
    "Für die Kugel ergibt sich nach (2.1) die Biot-Zahl Bi ≈ 0,003, also "
    "ist das einfache Modell hier anwendbar.\n\n"
    "Das Institut für Physik hat die Messungen in situ durchgeführt.\n\n"
    "Der Wert sinkt auf etwa 37 % ab, wie Müller et al. zeigen.\n")

_EN_KAYNAK = (
    "The heat always flows from the warmer to the colder body, and this "
    "process is described in detail in this chapter.\n\n"
    "Then Q is the point on the circle with the same abscissa value as P.\n\n"
    "Here the loss function is minimized with respect to the weights.\n\n"
    "The samples were measured in situ, as Roe et al. reported.\n")

_RU_KAYNAK = (
    "Теплота всегда переходит от более нагретого тела к менее нагретому, "
    "и этот процесс подробно описан в данной главе.\n\n"
    "Это давление называется полным давлением в камере ЖРД.\n")


def _sozluk(**girdi):
    from latex_pipeline.kitap_sozlugu import KitapSozlugu, SozlukGirdisi
    return KitapSozlugu([SozlukGirdisi(k, v) for k, v in girdi.items()], "de")


class TestKaynakDildeOBek:
    def test_ingilizce_iyelik_eki_yakalanir(self):
        found = _obek("Denk. (1.3) Ohm’s Gesetz ile bir benzerlik önerir.",
                      _DE_KAYNAK)
        assert len(found) == 1, [i.message for i in found]
        assert "Ohm’s" in found[0].message
        assert found[0].severity == "medium"

    def test_islev_sozcuklu_birim_obegi_yakalanir(self):
        found = _obek("Malzeme & $\\rho$ in kg/$m^{3}$ & $\\lambda$ in W/(m K) \\\\",
                      _DE_KAYNAK)
        assert len(found) == 1, [i.message for i in found]
        assert "in kg" in found[0].message

    def test_sozlukte_karsiligi_olan_kaynak_terim_yakalanir(self):
        found = _obek("(2.1) Biot-Zahl Bi ≈ 0,003 elde edilir; model uygundur.",
                      _DE_KAYNAK, _sozluk(**{"Biot-Zahl": "Biot sayısı"}))
        assert len(found) == 1, [i.message for i in found]
        assert "Biot-Zahl" in found[0].message

    def test_sozlukte_bilerek_kaynak_dilde_birakilan_terim_muaf(self):
        assert _obek("(2.1) Biot-Zahl Bi ≈ 0,003 elde edilir; model uygundur.",
                     _DE_KAYNAK,
                     _sozluk(**{"Biot-Zahl": "Biot-Zahl (Biot sayısı)"})) == []

    def test_parantez_icinde_aciklama_muaf(self):
        assert _obek("Bu orana Biot sayısı (Biot-Zahl) denir ve model uygundur.",
                     _DE_KAYNAK, _sozluk(**{"Biot-Zahl": "Biot sayısı"})) == []

    def test_kaynakta_birebir_ingilizce_obek_yakalanir(self):
        found = _obek("Burada kayıp, ağırlıklar with respect to küçültülür.",
                      _EN_KAYNAK)
        assert len(found) == 1, [i.message for i in found]
        assert "with respect" in found[0].message

    def test_artikel_bulgusu_olan_satirda_ikinci_kez_sayilmaz(self):
        # "the loss": Check 34 (İngilizce artikel) zaten raporluyor.
        eng = QCEngine()
        tr = (_TR_GOVDE + "\n\nBurada the loss function ağırlıklara göre "
              "küçültülür.\n\n" + _TR_GOVDE)
        rep = eng.analyze(tr, _EN_KAYNAK)
        assert [i for i in rep.issues if i.check_name == "turkish_naturalness"
                and "artikel" in i.message]
        assert [i for i in rep.issues if i.check_name == "mixed_language_line"
                and "öbek" in i.message] == []

    def test_turkce_olmayan_yazimli_kaynak_sozcuk_yakalanir(self):
        found = _obek("Q, P ile aynı abscissa değerine sahip noktadır.",
                      _EN_KAYNAK)
        assert len(found) == 1, [i.message for i in found]
        assert "abscissa" in found[0].message

    def test_rusca_sozcuk_yakalanir_kisaltma_muaf(self):
        found = _obek("Bu değer давление olarak bilinir ve ЖРД içinde ölçülür.",
                      _RU_KAYNAK)
        assert len(found) == 1, [i.message for i in found]
        assert "давление" in found[0].message

    @pytest.mark.parametrize("cumle, kaynak", [
        ("Ölçümleri Institut für Physik yerinde yaptı.", _DE_KAYNAK),
        ("Örnekler in situ ölçüldü; Roe et al. bunu bildirdi.", _EN_KAYNAK),
        ("Kitap \\textit{Wärmeleitung in Festkörpern} adını taşır.", _DE_KAYNAK),
        ("Değer on beş saniye sonra son olarak de ölçüldü.", _EN_KAYNAK),
        ("Kayıp fonksiyonu (loss function) burada küçültülür.", _EN_KAYNAK),
        ("Müller et al. değerin yaklaşık \\%37'ye indiğini gösterir.", _DE_KAYNAK),
    ])
    def test_ozel_ad_latince_alinti_eser_adi_aciklama_bulgu_degil(
            self, cumle, kaynak):
        assert _obek(cumle, kaynak) == []

    def test_cevrilmemis_satir_ikinci_kez_sayilmaz(self):
        satir = ("Here the loss function is minimized with respect to the "
                 "weights.")
        assert _obek(satir, _EN_KAYNAK) == []


class TestKaynakDildeOBekYanlisAlarm:
    def test_ortam_adi_ve_cok_satirli_matematik_taranmaz(self):
        kaynak = (_RU_KAYNAK + "\n\n\\begin{equation}\np_{\\text{при}} = "
                  "p_{a}\n\\end{equation}\n")
        tr = ("Bu değer basınç olarak bilinir.\n\n\\begin{equation}\n"
              "p_{\\text{при}} = p_{a}\n\\end{equation}\n")
        eng = QCEngine()
        rep = eng.analyze(_TR_GOVDE + "\n\n" + tr + "\n\n" + _TR_GOVDE, kaynak)
        assert [i for i in rep.issues if i.check_name == "mixed_language_line"
                and "öbek" in i.message] == []

    def test_renk_ve_bosluk_komutu_bagimsiz_degiskeni_taranmaz(self):
        kaynak = _EN_KAYNAK + "\n\n\\textcolor{scarlet}{Note} \\vspace{2mm}\n"
        assert _obek("\\textcolor{scarlet}{Not:} burada \\vspace{2mm} boşluk var.",
                     kaynak) == []

    # Korpusta görülen yanlış alarm sınıfları (sentetik karşılıkları).
    _EN_K2 = (
        "The Example Labs in their servers keep the PHASE ONE token "
        "zzASK_PHASE_ONE_TO for testing.\n\n"
        "The trajectory equation follows from the angular momentum.\n\n"
        "Jones-Falls-Street had an optician open until midnight.\n\n"
        "As Le Bon wrote, the crowd is never guided by reason.\n")
    _IT_K2 = (
        "Il programma si proponeva di far convergere ogni sforzo, come diceva "
        "il motto: Faire converger toutes les lumières vers le même but, e "
        "nient'altro.\n")
    _LA_K2 = ("Lex I. Corpus omne perseverare in statu suo quiescendi vel "
              "movendi uniformiter in directum, nisi quatenus a viribus "
              "impressis cogitur statum illum mutare.\n")

    @pytest.mark.parametrize("cumle, kaynak", [
        ("Example Labs'in sunucularında test belirteci tutulur.", _EN_K2),
        ("Belirteç \\texttt{zzASK\\allowbreak{}\\_PHASE\\allowbreak{}ONE"
         "\\allowbreak{}\\_TO} testte kullanılır.", _EN_K2),
        ("Açısal momentum trajectory equation (yörünge denklemi) ile verilir.",
         _EN_K2),
        ("Gözlükçü Jone's-Fall-Street üzerinde gece yarısına kadar açıktı.",
         _EN_K2),
        ("Le Bon'un yazdığı gibi kalabalık akılla yönetilmez.", _EN_K2),
        ("Program şu ilkeyi benimsedi: Faire converger toutes les lumières "
         "vers le même but.", _IT_K2),
        ("Lex I. Corpus omne perseverare in statu suo quiescendi vel movendi "
         "uniformiter in directum.", _LA_K2),
    ])
    def test_korpus_yanlis_alarm_siniflari(self, cumle, kaynak):
        assert _obek(cumle, kaynak) == []


# ---------------------------------------------------------------------------
# A3 önerisi (oneri.patch hunk 2): display sonuna taşınan noktalama 29a
# çapa eşleşmesini bozmaz
# ---------------------------------------------------------------------------

class TestCapaNoktalama:
    def test_kapanis_oncesi_tek_noktalama_anahtara_girmez(self):
        key = QCEngine._para_anchor_key
        assert key("\\[\nx = y + z;\n\\]") == key("\\[\nx = y + z\n\\]")
        assert key("\\[\nx = y + z{:}\n\\]") == key("\\[\nx = y + z\n\\]")
        assert key("$$x = y + z.$$") == key("$$x = y + z$$")

    def test_gorunmez_ayrac_korunur(self):
        key = QCEngine._para_anchor_key
        k = key("\\[\n\\left\\{ a \\right.\n\\]")
        assert "\\right." in k


class TestKaynakDildeOBekTeXYolu:
    def test_tex_yolunda_tek_sozcuk_jargon_sayilmaz_yerel_yolda_sayilir(self):
        kaynak = "The pooling layer reduces the width of the image.\n"
        tr = (_TR_GOVDE + "\n\nBu katman görüntünün boyunu pooling ile "
              "küçültür ve genişliği azaltır.\n\n" + _TR_GOVDE)

        def say(manual):
            rep = QCEngine().analyze(tr, kaynak, manual_translation=manual)
            return [i for i in rep.issues if i.check_name ==
                    "mixed_language_line" and "öbek" in i.message]
        assert say(True) == []
        assert len(say(False)) == 1

    def test_tireli_birlesik_terim_islev_sozcugu_obegi_degil(self):
        kaynak = "The output labels need to be one-hot encoded.\n"
        assert _obek("Çıktı etiketleri one-hot kodlanmalıdır.", kaynak) == []


# ---------------------------------------------------------------------------
# Kalem 6: iki yolun çıkış 3 kararı yeni (ölçekli) puanla
# ---------------------------------------------------------------------------

def _kitap_klasoru(tmp_path, tr, en):
    out = tmp_path / "kitap"
    (out / "source").mkdir(parents=True)
    (out / "full_book.md").write_text("# Kitap\n\n" + en, encoding="utf-8")
    (out / "source" / "body.tex").write_text(en, encoding="utf-8")
    (out / "source" / "translated_body.tex").write_text(tr, encoding="utf-8")
    return out


class TestCikis3Karari:
    @pytest.mark.parametrize("manual", [True, False])   # TeX yolu / yerel model
    def test_uzun_kitapta_tek_cevrilmemis_paragraf_cikis_0(
            self, tmp_path, monkeypatch, manual):
        import translate_book as tb
        monkeypatch.setattr(tb, "_preflight_check", lambda *a, **k: [])
        n = _uzun_n(40)
        # 200+ karakterlik İngilizce paragraf: CRITICAL (ham puan 85 < 90).
        tr, en = _belge(n, ingilizce=frozenset({n // 2}), ek_tr={
            n // 2: "The same procedure was repeated for every sample."})
        out = _kitap_klasoru(tmp_path, tr, en)
        code = tb.run_pipeline(str(out), "Kitap", skip_translate=True,
                               skip_compile=True, resume=True,
                               manual_translation=manual)
        rapor = (out / "qc_report.txt").read_text(encoding="utf-8")
        assert "Ham puan: 85/100" in rapor     # eski formülle çıkış 3 olurdu
        assert parse_qc_report_summary(rapor)["score"] >= 90
        assert code == 0

    def test_uzun_kitapta_yarim_bolum_kaynak_dilde_cikis_3(
            self, tmp_path, monkeypatch):
        import translate_book as tb
        monkeypatch.setattr(tb, "_preflight_check", lambda *a, **k: [])
        n = _uzun_n(10)
        bas = n // 3
        tr, en = _belge(n, ingilizce=frozenset(range(bas, bas + n // 10)))
        out = _kitap_klasoru(tmp_path, tr, en)
        code = tb.run_pipeline(str(out), "Kitap", skip_translate=True,
                               skip_compile=True, resume=True,
                               manual_translation=True)
        assert parse_qc_report_summary(
            (out / "qc_report.txt").read_text(encoding="utf-8"))["score"] < 90
        assert code == 3


class TestKaynakDildeOBekKorpus2:
    _EN = ("System 1 in our model reacts fast, as Doe 2009; Das 2010 noted. "
           "The von Neumann architecture and the King's College London team "
           "studied the share of messages with flags. The hash e4ce was "
           "checked. Lambert's problem is solved next.\n")

    @pytest.mark.parametrize("cumle", [
        "Sistem 1'in davranışı hızlıdır.",
        "Bu sonuç (Doe 2009; Das 2010) çalışmalarında görülür.",
        "Bu mimari von Neumann tarafından önerildi.",
        "Yazar King's College London'da profesördü.",
        "Özet e4ce değeriyle doğrulandı.",
        "Şekil (Çevirmen notu: grafikteki adlar — share of messages with "
        "flags: işaretli mesaj payı) aşağıdadır.",
    ])
    def test_ikinci_tur_yanlis_alarm_siniflari(self, cumle):
        assert _obek(cumle, self._EN) == []

    def test_sozlukte_tanimlayici_buyuk_harf_sayilmaz(self):
        sozluk = _sozluk(flag="bayrak")
        assert _obek("Ayar FLAG değeriyle açılır.", self._EN, sozluk) == []
        assert len(_obek("Ayar bir flag ile açılır.", self._EN, sozluk)) == 1

    def test_kaynakta_olmayan_iyelik_ozel_ad_bile_olsa_yakalanir(self):
        found = _obek("Ardından Lambert's problemi çözülür.", self._EN)
        assert len(found) == 1 and "Lambert's" in found[0].message
