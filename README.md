<h1 align="center">Kitapçevir</h1>

<p align="center">
  <strong>Akademik ve teknik kitapları Türkçeye çeviren, sonucu dizgisi yapılmış bir PDF olarak veren macOS uygulaması</strong><br>
  PDF / EPUB &rarr; Türkçe PDF &mdash; formüller, şekiller, tablolar, dipnotlar ve çapraz referanslar yerinde kalır
</p>

<p align="center">
  <a href="https://github.com/berketez/kitap_cevir/releases/latest"><img src="https://img.shields.io/github/v/release/berketez/kitap_cevir?style=flat-square&label=S%C3%BCr%C3%BCm" alt="Sürüm"></a>
  <img src="https://img.shields.io/badge/Platform-macOS_%28Apple_Silicon%29-000?style=flat-square&logo=apple" alt="macOS (Apple Silicon)">
  <img src="https://img.shields.io/badge/Dizgi-XeLaTeX-008080?style=flat-square&logo=latex" alt="XeLaTeX">
  <img src="https://img.shields.io/badge/Lisans-GPL--3.0-blue?style=flat-square" alt="GPL-3.0">
</p>

<p align="center">
  <a href="https://github.com/berketez/kitap_cevir/releases/latest"><strong>DMG'yi indir</strong></a>
  &nbsp;·&nbsp; <a href="docs/KURULUM_VE_KULLANIM.md">Kurulum ve kullanım rehberi</a>
  &nbsp;·&nbsp; <a href="docs/Kullanma_Kilavuzu.pdf">PDF kılavuz</a>
</p>

---

Genel amaçlı çeviri araçları akademik kitabı bozar: LaTeX komutlarını çevirir, denklem numaralarını karıştırır, çapraz referansları koparır, aynı terimi her sayfada başka türlü çevirir. Kitapçevir kitabı önce LaTeX'e dönüştürür, teknik öğeleri (denklemler, `\ref` / `\cite` / `\label`, şekiller, tablolar) çeviriden ayırıp korur, yalnız doğal dildeki metni çevirtir ve sonucu kalite denetiminden geçirip XeLaTeX ile dizer.

*In English: Kitapçevir is a macOS (Apple Silicon) app that translates academic and technical books (PDF/EPUB) into Turkish and typesets the result with XeLaTeX, keeping equations, figures, tables, footnotes and cross-references intact.*

> **Durum:** Sürüm 1.1.2. Geliştirme tamamlandı; yeni özellik planlanmıyor.

## Öne çıkanlar

- **İki çeviri yolu.** "PDF'den TeX çıkar" ile çeviriyi siz ya da bir yapay zekâ asistanı (ör. Claude Code) yaparsınız, "Yerel model ile çevir" ile bilgisayarınızdaki model çevirir. İkisinde de dizgi ve denetim aynıdır.
- **Altı kaynak dil.** İngilizce, Almanca, Rusça, Fransızca, İspanyolca, İtalyanca. Hedef dil her zaman Türkçe.
- **Kayıpsız çeviri.** Hiçbir cümle, dipnot, tablo hücresi ya da altyazı bilerek atlanmaz. Yalnız sayfalama artıkları (sayfa numarası, sızmış üst bilgi, devam eden tablonun yinelenen başlığı) silinir ve sayılır. Kalite denetiminin kayıpsızlık bölümü, kanıtı bulunan her içerik kaybını ya da eklenen içeriği konumuyla `qc_report.txt`'e yazar.
- **Kaynak PDF'den onarım.** PDF çıkarımının (Marker) düşürdüğü kalın/italik vurgu (kod bloklarındakiler dahil), çerçeveli kutular (zemin ve çizgi rengiyle), dipnot numaraları, bölünmüş paragraf ve tablolar, kesintili numaralı listeler ve dar bağlantılar kaynak PDF'nin metin ve çizim katmanından geri getirilir. Taranmış sayfalar macOS'un metin tanımasıyla ikinci kez okunur.
- **Kitap sözlüğü.** Her kitap kendi terim sözlüğünü (`glossary_shared.tsv`) kaynak dilde tutar; terim tutarlılığı bu sözlükle denetlenir.
- **Kalite denetimi.** Çevrilmeden kalan cümle, bozulan formül, kayan numara, eksik dipnot ve yapı farkları raporlanır; derleme günlüğünden TeX hataları ve eksik glifler okunur.
- **Yerel ve çevrim dışı.** Yerel model yolunda metin internete gönderilmez. Önerilen model Hy-MT2 7B; `models/` klasöründeki MLX ve GGUF modelleri, Ollama, LM Studio ve OpenAI uyumlu yerel sunucular da seçilebilir.
- **Kesintiden devam.** Yarıda kalan yerel model çevirisi kaldığı yerden sürer; bitmiş parçalar yeniden çevrilmez.

## İndir ve kur

1. [Releases](https://github.com/berketez/kitap_cevir/releases/latest) sayfasından `Kitapcevir-1.1.2.dmg`'yi indirin, açın ve **Kitapçevir**'i **Uygulamalar** klasörüne sürükleyin.
2. Uygulama imzasızdır. İlk açılışta Finder'da uygulamaya sağ tıklayıp **Aç**'ı seçin. macOS 15 ve sonrasında gerekirse **Sistem Ayarları → Gizlilik ve Güvenlik → Yine de Aç**.
3. Uygulamanın içindeki **kurulum sihirbazı** Mac'inizi denetler, lisansları gösterip onaylatır ve seçtiğiniz bileşenleri yayıncılarının sunucularından indirir. Zorunlu kurulum (Hafif TeX ile) yaklaşık 3,8 GB indirir, diskte 5 GB yer kaplar. Hy-MT2 7B çeviri modeli isteğe bağlıdır (yaklaşık 16 GB).

**Gereksinim:** macOS 14 ya da sonrası, Apple Silicon (M serisi) Mac. Uygulama Intel Mac'te, Linux'ta ve Windows'ta çalışmaz.

## Donanım gereksinimi

**PDF'den TeX çıkar** her Apple Silicon Mac'te çalışır. **Yerel model ile çevir** güçlü donanım ister. Uygulama Mac'in kullanılabilir belleğini ölçer ve her modelin tahmini bellek gereksinimiyle karşılaştırır:

- **Hy-MT2 7B'nin tam (bf16) sürümü en az 32 GB belleği olan bir Mac ister.** Uygulamanın hesabına göre model en az yaklaşık 20 GB kullanılabilir bellek gerektirir; 16, 18 ve 24 GB'lık Mac'lere sığmaz ve listede "bu Mac'e sığmaz" diye işaretlenir.
- **16–24 GB'lık Mac için Hy-MT2 7B'nin 8 bit nicemlenmiş sürümü önerilir** (diskte ~8 GB; çeviride en az ~10,8 GB kullanılabilir bellek ister, 16 GB'ta dar sığar). Tam model sığmadığında uygulama bu sürümü ve kurulum komutunu kendisi gösterir; kurulumu: [kurulum rehberi, "16–24 GB Mac'te Hy-MT2 7B (8 bit sürüm)"](docs/KURULUM_VE_KULLANIM.md#27-1624-gb-macte-hy-mt2-7b-8-bit-sürüm). 8 bit sürüm daha az bellek ister; tam sürümle kalite farkı ölçülmedi.
- **Başka modeller de seçilebilir:** `models/` klasörüne bırakılan daha küçük ya da nicemlenmiş bir MLX klasörü ya da GGUF dosyası, Ollama, LM Studio ya da OpenAI uyumlu yerel bir sunucudaki bir model.
- **8 GB'lık Mac'te yerel model önerilmez.** Bu Mac 4 bit nicemlenmiş bir 7B modeli bile çalıştıramıyorsa kart nedenini sayılarla yazarak kapanır, komut satırı da çıkarımdan önce durur; formüle göre bu 8 GB'lık Mac'lerde olur.

Formül, ölçümler ve kaynakları: [docs/DONANIM_VARSAYIMLARI.md](docs/DONANIM_VARSAYIMLARI.md).

## İki çeviri yolu

| | **PDF'den TeX çıkar** (önerilen) | **Yerel model ile çevir** |
|:--|:--|:--|
| Çeviriyi kim yapar | Siz ya da bir yapay zekâ asistanı | Bu Mac'teki çeviri modeli (önerilen: Hy-MT2 7B) |
| Çeviri modeli | Gerekmez | Gerekir (Hy-MT2 7B diskte ~16 GB) |
| Donanım | Her Apple Silicon Mac | Güçlü donanım (aşağıda "Donanım gereksinimi") |
| Kalite | Çeviriyi yapana bağlı; en iyi sonuç bu yoldadır | Seçilen modele bağlı; çıktı gözden geçirilmemiş makine çevirisidir |
| Akış | TeX'i çıkar → çevir → derle | Kitabı baştan sona kendisi çevirir ve dizer |

**PDF'den TeX çıkar:** Uygulama kitaptan çevrilmeye hazır `EXPORT.tex`'i çıkarır. Çeviriyi aynı klasöre `EXPORT_TR.tex` adıyla kaydedersiniz; uygulama onu dizip Türkçe PDF üretir. Kaynak kodla çalışıyorsanız proje klasöründe Claude Code'a **"bu kitabı çevir"** demeniz yeter: asistan [CEVIRI_TALIMATI.md](CEVIRI_TALIMATI.md)'ye göre çıkarır, çevirir ve derler.

**Yerel model ile çevir:** Model kitabı baştan sona çevirir; kalite denetimi ve dizgi kendiliğinden ilerler. Çeviri kalitesi seçilen modele bağlıdır; çıktı, bir insanın gözden geçirmediği makine çevirisidir. Çıktının başında, metnin hangi modelle çevrildiğini ve gözden geçirilmemiş bir taslak olduğunu yazan kısa bir künye bulunur. Kitap sözlüğü çeviriden önce hazırlanır; parçada geçen terimler karşılıklarıyla birlikte modele verilir. Sözlük arayüzde düzenlenebilir. Yarıda kalan iş kaldığı yerden sürer.

**Yerel modelin kaynakları:** Önerilen model **Hy-MT2 7B**'dir (Tencent; Apache-2.0; MLX ile çalışır); en çok sınanan model budur. Model listesinden şunlar da seçilebilir: `models/` klasöründeki (DMG kurulumunda `veri/models/`) bir MLX klasörü ya da GGUF dosyası, Ollama, LM Studio ya da OpenAI uyumlu başka bir yerel sunucu. Bunlar desteklenir; boru hattı (kalite denetimi, kayıpsızlık denetimi, dizgi) her modelde aynı çalışır, çeviri kalitesi ise seçilen modele bağlıdır. **Modelleri tara** yalnız `models/` klasörüne ve bu bilgisayarda açık sunuculara bakar (varsayılan adresler: `config/defaults.py`); başka yerdeki bir model `models/` altına sembolik bağla konur. Çeviri belleği model başına ayrıdır. Düşünen modellerde düşünme resmî yolla kapatılabiliyorsa kapatılır, kapatılamıyorsa model düşünerek çevirir. Seçili model kullanılamıyorsa iş çevirmeden durur (komut satırında çıkış kodu 5). Ayrıntı: [docs/YENI_MODEL_EKLEME.md](docs/YENI_MODEL_EKLEME.md).

**Yerel modelde dil denetimi:** İngilizceden başka kaynak dillerde çeviri kalitesi seçilen modele bağlıdır; Hy-MT2 7B ile bu dillerden yalnız kısa Almanca ve Rusça deneme belgeleri sınandı. Kitabın dili iki kapıda ölçülür: **ön kapı** çıkarımdan önce PDF'nin metin katmanına ya da EPUB metnine bakar, **tam kapı** çıkarımdan sonra çıkarılan metni ölçer. Kitap desteklenmeyen bir dildeyse iş çeviri başlamadan çıkış kodu 4 ile durur ve arayüz "Yerel model bu kitabı çevirmedi: kitabın dili desteklenmiyor" der. Tespit yanlışsa dil arayüzdeki **Kaynak dil** listesinden ya da komut satırında `--kaynak-dil KOD` ile seçilir; iki kapıyı birden atlayan `--dil-kontrolu-yok` bayrağı arayüzde yoktur.

## Nasıl çalışır?

```mermaid
flowchart LR
    A["Kitap<br/>PDF / EPUB"] --> B["Çıkarım<br/>Marker · EPUB ayrıştırıcı"]
    B --> C["Kaynak PDF'den onarım<br/>vurgu · kutu · dipnot · liste"]
    C --> D["LaTeX dönüşümü<br/>EXPORT.tex"]
    D --> E{"Çeviri"}
    E -->|"PDF'den TeX çıkar"| F["Siz ya da yapay zekâ asistanı<br/>EXPORT_TR.tex"]
    E -->|"Yerel model ile çevir"| G["Yerel model<br/>çeviri belleği · kitap sözlüğü"]
    F --> H["Temizlik ve kalite denetimi"]
    G --> H
    H --> I["XeLaTeX dizgisi<br/>Türkçe PDF"]
```

TeX yolunda derleme *manuel çeviri kipinde* çalışır: yapısal denetimler aynen yapılır, ama çevirmenin sözcük seçimlerinin üzerine yazılmaz. EPUB kaynaklı kitapta Türkçe EPUB de üretilir.

## Kullanım

**Arayüz.** Kitabı (PDF ya da EPUB) sürükleyin; iki kart belirir.

- **PDF'den TeX çıkar:** "1 · TeX'i çıkar" → `EXPORT.tex` → çeviriyi `EXPORT_TR.tex` olarak kaydedin → "2 · Çevrilmiş TeX'i derle" → PDF.
- **Yerel model ile çevir:** model ve kaynak dil seçilir → "Çevir". Seçili model kullanılamıyorsa düğme kapalı kalır, nedeni altında yazar. "Sözlüğü hazırla" çeviriden önce yalnız kitap sözlüğünü hazırlar; sözlük Terimler sekmesinde düzeltilip öyle çevrilir. İş yarıda kalmışsa "Çevir"in yerinde "Kaldığı yerden devam" ve "Baştan çevir" çıkar.
- **Araçlar:** Terimler (kitabın sözlüğü; düzenlenebilir), Bellek (çeviri belleği), Karşılaştırma (iki PDF'nin sayfa sayfa farkı).

İlerleme yalnız gerçek sayaçlardan (faz, sayfa, segment, geçen süre) gösterilir; iş "İptal" ile durdurulabilir. Sonuçta "PDF'yi aç" ve "İndir" düğmeleri çıkar.

**Komut satırı** (kaynak koddan kurulumda):

```bash
python 1_cikar.py kitap.pdf                    # → output/<ad>/EXPORT.tex
python 2_derle.py output/<ad>/EXPORT_TR.tex    # → Türkçe PDF
python translate_book.py kitap.pdf             # yerel modelle baştan sona çeviri
python translate_book.py kitap.pdf --resume    # yarıda kalan çeviriyi aynı modelle sürdür
python -m core.mt_engines.discovery            # bulunan modeller ve sunucular
```

## Kaynak koddan kurulum

Apple Silicon Mac, arm64 Python 3.12 ve XeLaTeX içeren bir TeX dağıtımı gerekir.

```bash
git clone https://github.com/berketez/kitap_cevir.git kitapcevir
cd kitapcevir
python3.12 -m venv venv && source venv/bin/activate
pip install --no-deps -r requirements.txt   # --no-deps gerekli; requirements.txt başındaki nota bakın
brew install --cask mactex                  # XeLaTeX yoksa
streamlit run app.py                        # → http://127.0.0.1:8501
```

Marker kendi modellerini (~3,5 GB) ilk PDF'de indirir. Yerel model yolu için Hy-MT2 7B'yi indirin (yaklaşık 16 GB; MLX ağırlıkları doğrudan yükler, dönüştürme gerekmez):

```bash
./venv/bin/hf download tencent/Hy-MT2-7B --revision 9b0eb4e8f001def3e5ff6469a0ac96fdb39ec223 --local-dir models/hymt2-7b
```

GGUF dosyasını Ollama ya da LM Studio olmadan doğrudan açmak için isteğe bağlı llama-cpp-python gerekir:

```bash
CMAKE_ARGS="-DGGML_METAL=on" ./venv/bin/pip install llama-cpp-python
```

Testler çeviri modeli gerektirmez: `pip install pytest && python -m pytest -q`.

## Belgeler

- [Kurulum ve kullanım rehberi](docs/KURULUM_VE_KULLANIM.md): her ekran, her seçenek, çıkış kodları, veri klasörleri
- [Yeni model ekleme](docs/YENI_MODEL_EKLEME.md): MLX klasörü, Ollama, LM Studio, GGUF
- [Donanım varsayımları](docs/DONANIM_VARSAYIMLARI.md): bellek formülü, ölçümler ve kaynakları
- [PDF kılavuz](docs/Kullanma_Kilavuzu.pdf)

## Bilinen sınırlamalar

- Yalnız macOS + Apple Silicon.
- "Yerel model ile çevir" yolunun çıktısı gözden geçirilmemiş makine çevirisidir. Kalite seçilen modele bağlıdır ve TeX yolundaki dikkatli çeviriden belirgin biçimde düşüktür.
- Kayıpsızlık denetimi içeriği kanıtla arar: iz bırakmayan bir kayıp gözden kaçabilir, cümleye başka sözcüklerle katılan bir parantez içi açıklama seyrek olarak kayıp görünebilir. Rapordaki satırı kaynağıyla karşılaştırın.
- Hy-MT2 7B'nin tam sürümü en az 32 GB bellek ister. 16–24 GB'lık Mac için önerilen 8 bit sürümün tam sürüme göre kalitesi ölçülmedi.
- Kaynak PDF'den onarımların çoğu metin katmanı gerektirir. Taranmış sayfalarda (kitabın yalnız bir bölümü taranmışsa o sayfalarda) metin macOS'un metin tanımasıyla ikinci kez okunur: çıkarımın düşürdüğü düzyazı geri konur, dikey çizgili tablolarda tek satıra sıkışmış satırlar sayfadaki yerlerine göre açılır. Yerine konamayan metin, denklem numarası, altyazı, tablo ve okumaların ayrıştığı tablo hücreleri kitap klasöründeki `sayfa_denetimi.json`'da sayfa numarasıyla listelenir. Formüllerin içeriği bu denetime girmez, dikey çizgisi olmayan tablo açılmaz, cümle içinden düşen kısa sözcük gözden kaçabilir.
- Kod bloğunda yalnız renkle ayrılan sözdizimi gösterilmez; kalın ve italik, metin katmanı olan PDF'lerde kaynaktan alınır.

## Telif notu

Bu depo yalnız pipeline kodunu içerir. Kitap dosyaları ve çeviri çıktıları depoya eklenmez; üretilen çeviriler yalnız kişisel kullanım içindir (FSEK m. 38).

## Lisans

Telif hakkı © 2026 Berke Tezgöçen. Kitapçevir GNU GPL v3.0 ile dağıtılır; tam metin [`LICENSE`](LICENSE) dosyasındadır.

Kullandığı ya da kurulumda indirdiği üçüncü taraf bileşenler kendi lisanslarıyla gelir; bağlayıcı olan resmî metinlerdir:

- **Marker ve Surya** (PDF çıkarımı): kod GPL-3.0-or-later; model ağırlıkları Datalab'ın model lisansıyla sunulur ([marker](https://github.com/datalab-to/marker), [surya](https://github.com/datalab-to/surya)). Sihirbaz indirmeden önce lisansı gösterip onay ister.
- **PyMuPDF** (GNU AGPL-3.0 ya da Artifex ticari lisansı) ve **EbookLib** (GNU AGPL-3.0-or-later): [PyMuPDF](https://github.com/pymupdf/PyMuPDF), [ebooklib](https://github.com/aerkalov/ebooklib).
- **Hy-MT2 7B** (isteğe bağlı çeviri modeli, Tencent): Apache-2.0 ([model sayfası](https://huggingface.co/tencent/Hy-MT2-7B)); lisans metni (`LICENSE.txt`) modelle birlikte iner. Kitapçevir bağımsız bir projedir; Tencent ile bağlantılı değildir, Tencent tarafından desteklenmez ya da onaylanmaz.
- **TeX:** tectonic (MIT); tectonic'in indirdiği TeX paketleri ve MacTeX, TeX Live bileşenlerinin kendi özgür lisanslarıyla gelir.

Uygulamadaki **Bileşenler → Lisanslar** bağlantısı, Kitapçevir'in GPL metnini, kaynak kodu bağlantılarını ve kurulan bileşenlerin lisans dosyalarını içeren klasörü açar.
