# CallLens — Geliştirme Yol Haritası

Sıra `docs/RAD.md` kullanım senaryolarını ve `docs/SDD.md` alt sistemlerini izler. Bağlayıcı ayrıntı kökteki `.cursorrules` dosyasındadır. Bir faz, kendi senaryosu bir önceki fazın kaydettiği veriyi bozmadan gösterilebildiğinde biter.

## Faz 0: Temel kurulum
- [x] Kökte `.cursorrules`, `PLAN.md`, `PROGRESS.md`.
- [x] Backend iskeleti: `api/`, `services/`, `repositories/`, `workers/`, `schemas/`, `core/`, sanal ortam, `requirements.txt`, `.env.example`, `GET /health`.
- [x] Firebase Admin bağlantısı. `seed.py` Şirket A ve Şirket B ile test değerlendirici eşleşmelerini yazar. Belge kimliği, hesabın Firebase UID değeridir.
- [x] `backend/storage/audio/` oluşturulur ve Git dışında kalır.
- [x] Frontend: Vite, React, Tailwind. E-posta ve parola ile giriş/çıkış. Korumalı `GET /api/auth/me`, token’dan çözülen şirketi döner.

## Faz 1: Kimlik, şirket izolasyonu ve sorular (UC-01, UC-02, UC-03)
- [x] `get_current_reviewer`: token doğrulama ve `reviewers/{uid}` üzerinden `companyId`. Gövdedeki veya sorgudaki şirket kimliği yok sayılır.
- [x] Soru API: listele, ekle, düzenle. Düzenleme `versions/{versionNo}` açar. Silme ucu yoktur. Boş metin kaydedilmez. Rehber metin, Evet’in başarılı davranış olduğunu ve soruların eşit ağırlıklı olduğunu söyler.
- [x] Ortak yerleşim. Türkçe gezinme: Çağrılar, Sorular, Performans, Çıkış Yap. Sorular sayfası SC-01’i karşılar.

## Faz 2: Yükleme ve yerel ses (UC-04 adım 1–4, SC-07)
- [x] Doğrulama: tek dosya, MP3 veya WAV, süre en fazla 10 dakika, boyut en fazla 50 MB, okunabilir dosya. Red Türkçedir. Reddedilen yüklemede çağrı, anlık kopya ve görev oluşmaz.
- [x] Şirkette güncel soru yoksa yükleme kabul edilmez (UC-04 PRE-2).
- [x] `representativeId` şirket içinde çözülür. Kimlik varsa mevcut temsilci kullanılır. Yoksa girilen kimlik ve ad ile yeni kayıt açılır.
- [x] Kabul, çağrı kaydını `Pending`, sesi `backend/storage/audio/{companyId}/{callId}.{ext}` ve `questionSnapshot` belgelerini yazar; ardından `processingTasks` kaydı açar. Yanıt, değerlendirme bitmeden döner.
- [x] `GET /calls/{callId}/audio` yalnızca çağrının şirketi token’daki şirketse akıtır.
- [x] Çağrı listesi ve yükleme formu. Rozetler `.cursorrules` içindeki durum eşlemesini kullanır.

## Faz 3: İş kuyruğu ve konuşma işleme (UC-04 adım 5–6, FR-06)
- [ ] Firestore transaction ile uygulama genelinde tek `Active` görev. İkinci çağrı `Pending` kalır. İşçi yeniden başlayınca yarım görevi aynı kilit kuralıyla sürdürür.
- [ ] M1 bütçesi: `faster-whisper` `small` `int8`, ardından `pyannote.audio`. İkisi birden kalıcı yüklenmez. `medium` ve `large` kullanılmaz.
- [ ] İki konuşmacı etiketi yoksa değerlendirme başlamaz; çağrı açıklamayla `Failed` olur. Transkript segmentleri `segments/{segmentId}` altındadır. Roller segment metnine gömülmez.
- [ ] Başarısız adım ara çıktıyı silmez. Yeniden deneme aynı `callId` ile ilk eksik adımdan kuyruğa girer (SC-10).

## Faz 4: Rol tespiti, değerlendirme ve puan (UC-04 adım 6–8, SC-11)
- [ ] `google-genai` yapılandırılmış çıktı ile konuşmacı rolleri: `Customer`, `Representative` veya `Role Review`. Rol kurulamazsa puan yoktur ve yuva bırakılır.
- [ ] Roller kurulunca `questionSnapshot` üzerindeki her soru için `Yes`, `No` veya `Unresolved`, açıklama, transkript kanıtı ve `uncertaintyFlag` üretilir.
- [ ] `AIResponseValidator` eksik veya bozuk çıktıyı `Failed` yapar. Eksik soru atlanıp `Final` yazılmaz.
- [ ] Puan motoru BR-01–BR-04 uygular. Özgün AI puanı ile güncel puan ayrı alanlardadır. Değerlendirme `Provisional` veya `Final` olur. Çağrının `processingStatus` değeri ancak kayıt başarılıysa `Completed` olur.
- [ ] Yazmadan önce çağrı vardır, `Deleting` değildir, `roleRevision` eşleşir ve görev `Invalidated` değildir.

## Faz 5: İnceleme, düzeltme, not ve silme (UC-05–UC-10)
- [ ] Çağrı detayı: yetkili ses oynatıcı, konuşmacı etiketli transkript, özgün AI yanıtı, değerlendirici kararı, kanıt, inceleme gerekçesi, Geçici veya Kesin puan. Puan yoksa `Henüz yok`.
- [ ] Yanıt onay ve düzeltme özgün AI alanını değiştirmez. Kayıt, güncel puanı ve değerlendirme durumunu BR-02 ve BR-03 ile yeniden hesaplar (SC-03, SC-05). Kaydedilmemiş seçim puanı değiştirmez.
- [ ] Rol düzeltmesi onay metninde silinecek değerlendirme ve kararları söyler. Onay, bir `Customer` ve bir `Representative` ister. `roleRevision` artar, eski değerlendirme silinir, yeniden kuyruk aynı transkript ve anlık kopyayı kullanır (SC-04). Ses, transkript ve genel notlar kalır.
- [ ] Genel notun yazarı ve zamanı vardır. Puanı etkilemez (UC-08).
- [ ] Silme iki adımlıdır. Onay, silinecek içeriği ve performans etkisini söyler. Çağrı `Deleting` olur. Yarım silme başarı sayılmaz ve çağrı erişilemez kalır. Geç sonuç içeriği geri yazamaz (SC-09).

## Faz 6: Performans ve doğrulama (UC-09, SC-01–SC-11)
- [ ] Performans servisi BR-06, BR-07 ve BR-08 ile yalnızca güncel `Final` değerlendirmeleri kullanır. Aynı tarihteki çağrılar ayrıdır. Sürümler ölçüt grafiğinde ayrıdır. Uygun veri yoksa ortalama 0 değil, `Gösterilecek veri yok` (Şekil 20).
- [ ] SC-01’den SC-11’e kadar senaryo testi. SC-08, Şirket A hesabıyla Şirket B çağrısı, sesi, yanıt düzeltmesi, performansı ve silmesini dener.
- [ ] M1 ölçümü: bellek, kuyruk süresi, aktif işlem süresi ve uçtan uca süre. On dakikalık kayıt hedefi NFR-10’daki 15 dakika ve %90 eşiğidir. Sayfa açılışı NFR-09’daki 3 saniye hedefiyle Chrome ve Safari’de bakılır.
