"""C4 (11 Kasım 2026, "Yerel model ile çevir" Beta okuması): dizgi.

Kanıt: 11 Kasım 2026 gerçek model çıktılarının sayfa sayfa okunması.

(B-5) Düzyazıdaki düz çift tırnak ("…") XeLaTeX'te iki kapanış tırnağı
      (”…”) basılıyordu; Türkçe “…” olur. Almanca „…“ ve tek tırnak da.
(B-6) Satır içi matematik çevresinde boşluk: "( $x$ )" -> "($x$)",
      "$x$ ," -> "$x$,".
(B-13) Dipnot işaretinden önce boşluk: "iletkenliğidir. \\footnote{…}".
(ek)  Sayı ve göndermeden sonraki ekin ünlü/ünsüz uyumu son rakamın
      okunuşuna göre: "(2.1)'ya" -> "(2.1)'e", "Şekil 2.1 ten" ->
      "Şekil 2.1'den".

Kural 9: cümleler SENTETİKTİR (kitap metni değil; yalnız LaTeX yapısı
kanıttakiyle aynı).
"""
from __future__ import annotations

import pytest

from latex_pipeline.sanitizer import LatexSanitizer


def _san(text: str, manual: bool = False) -> str:
    return LatexSanitizer(manual_translation=manual).sanitize(text)[0]


def _doc(body: str) -> str:
    return ("\\documentclass[a4paper,11pt]{book}\n\\usepackage{amsmath}\n"
            "\\begin{document}\n" + body + "\n\\end{document}\n")


# ===========================================================================
# B-5 — tırnak
# ===========================================================================
class TestB5Tirnak:
    @pytest.mark.parametrize("before,after", [
        ('Son yasa, "Gök Düzeni" adlı eserde yazıldı.',
         "Son yasa, “Gök Düzeni” adlı eserde yazıldı."),
        ('Isı her zaman "aşağı" yönde akar.',
         "Isı her zaman “aşağı” yönde akar."),
        # Kapanış tırnağı cümle sonu noktasından sonra
        ('Eski bir kural şudur: "Önce sayı, sonra formül." Bunu bilen anlar.',
         "Eski bir kural şudur: “Önce sayı, sonra formül.” Bunu bilen anlar."),
        # Almanca tırnak
        ("Isı her zaman „aşağı“ yönde akar.",
         "Isı her zaman “aşağı” yönde akar."),
        # Yönü ters basılmış kapanış tırnağı açılışta
        ("Isı her zaman ”aşağı” yönde akar.",
         "Isı her zaman “aşağı” yönde akar."),
        # Tek tırnak (düz ve Almanca)
        ("Lüle yalnız bir irtifada 'ideal' olur.",
         "Lüle yalnız bir irtifada ‘ideal’ olur."),
        ("Lüle yalnız bir irtifada ‚ideal‘ olur.",
         "Lüle yalnız bir irtifada ‘ideal’ olur."),
        # Parantez içinde ve formülün yanında
        ('Bu değer ("kritik" değer) $x$ ile gösterilir.',
         "Bu değer (“kritik” değer) $x$ ile gösterilir."),
        # İki ayrı çift aynı paragrafta
        ('Biri "sıcak", öteki "soğuk" uç.',
         "Biri “sıcak”, öteki “soğuk” uç."),
        # Başlıkta
        ('\\section{"Yeni" yöntem}', "\\section{“Yeni” yöntem}"),
        # Kapanıştan sonra kesmesiz ek (TDK)
        ('bildirilen "bağlantı"nın nedensel olması',
         "bildirilen “bağlantı”nın nedensel olması"),
        ('"Biz"den "Ben"e geçiş', "“Biz”den “Ben”e geçiş"),
        # Açılış tırnağından sonra komut
        ('Ad "\\textbf{X} yöntemi" olarak geçer.',
         "Ad “\\textbf{X} yöntemi” olarak geçer."),
    ])
    def test_tirnak_turkce_olur(self, before, after):
        for manual in (False, True):
            out = _san(before + "\n", manual=manual)
            assert after in out, (manual, out)

    @pytest.mark.parametrize("text", [
        # Matematik, kod, URL, dosya yolu, \cite/\ref/\label anahtarı
        '$a = "b"$ ifadesi.',
        '\\texttt{"abc"} komutu.',
        '\\url{http://ornek.org/"a"} adresi.',
        'Dosya "/usr/local/bin/araç" yolunda.',
        'Dosya "C:\\Belgeler\\x" yolunda.',
        '\\includegraphics{images/"a b".png}',
        # İşaretlenmemiş satır içi kod (çağrı, atama, indis)
        "Aygıt: device = torch.device('cuda:0' if hazir else 'cpu') olur.",
        'Komut print("merhaba") yazar.',
        'Sütun df["yaş"] ile alınır, "yaş" sütunu.',
        # İç içe ya da dengesiz
        'Dedi ki "biri "x" yazdı" ve gitti.',
        'Tek "tırnak kaldı.',
        # İnç işareti
        'Boru 5" ve 3" çaplıdır.',
        'Boru 5"lik ve 3"lük çaplıdır.',
        # Sözcüğe bitişik açılış (yönü belirsiz)
        'Deyimiyle"Ekon" denir.',
        # \char ile onaltılık kod
        '\\char"201C işareti.',
        # Zaten doğru
        "Zaten “doğru” yazılmış.",
        # LaTeX tırnakları
        "LaTeX ``tırnak'' biçimi.",
        # Kesme işaretleri (tırnak değil)
        "Kepler'in yasası ve Newton’un yasası.",
        "Ankara 'da toplantı ve İzmir 'de karar.",
        # Tek tırnaklının içinde kesme: belirsiz
        "Bir 'Kepler'in yasası' ifadesi.",
    ])
    def test_dokunulmayanlar(self, text):
        out = _san(text + "\n")
        assert text in out, out

    def test_kod_ortamina_dokunulmaz(self):
        code = '\\begin{verbatim}\nprint("merhaba")\n\\end{verbatim}\n'
        assert code in _san(code)

    def test_idempotent(self):
        text = 'Biri "sıcak", öteki „soğuk“ ve \'ılık\' uç.\n'
        once = _san(text)
        assert _san(once) == once

    def test_tam_belgede_de(self):
        out = _san(_doc('Isı her zaman "aşağı" yönde akar.'))
        assert "“aşağı”" in out and '"aşağı"' not in out


# ===========================================================================
# B-6 — satır içi matematik çevresinde boşluk
# ===========================================================================
class TestB6MatematikBoslugu:
    @pytest.mark.parametrize("before,after", [
        (r"açısı da sabit kalır ( $a \cdot b = \cos w$ ). Bu durum",
         r"açısı da sabit kalır ($a \cdot b = \cos w$). Bu durum"),
        (r"çekim parametresi ( $\mu = 3 \text{ km}$ ) ve yarıçapı",
         r"çekim parametresi ($\mu = 3 \text{ km}$) ve yarıçapı"),
        # Satır sonunda kalan açılış ayracı
        ("sabit kalır (\n$a = b$ ). Bu", "sabit kalır ($a = b$). Bu"),
        # Matematikten sonra noktalama
        (r"$r_P = p/(1+e)$ ve $r_A = p/(1-e)$ , böylece",
         r"$r_P = p/(1+e)$ ve $r_A = p/(1-e)$, böylece"),
        (r"değer $x$ . Sonra", r"değer $x$. Sonra"),
        (r"değer $x$ ; sonra", r"değer $x$; sonra"),
        (r"şunlar $x$ : hız", r"şunlar $x$: hız"),
        (r"ısı kapasiteleri $c_p$ , $c_v$ , ısı", r"ısı kapasiteleri $c_p$, $c_v$, ısı"),
        # \( \) biçimi
        (r"sabit ( \(x = 1\) ) kalır", r"sabit (\(x = 1\)) kalır"),
    ])
    def test_bosluk_silinir(self, before, after):
        for manual in (False, True):
            out = _san(before + "\n", manual=manual)
            assert after in out, (manual, out)

    @pytest.mark.parametrize("text", [
        # Üç nokta ve oran: boşluk anlamlı
        r"dizi $x_1$ ... $x_n$ biçimindedir.",
        r"oran $a$ : $b$ olarak verilir.",
        # Matematik olmayan parantez
        "Burada ( metin ) kalır.",
        # Display matematik (B-1 kapsamı, C1)
        "Denklem\n\\[\nx = 1\n\\]\n, burada x hızdır.",
        "Denklem $$x = 1$$ , burada x hızdır.",
        # Ondalık başlayan sayı
        r"değer $x$ .5 kadar",
    ])
    def test_dokunulmayanlar(self, text):
        out = _san(text + "\n")
        assert text in out, out

    def test_kod_ortamina_dokunulmaz(self):
        code = "\\begin{verbatim}\nf ( $x$ ) , g\n\\end{verbatim}\n"
        assert code in _san(code)

    def test_idempotent(self):
        text = r"sabit kalır ( $x$ ) ve $y$ , sonra." + "\n"
        once = _san(text)
        assert _san(once) == once


# ===========================================================================
# B-13 — dipnot işaretinden önce boşluk
# ===========================================================================
class TestB13DipnotBoslugu:
    @pytest.mark.parametrize("before,after", [
        ("tabakanın iletkenliğidir. \\footnote[2]{Bir not.} Sonra",
         "tabakanın iletkenliğidir.\\footnote[2]{Bir not.} Sonra"),
        ("Biot sayısı olarak adlandırılır, \\footnote[1]{Bir ad.} bu oran",
         "Biot sayısı olarak adlandırılır,\\footnote[1]{Bir ad.} bu oran"),
        ("metin \\footnotemark[1] devam", "metin\\footnotemark[1] devam"),
        # Satır sonunda kalan işaret
        ("tabakanın iletkenliğidir.\n\\footnote{Bir not.}",
         "tabakanın iletkenliğidir.\\footnote{Bir not.}"),
        # Dipnot olarak kullanılan üst simge
        ("lüle olarak adlandırılır. $^1$\n\nYeni paragraf.",
         "lüle olarak adlandırılır.$^1$\n\nYeni paragraf."),
        ("lüle olarak adlandırılır. $^{2}$ Sonra",
         "lüle olarak adlandırılır.$^{2}$ Sonra"),
        ("lüle olarak adlandırılır, \\textsuperscript{1} sonra",
         "lüle olarak adlandırılır,\\textsuperscript{1} sonra"),
        ("yoğunluk g/cm \\textsuperscript{3} birimindedir",
         "yoğunluk g/cm\\textsuperscript{3} birimindedir"),
    ])
    def test_bosluk_silinir(self, before, after):
        for manual in (False, True):
            out = _san(before + "\n", manual=manual)
            assert after in out, (manual, out)

    @pytest.mark.parametrize("text", [
        # Paragraf başı: dipnot tanımı (B-20, C5), işaret değil
        "Önceki paragraf.\n\n \\textsuperscript{1} Daha sonra bir not.",
        "Önceki paragraf.\n\n\\footnote{Bir not.}",
        # Derece işareti: sayı ile birim arasındaki boşluk korunur
        r"sıcaklık 18 $^{\circ}$C olur.",
        # Denetim sözcüğünden sonra (görünür boşluk değil)
        "\\begin{itemize}\n\\item \\footnote{Bir not.} madde\n\\end{itemize}",
        # Tablo hücresi ayracı
        "a & \\footnote{Bir not.} b \\\\",
        # Dipnot metni (tanım)
        "metin \\footnotetext{Bir not.}",
    ])
    def test_dokunulmayanlar(self, text):
        out = _san(text + "\n")
        assert text in out, out

    def test_idempotent(self):
        text = "bir iletkenliğidir. \\footnote{Not.} ve $^1$ sonra.\n"
        once = _san(text)
        assert _san(once) == once


# ===========================================================================
# Sayı ve göndermeden sonraki ek uyumu
# ===========================================================================
class TestSayiEkUyumu:
    @pytest.mark.parametrize("before,after", [
        # Kanıttaki biçimler (sentetik cümlelerle)
        ("Şekil 2.1 ten anlaşıldığı üzere", "Şekil 2.1’den anlaşıldığı üzere"),
        ("Denk. (2.1)'ya göre değişir.", "Denk. (2.1)'e göre değişir."),
        ("Tablo 1.1'a göre bu değerler", "Tablo 1.1'e göre bu değerler"),
        ("Denk. (1.5)'den gelen akı", "Denk. (1.5)'ten gelen akı"),
        ("Denk. (1.5)'dan gelen akı", "Denk. (1.5)'ten gelen akı"),
        ("Denklem (1.1)'teki ikinci terim", "Denklem (1.1)'deki ikinci terim"),
        ("Denklem (1.1) ve (1.3)'den alınan", "Denklem (1.1) ve (1.3)'ten alınan"),
        ("Denklem (1.1)'ya göre artar", "Denklem (1.1)'e göre artar"),
        # Satır içi matematik rakamla bitiyor
        (r"ilginin diğer $n-1$'nin yörüngesi", r"ilginin diğer $n-1$'in yörüngesi"),
        (r"$m_2$'nin $m_1$'ye göre konumu", r"$m_2$'nin $m_1$'e göre konumu"),
        (r"nokta $P_{1}$'dan nokta $P_{2}$'a olan süre",
         r"nokta $P_{1}$'den nokta $P_{2}$'ye olan süre"),
        (r"çünkü $E_{2}$'e bir terim eklenir", r"çünkü $E_{2}$'ye bir terim eklenir"),
        # Tipografik kesme işareti korunur
        ("Denk. (2.1)’ya göre", "Denk. (2.1)’e göre"),
        # Okunuşun son sözcüğü
        ("değer 10'den büyük", "değer 10'dan büyük"),
        ("değer 40'ten büyük", "değer 40'tan büyük"),
        ("değer 100'dan büyük", "değer 100'den büyük"),
        ("değer 2000'dan büyük", "değer 2000'den büyük"),
        ("değer 6'ye eşit", "değer 6'ya eşit"),
        ("değer 0'den büyük", "değer 0'dan büyük"),
        ("değer 0,0123'i kadardır", "değer 0,0123'ü kadardır"),
        ("1960'lerde başladı", "1960'larda başladı"),
        ("3'nci bölüm", "3'üncü bölüm"),
        ("2'inci bölüm", "2'nci bölüm"),
        ("Denk. (2.2)'inde görülür", "Denk. (2.2)'sinde görülür"),
        ("sonuç 5'dir.", "sonuç 5'tir."),
        ("Bölüm 2.3'deki tanım", "Bölüm 2.3'teki tanım"),
        ("[12]'da verilir", "[12]'de verilir"),
        # Önceki kural (G3a-5) boşluğu siler, bu kural eki uyumlar
        ("yazılabilir. Şekil 2.1 ’dan", "yazılabilir. Şekil 2.1’den"),
        ("Denk. (1.3) ’ın geçerli olduğu", "Denk. (1.3)’ün geçerli olduğu"),
    ])
    def test_ek_uyumlanir(self, before, after):
        for manual in (False, True):
            out = _san(before + "\n", manual=manual)
            assert after in out, (manual, out)

    @pytest.mark.parametrize("text", [
        # Ek değil (eksik ek eklenmez)
        "Denk. (1.4) göre değişir.",
        # Zaten doğru
        "Denk. (2.1)'e göre ve Şekil 1.9'da ve 1619'da ve §1.3'e bakınız.",
        "1'den 2'ye olan iş ve 0,0123'ü kadar.",
        # Kesir: okunuş belirsiz ("yedide biri" / "bir bölü yedi")
        "kütlenin 1/7'sine eşit",
        # Üst simge ve rakamla bitmeyen formül
        r"$h^2$'nin ve $t^{1/3}$'nin kuvvetleri",
        r"$10^{-11}$'den küçük",
        # Numarası bilinmeyen gönderme
        r"Denk. \eqref{eq:a}'ya göre",
        # Sıfırla biten öbek (sürüm / binlik): belirsiz
        "Sürüm 2.0'dan sonra ve 10.000'den fazla",
        # Baştaki sıfır
        "kod 007'den",
        # Belirtme / iyelik belirsizliği (ünlüyle biten okunuş)
        "Denk. (2.2)'i kullanarak",
        # Bağlaç "de/da" ve "ya da"
        "Şekil 2.1 de aynı sonucu verir.",
        "Denk. (2.1) ya da (2.2) kullanılır.",
        # Harfle biten ad
        "H2O'nun yoğunluğu ve CO'nun",
        # Çözümlenemeyen ek zinciri
        "2'dakiler gitti.",
        # Büyük harf
        "Model 3'Ün adı",
    ])
    def test_dokunulmayanlar(self, text):
        out = _san(text + "\n")
        assert text in out, out

    def test_kod_ortamina_dokunulmaz(self):
        code = "\\begin{verbatim}\nDenk. (2.1)'ya\n\\end{verbatim}\n"
        assert code in _san(code)

    def test_idempotent(self):
        text = "Şekil 2.1 ten ve (1.5)'den ve $n-1$'nin sonra.\n"
        once = _san(text)
        assert _san(once) == once


# ===========================================================================
# Okunuş ve ek üretimi (birim)
# ===========================================================================
class TestOkunus:
    @pytest.mark.parametrize("num,word", [
        ("1", "bir"), ("2", "iki"), ("3", "üç"), ("4", "dört"), ("5", "beş"),
        ("6", "altı"), ("7", "yedi"), ("8", "sekiz"), ("9", "dokuz"),
        ("10", "on"), ("20", "yirmi"), ("30", "otuz"), ("40", "kırk"),
        ("50", "elli"), ("60", "altmış"), ("70", "yetmiş"), ("80", "seksen"),
        ("90", "doksan"), ("100", "yüz"), ("1000", "bin"), ("2000", "bin"),
        ("1000000", "milyon"), ("398600", "yüz"), ("1619", "dokuz"),
        ("0", "sıfır"),
    ])
    def test_son_sozcuk(self, num, word):
        from latex_pipeline.sanitizer import sayi_son_sozcugu
        assert sayi_son_sozcugu(num) == word

    @pytest.mark.parametrize("num", ["2.0", "10.000", "007", "1/7", "12a"])
    def test_belirsiz(self, num):
        from latex_pipeline.sanitizer import sayi_son_sozcugu
        assert sayi_son_sozcugu(num) is None

    @pytest.mark.parametrize("word,ek,beklenen", [
        ("bir", "ya", "e"), ("iki", "a", "ye"), ("üç", "den", "ten"),
        ("beş", "dan", "ten"), ("bir", "teki", "deki"), ("on", "den", "dan"),
        ("kırk", "den", "tan"), ("altı", "nin", "nın"), ("dokuz", "in", "un"),
        ("yüz", "nın", "ün"), ("iki", "ın", "nin"), ("bir", "nin", "in"),
        ("altmış", "lerde", "larda"), ("üç", "nci", "üncü"),
        ("iki", "inci", "nci"), ("altı", "nci", "ncı"), ("dokuz", "nci", "uncu"),
        ("beş", "dir", "tir"), ("iki", "le", "yle"), ("bir", "yle", "le"),
        ("iki", "lık", "lik"), ("iki", "inde", "sinde"),
    ])
    def test_ek_uretimi(self, word, ek, beklenen):
        from latex_pipeline.sanitizer import ek_uyumla
        assert ek_uyumla(word, ek) == beklenen

    @pytest.mark.parametrize("word,ek", [
        ("iki", "i"),        # belirtme 'yi' mi iyelik 'si' mi?
        ("iki", "dakiler"),  # çözümlenemeyen zincir
        ("iki", "xyz"),
    ])
    def test_ek_belirsiz(self, word, ek):
        from latex_pipeline.sanitizer import ek_uyumla
        assert ek_uyumla(word, ek) is None
