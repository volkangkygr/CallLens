# CallLens — İlerleme Kaydı

**Son güncelleme:** 15 Kasım 2026
**Aktif faz:** Faz 1 — Kimlik, şirket izolasyonu ve sorular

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

## Sıradaki adım
1. Faz 1: soru ekleme, düzenleme ve versiyonlama.
2. Ortak yerleşim: Çağrılar, Sorular, Performans, Çıkış Yap.
