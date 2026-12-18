# Zamanlama: GitHub Actions cron gecikmeleri

Durum: 2026-12-17. Ölçüm kaynağı: `Enesp4rl4k/esham` deposundaki "Esham Yayın Döngüsü" koşuları (GitHub Actions API koşu listesi ve koşu günlükleri, 15-16 Aralık 2026, 32 zamanlanmış koşu).

## Ölçülen gecikmeler

Gecikme = koşunun GitHub'da oluşturulma anı (`createdAt`) − o işin cron saati (UTC). Koşuyu hangi güne ait saydığımız, "o koşunun commit mesajındaki cron ifadesi + en yakın önceki planlı an" kuralıyla bulundu; bu yüzden değerler **alt sınırdır** (bir gün tamamen kaçmışsa gerçek gecikme 24 saat daha fazla olurdu).

| Ölçü | Değer |
| --- | --- |
| En küçük gecikme | 6,4 sa |
| Ortanca | 15,9 sa |
| %90'lık dilim | 20,2 sa |
| En büyük | 20,6 sa |

Örnekler (UTC):

| İş | Planlı | Gerçek başlangıç | Gecikme |
| --- | --- | --- | --- |
| Günlük bülten (`30 5`) | 15 Ara 05:30 | 16 Ara 01:27 | ~20 sa |
| Günlük bülten (`30 5`) | 16 Ara 05:30 | 16 Ara 16:14 | 10 sa 44 dk |
| BIST açılış (`20 7`) | 16 Ara 07:20 | 16 Ara 18:07 | 10 sa 47 dk |
| VİOP gün içi (`45 11`) | 16 Ara 11:45 | 16 Ara 20:24 | 8 sa 39 dk |
| Kapanış (`15 15`) | 16 Ara 15:15 | 16 Ara 22:36 | 7 sa 21 dk |

Desen: gecikme sabit değil, **toplu**. Bir günün işleri GitHub tarafından öbek hâlinde başlatılıyor (16 Aralık'ta 01:27-07:48 UTC arası 20 koşu, sonra 16:14-23:15 UTC arası ~17 koşu) ve `concurrency: esham-publish` grubu yüzünden art arda, her biri ~5 dk sürerek çalışıyor. Öbekteki ilk iş en geç, son iş en az gecikmeli. Kuyrukta bekleyen koşu yenisiyle değiştiği için bazıları iptal oluyor (16 Aralık 16:18 UTC iptal).

Not: bu, GitHub'ın zamanlanmış iş akışları için verdiği "yoğun zamanlarda gecikebilir" davranışıyla uyumludur; kesin nedeni (yük, depo etkinliği, hesap sınırları) dışarıdan ölçemeyiz.

## Bu PR ne yapıyor, ne yapmıyor

Yapıyor: gecikmeyi **düzeltmeden**, gecikmiş bir koşunun yanlış şey söylemesini engelliyor. Zaman damgalı her rapor için gerçek koşu anına (Europe/Istanbul, UTC+3) bakılır: zamanında ise olduğu gibi, geç ama içerik hâlâ doğruysa başlıkta/metinde gerçek saatle, anlamını yitirmişse hiç yayınlanmaz (günlükte `ZAMANLAMA ATLANDI` satırı). Ayrıntı: `bot/esham/timing.py`.

Yapmıyor: işleri doğru saatte çalıştırmak. Aşağıdakilerin hiçbiri uygulanmadı; hepsi sahibin kararı ve çoğu `.github/**` ya da gizli anahtar/hesap gerektirir.

## Tam saatli çalışma seçenekleri (sahibin kararı)

| # | Seçenek | Maliyet | Emek | Not |
| --- | --- | --- | --- | --- |
| 1 | **Dış tetikleyici**: Cloudflare Workers Cron Trigger (ya da benzeri bir zamanlayıcı servisi) GitHub'a `workflow_dispatch` API çağrısı yapar | Cloudflare Workers ücretsiz katmanında cron tetikleyici var (cadastrum zaten ücretli planda); GitHub'da ek ücret yok | ~yarım gün. Gerekenler: `actions:write` yetkili ince ayarlı kişisel erişim anahtarı (süresi dolar, yenilenmeli), Worker kodu, iş akışında `viop` seçeneğinin `--publish` ile eşlenmesi (`.github/**` değişikliği) | `workflow_dispatch` olayları da aynı kuyruğa girer ama cron gibi saatlerce geciktiği ölçülmedi (**bu repoda doğrulanmadı**, denenmeli). Cron satırları iş akışından kaldırılmalı yoksa çift koşu olur |
| 2 | **Botu GitHub dışında çalıştırmak** (VPS/Render; depoda `RENDER_KURULUM.md` ve `run` komutu var) | Küçük bir sunucu için aylık birkaç ABD doları (tutar doğrulanmadı) | 1-2 gün: git push yetkisi, Cloudflare dağıtımı, Telegram gönderimi akışı bugünkü iş akışının adımlarını taşımalı | Zamanlama tam olur; ama bugün Actions'ın yaptığı yayın kapısı/derleme/dağıtım zincirini yeniden kurmak gerekir; işletme yükü sahibe geçer |
| 3 | **Cron dakikalarını yoğun olmayan dakikalara kaydırmak** (`:30`, `:00`, `:15` yerine `:07`, `:23`, `:41` gibi) | Ücretsiz | ~1 saat (`.github/workflows/esham-schedule.yml`, `case` satırları aynı anda değişmeli) | GitHub'ın kendi önerisi budur; kazancı ölçülmeden söz verilemez (bu depoda 6-20 sa gecikme var, dakika seçimi tek başına yetmeyebilir). Düşük riskli, önce denenebilir |
| 4 | **Seans içi işleri azaltmak/birleştirmek** (sabah bülteni + e-posta + global rapor tek koşu, 15 dk'lık haber taraması seyreltmek) | Ücretsiz | ~yarım gün + ürün kararı | Koşu sayısı azalınca kuyruk kısalır, ama gecikme nedeni kuyruk uzunluğu değilse etkisi sınırlı |
| 5 | **Hiçbir şey yapmamak**: bu PR'daki koruma yeter | Ücretsiz | 0 | Sabah bülteni/açılış gibi saate bağlı raporlar çoğu gün hiç yayınlanmaz (içerik doğru kalır ama eksik). Haftalık/akşam raporları büyük kısmı etkilenmez |

Öneri değil, karar gerektiren fark: seçenek 5 kullanıcıya "sabah bülteni yok" olarak görünür; 1 ve 2 bunu gidermek için tek yoldur, 3 ucuz bir ilk deneme olabilir.

## Sahibin karar vermesi gerekenler

1. Sabah/açılış gibi raporlar için tam saat gerekli mi, yoksa "geç ama dürüst" yeterli mi?
2. Gerekliyse seçenek 1 mi 2 mi (hesap/anahtar ve işletme sorumluluğu sahibe ait).
3. Seçenek 3 denenecekse `.github/**` değişikliğine onay.
4. Borsa İstanbul 2027 resmî tatil takvimi yayımlanınca `bot/esham/timing.py` içindeki `BIST_HOLIDAYS` listesine eklenmeli (yalnız 2026 ve 1 Ocak 2027 yazılı; bu PR'da kaynaktan doğrulanamadı: Borsa İstanbul sayfasına erişilemedi).
