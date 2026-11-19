# CallLens — İlerleme Kaydı

**Son güncelleme:** 18 Kasım 2026
**Aktif faz:** Faz 9 tamamlandı — Canlı QR CSAT, CSAT sıfırlama, performans CSAT grafiği ve Firestore kota koruması

## Tamamlananlar
- [x] `docs/RAD.md`, `docs/SDD.md` ve karşılık gelen PDF’ler repoda.
- [x] Yerel klasör `https://github.com/volkangkygr/CallLens.git` üzerindeki `main` dalına bağlı. `.gitignore` hizmet hesabını, ortam dosyalarını ve `backend/storage/` altını dışarıda bırakıyor.
- [x] Firebase projesi `CallLens-8d614` oluşturuldu. E-posta/parola ile `degerlendirici@sirketa.com` ve `degerlendirici@sirketb.com` hesapları ile Cloud Firestore üretim kipinde açıldı.
- [x] `backend/serviceAccountKey.json` yerelde duruyor ve Git’e girmiyor. Gemini anahtarı ile frontend Firebase yapılandırması yerelde hazır.
- [x] Ses dosyaları Spark planı nedeniyle Cloud Storage yerine yerel diskte tutulacak. Bu, SDD 3.3.4, 3.4.3 ve `storeAudio()` maddelerinin belgelenmiş sapmasıdır. Ayrıntı `.cursor/rules/02-backend.mdc` ses deposu bölümündedir.
- [x] `.cursor/rules/` altında `01-general.mdc`, `02-backend.mdc`, `03-frontend.mdc`; kökte `PLAN.md` ve `PROGRESS.md`.
- [x] Backend FastAPI iskeleti, Python 3.12 sanal ortamı ve Firebase Admin bağlantısı. `GET /health` `{"status": "ok"}` döner.
- [x] `seed.py` Şirket A (`sirket-a`) ve Şirket B (`sirket-b`) kayıtlarını, hesap UID’leri `reviewers/{uid}` olacak şekilde Firestore’a yazdı.
- [x] Frontend Vite, React, Tailwind iskeleti ve Türkçe giriş ekranı. Boş form ve hatalı parola mesajları doğrulandı.
- [x] `GET /api/auth/me` token’ı doğrular ve şirket kaydını `companies/{companyId}/reviewers/{uid}` üzerinden çözer. Token yoksa veya bozuksa 401 döner.
- [x] Soru uçları `get_current_reviewer` kullanır. `companyId` istekten okunmaz. `GET/POST/PUT /api/questions` şirket sorularını listeler, `S-001` sırasıyla ekler ve yeni sürümü `versions/{versionNo}` altına yazar. Boş metin Türkçe 422 döner. Silme ucu yoktur.
- [x] Giriş yapılmış ekranlarda Türkçe menü: Çağrılar, Sorular, Performans, Çıkış Yap ve aktif şirket adı. Sorular ekranı rehber metni, Kaydet, İptal ve `S-001 / v1` biçimini gösterir.
- [x] `POST /api/calls` tek MP3/WAV dosyasını doğrular: en fazla 50 MB, en fazla 10 dakika, okunabilir başlık. AAC, bozuk dosya, eksik tarih ve eksik temsilci Türkçe `422` döner; çağrı, ses, anlık kopya ve görev yazılmaz.
- [x] Şirkette güncel soru yoksa yükleme kabul edilmez. Temsilci kimliği yalnızca oturumdaki şirkette çözülür; varsa mevcut kayıt kullanılır, yoksa girilen adla açılır.
- [x] Kabul, sesi `backend/storage/audio/{companyId}/{callId}.{ext}` yoluna yazar; çağrıyı `Pending` ve `roleRevision: 1` ile, soru anlık kopyasını ve `processingTasks` içinde `Pending` görevi kaydeder. Yanıt değerlendirme bitmeden döner.
- [x] `GET /api/calls` şirket çağrılarını listeler. `GET /api/calls/{callId}/audio` yalnızca o şirketin çağrısını yetkili akıtır; başka şirket `404` alır.
- [x] Çağrılar ekranı durum rozetlerini ve puan yoksa `Henüz yok` gösterir. Çağrı Yükle formu sınırları, mevcut veya yeni temsilciyi, çağrı tarihini ve dosyayı alır.
- [x] Uygulama genelinde tek `Active` görev Firestore transaction ile alınır. Taze başka bir görev varken yeni çağrı `Pending` kalır. Yarım kalan `Active` görev, sahibi bu süreçse veya `lastUpdated` yaklaşık 3 dakikadır yenilenmediyse aynı kilit ile sürdürülür. Yazmadan önce çağrı vardır, `Deleting` değildir ve `roleRevision` eşleşir.
- [x] Konuşma işi FastAPI yaşam döngüsünde, istek döngüsünü bekletmeden çalışır. `faster-whisper` `small` `int8` bittikten sonra model bırakılır; ardından `pyannote/speaker-diarization-3.1` çalışır. `HF_TOKEN` ortam değişkenindedir ve günlüğe yazılmaz.
- [x] `C-001` üzerinde kelime zaman damgası 175 saniyelik kaydı 4 dakika 38 saniyeye çıkardı; `min_cluster_size=1` üçüncü kişiyi ayrı küme yapıp iki konuşmacı hatası verdi. Konuşma artık segment hizası, `num_speakers=2` ve en uzun iki etikete katlama kullanır. Adım süreleri ve RSS, transkript yazılmadan loglanır.
- [x] `C-004` diyarizasyonu CPU’da 217 saniye sürdü ve ardışık segmentler tek blokta birleşti. Pyannote MPS’e alınır, hata olursa CPU’da kalır. Her Whisper segmenti kendi zaman aralığıyla durur. Başarısız çağrının yeniden denemesi, takılı görevi ve indeks hatasını 503 yapmadan ele alır.
- [x] Tam iki konuşmacı etiketinde segmentler `segments/SEG-001` biçiminde `order`, `speakerLabel`, `startTime`, `endTime` ve `text` olarak yazılır. Çağrı `Pending`, görev `stage=evaluation` olur. Liste rozeti **Beklemede** kalır ve **Transkript hazır** yazar. Rol ve puan üretilmez.
- [x] ASR, diarization veya konuşmacı sayısı hatasında çağrı ve görev Türkçe `errorMessage` ile `Failed` olur. Ses dosyası, çağrı meta verisi ve `questionSnapshot` durur. `POST /api/calls/{callId}/retry` aynı çağrıyı ilk eksik konuşma adımından kuyruğa alır.
- [x] `evaluation` aşamasındaki görev, konuşma ile aynı tek yuvada alınır. Segmentler doluysa Whisper yeniden çalışmaz. Kayıtlı `questionSnapshot` üzerinden `google-genai` yapılandırılmış çıktı istenir. Puan BR-03 ile Python’da hesaplanır.
- [x] Geçerli yanıt `evaluations/EV-{roleRevision}` ve `items/{questionId}` altına yazılır; çağrı ancak o zaman `Completed` olur ve liste `Provisional` / `Final` ile güncel puanı gösterir. Rol kurulamazsa `Role Review`, puan yoktur. Eksik soru, uydurma kanıt, boş anlık kopya veya model hatası `Failed` olur; segmentler durur.
- [x] Şirket A `C-001` üzerinde değerlendirme adımı çalıştı. Eski anahtar `402` verdiği için çağrı önce `evaluation_failed` kaldı; segmentler durdu. Yeni anahtarla `gemini-3.5-flash` değerlendirmeyi yazdı: `SPEAKER_00` müşteri, `SPEAKER_02` temsilci, `evaluations/EV-001` içinde `S-001` ve `S-002` için `Yes`, durum `Final`, güncel puan 100. 25 segment duruyor. Yeni hesaplar `gemini-2.5-flash` kullanamıyor.
- [x] `GET /api/calls/{callId}` meta veri, roller, segmentler, soru anlık kopyası, güncel değerlendirme kalemleri ve notları döner. `Deleting` ve başka şirket `404` alır. Ses ucu da `Deleting` çağrıyı vermez.
- [x] `PUT /api/calls/{callId}/items/{questionId}` yalnızca `reviewerDecision`, `decidedBy` ve `decidedAt` yazar. Güncel puan ve `Provisional` / `Final` durumu `scoring.py` ile hesaplanır. Değerlendirici `Yes`/`No` kararı inceleme bayrağını kapatır; özgün AI alanları ve `originalScore` durur.
- [x] `POST /api/calls/{callId}/roles` bir `Customer` ve bir `Representative` ister. `roleRevision` artar, eski değerlendirme silinir, görev `evaluation` aşamasıyla kuyruğa girer. Segmentler, anlık kopya, notlar ve ses kalır. Onay, çağrıya `confirmedRoleMap` yazar.
- [x] `C-003` rol onayı `200` döndükten sonra değerlendirme işçisi `confirmedRoleMap` yerine yeniden rol çıkarıp `role_unresolved` ile çağrıyı `Role Review` yaptı. Aktif revizyonda harita varsa çıkarım atlanır ve Gemini değerlendirmesi bu rollerle başlar. Harita yoksa çıkarım sürer.
- [x] `C-005` ASR `faster-whisper` `medium` `int8` CPU ile yeniden işlendi. `İstikbar` ve `Ver lan iç randım ağlamlıyorum` tekrar döngüleri yok. Açılışta selamlama ve servis memnuniyet sorusu temsilci segmentinde duruyor. Kişi adıyla görüşme sorusu bütün cümle olarak çıkmadı. Kayıtlı değerlendirme `EV-002`, `Final`, güncel puan 16,7. Whisper tepe RSS 1374,5 MB; 2500 MB tavanının altında.
- [x] `C-006` 254,1 saniye, 6,1 MB MP3. Kayıtlı transkript 64 segmentti. Aynı ses, Firestore’a yazılmadan yeniden ölçüldü: `whisper_load_s=0,731`, `transcribe_s=68,359`, `whisper_peak_rss_mb=1697,2`, `pyannote_load_s=2,179`, `diarize_s=35,504`, `diarize_device=mps`, `pyannote_peak_rss_mb=222,7`, `align_s=0,001`, konuşma `total_s=121,395`. İki konuşmacı, 40 segment. Ortalama segment uzunluğu 6,97 kelimeden 11,35 kelimeye çıktı; üç kelime ve daha kısa segment sayısı 17’den 8’e indi. 1697,2 MB, 2500 MB tavanının altında; model `q4`e indirilmedi. Gemini `thinking_level=LOW` ile 6 soruyu 40,768 saniyede döndürdü ve 90 saniye zaman aşımına girmedi. Çağrı `Completed` olduğu için segmentler ve değerlendirme kaydı yerinde bırakıldı.
- [x] Konuşma hattı Turn-First oldu: `ffmpeg` ile 16 kHz mono, `highpass=80`, `lowpass=7500`, `loudnorm`; ardından Pyannote; model boşaltıldıktan sonra kesit bazlı `mlx-whisper`. `C-005` yeniden işlendi. Açılışta «İyi günler efendim.» ve «Hüseyin Bey ile mi görüşüyorum?» ayrı segmentlerde duruyor. Servis cümlesi «İstiklal servislerini arıyorum» olarak yazıldı. Dört tek kelimelik segment kaldı. fp16 turbo tepe RSS 1411,4 MB olduğu için model `q4`e indirilmedi. Değerlendirme yeniden yazıldı: `SPEAKER_01` temsilci, `SPEAKER_00` müşteri, `Final`, güncel puan 50,0.
- [x] `POST /api/calls/{callId}/notes` yazarı ve zamanı olan genel not ekler. Puan yazılmaz.
- [x] `DELETE /api/calls/{callId}` çağrıyı `Deleting` yapar, açık görevleri `Invalidated` işaretler, sonra sesi ve alt koleksiyonları siler. Yarım silme `503` döner; çağrı erişilemez kalır ve listeden sürdürülebilir.
- [x] `GET /api/performance` oturum şirketinin güncel `Final` çağrılarından şirket ortalamasını, temsilci ortalamalarını, ayrı çağrı noktalarını ve `S-001 / v1` biçiminde ölçüt yüzdelerini hesaplar. Uygun veri yoksa ortalama `null` döner. Bilinmeyen temsilci `404` olur. Tarih aralığı filtresi yoktur.
- [x] Performans ekranı şirket özetini, temsilci tablosunu, aynı tarihteki çağrıları ayrı noktalar olarak ve soru sürümlerini ayrı çubuklar olarak gösterir. Sayı yoksa `0` yerine «Gösterilecek veri yok» yazar.
- [x] Müşteri CSAT oyu girişsiz public uçtan alınır. Ortalama ve son oy çağrıda durur. Rubrik `>= 80` ve CSAT `<= 2`, ya da rubrik `<= 50` ve CSAT `>= 4` ise `csatMismatchFlag` açılır. Bayrak puan değişince yeniden hesaplanır. Rol düzeltmesi oyları silmez. CSAT performans ortalamasına girmez.
- [x] `python -m unittest discover` 119 testle geçti. Yeni senaryolar `tests/test_csat.py` içindedir.
- [x] CSAT metni yalnızca ortalama ve oy sayısıdır (`4,0 / 5 (2 oy)`). Son müşteri yorumu çağrı detayında görünür. `DELETE /api/calls/{callId}/csat` deneme oylarını siler, token’ı bırakır.
- [x] `GET /api/performance` temsilci ve şirket için oy ağırlıklı `csatAverage`, oy sayısı, oylu çağrı sayısı ve uyumsuzluk sayısını döner. Rubrik `companyAverage` yalnız güncel `Final` çağrılardandır. `Deleting` ve CSAT alanı olmayan eski çağrı CSAT ortalamasına girmez; oy yoksa ortalama `null`dır.
- [x] Performans ekranı Ortalama CSAT ve Rubrik–CSAT uyumsuzluğu kartlarını, temsilci tablosunda `Ort. CSAT` ile uyumsuzluk sütununu ve rubrik–CSAT gruplu çubuk grafiğini gösterir. CSAT yoksa `Henüz yok`. Görünür sekme 15 saniyede bir sessiz yenilenir; ölçüt çubukları bu turda okunmaz. `tests.test_performance` CSAT senaryolarını korur.
- [x] Firestore 429 kota koruması: `GET /api/calls/{callId}/summary` tek çağrı belgesidir ve detay sayfası bunu 3 saniyede bir okur. Segment, kalem, not ve oy listesi ancak sayfa açılışında, manuel işlemde veya `processingStatus` / `csatCount` / `currentScore` / `processingStage` değişince yüklenir. Ses dosyası çağrı kimliği değişmeden yeniden indirilmez. Liste `summary=true` ile 15 saniyede bir yalnız çağrı belgelerini okur. Performans `includeCriteria=false` ile aynı aralıkta değerlendirme kalemlerini atlar. Sekme görünür olunca ve Yenile tam veriyi çeker. İşçi boşta 10 saniye bekler; yeni çağrı, yeniden deneme ve rol düzeltmesi beklemeyi keser.

## Senaryo doğrulaması
- SC-01: Sorular sayfası ekleme, düzenleme ve `S-001 / v3` biçimini gösterir. Şirket A’da `S-001 / v3` ve `S-002 / v1` duruyor.
- SC-02: Şirket A `C-001` kesin puanı 100,0 ve performans hesabına giriyor. Şekil 15’teki 60, 100 ve 80 ortalaması `tests/test_performance.py` içinde 80 olarak doğrulandı.
- SC-03: `tests/test_review.py` belirsiz yanıtın karar sonrası 80 ve `Final` olduğunu doğrular. `Provisional` performans ortalamasının dışında kalır.
- SC-04: Rol düzeltmesi puanı ve değerlendirme durumunu temizler. Güncel sürümle eşleşmeyen eski değerlendirme ortalamaya girmez.
- SC-05: Yanıt düzeltmesi özgün AI alanını değiştirmez. Ölçüt, değerlendirici kararını geçerli yanıt sayar.
- SC-06: `S-001 / v1` ile `S-001 / v2` ayrı yüzde üretir.
- SC-07: AAC ve diğer geçersiz yüklemeler Faz 2’de Türkçe `422` ile reddedildi. Bu turda yeni ses yüklenmedi.
- SC-08: Şirket B oturumuyla Şirket A `C-001` çağrısı, sesi, `S-001` yanıt düzeltmesi ve silmesi `404` döndü. Şirket B performansında Şirket A temsilcisi `404`, boş şirket ortalaması `null`. Şirket A puanı 100,0 kaldı.
- SC-09: Silme çağrıyı `Deleting` yapar ve puanı temizler. `Deleting` kayıt performans testinde hariçtir. Gecikmiş sonuç denemesi bu turda tekrar çalıştırılmadı.
- SC-10: Başarısız değerlendirme sonrası aynı çağrının yeniden denenmesi Faz 3 ve Faz 4’te `C-001` üzerinde doğrulandı. Bu turda yeni deneme yapılmadı.
- SC-11: `Role Review` puan üretmez ve performans testinde ortalamaya girmez.

## NFR ölçümü
Ortam: MacBook Air M1, 8 GB. Konuşma yapılandırması `faster-whisper` `medium` `int8` CPU, ardından `pyannote/speaker-diarization-3.1`. İki model aynı anda kalıcı tutulmuyor. `C-001` ölçümünde `small` `int8` Whisper tepe RSS 664 MB, pyannote tepe RSS 509 MB idi.

`C-005`: 173,1 saniye, 4,2 MB MP3. Eski `faster-whisper` `medium` ölçümü görev `7a9f91bcf75d4a98ba95e3e55f3272f8`: `whisper_load_s=2,874`, `transcribe_s=77,607`, `whisper_peak_rss_mb=1374,5`, `pyannote_load_s=2,413`, `diarize_s=24,852`, `diarize_device=mps`, `pyannote_peak_rss_mb=173,9`, `align_s=0,044`, konuşma `total_s=113,132`.

Turn-First yeniden işleme, önbellekteki `mlx-community/whisper-large-v3-turbo` ile: `whisper_load_s=0,769`, `transcribe_s=135,984`, `whisper_peak_rss_mb=1411,4`, `pyannote_load_s=2,016`, `diarize_s=24,955`, `diarize_device=mps`, `pyannote_peak_rss_mb=164,4`, `align_s=0,003`, konuşma `total_s=176,313`. İki konuşmacı, 58 segment. 1411,4 MB, 2500 MB tavanının altında. Aktif süre on dakikalık NFR-10 eşiğini bu kısa kayıtla kapatmaz.

`C-006`: 254,1 saniye, 6,1 MB MP3. Birleştirme `0,85` saniye, kesit tavanı `22` saniye, `condition_on_previous_text=True` ve ikinci geçiş eşiği `-0,85` ile, kayda yazılmadan: `whisper_load_s=0,731`, `transcribe_s=68,359`, `whisper_peak_rss_mb=1697,2`, `pyannote_load_s=2,179`, `diarize_s=35,504`, `diarize_device=mps`, `pyannote_peak_rss_mb=222,7`, `align_s=0,001`, konuşma `total_s=121,395`. İki konuşmacı, 40 segment; kayıtlı transkript 64 segmentti. Gemini `thinking_level=LOW` 40,768 saniye sürdü. 1697,2 MB tavanın altında. Bu kayıt da on dakikanın altında olduğu için NFR-10 kapanmaz.

Eldeki kayıt Şirket A `C-001`: 175,0 saniye, 4,2 MB MP3. On dakikalık kayıt olmadığı için NFR-10’daki 15 dakika ve %90 eşiği bu örnekle karara bağlanmadı. Görev `d96d1ee2edb34c2cbb8dcfd8405d1360` kabul zamanı 18:02:04 UTC, `startedAt` 19:26:09 UTC, `lastUpdated` 19:33:44 UTC. Bu aralık başarısız denemeyi ve yeniden denemeden önceki beklemeyi de içerir; temiz kuyruk, aktif konuşma ve uçtan uca süre değildir. `startedAt` ile kayıtlı değerlendirme arasındaki süre 455 saniyedir ve yalnız değerlendirme yeniden denemesini kapsar. Sonraki tamamlanan değerlendirme göreve `speechStartedAt`, `queueWaitSeconds`, `activeSeconds` ve `endToEndSeconds` yazar.

Chrome masaüstü, geliştirme sunucusu, şirkette 1 çağrı. Belge yüklemesi 39–117 ms. İlk veri yanıtları: çağrı listesi 416 ms, çağrı detayı 1251 ms, sorular 365 ms, performans 1542 ms. Ses isteği 3078 ms sürdü ve detay süresi hesabının dışındadır. React `StrictMode` aynı isteği ikinci kez attı; ikinci yanıtlar 791 ms, 3034 ms, 1517 ms ve 2402 ms oldu. Safari bu oturumda ölçülmedi.

## Sıradaki adım
1. On dakikalık kayıtla NFR-10 turunu ve Safari sayfa ölçümünü tamamlamak. Ölçüm Turn-First `mlx-whisper` turbo ile yapılacak.
2. Jüri sunumunda uygulamayı Cloudflare tünel adresinden açıp çağrı detayındaki QR ile telefondan oy vermek. Localhost origin’i telefona açılmaz.
