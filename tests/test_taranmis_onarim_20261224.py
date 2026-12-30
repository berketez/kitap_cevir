# -*- coding: utf-8 -*-
"""Taranmış Kiril kitapta düzyazı, birim, numara, kimya, tg/lg, karışık
alfabe onarımları ve yaklaşık çift yazım (24 Aralık 2026).

Bütün olgular SENTETİK metinle kurulur (aynı OCR yapısı, kitap metni yok).
Her kuralın iki yönü sınanır: hedefini yakalar, benzer görünen gerçek
metne dokunmaz.
"""
from __future__ import annotations

import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from latex_pipeline import kiril_indis as ki  # noqa: E402
from latex_pipeline import ocr_cop as oc  # noqa: E402

# Kitabın sözcük dağarcığı: kuralların kanıt aradığı düzyazı.
DAGARCIK = (
    "где в этой книге описано, что на стенде и в цехе из стали с медью; "
    "о работе на стенде, где видно, что из бака в насос с маслом. "
    "о том, что на полу из доски с краской в углу, где стоит насос. "
    "Основы теории и расчета насоса. Основы теории и расчета вала. "
    "Основы теории и расчета колеса. Насосы для масла, насосы для воды, "
    "насосы для спирта. Величины давления, величины расхода. "
    "Действительно так. Возмущений нет. Удельным весом. Удельным весом. "
    "Удельным весом.\n\n")


def _onar(govde: str) -> str:
    return ki.tarama_onar(DAGARCIK + govde, True)[0][len(DAGARCIK):]


def _turler(govde: str) -> list:
    return [k.tur for k in ki.tarama_onar(DAGARCIK + govde, True)[1]]


class TestDuzyaziSozcugu:
    @pytest.mark.parametrize("once,sonra", [
        (r"Из графика видно,  $4_{TO}$  период растет.", "Из графика видно,  что  период растет."),
        (r"давление в баке  $_{\rm Ha}$ стенде растет", "давление в баке  на стенде растет"),
        (r"зависит от режима  $_{\rm B}$  насосе.", "зависит от режима  в  насосе."),
        (r"соединен  $_{\rm C}$  насосом", "соединен  с  насосом"),
        (r"поставлен  $_{\rm Ha}$  платформу", "поставлен  на  платформу"),
        ("$$a = b.$$\n\n $_{\\text{ГДе}} k$  — показатель", "$$a = b.$$\n\n Где $k$  — показатель"),
        ("$$a = b,$$\n\n $_{\\Gamma \\text{Де}} \\ \\mu$  — вес", "$$a = b,$$\n\n где $\\mu$  — вес"),
    ])
    def test_kitabin_sozcugu_duz_metne_doner(self, once, sonra):
        assert _onar(once) == sonra

    @pytest.mark.parametrize("once,sonra", [
        (r"среднее величи $_{\rm Hbl}$  давления", "среднее величины  давления"),
        (r"по дей- $_{\rm CTB}$ ительно малому", "по действительно малому"),
        (r"скорость  $_{\rm BO3}$ мущения потока", "скорость  возмущения потока"),
    ])
    def test_bolunmus_sozcuk_birlesir(self, once, sonra):
        assert _onar(once) == sonra

    @pytest.mark.parametrize("metin", [
        r"кислота HNO  $_3$  и вода",                 # kimyasal alt simge
        r"сила  $I_{\rm v}$   $_{\rm x}$  <  $I$",   # soldaki simgenin indisi
        r"размерность моль  $_{\rm r}$ , иначе",     # sözcük değil
        r"отклонение  $_{\rm max} \leqslant 3\%$ ",  # Latin indis
        r"в точке  $x_{TO}$  и далее",                # tabanı var
        "где  $_{\\bf p} = P/m$  — импульс",          # ifade
    ])
    def test_gercek_simge_kalir(self, metin):
        assert _onar(metin) == metin

    @pytest.mark.parametrize("once,sonra", [
        ("Итог.\n\n $\\hat{\\Pi}$ асосы новые", "Итог.\n\n $\\hat{\\Pi}$ асосы новые"),
        ("Итог.\n\n $\\dot{H}$ асосы новые", "Итог.\n\n Насосы новые"),
        ("доля,\n\n $\\Gamma$ де m = 1", "доля,\n\n где m = 1"),
        ("| 1 |  $\\Phi$ актор |", "| 1 |  $\\Phi$ актор |"),
        ("здесь  $\\hat{\\mathbf{y}}$ дельным весом", "здесь  удельным весом"),
    ])
    def test_kopuk_bas_harf(self, once, sonra):
        assert _onar(once) == sonra

    @pytest.mark.parametrize("metin", [
        r"величина  $y$  дельным",                    # küçük harfli değişken
        r"при  $\Gamma$  насосы стоят",               # komşu zaten sözcük
        r"сумма  $\Pi_1$  асосы",                     # indisli simge
    ])
    def test_gercek_degisken_kalir(self, metin):
        assert _onar(metin) == metin

    def test_kitapta_gecmeyen_okunus_kalir(self):
        metin = r"Сначала  $_{\rm KOT}$  и далее"
        assert _onar(metin) == metin

    @pytest.mark.parametrize("once,sonra", [
        (r"процесса, т.  $\varepsilon$ . отсутствие", "процесса, т. е. отсутствие"),
        (r"баки, трубы и т. $\pi$. изделия", "баки, трубы и т. п. изделия"),
        (r"момент  $t-\tau$ ,  $\tau$ . е. раньше", r"момент  $t-\tau$ ,  т. е. раньше"),
    ])
    def test_kisaltma(self, once, sonra):
        assert _onar(once) == sonra

    def test_cumle_sonundaki_tau_kalir(self):
        metin = r"зависит от  $\tau$ . Если давление растет"
        assert _onar(metin) == metin


class TestBirim:
    @pytest.mark.parametrize("once,sonra", [
        (r"$I=3040~{\rm m/c}$", r"$I=3040~\text{м/с}$"),
        (r"$0.0010~{\rm kr/H}$", r"$0.0010~\text{кг/Н}$"),
        (r"$p = 0.05 \text{ M}\Pi a$", r"$p = 0.05 \text{ МПа}$"),
        (r"$p = 0.11 \ {\rm MHa}$", r"$p = 0.11 \ \text{МПа}$"),
        (r"$7 \text{ M}\Pi a/0,1 \text{ M}\Pi a$", r"$7 \text{ МПа}/0,1 \text{ МПа}$"),
        (r"$m = 52,2 \text{ г/c}$", r"$m = 52,2 \text{ г/с}$"),
        (r"$[r/(\text{cm}^2 \cdot \text{c})]$", r"$[\text{г}/(\text{см}^2 \cdot \text{с})]$"),
        (r"давление, M $\Pi a$ и", "давление, МПа и"),
    ])
    def test_birim_kaynak_yazimina_doner(self, once, sonra):
        assert _onar(once) == sonra

    @pytest.mark.parametrize("metin", [
        r"$r_{\text{c}} = 2$", r"$\Delta_{\rm m} = 1$",   # indis
        r"$0.73\text{M}_{\text{ск}}$",                     # Mach sayısı
        r"$t = 20^{\circ}\,\text{C}$",                    # santigrat
        r"$T = 298 \text{ K}$",                             # görünüşü aynı
        r"$x = 2 {\rm const}$", r"$a {\rm m}$",            # sayı yok
        r"$5 \text{ if } x$",
    ])
    def test_birim_olmayan_kalir(self, metin):
        assert _onar(metin) == metin


class TestNumaraVeAralik:
    BOLUMLER = ("## § 4.1. А\n\nт\n\n## § 4.2. Б\n\nт\n\n## § 4.3. В\n\nт\n\n"
                "## § %s. Г\n\nт\n\n## § 5.1. Д\n")

    def test_noktasi_dusmus_bolum_numarasi(self):
        assert "§ 4.4. Г" in _onar(self.BOLUMLER % "44")

    def test_dizide_yeri_olmayan_numara_supheli(self):
        md, kayit, supheli = ki.tarama_onar(DAGARCIK + self.BOLUMLER % "49", True)
        assert "§ 49. Г" in md and not kayit
        assert [k.tur for k in supheli] == ["bolum_no"]

    def test_duz_numarali_dizi_kalir(self):
        metin = self.BOLUMLER % "44" + "\n## § 45. Е\n"
        assert _onar(metin) == metin

    TABLO = ("| вещество | t | r |\n|---|---|---|\n| спирт | 990 | 1690 |\n"
             "| масло | 870—1300 | %s |\n| вода | 1288 | 1600 |\n")

    def test_bitisik_aralik_sutun_kanitiyla(self):
        assert "| 1280—1350 |" in _onar(self.TABLO % "12801350")

    def test_sutunla_uyusmayan_sayi_supheli(self):
        md, kayit, supheli = ki.tarama_onar(DAGARCIK + self.TABLO % "10143099", True)
        assert "10143099" in md and not kayit
        assert [k.once for k in supheli] == ["10143099"]

    def test_ayni_rakamli_aralik_ornegi(self):
        t = "| 4 | 1050250 |\n|---|---|\n| 8 | 10—50—250 |\n"
        assert "| 4 | 10—50—250 |" in _onar(t)

    def test_bolu_isaretli_sayi_yalniz_raporlanir(self):
        t = "| 1,0/38 | 1,1100 |\n|---|---|\n| 1,1000 | 1,2000 |\n"
        md, kayit, supheli = ki.tarama_onar(DAGARCIK + t, True)
        assert md.endswith(t) and not kayit and supheli[0].once == "1,0/38"

    def test_kesir_kalir(self):
        metin = r"$\bar{a} = 1/63 = 0.0159$"
        assert _onar(metin) == metin


class TestKimya:
    KANIT = r"окислы  $B_2O_3$ ,  $B_2O_3$ ,  $Al_2O_3$ ,  $Al_2O_3$ . "

    def test_a1_aluminyum(self):
        assert _onar(self.KANIT + r"$A1_2\,O_{3\,\text{тв}}$").endswith(
            r"$Al_2\,O_{3\,\text{тв}}$")

    def test_virgullu_indis(self):
        assert _onar(self.KANIT + r"$K'_{B,O_3} = 1$").endswith(r"$K'_{B_2O_3} = 1$")

    def test_eksik_bilesik_supheli(self):
        md, _k, supheli = ki.tarama_onar(DAGARCIK + self.KANIT + r"$K'_{B,O} = 1$", True)
        assert r"K'_{B,O}" in md and [s.tur for s in supheli] == ["kimya"]

    def test_kismi_basinc_carpimi(self):
        assert _onar(self.KANIT + r"$1/(p_B^2p_0^3)$").endswith(r"$1/(p_B^2p_O^3)$")

    @pytest.mark.parametrize("metin", [
        r"$p_0 = \rho_0 R T_0$", r"$p_a^2 p_0^3$", r"$OH, H_2, O_2$",
        r"$A1_2 + 3$", r"$p_B^2 p_0^4$",
    ])
    def test_kanitsiz_yer_kalir(self, metin):
        assert _onar(self.KANIT + metin) == self.KANIT + metin

    def test_bilesik_kitapta_yoksa_dokunulmaz(self):
        assert _onar(r"$K'_{B,O_3} = 1/(p_B^2p_0^3)$") == r"$K'_{B,O_3} = 1/(p_B^2p_0^3)$"


class TestTgVeMach:
    COGUNLUK = r"$\operatorname{tg} \beta + \operatorname{tg} \beta_a + \operatorname{tg}(\beta - 1)$ "

    def test_aci_degiskeni_tg_olur(self):
        assert _onar(self.COGUNLUK + r"$1/\lg \beta_m$").endswith(
            r"$1/\operatorname{tg} \beta_m$")

    @pytest.mark.parametrize("metin", [
        r"$\lg p_2/p_1$", r"$\lg \frac{p}{q}$", r"$\lg \lambda = 25/(\lg Re)$",
        r"$\lg \alpha$",                       # kitapta tg α yok
    ])
    def test_gercek_logaritma_kalir(self, metin):
        assert _onar(self.COGUNLUK + metin) == self.COGUNLUK + metin

    def test_mach_cogunluga_iner(self):
        kalin = r"$\mathbf{M}$ " * 6
        assert _onar(kalin + r"$\mathbb{M}_a + \mathfrak{M}$") == (
            kalin + r"$\mathbf{M}_a + \mathbf{M}$")

    def test_mach_cogunluk_yoksa_kalir(self):
        metin = r"$\mathbf{M}$ $\mathbb{M}$ $\mathbb{R}$"
        assert _onar(metin) == metin


class TestKarisikAlfabe:
    def test_baslik(self):
        assert _onar("# ©CH©BЫ TEOPИИ И PACYETA HACOCA\n").startswith(
            "# ОСНОВЫ ТЕОРИИ И РАСЧЕТА")

    def test_baslikta_tek_harf_uzaklik(self):
        # "Ж" yanlış okunmuş: kitabın sözcüğüne tek harf uzak.
        assert "ОСНОВЫ" in _onar("# OCHОЖЫ НАСОСА\n")

    def test_duzyazida_karisik_sozcuk(self):
        assert _onar("с Vдельным весом и Hатанов") == "с Удельным весом и Натанов"

    @pytest.mark.parametrize("metin", [
        "# Ракета Saturn и HACA\n", "Ракета Saturn и Apollo летит",
        "# Реакция CO и HNO\n", "сайт www.насос-ABC.ru", "Т0 и К3 даны",
        "двигатель РД-107 и V-2", "вода H2O и газ CO2",
    ])
    def test_gercek_latin_kalir(self, metin):
        assert _onar(metin) == metin


class TestKapsam:
    def test_latin_belgede_calismaz(self):
        md = "The pump " * 60 + "\n\n" + r"speed $30~{\rm m/c}$ and $4_{TO}$ here"
        assert ki.tarama_onar(md) == (md, [], [])

    def test_metin_katmanli_pdfte_calismaz(self):
        md = DAGARCIK + r"видно,  $4_{TO}$  период. $I=30~{\rm m/c}$"
        assert oc.ayikla_raporlu(md, None, taranmis=False)[0] == md

    def test_taranmis_kaynakta_rapora_girer(self):
        md = DAGARCIK + r"видно,  $4_{TO}$  период. $I=30~{\rm m/c}$"
        yeni, rapor = oc.ayikla_raporlu(md, None, taranmis=True)
        assert "видно,  что  период" in yeni and r"\text{м/с}" in yeni
        assert [k.tur for k in rapor.onarimlar] == ["sozcuk", "birim"]
        assert not rapor.kayitlar                # hiçbir şey silinmedi

    def test_ikinci_kosu_degistirmez(self):
        md = DAGARCIK + ("видно,  $4_{TO}$  период. $I=30~{\\rm m/c}$\n\n"
                         "# ©CH©BЫ TEOPИИ\n")
        bir = ki.tarama_onar(md, True)[0]
        assert ki.tarama_onar(bir, True)[0] == bir

    def test_hata_boru_hattini_durdurmaz(self, monkeypatch):
        def patla(*_a, **_k):
            raise RuntimeError("deneme")
        monkeypatch.setattr(ki, "tarama_onar", patla)
        assert ki.tarama_onar_guvenli("metin") == ("metin", [], [])


# ---------------------------------------------------------------------------
# Yaklaşık çift yazım
# ---------------------------------------------------------------------------

def _cift(md: str):
    rapor = oc.CopRaporu()
    return oc._yaklasik_cift(md, rapor), rapor


class TestYaklasikCift:
    def test_farkli_okunmus_yarim_parca_teke_iner(self):
        md = ("Состав дан. При нагреве выше  $2000-2200~\\mathrm{K}$  тяжелые капли\n\n"
              "При нагреве выше 2000—2200 К тяжелые капли масла распадаются.\n")
        yeni, rapor = _cift(md)
        assert yeni == ("Состав дан.\n\n"
                        "При нагреве выше 2000—2200 К тяжелые капли масла распадаются.\n")
        assert [k.tur for k in rapor.kayitlar] == ["yaklasik_cift_yazim"]
        assert rapor.silinen_karakter > 0

    def test_araya_sekil_girmis(self):
        md = ("Насос стоит в цехе. Если давление масла в насосе\n\n![](a.jpeg)\n\n"
              "Рис. 1. Насос\n\nЕсли давление масла в насосе растет, клапан открыт.\n")
        yeni, _ = _cift(md)
        assert yeni.count("Если давление масла в насосе") == 1
        assert "![](a.jpeg)" in yeni and "Рис. 1. Насос" in yeni

    def test_bolunmus_son_sozcuk(self):
        md = ("Итог дан. Пример. Составить общую формулу 96%-ного раствора. Молеку-\n\n"
              "**Пример.** Составить общую формулу 96%-ного раствора. Молекула дана.\n")
        assert _cift(md)[0].count("Составить") == 1

    def test_sozcuk_ortasindan_baslayan_yineleme(self):
        md = ("Преобразованные функции расхода масла насоса будут:\n\n"
              "ванные функции расхода масла насоса будут:\n\nдалее\n")
        yeni, rapor = _cift(md)
        assert yeni.startswith("Преобразованные функции расхода масла насоса будут:")
        assert "\nванные" not in yeni and "далее" in yeni and len(rapor.kayitlar) == 1

    def test_numarali_madde_iki_kez(self):
        md = ("2. При параллельном движении масла и воды\n"
              "2. При параллельном движении масла и воды в трубе расход мал.\n")
        assert _cift(md)[0].count("2. При параллельном") == 1

    @pytest.mark.parametrize("md", [
        # sayısı farklı
        "Расчет дан. По общей формуле насоса (8.12) получим\n\n"
        "По общей формуле насоса (8.13) получим расход.\n",
        # tamamlanmış cümle
        "Насос работает на полной мощности весь день.\n\n"
        "Насос работает на полной мощности весь день.\n",
        # aynı sözcüklerle başlayan iki ayrı madde
        "- давление масла на входе в насос\n- давление масла на входе в насос высокого давления\n",
        # aynı sözcüklerle başlayan numarası farklı maddeler
        "1. При параллельном движении масла и воды\n2. При параллельном движении масла и воды в трубе\n",
        # altyazı ile metin
        "Рис. 1. Схема насоса для подачи масла\n\nСхема насоса для подачи масла проста.\n",
        # başlık ile ilk cümle
        "## Уравнение расхода масла насоса\n\nУравнение расхода масла насоса имеет вид\n",
    ])
    def test_yineleme_olmayan_kalir(self, md):
        yeni, rapor = _cift(md)
        assert yeni == md and not rapor.kayitlar

    def test_ayni_numarali_denklem_supheli(self):
        md = "$$c = \\sum a N$$\n (2.16)\n\n$c = \\sum a_i N$ . (2.16) Здесь N — число.\n"
        yeni, rapor = _cift(md)
        assert yeni == md and [s.tur for s in rapor.supheliler] == ["yinelenen_denklem"]

    def test_pdf_metninde_iki_kez_varsa_kalir(self):
        md = ("Состав дан. При нагреве выше 2000 К тяжелые капли\n\n"
              "При нагреве выше 2000 К тяжелые капли масла распадаются.\n")
        rapor = oc.CopRaporu()
        assert oc._yaklasik_cift(md, rapor, lambda _p: True) == md

    def test_kod_blogu_atlanir(self):
        md = ("```\nесли давление масла насоса падает\n\n"
              "если давление масла насоса падает быстро\n```\n")
        assert _cift(md)[0] == md
