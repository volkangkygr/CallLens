# Faz 19 ölçüm yedekleri

Bu dizindeki JSON dosyaları Git'e girmez. Adım 0 baseline, çağrı
transkriptlerini (`segments`), `questionSnapshot` ve değerlendirme kalemlerini
içerir; ses dosyası yoktur.

19c yeniden işlemesinden önce en son `phase19-baseline-*.json` dosyasını saklayın;
gerekirse bu içerik referans alınır.

`ADDRESS_QUESTION_IDS` (19a): başlangıç önerisi `S-003`. Baseline JSON içindeki
`questionSnapshot` metinlerini kontrol edip hitap/üslup sorularını `backend/.env`
içine ekleyin:

```bash
ADDRESS_QUESTION_IDS=S-001,S-003
```

Firestore’da S-003 metni farklıysa veya ek sorular varsa virgülle genişletin
(ör. `S-003,S-001`).