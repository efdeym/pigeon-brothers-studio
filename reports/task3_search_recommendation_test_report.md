# Task 3 — Search and Recommendation Accuracy

## Son doğrulama özeti

Bu rapor, Görev 3 için son kod ve test doğrulamalarını yansıtır. Önceki rapor sürümlerindeki test sayıları ve eski hata listeleri tarihsel sonuçlardır; aşağıdaki son koşularla güncellenmiştir.

| Kontrol | Sonuç | Açıklama |
|---|---|---|
| Backend test paketi | **PASS — 171/171** | Son tam backend test koşusu; başarısız test yok. |
| Intro odaklı testler | **PASS — 20/20** | `test_why_explanations.py` odaklı koşu. |
| Frontend production build | **PASS** | `npm run build` (`tsc -b && vite build`). |
| `git diff --check` | **PASS** | Kod değişiklikleri sonrası çalıştırıldı. |
| Gerçek katalog API istekleri | **PASS — 2/2** | Her iki istek HTTP 200, `web=false`, relaxation yok. |
| Gerçek tarayıcı E2E | **NOT RUN** | Manuel tarayıcı doğrulaması yapılmadı. |

## Son gerçek API doğrulaması

İstekler yerel backend’e gönderildi. Health endpoint’i `titles=3590` bildirdi. Web/TMDB araması isteklerde kapalı tutuldu.

| İstek | Uygulanan filtre | HTTP / gevşetme | Dönen filmler | Intro kontrolü |
|---|---|---|---|---|
| 2000 sonrası Fransız komedisi | `genres=["Comedy"]`, `min_year=2001`, `country="FR"` | **200**; `relaxed=false`, `dropped=[]`, `used_web=false` | Amélie (2001), The Spanish Apartment (2002), The Triplets of Belleville (2003) | **PASS** — başlıklar, yıl/tür ve varsa yönetmen bilgisi seçilen kartların metadata’sından üretildi; dahili ID veya kart dışı hikâye/oyuncu bilgisi yok. |
| Türkiye yapımı filmler | `country="TR"` | **200**; `relaxed=false`, `dropped=[]`, `used_web=false` | Red Istanbul (2017), Oh, Beautiful Istanbul (1966), The Turks Must Be Crazy (2009) | **PASS** — intro, dönen kartların başlık/yıl/tür/yönetmen metadata’sıyla tutarlı; dahili ID veya kart dışı hikâye/oyuncu bilgisi yok. |

## Önceki gerçek API doğrulamaları

Önceki Task 3 gerçek backend/katalog testlerinde elde edilen sonuçlar korunmuştur. Mock/fixture testleri gerçek katalog testi olarak değerlendirilmemiştir.

### Tekil filtreler

| Filtre | Gerçek API sonucu |
|---|---|
| Comedy türü | **PASS** — dönen kartların tür metadata’sı filtreyle eşleşti. |
| Horror hariç tutma | **PASS** — Horror filmleri dönmedi. |
| Yıl sınırı | **PASS** — dönen filmlerin yılları uygulanan sınırla uyumluydu. |
| En fazla 120 dakika | **PASS** — bilinen runtime metadata’sı sınıra uydu. |
| Türkiye (`TR`) | **PASS** — dönen filmlerin ülke metadata’sında Türkiye vardı. |
| Christopher Nolan kişi filtresi | **PASS** — kişi filtresiyle eşleşen filmler döndü. |
| Minimum 7 puan | **PASS** — `min_rating` TMDB `vote_average` alanına uygulandı; IMDb puanı ayrı alandır. |
| Yaş sertifikası | **BLOCKED** — gerçek katalog health yanıtında `has_certs=false`; sertifika filtresi doğrulanamadı. |

### Sohbetten öneriye akış, relaxation ve NO_MATCH

- Önceki gerçek `/api/chat` → `/api/recommend` senaryolarında sohbet filtreleri recommendation isteğine taşındı. Özet ile uygulanan filtreler arasında raporlanmış bir çelişki yoktu.
- “Bilmiyorum”, “Fark etmez” ve tüm soruları atlama cevapları taste/filter verisini kirletmedi. Yalnızca mood belirtme senaryosu gereksiz yapılandırılmış filtre üretmedi.
- Sağlayıcısız “en az 7 puan” isteği TMDB puanı olarak ele alındı ve kullanıcıya puan kaynağı açıklandı. Açık IMDb filtresi TMDB filtresine çevrilmedi; IMDb’ye göre filtreleme desteklenmiyor.
- Dar `IS` + 1950 + Animation aramasında backend relaxation uyguladı: `relaxed=true`, `dropped=["genres","min_year","max_year"]`; ülke filtresi korundu.
- Horror hariç tutma filtresi relaxation sırasında kaldırılmadı.
- Sonuç bulunmayan kişi araması yapılandırılmış `NO_MATCH` yanıtı verdi.
- Panelden kilitlenen filtrelerin gevşetilmeden korunduğu gerçek API akışında doğrulandı.

### Tekrarlar ve feedback

- Gerçek öneri listelerinde aynı film yinelenmedi.
- Watched, dislike ve swap akışları gerçek backend kodu ve Chroma ile, uygulamanın kalıcı kullanıcı verisini etkilemeyen geçici SQLite kullanılarak doğrulandı. İşaretlenen hedef film sonraki öneride tekrar dönmedi.
- Bu kontroller için geçici servis/veritabanı kullanıldı; kalıcı kullanıcı verisi değiştirilmedi.

## Intro ve API sözleşmesi düzeltmeleri

- Önceki gerçek API testlerinde görülen, modelin intro içinde kartla ilgisiz hikâye ve başka film bilgileri üretmesi **çözüldü**; artık açık hata olarak değerlendirilmemektedir. Model yalnızca aday seçer; intro seçilen kartların başlık, yıl, tür ve yönetmen metadata’sından deterministik oluşturulur. Geçersiz JSON veya prompt yankısı kullanıcıya gösterilmez.
- Intro regresyon testleri The Spanish Apartment, Windfall, doğrulanmamış oyuncu/yönetmen iddiaları, birden fazla filmde metadata ayrışması, prompt echo, Türkçe/İngilizce çıktı ve metadata tabanlı fallback durumlarını kapsar.
- `frontend/src/types.ts` içindeki kullanılmayan ve backend’in başarılı yanıtında bulunmayan zorunlu `web_note` alanı kaldırıldı. TypeScript/API sözleşmesi bu şekilde hizalandı.
- Önceki rapordaki 115 test / 86 PASS / 29 FAIL gibi ara toplamlar eski anlık görüntülerdir ve son sonuç değildir. Güncel tam koşu **171/171 PASS**’tır.

## Doğrulanamayanlar ve sınırlamalar

- **Age certificate:** Chroma koleksiyonunda sertifika verisi yok (`has_certs=false`); sertifika filtresi gerçek katalogda doğrulanamadı.
- **TMDB/web:** API anahtarı mevcut değil (`no_key`). Gerçek web/TMDB isteği yapılmadı; ilgili gerçek API testlerinde `web=false` kullanıldı.
- **Tarayıcı:** Manuel tarayıcı üzerinden uçtan uca doğrulama yapılmadı.

## Sonuç

Görev 3’ün backend testleri, frontend üretim derlemesi, son iki gerçek katalog recommendation isteği ve önceki gerçek API filtre/chat/relaxation/NO_MATCH/feedback kontrolleri başarılıdır. Intro artık yalnızca seçilen film kartlarının doğrulanmış metadata’sına dayanır; `web_note` frontend tipi kaldırılarak API sözleşmesi düzeltildi. Kalan doğrulama sınırları sertifika verisinin olmaması, TMDB anahtarının bulunmaması ve manuel tarayıcı testinin yapılmamış olmasıdır.
