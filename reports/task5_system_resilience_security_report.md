# Task 5 — Sistem, Dayanıklılık ve Güvenlik Raporu

**İncelenen Dal / Commit:** `main` (`e70940b`)  
**Kapsam:** Servis kesintileri, CORS başlıksız `500` hata yolları, API sağlığı, güvenlik & gizli bilgi taraması, veri kalitesi (`tr_movies.csv` ve `tmdb_5000_movies.csv`), poster mekanizması ve performans ölçümleri.

---

## 1. Doğrulama Durumu Özeti

| Kontrol Alanı | Durum | Yöntem |
|---|---|---|
| Güvenlik, `.env`, `.gitignore`, git geçmişi taraması | **DONE (Statik)** | `git log --all`, `git check-ignore`, `git ls-files`, kod incelemesi |
| Veri kalitesi (`tr_movies.csv`, `tmdb_5000_movies.csv`) | **DONE (Statik)** | Python CSV/JSON taraması + `backend/ingest.py` analizi |
| Poster mekanizması (`ensure_poster`, izinler, JPEG, `SafeImage`) | **DONE (Statik)** | Disk JPEG/izin testi + `recommender.py` & `SafeImage.tsx` incelemesi |
| Yanlış hata mesajı (CORS başlıksız `500` listesi) | **DONE (Kod Analizi)** | `backend/main.py` & `frontend/src/api.ts` incelemesi |
| Servis × hata davranışı tablosu | **DONE (Kod Analizi) / PENDING (Canlı)** | Kod üzerinden çıkarıldı; canlı backend ortamında teyit edilecek |
| API sağlığı (`/api/health`, `/api/ai-check`, `/api/models`, `/api/buzz`) | **DONE (Kod Analizi) / PENDING (Canlı)** | Şema uyumu doğrulandı; canlı Postman testi WSL ortamında yapılacak |
| Canlı prompt enjeksiyonu testi | **PENDING** | Canlı backend + Ollama ortamı bekleniyor |
| Performans ölçümleri (cold start, 7B, 3–5 eşzamanlı, uzun metin) | **PENDING** | Canlı backend + Ollama ortamı bekleniyor |

> **Ortam Notu:** Yerel Windows cihazda Uygulama Denetimi ilkesi (`Smart App Control`), imzasız `.pyd` DLL dosyalarının (`cygrpc` / `chromadb`) ve `pip.exe`'nin yüklenmesini engellediği için canlı backend koşuları WSL (Ubuntu) kurulumu sonrası tamamlanacaktır. Ayrıca `README.md` "Python 3.10 or newer" belirtmesine rağmen Python 3.15.0 ortamında `numpy` derlemesi başarısız olmakta, Python 3.12 gerekmektedir.

---

## 2. Servis × Hata Davranışı Tablosu *(Kod Analizi)*

| Kesinti Senaryosu | Etkilenen Uç Noktalar | HTTP / CORS | Backend Yanıtı | Arayüzde Görünen / Anlaşılır mı? |
|---|---|---|---|---|
| **1. Ollama kapalı** | `/api/health`, `/api/models`<br>`/api/ai-check`<br>`/api/recommend`, `/api/buzz` | `200` / ✅<br>`200` / ✅<br>`503` / ✅ | `model: null`<br>`ollama: false`, `"Ollama is not reachable. Start the Ollama app."`<br>`"No chat model found. Run: ollama pull qwen2.5:7b"` | ❌ **Yanıltıcı:** `/api/recommend` Ollama kapalıyken *"chat model yok"* mesajı dönüyor.<br>❌ `AIPanel` `result.checks` beklediği için `/api/ai-check` sonrası arayüz çöker. |
| **2. Chat modeli yok** *(Ollama açık)* | `/api/health`<br>`/api/ai-check`<br>`/api/recommend`, `/api/buzz` | `200` / ✅<br>`200` / ✅<br>`503` / ✅ | `model: null`<br>`"No chat model installed. Run: ollama pull qwen2.5:7b"`<br>`"No chat model found. Run: ollama pull qwen2.5:7b"` | ✅ **Anlaşılır** *(yalnızca `AIPanel` şema uyuşmazlığı hariç)*. |
| **3. Embedding modeli yok** *(`nomic-embed-text`)* | `/api/health`<br>`/api/ai-check`<br>`/api/recommend` (`L264`) | `200` / ✅<br>`200` / ✅<br>**`500` / ❌ CORS YOK** | Sağlık kontrolünde tespit edilmez<br>`"Embedding model missing. Run: ollama pull nomic-embed-text"`<br>Yakalanmayan `ollama` istisnası (`embed_query`) | ❌ **Hatalı mesaj:** CORS başlığı düştüğü için `frontend/src/api.ts` **`"Can't reach the backend"`** gösterir. |
| **4. `chroma_db` yok** *(indeks kurulmamış)* | `/api/facets`, `/api/chat`, `/api/recommend` (`gather`)<br>`/api/watchlist`, `/api/watched`, `recommend` (`watched`/`zodiac`+metin) | `503` / ✅<br>**`500` / ❌ CORS YOK** | `"Film index not ready: run python ingest.py (...)"`<br>Yakalanmayan `index()` istisnası | ⚠️ **Kısmen:** Chat/Facets anlaşılır (`503`), ancak sayfa açılışında Watchlist/Watched çağrısı **`500` → `"Can't reach the backend"`** hatasına düşer. |
| **5. TMDB anahtarı yok** | `/api/health`<br>`/api/recommend`<br>`/api/poster/{title_id}` | `200` / ✅<br>`200` (veya `404`) / ✅<br>`404` / ✅ | `web_ready: false`, `web_reason: "no_key"`<br>Yalnızca yerel katalog ile çalışır (`used_web: false`)<br>`"No poster"` | ✅ **Anlaşılır ve dayanıklı:** Yerel veritabanı + placeholder posterlerle kesintisiz çalışır. |
| **6. İnternet yok** *(çevrimdışı)* | `/api/health`<br>`/api/recommend`<br>`/api/imdb`<br>`/api/buzz` | `200` / ✅<br>`200` / ✅<br>`200` / ✅<br>`502` / ✅ | `web_reason: "offline"`<br>Yerel katalog ile çalışır<br>`rating: null`<br>`"Review summary could not be prepared..."` | ✅ **Dayanıklı:** Çevrimdışı çalışır. *(Not: `ddgs` paketi eksik olsa da `/api/buzz` genel `502` mesajı döner, paket eksikliğini bildirmez.)* |

---

## 3. Yanlış Hata Mesajı Analizi (CORS Başlıksız `500` Hataları)

### Kök Neden
Starlette/FastAPI mimarisinde `raise HTTPException(...)` ile döndürülen hatalar `CORSMiddleware` üzerinden geçer ve `Access-Control-Allow-Origin` başlığı taşır. Ancak `try/except` ile yakalanmayan Python istisnaları `500 Internal Server Error` üretir ve yanıt `CORSMiddleware` dışında döndüğü için tarayıcı CORS başlığı göremez. `frontend/src/api.ts` (`L20–L24`) bu engellenen yanıtı ağ bağlantısı kopukluğu sanarak `"Can't reach the backend. Is uvicorn main:app --port 8000 running?"` mesajını gösterir.

### `backend/main.py` İçinde `500` Üreten Noktalar
| # | Endpoint & Satır | Yakalanmayan Çağrı | Tetiklenme Koşulu |
|---|---|---|---|
| 1 | `POST /api/recommend` (`L264`) | `rec.embed_query(english)` | `nomic-embed-text` kurulu değilken veya Ollama embed çağrısında hata verirse. |
| 2 | `GET /api/watchlist` (`L475–477`), `GET /api/watched` (`L480–482`) | `rec.cards_from_entries(...)` → `rec.index()` | `chroma_db` yokken Watchlist/Watched listeleri çekildiğinde. |
| 3 | `POST /api/recommend` (`L218–219`) | `db.items("watched")` & `rec.watched_vector(...)` | `mode="watched"` iken `chroma_db` yoksa, `embed_docs()` hata verirse veya SQLite/JSON bozuksa. |
| 4 | `POST /api/recommend` (`L241–245`) | `rec.facets()["genres"]` | `mode="zodiac"` + yazılı metin birlikte gönderildiğinde `chroma_db` yoksa (`try/except` bloğunun üstünde kalıyor). |
| 5 | `POST /api/recommend` (`L390–397`) | `rec.localize_picks(...)` | Yalnızca `RuntimeError` yakalanıyor; diğer Ollama/ağ istisnaları `500` fırlatır. |
| 6 | `POST /api/feedback` (`L458–472`), `/api/chats*` (`L487–543`) | `db.*` fonksiyonları | `studio.db` kilitli/salt-okunur (`sqlite3.Error`) veya `payload` bozuk JSON (`JSONDecodeError`) olduğunda. |
| 7 | `GET /api/poster/{title_id}` (`L144`) | `FileResponse(path)` | Dosya varlık kontrolü ile okuma arasında dosya silinir veya okuma izni reddedilirse. |

*(Ek gözlem: `POST /api/recommend` `L271–316` arasındaki `rec.gather()` bloğundaki geniş `except Exception` her hatayı `503 "Film index not ready: run python ingest.py"` mesajına çevirdiği için olası embedding hatalarında da yanlış yönlendirme yapar.)*

---

## 4. API Sağlığı İncelemesi (`main.py` & `AIPanel.tsx`)

- **`GET /api/health` (`main.py` `L96–107`):** Güncel `main` dalında `web_reason` alanı (`ok` / `no_key` / `offline`) eklenmiş ve `frontend/src/types.ts` ile hizalanmıştır.
- **`GET /api/ai-check` (`main.py` `L147–180`) ↔ `AIPanel.tsx` (`L54–61`) Uyumsuzluğu (Kritik Bug):**
  - Backend: `{"ollama": bool, "model": str | None, "chat_ms": int | None, "embed_ms": int | None, "titles": int, "error": str}` döner.
  - Frontend (`AIPanel.tsx` & `types.ts`): `result.checks` (`Array<{status: "ok" | "bad" | "info", text: string}>`) bekler ve `result.checks.map(...)` çağırır.
  - **Sonuç:** "RUN SYSTEM CHECK" butonuna basıldığında `result.checks` `undefined` olduğu için arayüzde çalışma zamanı hatası (crash) oluşur.
- **`GET /api/models` (`main.py` `L110–112`):** `embed` içeren modelleri hariç tutar; Ollama kapalıysa boş liste ve `default: null` döner.
- **`GET /api/buzz` (`main.py` `L435–455`, `recommender.py` `L1758+`):** `requirements.txt` içinde `ddgs` yer alır. Ancak `ddgs` eksik olduğunda fırlatılan `RuntimeError("the 'ddgs' package is not installed...")` `main.py` içinde yakalanıp genel `"Review summary could not be prepared..."` (`502`) mesajıyla maskelenir.

---

## 5. Güvenlik Bulguları

| Başlık | Durum | Bulgu ve Açıklama |
|---|---|---|
| **Git geçmişinde API anahtarı** | ✅ **Temiz** | `git log --all` taramasında (`.env`, `*keys*`, `TMDB_API_KEY`, JWT/hex desenleri) gerçek API anahtarı sızıntısı bulunmadı (`README.md` içinde yalnızca sahte örnek string mevcut). |
| **`.env` ve `.env.example`** | ⚠️ **Eksik şablon** | `backend/config.py` `load_dotenv(BASE / ".env")` ile anahtarları ortamdan okur. `backend/.env` repoda yok; ancak `README.md` (`L87`) tarafından referans verilen `backend/.env.example` dosyası da repoda bulunmuyor. |
| **`backend/.gitignore` yol hatası** | ❌ **Bulgu** | `backend/.gitignore` `backend/` dizini içindeyken kuralları `backend/data/*.csv`, `backend/studio.db`, `backend/chroma_db/`, `frontend/public/posters/` biçiminde yazmış. Göreli yollar eşleşmediği için 3 CSV dosyası ve poster `.jpg` dosyaları git'e girmiş; kök dizinde `keys.bat` oluşturulursa ignore edilmiyor (`git check-ignore` doğrulaması boş döndü). |
| **Hata loglarında TMDB v3 Key Riski** | ⚠️ **Bulgu** | `recommender.py` (`L510–518`) JWT olmayan v3 anahtarını `?api_key=...` query parametresine ekler. `r.raise_for_status()` istisnası tam URL'yi içerdiğinden, HTTP hatasında anahtar loglara/hata çıktısına yazılabilir. |
| **CORS Politikası** | ⚠️ **İyileştirilebilir** | `main.py` (`L22–26`) wildcard `*` kullanmaz; yalnızca `http://localhost:5173` ve `http://127.0.0.1:5173` izinli. Ancak `500` istisnalarında CORS başlığı düşer; ayrıca Vite farklı portta (`5174`) başlatılırsa istekler engellenir. |
| **SQL Injection (`db.py`)** | ✅ **Güvenli** | Tüm SQLite sorguları parametreli (`?`) hazırlanıyor. |
| **Path Traversal (`ensure_poster`)** | ✅ **Güvenli** | `re.fullmatch(r"(movie|tv)-(\d+)", title_id)` doğrulaması `../` gibi yol geçişlerini engeller. |
| **Prompt Enjeksiyonu (Statik)** | ❌ **Bulgu** | `chat.py` tamamen kural tabanlı olduğu için doğrudan etkilenmez. Ancak `to_english()`, `choose()` ve `buzz()` kullanıcı girdisini / web özetlerini `system` rol ayrımı ve uzunluk sınırı olmadan tek `user` mesajına ekler; `by_id` sahte film ID'sini engellese de `why`/özet metinleri manipüle edilebilir. Ayrıca `CHOOSE_PROMPT` zincirleme `.replace()` kullandığı için `<<CANDIDATES>>` metni placeholder enjeksiyonuna açıktır. *(Canlı test: PENDING)* |

---

## 6. Veri Kalitesi (`tr_movies.csv` ve `tmdb_5000_movies.csv`)

1. **`tr_movies.csv` (590 satır):**
   - Boş/kısa (`<= 40` krk) özet: `0` | Eksik tarih: `0` | Tekrar eden ID / başlık: `0` | `TR` kodu eksik satır: `0`
   - **İndekse sızan kusurlar:** `3` filmde tür (`genres`) boş, `7` filmde `runtime <= 0`.
2. **`tmdb_5000_movies.csv` (4,803 satır):**
   - Boş özet: `4` | Kısa (`<= 40` krk) özet: `2` | Eksik tarih: `1` | Dosya içi `(title+year)` tekrarı: `0` (aynı isimli 3 çift farklı yıllara ait farklı filmler: *The Host*, *Batman*, *Out of the Blue*)
   - Dosyalar arası ortak ID: `1` (`11818` — *Valley of the Wolves: Iraq*)
   - `ingest.py` (`L112–132`) boş/kısa özetleri, eksik tarihi ve dosya arası ortak ID'yi otomatik eler/tekilleştirir.
   - **İndekse sızan kusurlar:** `174` satırda ülke kodu boş; tarihi/geçersiz ISO kodu `'CS'` (*Serbia and Montenegro*) mevcut; `28` filmde tür (`genres`) boş; `37` filmde `runtime <= 0` (`max_runtime` filtresinde `0` değerli uzun filmlerin kaçmasına yol açar).

---

## 7. Poster Mekanizması (`ensure_poster` ve `SafeImage`)

- **Disk ve Bütünlük Doğrulaması:** İncelenen 10 örnek poster dosyasının tamamı geçerli JPEG (`FF D8 FF`) başlığına sahip ve `frontend/public/posters/` klasöründe yazma izni mevcut.
- **Bulgular:**
  1. `ensure_poster` (`recommender.py` `L893+`) `if path.exists(): return path` kontrolünde dosyanın `> 0` byte ve geçerli görsel olduğunu doğrulamaz; bozuk/yarım kalmış dosya tekrar indirilmez.
  2. Klasör yazma izni hatası (`PermissionError`) `except Exception:` içinde loglanmadan yutulup `None` (`404 No poster`) döndürülür.
  3. `frontend/src/components/SafeImage.tsx` (`L12–28`) kırık görselde `onError` ile yedek placeholder'a geçer (`✅`), ancak `srcs` değiştiğinde `idx` state'ini sıfırlayan `useEffect` eksik olduğu için sonraki sağlam posterlerde de placeholder'da takılı kalabilir.

---

## 8. Performans Testleri *(PENDING — Canlı Ortamda Ölçülecek)*

| Senaryo | Hedef Uç Nokta | Ölçülen Süre / Sonuç | Notlar |
|---|---|---|---|
| İlk istek süresi (cold start) | `/api/recommend` | *PENDING* | Model ve indeksin ilk yükleme süresi |
| `qwen2.5:7b` yanıt süresi | `/api/recommend` | *PENDING* | `3b` / `1.5b` ile karşılaştırma |
| 3–5 eşzamanlı kullanıcı | `/api/recommend` + `/api/chat` | *PENDING* | Kuyruk bekleme / timeout davranışı |
| Uzun metin girdisi (500+ krk) | `/api/chat` + `/api/recommend` | *PENDING* | `to_english` 600 krk kesme ve gecikme etkisi |

---

## 9. Öncelikli Düzeltme Önerileri
1. `/api/ai-check` dönüş yapısını `AIPanel.tsx` (`checks: [{status, text}]`) ile uyumlu hale getirmek (veya `AIPanel`'i güncellemek).
2. `FastAPI` global exception handler ekleyerek yakalanmayan `500` hatalarında da CORS başlıklarını korumak ve `embed_query` / `index()` çağrılarını `try/except` içine almak.
3. `backend/.gitignore` kurallarını bulunduğu klasöre göre düzeltmek ve `backend/.env.example` eklemek.
4. `ensure_poster` içinde dosya boyutu/JPEG doğrulaması yapmak ve `SafeImage.tsx` içine `srcs` değişiminde `setIdx(0)` eklemek.
5. Ollama çağrılarında `system`/`user` rol ayrımı ve `CHOOSE_PROMPT` için güvenli tek-geçişli şablonlama uygulamak.
