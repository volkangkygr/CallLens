# CallLens — Geliştirme Yol Haritası

Sıra `docs/RAD.md` kullanım senaryolarını ve `docs/SDD.md` alt sistemlerini izler. Bağlayıcı ayrıntı `.cursor/rules/` altındaki kural dosyalarındadır. Bir faz, kendi senaryosu bir önceki fazın kaydettiği veriyi bozmadan gösterilebildiğinde biter.

## Faz 0: Temel kurulum
- [x] `.cursor/rules/` (`01-general.mdc`, `02-backend.mdc`, `03-frontend.mdc`), `PLAN.md`, `PROGRESS.md`.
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
- [x] Çağrı listesi ve yükleme formu. Rozetler `.cursor/rules/03-frontend.mdc` içindeki durum eşlemesini kullanır.

## Faz 3: İş kuyruğu ve konuşma işleme (UC-04 adım 5–6, FR-06)
- [x] Firestore transaction ile uygulama genelinde tek `Active` görev. İkinci çağrı `Pending` kalır. İşçi yeniden başlayınca yarım görevi aynı kilit kuralıyla sürdürür.
- [x] M1 bütçesi: konuşma hattı Faz 7’deki Turn-First sırasıdır (`pyannote.audio`, ardından `mlx-whisper` `mlx-community/whisper-large-v3-turbo`). İkisi birden kalıcı yüklenmez. Tepe RSS 2500 MB’ı aşarsa model `q4` olur.
- [x] İki konuşmacı etiketi yoksa değerlendirme başlamaz; çağrı açıklamayla `Failed` olur. Transkript segmentleri `segments/{segmentId}` altındadır. Roller segment metnine gömülmez.
- [x] Başarısız adım ara çıktıyı silmez. Yeniden deneme aynı `callId` ile ilk eksik adımdan kuyruğa girer (SC-10).

## Faz 4: Rol tespiti, değerlendirme ve puan (UC-04 adım 6–8, SC-11)
- [x] `google-genai` yapılandırılmış çıktı ile konuşmacı rolleri: `Customer`, `Representative` veya `Role Review`. Rol kurulamazsa puan yoktur ve yuva bırakılır.
- [x] Roller kurulunca `questionSnapshot` üzerindeki her soru için `Yes`, `No` veya `Unresolved`, açıklama, transkript kanıtı ve `uncertaintyFlag` üretilir.
- [x] `AIResponseValidator` eksik veya bozuk çıktıyı `Failed` yapar. Eksik soru atlanıp `Final` yazılmaz.
- [x] Puan motoru BR-01–BR-04 uygular. Özgün AI puanı ile güncel puan ayrı alanlardadır. Değerlendirme `Provisional` veya `Final` olur. Çağrının `processingStatus` değeri ancak kayıt başarılıysa `Completed` olur.
- [x] Yazmadan önce çağrı vardır, `Deleting` değildir, `roleRevision` eşleşir ve görev `Invalidated` değildir.

## Faz 5: İnceleme, düzeltme, not ve silme (UC-05–UC-10)
- [x] Çağrı detayı: yetkili ses oynatıcı, konuşmacı etiketli transkript, özgün AI yanıtı, değerlendirici kararı, kanıt, inceleme gerekçesi, Geçici veya Kesin puan. Puan yoksa `Henüz yok`.
- [x] Yanıt onay ve düzeltme özgün AI alanını değiştirmez. Kayıt, güncel puanı ve değerlendirme durumunu BR-02 ve BR-03 ile yeniden hesaplar (SC-03, SC-05). Kaydedilmemiş seçim puanı değiştirmez.
- [x] Rol düzeltmesi onay metninde silinecek değerlendirme ve kararları söyler. Onay, bir `Customer` ve bir `Representative` ister. `roleRevision` artar, eski değerlendirme silinir, yeniden kuyruk aynı transkript ve anlık kopyayı kullanır (SC-04). Ses, transkript ve genel notlar kalır.
- [x] Genel notun yazarı ve zamanı vardır. Puanı etkilemez (UC-08).
- [x] Silme iki adımlıdır. Onay, silinecek içeriği ve performans etkisini söyler. Çağrı `Deleting` olur. Yarım silme başarı sayılmaz ve çağrı erişilemez kalır. Geç sonuç içeriği geri yazamaz (SC-09).

## Faz 6: Performans ve doğrulama (UC-09, SC-01–SC-11)
- [x] Performans servisi BR-06, BR-07 ve BR-08 ile yalnızca güncel `Final` değerlendirmeleri kullanır. Aynı tarihteki çağrılar ayrıdır. Sürümler ölçüt grafiğinde ayrıdır. Uygun veri yoksa ortalama 0 değil, `Gösterilecek veri yok` (Şekil 20).
- [x] SC-01’den SC-11’e kadar senaryo testi. SC-08, Şirket A hesabıyla Şirket B çağrısı, sesi, yanıt düzeltmesi, performansı ve silmesini dener.
- [x] M1 ölçümü: bellek, kuyruk süresi, aktif işlem süresi ve uçtan uca süre. On dakikalık kayıt hedefi NFR-10’daki 15 dakika ve %90 eşiğidir. Sayfa açılışı NFR-09’daki 3 saniye hedefiyle Chrome ve Safari’de bakılır.

## Faz 7: Konuşma ayrımı ve değerlendirme kalitesi
- [x] Kelime zaman damgası olan parça, Pyannote aralığında konuşmacı değişince bölünür. Kelimesiz parça en çok örtüşen konuşmacıya yazılır. Örtüşmeyen kelime en yakın aralığa 0,4 saniye içinde yapışır; daha uzak parça elenir. VAD `threshold=0.4`, `speech_pad_ms=600`, `min_silence_duration_ms=250`, `min_speech_duration_ms=150`.
- [x] Pyannote `num_speakers=2`. MPS varsa diyarizasyon orada çalışır, hata olursa CPU’ya düşer. İkiden fazla etiket çıkarsa toplam süresi en yüksek iki konuşmacı kalır. Yalnızca tek konuşmacı `Failed` olur.
- [x] Konuşma adımlarının süresi ve RSS değeri, transkript veya ses içeriği yazılmadan `callId` ile loglanır.
- [x] ASR `mlx-whisper` ile kesit bazlıdır. Türkçe dil, `initial_prompt`, `temperature=0.0`, `condition_on_previous_text=True`, `compression_ratio_threshold=2.2` ve `no_speech_threshold=0.6` kullanılır. Aynı konuşmacı `0.85` saniyeye kadar birleşir; kesit en fazla `22` saniyedir. Tamponlu ikinci geçiş yalnızca boş veya `avg_logprob < -0.85` kesitte çalışır. Kelime zaman damgası ve `no_repeat_ngram_size` yoktur. Model `mlx-community/whisper-large-v3-turbo`; tepe RSS 2500 MB’ı aşarsa `mlx-community/whisper-large-v3-turbo-q4`. Aynı çağrıda iki model yüklenmez. Gemini değerlendirmesi `thinking_level=LOW` kullanır.
- [x] Gemini `explanation` en fazla 15 kelimelik, kanıta dayalı tek Türkçe cümledir. Puan formülü değişmez.
- [x] Aktif `roleRevision` için denetleyicinin onayladığı `confirmedRoleMap` varsa değerlendirme işçisi rol çıkarımını atlar ve bu rolleri kullanır. Çıkarım yalnızca harita yoksa çalışır (UC-06, SC-04).

## Faz 8: Canlı QR müşteri memnuniyeti
- [x] Girişsiz public sayfa `/csat/{token}` ve `GET/POST /api/public/csat/{token}`. Token `csatLinks` üzerinden şirketi çözer; `companyId` istemciden okunmaz.
- [x] Oy ortalaması, son oy ve rubrik–CSAT uyumsuzluk bayrağı çağrı belgesine kısmi yazılır. Eski çağrılarda alan yoksa puan yoktur. Rol düzeltmesi oyu tutar, puan silinince bayrağı kapatır.
- [x] Tek tünel: Vite `/api` vekili ve göreli API tabanı. QR adresi tarayıcı origin’inden kurulur. CSAT, performans ortalamasına girmez.
- [x] Ekranda CSAT `4,0 / 5 (2 oy)` biçimindedir. Son yorum çağrı detayında alıntı olarak durur. Yetkili `DELETE /api/calls/{callId}/csat` oyları ve puanı siler; `csatToken` kalır.

## Faz 9: Performans ekranında CSAT
- [x] CSAT ortalaması oy ağırlıklıdır ve BR-06 rubrik ortalamasına girmez. `Deleting` çağrı dışarıda kalır. Oy yoksa ortalama `null`dır.
- [x] Performans ekranı şirket CSAT ortalamasını, uyumsuzluk sayısını, temsilci tablosunu ve rubrik–CSAT çubuklarını gösterir. Görünür sekme 15 saniyede bir sessiz yenilenir. Ölçüt çubukları yoklamada yeniden okunmaz.
- [x] Firestore kota koruması: çağrı detayı 3 saniyede bir yalnızca çağrı belgesini okur; tam detay durum, puan, CSAT sayısı veya işlem adımı değişince yenilenir. Liste ve performans 15 saniyede bir çağrı belgelerini okur. Sekme görünür olunca ve Yenile ile tam veri gelir. İşçi kuyruk boşken 10 saniye uyur; yükleme, yeniden deneme veya rol düzeltmesi işçiyi uyandırır.

## Faz 10: Ses ve transkript senkronu (v1.1)
- [x] Veri şeması değişmez. Aktif segment `startTime <= t < endTime` kuralıyla seçilir; çakışmada küçük `order` kazanır. Aralıkta, boş listede ve negatif zamanda seçim yoktur.
- [x] Çağrı detayında balon ve kanıt tıklaması aynı saniyeye atlar. Çalma ve sarma sırasında aktif balon vurgulanır, segment kimliği görünür ve satır görünür alanda kalır. Ses veya transkript yokken vurgu yoktur.
- [x] Seçim `frontend/src/audioSync.js` içindedir ve `node --test` ile doğrulanır. Yeni API, Gemini isteği ve Firestore okuması yoktur. Puan ve yoklama aralığı değişmez.

## Faz 11: Çağrı listesi süzgeci ve CSV (v1.2)
- [x] Çağrı listesi süzgeci bellekteki dizi üzerinde çalışır: metin (`callId`, temsilci adı ve kimliği), durum, temsilci, tarih aralığı. Şirkette çağrı yoksa «Henüz çağrı yok.»; süzgeç boş dönerse «Bu süzgece uyan çağrı yok.» 15 saniyelik `summary=true` yenilemesi seçili süzgeci silmez.
- [x] Çağrı listesi ve performans temsilci tablosu UTF-8 BOM ve noktalı virgül ile CSV indirir. Formül başlangıcı kaçışlanır. Transkript, not ve kanıt dosyaya girmez.
- [x] `callFilter.js` ve `csvExport.js` `node --test` ile doğrulanır. Yeni API, Firestore okuması ve yoklama aralığı yoktur.

## Faz 12: Zorunlu kriter (v1.3)
- [x] Soru kaydına `knockout` eklenir. Eski belgede alan yoksa `false` okunur. Metin aynı kalırsa sürüm artmaz; yalnızca bayrak güncellenir. Çağrı kabulünde anlık kopya bu bayrağı taşır.
- [x] Geçerli yanıt `No` olan en az bir zorunlu soru çağrıda `knockoutFailed` açar. `currentScore` BR-03 ile kalır. Değerlendirici `Yes` kararı bayrağı kapatır. Rol düzeltmesi ve başarısız adım bayrağı temizler.
- [x] Çağrı listesi ve detayında **Kritik İhlal** rozeti vardır. Durum süzgecine aynı seçenek eklenir. Liste ve detay yoklama aralığı değişmez.

## Faz 13: Duygu ve eskalasyon (v1.4)
- [x] Mevcut tek değerlendirme şemasına opsiyonel `sentiment` ve `escalationRisk` eklenir. Eksik veya tanınmayan duygu değerlendirmeyi `Failed` yapmaz. Eski çağrı için yeni Gemini isteği atılmaz.
- [x] Çağrı belgesinde duygu `Olumlu`, `Nötr`, `Gergin` veya `Öfkeli` rozeti olarak durur. `escalationRisk` **Eskalasyon Riski** etiketidir ve liste süzgecine bağlanır.

## Faz 14: Koçluk özeti ve sıralı toplu yükleme (v1.5)
- [x] `POST /api/representatives/{rep_id}/coaching-summary` yalnızca düğmeyle çalışır. Son kesin çağrıların sık `No` kriter başlıkları ve CSAT yorumları 4 kademeli Gemini zincirine gider. Tam transkript gitmez. `coachingSummary` ve `coachingSourceCallIds` kaynak kümesi değişmediyse önbellekten döner.
- [x] Yükleme birden fazla dosya kabul eder. Biçim ve 50 MB sınırı dosya dosya uygulanır. Geçerli dosyalar mevcut tek aktif görev kuyruğuna sırayla yazılır. Özet, sıraya alınan ve reddedilen dosyaları gösterir.

## Faz 15: Saha iyileştirmeleri (v1.6.0)
- [x] Diyarizasyon `min_speakers=2`, `max_speakers=4` kullanır. `num_speakers=2` ve en uzun iki etikete katlama kalkar. 2, 3 veya 4 konuşmacı değerlendirmeye gider. 1 veya 5+ konuşmacı `Failed` olur.
- [x] Geçerli rol tam bir `Representative` ve en az bir `Customer` ister. Fazla konuşmacı müşteri olur. Temsilci sayısı 1 değilse çağrı `Role Review` olur ve puan üretilmez. Çağrı detayında 2, 3 veya 4 konuşmacı için aynı seçim kaydedilir.
- [x] Gemini `500`, `503` ve `504` hataları, `429` ve `404` gibi yedek `flash-lite` modeline düşer. Değerlendirme ve koçluk aynı kapıyı kullanır. `400` ve zaman aşımı yedek modele geçmez.
- [x] `GET /api/calls/{callId}/summary` `manualOverrideCount`, `knockoutFailed`, `sentiment` ve `escalationRisk` döner. Detay yoklaması bu alanları açık çağrıya yazar; segment listesini yeniden okumaz.
- [x] 0,35 saniyenin altındaki izole konuşma turu transkriptten çıkar. Aynı konuşmacı sonra devam ediyorsa kısa açılış durur. 0,65 saniyelik açılış birleştirme koruması değişmez.

## Faz 16: Operasyonel konuşma telemetrisi, kalibrasyon ve işlem süresi (v1.7.0)
- [x] Segment zamanlarından temsilci ve müşteri süresi, tek sayılan örtüşme, iç sessizlik, en uzun sessizlik, ilk temsilci başlangıcı, tur sayısı ve etiket payı hesaplanır. Puan formülüne girmez. `Role Review` yalnız etiket sürelerini yazar. Rol düzeltmesi, silme ve başarısız adım bu alanları temizler; yeni değerlendirme yeniden hesaplar.
- [x] Değerlendirme `Completed` olunca görevdeki `queueWaitSeconds`, `activeSeconds` ve `endToEndSeconds` çağrı belgesine kopyalanır. `processingTasks` taranmaz. Performans ekranı ölçülen çağrı sayısını, medyan aktif süreyi ve 900 saniye eşiğini gösterir.
- [x] İlk değerlendirme ve her karar kaydı `aiYesNoCount`, `reviewerOverrideCount`, `uncertaintyCount` ve `humanResolvedCount` yazar. Performans, kesin çağrılarda karar uyum oranını, değiştirilen madde sayısını ve `currentScore - originalScore` ortalamasını döner. Bu sayılar rubrik ortalamasına girmez.

## Faz 17: İnceleme öncelik masası, tarih aralığı ve denetim dosyası (v1.8.0)
- [x] Çağrı listesindeki yüklü dizi, ek okuma olmadan öncelik sırasına girer: kritik ihlal, eskalasyon, CSAT–rubrik çelişkisi, geçici değerlendirme, rol incelemesi, başarısız işlem. Şerit en acil beş çağrıyı açar. `summary=true` yoklaması süzgeci silmez.
- [x] `GET /api/performance` isteğe bağlı `from` ve `to` alır. Aralık, BR-06 uygunluğundan sonra rubrik, ölçüt, CSAT, kalibrasyon ve işlem süresi hesabını daraltır. Uygun çağrı yoksa ortalama `null` kalır. `companyId` sorguda yoktur.
- [x] Çağrı detayı yazdırma görünümü gezinmeyi, ses denetimlerini ve form düğmelerini gizler. Puanlar backend metnidir. Tam transkript varsayılan olarak kapalıdır.

## Faz 18: Warm Sand Glass arayüz yenilemesi (v2.0.0)
- [x] Cam tema, açık/koyu mod, Inter yazı tipi ve ortak kabuk. Komut paleti `catalog` üzerinden sayfa ve kayıt gezintisi sağlar; `companyId` istemciden gönderilmez.
- [x] Gösterim katmanı (`present.js`) puan, CSAT ve etiket metnini biçimlendirir. Rubrik puanı arayüzde yeniden hesaplanmaz.
- [x] Çağrı listesi ızgara hizası, tarih/puan/CSAT/gap sıralaması ve genişletilmiş süzgeç özetleri. Liste ve detay yoklama aralıkları değişmez.
- [x] Girişsiz `GET /api/public/csat/{token}` yanıtına opsiyonel `callDate` eklenir; yalnızca geçerli `YYYY-MM-DD` döner. Public CSAT sayfası tarihi gösterir.
- [x] `node --test` ve `npm run build` doğrulanır; ek Gemini çağrısı ve ek model yoktur. `BR-02`, `BR-03` ve `BR-06` formülleri değişmez.
