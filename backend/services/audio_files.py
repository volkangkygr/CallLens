import struct
import wave
from pathlib import Path

from mutagen.mp3 import MP3

from core.config import AUDIO_DIR

MAX_AUDIO_BYTES = 50 * 1024 * 1024
MAX_AUDIO_SECONDS = 600

MSG_FILE = "Bir ses dosyası seçin."
MSG_FORMAT = "Yalnızca MP3 veya WAV dosyası kabul edilir."
MSG_SIZE = "Dosya boyutu 50 MB sınırını aşıyor."
MSG_DURATION = "Kayıt süresi 10 dakikayı aşıyor."
MSG_UNREADABLE = "Ses dosyası okunamadı veya bozuk."


class UploadRejected(Exception):
    def __init__(self, detail: str) -> None:
        self.detail = detail
        super().__init__(detail)


def extension_from_filename(filename: str | None) -> str:
    if filename is None or not filename.strip():
        raise UploadRejected(MSG_FILE)
    suffix = Path(filename).suffix.lower().lstrip(".")
    if suffix not in {"mp3", "wav"}:
        raise UploadRejected(MSG_FORMAT)
    return suffix


def copy_limited(source, dest: Path) -> None:
    dest.parent.mkdir(parents=True, exist_ok=True)
    size = 0
    try:
        with dest.open("wb") as handle:
            while True:
                chunk = source.read(64 * 1024)
                if not chunk:
                    break
                size += len(chunk)
                if size > MAX_AUDIO_BYTES:
                    raise UploadRejected(MSG_SIZE)
                handle.write(chunk)
        if size <= 0:
            raise UploadRejected(MSG_FILE)
    except Exception:
        dest.unlink(missing_ok=True)
        raise


def inspect_audio(path: Path, extension: str) -> None:
    kind = _header_kind(path)
    if extension == "wav":
        if kind != "wav":
            raise UploadRejected(MSG_UNREADABLE if kind == "unknown" else MSG_FORMAT)
        _reject_long_duration(_wav_duration(path))
        return
    if extension == "mp3":
        if kind != "mp3":
            raise UploadRejected(MSG_UNREADABLE if kind == "unknown" else MSG_FORMAT)
        _reject_long_duration(_mp3_duration(path))
        return
    raise UploadRejected(MSG_FORMAT)


def relative_audio_path(company_id: str, call_id: str, extension: str) -> str:
    return f"storage/audio/{company_id}/{call_id}.{extension}"


def absolute_audio_path(company_id: str, call_id: str, extension: str) -> Path:
    company_dir = (AUDIO_DIR / company_id).resolve()
    path = (company_dir / f"{call_id}.{extension}").resolve()
    if not path.is_relative_to(company_dir):
        raise UploadRejected(MSG_UNREADABLE)
    return path


def resolve_stored_audio(company_id: str, call_id: str, audio_path: str) -> Path:
    prefix = f"storage/audio/{company_id}/{call_id}."
    if not isinstance(audio_path, str) or not audio_path.startswith(prefix):
        raise FileNotFoundError
    extension = audio_path[len(prefix) :]
    if extension not in {"mp3", "wav"}:
        raise FileNotFoundError
    return absolute_audio_path(company_id, call_id, extension)


def _reject_long_duration(duration: float) -> None:
    if duration > MAX_AUDIO_SECONDS:
        raise UploadRejected(MSG_DURATION)


def _wav_duration(path: Path) -> float:
    try:
        with wave.open(str(path), "rb") as wav_file:
            frames = wav_file.getnframes()
            rate = wav_file.getframerate()
    except (wave.Error, EOFError, struct.error, OSError):
        raise UploadRejected(MSG_UNREADABLE) from None
    if rate <= 0 or frames < 0:
        raise UploadRejected(MSG_UNREADABLE)
    return frames / float(rate)


def _mp3_duration(path: Path) -> float:
    try:
        duration = MP3(path).info.length
    except Exception:
        raise UploadRejected(MSG_UNREADABLE) from None
    if not isinstance(duration, (int, float)) or duration < 0:
        raise UploadRejected(MSG_UNREADABLE)
    return float(duration)


def _header_kind(path: Path) -> str:
    try:
        with path.open("rb") as handle:
            header = handle.read(64)
            if len(header) < 12:
                return "unknown"
            if _is_wav(header):
                return "wav"
            if _is_ftyp(header):
                return "other"
            offset = _id3_payload_offset(header)
            if offset:
                handle.seek(offset)
                after = handle.read(16)
                if _is_wav(after):
                    return "wav"
                if _is_ftyp(after):
                    return "other"
                if _is_mpeg_frame(after):
                    return "mp3"
                return "unknown"
    except OSError:
        return "unknown"
    if header[:3] == b"ID3" or _is_mpeg_frame(header):
        return "mp3"
    return "unknown"


def _is_wav(header: bytes) -> bool:
    return len(header) >= 12 and header[:4] == b"RIFF" and header[8:12] == b"WAVE"


def _is_ftyp(header: bytes) -> bool:
    return len(header) >= 8 and header[4:8] == b"ftyp"


def _is_mpeg_frame(header: bytes) -> bool:
    return len(header) >= 2 and header[0] == 0xFF and (header[1] & 0xE0) == 0xE0


def _id3_payload_offset(header: bytes) -> int:
    if len(header) < 10 or header[:3] != b"ID3":
        return 0
    size = (
        ((header[6] & 0x7F) << 21)
        | ((header[7] & 0x7F) << 14)
        | ((header[8] & 0x7F) << 7)
        | (header[9] & 0x7F)
    )
    return 10 + size
