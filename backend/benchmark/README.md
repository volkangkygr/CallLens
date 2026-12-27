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

## Tek geçiş ASR (Faz 19b)

Varsayılan konuşma hattı kesit döngüsü yerine tam dosya transkripsiyonu kullanır.
Geri almak için `backend/.env` içinde `SPEECH_LEGACY_CLIP_MODE=true` yazın.

| Ortam değişkeni | Varsayılan | Açıklama |
|-----------------|------------|----------|
| `ASR_PROVIDER` | `groq_with_mlx_fallback` | `groq`, `mlx`, `groq_with_mlx_fallback` |
| `GROQ_API_KEY` | (boş) | Yoksa uyarı logu ve otomatik `mlx` |
| `GROQ_ASR_MODEL` | `whisper-large-v3` | Turbo kullanılmaz |
| `GROQ_USE_WORD_TIMESTAMPS` | `true` | Yanıtta kelime hizası işleme; multipart'a gönderilmez (aşağı) |
| `GROQ_PROMPT` | (boş) | Boşsa `WHISPER_INITIAL_PROMPT` |
| `GROQ_ASR_TIMEOUT` | `300` | saniye |
| `GROQ_MAX_429_RETRIES` | `3` | `Retry-After` destekli |
| `SPEECH_LEGACY_CLIP_MODE` | `false` | Eski kesit bazlı mlx döngüsü |

Tek geçiş Groq, `whisper-large-v3` + `verbose_json` ile **16 kHz mono normalize WAV**
(groq wav ≤ 25 MB) gönderir; orijinal MP3 refinment bayraklarından bağımsızdır.
Metin Groq’un segment listesinden gelir, konuşmacı pyannote turn örtüşmesi ile
atanır. Yalnızca boş / reddedilen turn’lerde lokal mlx yama vardır. Groq düşerse
mlx kesit.

### Groq API notları (C-029 teşhisi)

- Multipart’ta `timestamp_granularities` **gönderilmez**; Groq `400 unknown_param`
döner. Kelime hizası yanıttaki `words` alanından okunur (yoksa segment düzeyi).
- `User-Agent` tarayıcı benzeri olmalı (`GROQ_HTTP_USER_AGENT`); aksi halde Cloudflare
`403` / Error 1010 görülebilir.

Pipeline günlüğünde `stage=speech event=end` satırında `asr_mode=single_pass`,
`asr_provider`, `groq_429`, `fallback_mlx` ve `mlx_patch_count` (mlx kesit sayısı)
görünür. Ek satır: `groq_segment_count` / `mlx_turn_patch` / `groq_stats`.

Kapsam denetimi (Firestore yazmaz):

```bash
cd backend
./venv/bin/python scripts/asr_coverage_check.py --call-id C-019
```

Çıktı: `benchmark/asr-coverage-<callId>.json` (süre boşlukları, segment sayıları).
API anahtarı ve ham transkript loga yazılmaz.