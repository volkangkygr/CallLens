# CallLens — İlerleme Kaydı

**Son güncelleme:** 15 Kasım 2026
**Aktif faz:** Faz 0 — Temel kurulum

## Tamamlananlar
- [x] `docs/RAD.md`, `docs/SDD.md` ve karşılık gelen PDF’ler repoda.
- [x] Yerel klasör `https://github.com/volkangkygr/CallLens.git` üzerindeki `main` dalına bağlı. `.gitignore` hizmet hesabını, ortam dosyalarını ve `backend/storage/` altını dışarıda bırakıyor.
- [x] Firebase projesi `CallLens-8d614` oluşturuldu. E-posta/parola ile `degerlendirici@sirketa.com` ve `degerlendirici@sirketb.com` hesapları ile Cloud Firestore üretim kipinde açıldı.
- [x] `backend/serviceAccountKey.json` yerelde duruyor ve Git’e girmiyor. Gemini anahtarı ile frontend Firebase yapılandırması yerelde hazır.
- [x] Ses dosyaları Spark planı nedeniyle Cloud Storage yerine yerel diskte tutulacak. Bu, SDD 3.3.4, 3.4.3 ve `storeAudio()` maddelerinin belgelenmiş sapmasıdır. Ayrıntı `.cursorrules` bölüm 4’tedir.
- [x] Kökte `.cursorrules`, `PLAN.md` ve `PROGRESS.md`.

## Devam edenler
- [ ] Backend FastAPI iskeleti, sanal ortam ve Firebase Admin bağlantısı.
- [ ] `seed.py` ile Şirket A ve Şirket B değerlendirici eşleşmeleri.
- [ ] Frontend Vite, React, Tailwind iskeleti ve giriş ekranı.

## Sıradaki adım
1. `backend/` katmanlarını, `requirements.txt`, `.env.example` ve `GET /health` ucunu ekle.
2. `seed.py` ile Firestore’da Şirket A ve Şirket B kayıtlarını, hesap UID’leri `reviewers/{uid}` olacak şekilde yaz.
3. Frontend girişini `GET /api/auth/me` ile doğrula.
