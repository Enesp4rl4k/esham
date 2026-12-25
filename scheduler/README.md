# Esham zamanlayıcısı (Cloudflare Worker)

> **Durum: hazırlık.** Bu klasörü birleştirmek hiçbir şeyi değiştirmez. Worker yayında değildir, anahtar yoktur; bot hâlâ GitHub'ın kendi zamanlayıcısıyla çalışır.

## Ne yapar

GitHub, botun zamanlanmış işlerini saatlerce geç başlatıyor (18–24 Aralık 2026 medyanı 6 sa 42 dk). Bu küçük Worker saati gelince GitHub'a "şu dilimi şimdi çalıştır" der. Bot yine GitHub Actions'ta koşar; yalnız tetikleyen değişir.

- Dilim tablosu tek yerde: [`src/slots.js`](src/slots.js) (18 dilim, saatler UTC; TR = UTC+3). Test, tabloyu `esham-schedule.yml` ile karşılaştırır.
- Cloudflare'de **tek cron** var: hafta içi 05:00–16:55 UTC arası 5 dakikada bir. Worker, planlanan ana denk gelen dilim varsa tetikler, yoksa hiçbir şey yapmaz.
- `DRY_RUN` tam olarak `"0"` değilse yalnız kayıt yazar, GitHub'a istek atmaz.
- 5xx, ağ hatası ve hız sınırında en çok 3 kez yeniden dener (5, 20, 80 sn; GitHub daha uzun bekleme isterse ona uyar). Sonunda olmazsa Cloudflare'de tetik "hata" görünür.
- Dışarıdan çağrılamaz: web adresi ve `fetch` işleyicisi yoktur.
- Her kayıtta dilim, planlanan an, gecikme (`lagMs`) ve GitHub koşu numarası (`runId`) bulunur. Anahtar kayda yazılmaz.

## Önce: iş akışında gereken değişiklik

Bütün komutlar elle çalıştırma listesinde var, ama elle çalıştırma zamanlanmış koşuyla **aynı işi yapmıyor**:

| Komut | Zamanlanmış koşu | Elle çalıştırma (bugün) |
|---|---|---|
| `viop` | `--publish` ile rapor yayınlar | yayınlamaz |
| `morning-report` | sonunda e-posta bülteni adımı da koşar | bülten adımı yok |
| `peer` | sektör haftaya göre döner | hep bankacılık |
| `news-stream` | en çok 5 haber | en çok 10 haber |
| `stocks` | 3 işçi | 4 işçi (varsayılan) |

`funds` aynıdır (varsayılan sınır zaten 200).

[`oneri/1-slot-girdisi.diff`](oneri/1-slot-girdisi.diff) bunu düzeltir. İş akışına `slot` ve `scheduled_at` girdilerini ekler, gecikmeyi koşuya yazar, bu klasörün testlerini CI'a bağlar. Ayrıca `queue: max` ile kuyrukta bekleyen raporun, arkadan gelen haber taraması yüzünden iptal edilmesini önler.

Bu değişiklik birleşmeden Worker gerçek moda alınırsa GitHub'ın tanımadığı girdi yüzünden isteği reddetmesi beklenir (422): yanlış iş koşmaz, ama Worker hiçbir şey de tetikleyemez.

## Sahibin adımları

Komutlar bu klasörde (`scheduler/`) çalıştırılır.

1. **İş akışı değişikliği.** `oneri/1-slot-girdisi.diff` ayrı bir PR olarak birleşir (`git apply scheduler/oneri/1-slot-girdisi.diff`, depo kökünde). GitHub cron'ları sürer. Denemek için Actions → "Esham Yayın Döngüsü" → *Run workflow*: `slot` alanına `50 12 * * 1-5` yazın. Günlükte `Çalıştırılıyor: macro` görünmeli. Bu gerçek bir koşudur, siteyi günceller.
2. **Kuru çalışmada yayına alma.** `npx wrangler@4 login`, sonra `npx wrangler@4 deploy`. Anahtar gerekmez, `DRY_RUN` "1" kalır.
3. **En az 2 iş günü izleme.** Cloudflare → Workers & Pages → `esham-scheduler` → Logs. Her dilim için `dry-run` kaydı olmalı ve `lagMs` küçük kalmalı (60000 = 1 dakika). Salı–Cuma günde 54, Pazartesi 56 kayıt beklenir.
4. **GitHub anahtarı.** GitHub → Settings → Developer settings → Fine-grained tokens → *Generate new token*.
   - Repository access: *Only select repositories* → yalnız `esham`
   - Permissions → Repository → **Actions: Read and write**. Başka izin eklemeyin ("Metadata: Read" kendiliğinden gelir).
   - Süre: 1 yıl. Bitişten iki hafta öncesine takvim hatırlatması koyun; süre dolunca hiçbir rapor çıkmaz.
5. **Anahtarı Cloudflare'e verme.** `npx wrangler@4 secret put GITHUB_TOKEN`; değeri yalnız komutun sorduğu yere yapıştırın. Dosyaya, sohbete ya da komut satırına yazmayın.
6. **Geçiş (Cumartesi öğleden sonra).** O gün dilim yoktur, Cuma'dan geciken koşular da bitmiş olur. Actions'ta bekleyen koşu kalmadığına bakın, sonra:
   1. `oneri/2-github-cron-kaldir.diff` ayrı PR olarak birleşir (GitHub cron'ları kalkar).
   2. `wrangler.jsonc` içinde `DRY_RUN` `"0"` yapılıp birleştirilir ve `npx wrangler@4 deploy` çalıştırılır.
7. **İlk gün kontrolü.** Pazartesi 08:35'te (TR) Actions'ta sabah koşusu başlamış olmalı. Yoksa Worker kayıtlarında `failed` satırına bakın: 401 = anahtar yanlış ya da süresi dolmuş, 403/404 = izin ya da depo seçimi eksik, 422 = 1. adım birleşmemiş.

**Geri dönüş:** Önce `DRY_RUN`'ı `"1"` yapıp `npx wrangler@4 deploy` çalıştırın, sonra 6.1'deki PR'ı geri alın (*Revert*). Sıra önemlidir: tersinde her iş iki kez koşar. O günün eksik raporu için 1. adımdaki gibi elle çalıştırın.

GitHub cron'ları dururken Worker'ı gerçek moda almayın. İki tetikleyici aynı işi iki kez başlatır.

## Maliyet

**Cloudflare: 0 $.** Ücretsiz plan sınırları ve bu Worker (belgeler 25 Aralık 2026'da okundu):

| | Ücretsiz plan | Bu Worker |
|---|---|---|
| Cron tetikleyici | hesap başına 5 (ücretli: 1.000) | 1 |
| İstek | günde 100.000 | günde 144 |
| İşlemci süresi | tetik başına 10 ms | çok küçük; yayında ölçülmedi |
| Tetik süresi | 15 dk | en kötü durumda birkaç dakika |
| Kayıt saklama | 7 gün, günde 0,5 GB | çok küçük |

18 ayrı cron ücretsiz plana sığmazdı; tek cron bu yüzden seçildi. En küçük cron aralığı 1 dakikadır.

**GitHub Actions: artabilir, geçişten önce bakın.** Haber taraması bugün gecikme yüzünden günde yaklaşık 2 kez koşuyor. Dakik tetiklemede tabloda yazdığı gibi **40 kez** koşar; toplam ayda yaklaşık 1.200 koşu olur. Depo herkese açıksa Actions ücretsizdir. Özelse GitHub Free ayda yaklaşık 2.000 dakika içerir, fazlası dakikası 0,006 $'dır: ortalama koşu süresindeki her dakika ayda yaklaşık 7 $ eder (içerilen dakikalar düşülmeden). Pahalı gelirse haber taraması seyreltilmelidir (tablo ve iş akışı birlikte değişir).

## Riskler

- **Anahtar sızarsa** bu depodaki iş akışları başlatılabilir, iptal edilebilir ve koşu günlükleri silinebilir; kod değiştirilemez, sırlar okunamaz. Çözüm: GitHub'da anahtarı silmek.
- **Hata e-postası yok.** Worker hatası yalnız Cloudflare'de görünür. `health.yml` içerik bayatlarsa e-posta attırır, ama o da GitHub'ın geciken cron'uyla çalışır.
- **Çift koşu ihtimali küçük ama sıfır değil.** GitHub isteği kabul edip yanıtı kaybolursa yeniden deneme ikinci koşuyu başlatır. Koşular sıraya girer.
- **Dakiklik garantisi yok.** Cloudflare belgesi kesin söz vermiyor; kuru çalışma bunu ölçmek içindir. Kaçan tetik kendiliğinden telafi edilmez.
- **Kuyruk.** Koşular tek tek çalışır. Uzun süren `stocks` arkasındaki işler birkaç dakika bekleyebilir.
- Cron değişikliğinin Cloudflare'e yayılması 15 dakikayı bulabilir.

## Dilim değiştirme

`src/slots.js` ile `esham-schedule.yml` içindeki `case` kolu birlikte değişir. Yeni dilim 05:00–16:55 UTC dışında ya da 5'in katı olmayan dakikadaysa `wrangler.jsonc` cron'u da değişir. Test: `npm test` (Node 22+, kurulum gerekmez).

## Değerlendirilen seçenekler

- **GitHub cron'larını :17, :43 gibi dakikalara kaydırmak:** GitHub saat başının yoğun olduğunu söylüyor, ama dilimlerin çoğu zaten :05, :15, :20, :45, :50'de ve yine saatlerce gecikiyor. Yeterli olması beklenmez.
- **PC'de Windows Zamanlanmış Görev:** ücretsiz, ama PC kapalı, uykuda ya da internetsizken rapor çıkmaz; anahtar da PC'de durur.
- **cron-job.org benzeri servis:** kurulumu en kolay olanı, ama GitHub anahtarını üçüncü bir tarafa vermek gerekir.
- **Cloudflare Worker (seçilen):** site zaten Cloudflare'de, yeni bir taraf eklenmez, ücretsiz planda kalır.

## Kaynaklar

Cloudflare: [sınırlar](https://developers.cloudflare.com/workers/platform/limits/), [cron](https://developers.cloudflare.com/workers/configuration/cron-triggers/), [ücret](https://developers.cloudflare.com/workers/platform/pricing/), [kayıtlar](https://developers.cloudflare.com/observability/pricing/).
GitHub: [dispatch](https://docs.github.com/en/rest/actions/workflows), [eşzamanlılık](https://docs.github.com/en/actions/how-tos/write-workflows/choose-when-workflows-run/control-workflow-concurrency), [Actions ücreti](https://docs.github.com/en/billing/concepts/product-billing/github-actions).
