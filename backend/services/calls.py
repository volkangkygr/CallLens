import os
from datetime import date
from pathlib import Path
from typing import NamedTuple
from uuid import uuid4

from core.config import AUDIO_DIR
from core.pipeline_log import log_call_upload
from repositories.calls import (
    RepresentativeNotAssignable,
    allocate_call_id,
    commit_accepted_call,
    get_call_record,
    list_call_records,
    read_call_summary,
)
from repositories.tasks import RetryNotAllowed, requeue_failed_call
from repositories.questions import list_question_records
from repositories.representatives import (
    get_representative_record,
    list_representative_records,
    resolve_representative_name,
    upload_representative_status,
)
from schemas.calls import CallResponse, CallSummaryResponse, RepresentativeResponse
from services.audio_files import (
    UploadRejected,
    absolute_audio_path,
    extension_from_filename,
    inspect_audio,
    relative_audio_path,
    resolve_stored_audio,
)
from workers.wake import request_worker_wake

MSG_DATE = "Çağrı tarihi gerekli."
MSG_DATE_INVALID = "Geçerli bir çağrı tarihi girin."
MSG_DATE_FUTURE = "Çağrı tarihi bugünden sonra olamaz."
MSG_REPRESENTATIVE = "Aktif bir temsilci seçin."
MSG_NAME = "Aktif bir temsilci seçin."
MSG_NO_QUESTIONS = "Yükleme için şirkette en az bir değerlendirme sorusu olmalıdır."
MSG_CALL_MISSING = "Çağrı bulunamadı."
MSG_AUDIO_MISSING = "Ses dosyası bulunamadı."
MSG_RETRY_STATE = "Yalnızca başarısız çağrılar yeniden denenebilir."
MSG_RETRY_BUSY = "Bu çağrı için açık bir işlem var."


class CallNotFoundError(Exception):
    def __init__(self) -> None:
        super().__init__(MSG_CALL_MISSING)


class AudioMissingError(Exception):
    def __init__(self) -> None:
        super().__init__(MSG_AUDIO_MISSING)


class RetryRejected(Exception):
    def __init__(self, detail: str, status_code: int) -> None:
        self.detail = detail
        self.status_code = status_code
        super().__init__(detail)


class ParsedUpload(NamedTuple):
    company_id: str
    uid: str
    call_date: str
    representative_id: str
    representative_name: str
    extension: str


class PreparedUpload(NamedTuple):
    company_id: str
    uid: str
    call_date: str
    representative_id: str
    representative_name: str
    extension: str
    questions: list[dict[str, str | int]]


def list_representatives(company_id: str) -> list[RepresentativeResponse]:
    return [
        RepresentativeResponse.model_validate(item)
        for item in list_representative_records(company_id)
    ]


def list_calls(company_id: str, *, summary: bool = False) -> list[CallResponse]:
    names = {}
    if not summary:
        names = {
            item.representativeId: item.name for item in list_representatives(company_id)
        }
    calls: list[CallResponse] = []
    for item in list_call_records(company_id, include_overlay=not summary):
        representative_id = item["representativeId"]
        if not isinstance(representative_id, str):
            continue
        stored_name = item.get("representativeName")
        calls.append(
            CallResponse.model_validate(
                {
                    **item,
                    "representativeName": resolve_representative_name(
                        stored_name,
                        names.get(representative_id),
                        representative_id,
                    ),
                    "finalScore": item.get("currentScore"),
                    "aiScore": item.get("originalScore"),
                }
            )
        )
    return calls


def get_call_summary(company_id: str, call_id: str) -> CallSummaryResponse:
    summary = read_call_summary(company_id, call_id)
    if summary is None:
        raise CallNotFoundError
    return CallSummaryResponse.model_validate(summary)


def parse_upload_fields(
    company_id: str,
    uid: str,
    call_date_raw: str,
    representative_id_raw: str,
    representative_name_raw: str,
    filename: str | None,
) -> ParsedUpload:
    return ParsedUpload(
        company_id,
        uid,
        _parse_call_date(call_date_raw),
        _clean_representative_id(representative_id_raw),
        representative_name_raw.strip(),
        extension_from_filename(filename),
    )


def prepare_upload(parsed: ParsedUpload) -> PreparedUpload:
    questions = list_question_records(parsed.company_id)
    if not questions:
        raise UploadRejected(MSG_NO_QUESTIONS)
    existing = get_representative_record(parsed.company_id, parsed.representative_id)
    if upload_representative_status(existing) != "ok":
        raise UploadRejected(MSG_REPRESENTATIVE)
    return PreparedUpload(
        parsed.company_id,
        parsed.uid,
        parsed.call_date,
        parsed.representative_id,
        parsed.representative_name,
        parsed.extension,
        questions,
    )


def store_upload(prepared: PreparedUpload, temp_path: Path, *, batch: bool = False) -> CallResponse:
    inspect_audio(temp_path, prepared.extension)
    call_id = allocate_call_id(prepared.company_id)
    final_path = absolute_audio_path(prepared.company_id, call_id, prepared.extension)
    final_path.parent.mkdir(parents=True, exist_ok=True)
    os.replace(temp_path, final_path)
    audio_path = relative_audio_path(prepared.company_id, call_id, prepared.extension)
    try:
        saved = commit_accepted_call(
            prepared.company_id,
            prepared.uid,
            call_id,
            prepared.call_date,
            prepared.representative_id,
            prepared.representative_name,
            audio_path,
            prepared.questions,
        )
    except RepresentativeNotAssignable:
        final_path.unlink(missing_ok=True)
        raise UploadRejected(MSG_REPRESENTATIVE) from None
    except UploadRejected:
        final_path.unlink(missing_ok=True)
        raise
    except Exception:
        final_path.unlink(missing_ok=True)
        raise
    log_call_upload(call_id, batch=batch)
    request_worker_wake()
    return CallResponse.model_validate(saved)


def retry_failed_call(company_id: str, call_id: str) -> CallResponse:
    try:
        saved = requeue_failed_call(company_id, call_id)
    except RetryNotAllowed as error:
        if error.reason == "missing":
            raise CallNotFoundError from None
        if error.reason == "busy":
            raise RetryRejected(MSG_RETRY_BUSY, 409) from None
        raise RetryRejected(MSG_RETRY_STATE, 422) from None
    representative_id = saved["representativeId"]
    if not isinstance(representative_id, str) or not representative_id:
        raise RetryRejected(MSG_RETRY_STATE, 422)
    try:
        existing = get_representative_record(company_id, representative_id)
    except Exception:
        existing = None
    if existing is None:
        record_name = None
    else:
        record_name = existing.get("name")
    request_worker_wake()
    return CallResponse.model_validate(
        {
            **saved,
            "representativeName": resolve_representative_name(
                saved.get("representativeName"),
                record_name,
                representative_id,
            ),
        }
    )


def open_call_audio(company_id: str, call_id: str) -> tuple[Path, str]:
    record = get_call_record(company_id, call_id)
    if record is None:
        raise CallNotFoundError
    try:
        path = resolve_stored_audio(company_id, call_id, record["audioPath"])
    except (FileNotFoundError, UploadRejected):
        raise AudioMissingError from None
    if not path.is_file():
        raise AudioMissingError
    media_type = "audio/mpeg" if path.suffix == ".mp3" else "audio/wav"
    return path, media_type


def new_incoming_path() -> Path:
    folder = AUDIO_DIR / "_incoming"
    folder.mkdir(parents=True, exist_ok=True)
    return folder / f"{uuid4().hex}.part"


def _parse_call_date(value: str) -> str:
    cleaned = value.strip()
    if not cleaned:
        raise UploadRejected(MSG_DATE)
    try:
        parsed = date.fromisoformat(cleaned)
    except ValueError:
        raise UploadRejected(MSG_DATE_INVALID) from None
    if parsed > date.today():
        raise UploadRejected(MSG_DATE_FUTURE)
    return parsed.isoformat()


def _clean_representative_id(value: str) -> str:
    cleaned = value.strip()
    if (
        not cleaned
        or len(cleaned) > 128
        or "/" in cleaned
        or "\\" in cleaned
        or cleaned in {".", ".."}
    ):
        raise UploadRejected(MSG_REPRESENTATIVE)
    return cleaned
