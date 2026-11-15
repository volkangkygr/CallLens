# CallLens — İlerleme Kaydı

**Son güncelleme:** 15 Kasım 2026
**Aktif faz:** Faz 6 — Performans ve doğrulama

## Tamamlananlar
- [x] `docs/RAD.md`, `docs/SDD.md` ve karşılık gelen PDF’ler repoda.
- [x] Yerel klasör `https://github.com/volkangkygr/CallLens.git` üzerindeki `main` dalına bağlı. `.gitignore` hizmet hesabını, ortam dosyalarını ve `backend/storage/` altını dışarıda bırakıyor.
- [x] Firebase projesi `CallLens-8d614` oluşturuldu. E-posta/parola ile `degerlendirici@sirketa.com` ve `degerlendirici@sirketb.com` hesapları ile Cloud Firestore üretim kipinde açıldı.
- [x] `backend/serviceAccountKey.json` yerelde duruyor ve Git’e girmiyor. Gemini anahtarı ile frontend Firebase yapılandırması yerelde hazır.
- [x] Ses dosyaları Spark planı nedeniyle Cloud Storage yerine yerel diskte tutulacak. Bu, SDD 3.3.4, 3.4.3 ve `storeAudio()` maddelerinin belgelenmiş sapmasıdır. Ayrıntı `.cursorrules` bölüm 4’tedir.
- [x] Kökte `.cursorrules`, `PLAN.md` ve `PROGRESS.md`.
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
- [x] Tam iki konuşmacı etiketinde segmentler `segments/SEG-001` biçiminde `order`, `speakerLabel`, `startTime`, `endTime` ve `text` olarak yazılır. Çağrı `Pending`, görev `stage=evaluation` olur. Liste rozeti **Beklemede** kalır ve **Transkript hazır** yazar. Rol ve puan üretilmez.
- [x] ASR, diarization veya konuşmacı sayısı hatasında çağrı ve görev Türkçe `errorMessage` ile `Failed` olur. Ses dosyası, çağrı meta verisi ve `questionSnapshot` durur. `POST /api/calls/{callId}/retry` aynı çağrıyı ilk eksik konuşma adımından kuyruğa alır.
- [x] `evaluation` aşamasındaki görev, konuşma ile aynı tek yuvada alınır. Segmentler doluysa Whisper yeniden çalışmaz. Kayıtlı `questionSnapshot` üzerinden `google-genai` yapılandırılmış çıktı istenir. Puan BR-03 ile Python’da hesaplanır.
- [x] Geçerli yanıt `evaluations/EV-{roleRevision}` ve `items/{questionId}` altına yazılır; çağrı ancak o zaman `Completed` olur ve liste `Provisional` / `Final` ile güncel puanı gösterir. Rol kurulamazsa `Role Review`, puan yoktur. Eksik soru, uydurma kanıt, boş anlık kopya veya model hatası `Failed` olur; segmentler durur.
- [x] Şirket A `C-001` üzerinde değerlendirme adımı çalıştı. Eski anahtar `402` verdiği için çağrı önce `evaluation_failed` kaldı; segmentler durdu. Yeni anahtarla `gemini-3.5-flash` değerlendirmeyi yazdı: `SPEAKER_00` müşteri, `SPEAKER_02` temsilci, `evaluations/EV-001` içinde `S-001` ve `S-002` için `Yes`, durum `Final`, güncel puan 100. 25 segment duruyor. Yeni hesaplar `gemini-2.5-flash` kullanamıyor.
- [x] `GET /api/calls/{callId}` meta veri, roller, segmentler, soru anlık kopyası, güncel değerlendirme kalemleri ve notları döner. `Deleting` ve başka şirket `404` alır. Ses ucu da `Deleting` çağrıyı vermez.
- [x] `PUT /api/calls/{callId}/items/{questionId}` yalnızca `reviewerDecision`, `decidedBy` ve `decidedAt` yazar. Güncel puan ve `Provisional` / `Final` durumu `scoring.py` ile hesaplanır. Değerlendirici `Yes`/`No` kararı inceleme bayrağını kapatır; özgün AI alanları ve `originalScore` durur.
- [x] `POST /api/calls/{callId}/roles` bir `Customer` ve bir `Representative` ister. `roleRevision` artar, eski değerlendirme silinir, görev `evaluation` aşamasıyla kuyruğa girer. Segmentler, anlık kopya, notlar ve ses kalır.
- [x] `POST /api/calls/{callId}/notes` yazarı ve zamanı olan genel not ekler. Puan yazılmaz.
- [x] `DELETE /api/calls/{callId}` çağrıyı `Deleting` yapar, açık görevleri `Invalidated` işaretler, sonra sesi ve alt koleksiyonları siler. Yarım silme `503` döner; çağrı erişilemez kalır ve listeden sürdürülebilir.

## Sıradaki adım
1. Faz 6: performans hesabı ve SC-01–SC-11 doğrulaması.
