# CallLens — İlerleme Kaydı

**Son güncelleme:** 15 Kasım 2026
**Aktif faz:** Faz 3 — İş kuyruğu ve konuşma işleme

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

## Sıradaki adım
1. Faz 3: uygulama genelinde tek aktif işlem, `faster-whisper` ve `pyannote` ile konuşma işleme, iki konuşmacı kontrolü ve kaldığı adımdan yeniden deneme.
