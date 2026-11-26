from pathlib import Path

from pydantic_settings import BaseSettings, SettingsConfigDict

BACKEND_DIR = Path(__file__).resolve().parents[1]
AUDIO_DIR = BACKEND_DIR / "storage" / "audio"


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=BACKEND_DIR / ".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    firebase_service_account_path: str = "serviceAccountKey.json"
    gemini_api_key: str = ""
    gemini_model: str = "gemini-3.5-flash-lite"
    gemini_timeout_seconds: int = 120
    hf_token: str = ""
    address_question_ids: str = "S-001,S-003"
    asr_provider: str = "groq_with_mlx_fallback"
    groq_api_key: str = ""
    groq_asr_model: str = "whisper-large-v3"
    groq_chat_model: str = "openai/gpt-oss-120b"
    groq_chat_fallback_model: str = "qwen/qwen3.8-27b"
    groq_asr_timeout: int = 300
    groq_max_429_retries: int = 3
    groq_use_word_timestamps: bool = True
    groq_prompt: str = ""
    speech_legacy_clip_mode: bool = False
    enable_llm_transcript_refinement: bool = False
    transcript_refinement_timeout_seconds: int = 30
    transcript_refinement_budget_seconds: int = 100
    evaluation_gemini_timeout_seconds: int = 30
    evaluation_gemini_budget_seconds: int = 150
    worker_enabled: bool = True
    worker_idle_seconds: int = 10
    worker_claim_backoff_seconds: int = 15

    def service_account_file(self) -> Path:
        path = Path(self.firebase_service_account_path)
        if not path.is_absolute():
            path = BACKEND_DIR / path
        return path


settings = Settings()


def address_question_ids() -> frozenset[str]:
    raw = settings.address_question_ids.strip()
    if not raw:
        return frozenset()
    parts = {item.strip() for item in raw.split(",") if item.strip()}
    return frozenset(parts)

# ASR bütçesi kodda kalır; ortam değişkeniyle değişmez.
# Apple Silicon mlx-whisper. fp16 turbo tepe RSS 2500 MB'ı aşarsa q4'e inilir.
# Aynı çağrıda iki model yüklenmez. Kelime zaman damgası ve n-gram freni kullanılmaz.
WHISPER_MODEL = "mlx-community/whisper-large-v3-turbo"
WHISPER_MODEL_FALLBACK = "mlx-community/whisper-large-v3-turbo-q4"
WHISPER_LANGUAGE = "tr"
WHISPER_TEMPERATURE = 0.0
WHISPER_CONDITION_ON_PREVIOUS_TEXT = True
WHISPER_RETRY_LOGPROB = -0.85
WHISPER_COMPRESSION_RATIO_THRESHOLD = 2.2
WHISPER_NO_SPEECH_THRESHOLD = 0.6
WHISPER_WORD_TIMESTAMPS = False
WHISPER_INITIAL_PROMPT = "Merhaba, iyi günler. Size nasıl yardımcı olabilirim?"
WHISPER_RSS_CEILING_MB = 2500
WHISPER_HALLUCINATION_NO_SPEECH = 0.55
WHISPER_SILENCE_NO_SPEECH = 0.85
WHISPER_SILENCE_LOGPROB = -1.5
WHISPER_HALLUCINATION_PHRASES = (
    "altyazı mk",
    "izlediğiniz için teşekkür",
    "abone ol",
    "abone olun",
    "beğenmeyi unutmayın",
)
WHISPER_FOREIGN_STOPWORDS = frozenset(
    {
        "a",
        "an",
        "and",
        "don't",
        "done",
        "i",
        "it",
        "now",
        "of",
        "oh",
        "okay",
        "please",
        "subscribe",
        "thanks",
        "thank",
        "the",
        "to",
        "um",
        "uh",
        "you",
    }
)
TURN_MERGE_GAP_S = 0.85
TURN_MICRO_S = 0.45
TURN_NOISE_S = 0.35
TURN_OPENING_S = 0.65
TURN_PAD_S = 0.08
GEMINI_MODEL_FALLBACKS = (
    "gemini-3.5-flash-lite",
    "gemini-3.1-flash-lite",
    "gemini-3.6-flash",
)
TRANSCRIPT_REFINEMENT_MODELS = (
    "gemini-3.5-flash-lite",
    "gemini-3.1-flash-lite",
    "gemini-2.5-flash-lite",
)
TURN_SILENCE_RMS = 0.01
TURN_BLEED_SIMILARITY = 0.85
TURN_CHUNK_MIN_S = 2.0
TURN_CHUNK_MAX_S = 22.0
GEMINI_THINKING_LEVEL = "LOW"
AUDIO_SAMPLE_RATE = 16000
AUDIO_FILTER = "highpass=f=80,lowpass=f=7500,loudnorm=I=-16:TP=-1.5:LRA=11"
# Groq yüklemesi: destekli format ve ≤25 MB ise orijinal dosya; aksi halde tek parça sıkıştırma.
GROQ_MAX_UPLOAD_BYTES = 25 * 1024 * 1024
GROQ_DIRECT_UPLOAD_SUFFIXES = frozenset(
    {".wav", ".mp3", ".m4a", ".ogg", ".flac", ".webm"}
)
GROQ_UPLOAD_BITRATE = "64k"


def ensure_audio_dir() -> Path:
    AUDIO_DIR.mkdir(parents=True, exist_ok=True)
    return AUDIO_DIR
