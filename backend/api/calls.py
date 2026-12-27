import asyncio
import logging
from pathlib import Path

from fastapi import APIRouter, Depends, File, Form, HTTPException, Response, UploadFile
from fastapi.responses import FileResponse

from api.deps import get_current_reviewer
from schemas.auth import MeResponse
from schemas.bulk import BulkFileResult, BulkUploadResponse
from schemas.calls import CallResponse, CallSummaryResponse
from schemas.csat import CsatLinkResponse
from schemas.review import CallDetailResponse, DecisionWrite, NoteWrite, RevertWrite, RolesWrite
from services.audio_files import MSG_FILE, UploadRejected, copy_limited, inspect_audio
from services.calls import (
    MSG_AUDIO_MISSING,
    MSG_CALL_MISSING,
    AudioMissingError,
    CallNotFoundError,
    RetryRejected,
    get_call_summary,
    list_calls,
    new_incoming_path,
    open_call_audio,
    parse_upload_fields,
    prepare_upload,
    retry_failed_call,
    store_upload,
)
from services.csat import create_csat_link, reset_csat
from services.review import (
    MSG_DELETE_INCOMPLETE,
    DeleteIncomplete,
    ReviewRejected,
    delete_call,
    get_call_detail,
    revert_evaluation,
    save_decision,
    save_note,
    save_roles,
)

logger = logging.getLogger(__name__)
router = APIRouter(prefix="/api/calls", tags=["calls"])
_UNAVAILABLE = "İşlem tamamlanamadı. Lütfen tekrar deneyin."


@router.get("", response_model=list[CallResponse])
async def get_calls(
    summary: bool = False,
    reviewer: MeResponse = Depends(get_current_reviewer),
) -> list[CallResponse]:
    try:
        return await asyncio.to_thread(list_calls, reviewer.companyId, summary=summary)
    except Exception:
        logger.error("errorCategory=call_list_failed")
        raise HTTPException(status_code=503, detail=_UNAVAILABLE) from None


@router.post("", response_model=CallResponse, status_code=201)
async def post_call(
    reviewer: MeResponse = Depends(get_current_reviewer),
    file: UploadFile | None = File(None),
    callDate: str = Form(""),
    representativeId: str = Form(""),
    representativeName: str = Form(""),
) -> CallResponse:
    if file is None or not file.filename:
        raise HTTPException(status_code=422, detail=MSG_FILE)
    temp_path: Path | None = None
    try:
        parsed = parse_upload_fields(
            reviewer.companyId,
            reviewer.uid,
            callDate,
            representativeId,
            representativeName,
            file.filename,
        )
        temp_path = new_incoming_path()
        copy_limited(file.file, temp_path)
        inspect_audio(temp_path, parsed.extension)
        prepared = prepare_upload(parsed)
        return store_upload(prepared, temp_path)
    except UploadRejected as error:
        raise HTTPException(status_code=422, detail=error.detail) from None
    except Exception:
        logger.error("errorCategory=call_create_failed")
        raise HTTPException(status_code=503, detail=_UNAVAILABLE) from None
    finally:
        if temp_path is not None:
            temp_path.unlink(missing_ok=True)


@router.post("/batch", response_model=BulkUploadResponse)
async def post_calls_batch(
    reviewer: MeResponse = Depends(get_current_reviewer),
    files: list[UploadFile] = File(...),
    callDate: str = Form(""),
    representativeId: str = Form(""),
    representativeName: str = Form(""),
) -> BulkUploadResponse:
    if not files:
        raise HTTPException(status_code=422, detail=MSG_FILE)
    queued: list[BulkFileResult] = []
    rejected: list[BulkFileResult] = []
    for upload in files:
        filename = upload.filename or "dosya"
        temp_path: Path | None = None
        try:
            if not upload.filename:
                raise UploadRejected(MSG_FILE)
            parsed = parse_upload_fields(
                reviewer.companyId,
                reviewer.uid,
                callDate,
                representativeId,
                representativeName,
                upload.filename,
            )
            temp_path = new_incoming_path()
            copy_limited(upload.file, temp_path)
            inspect_audio(temp_path, parsed.extension)
            prepared = prepare_upload(parsed)
            saved = store_upload(prepared, temp_path, batch=True)
            temp_path = None
            queued.append(
                BulkFileResult(
                    filename=filename,
                    accepted=True,
                    callId=saved.callId,
                )
            )
        except UploadRejected as error:
            rejected.append(
                BulkFileResult(filename=filename, accepted=False, detail=error.detail)
            )
        except Exception:
            logger.error("errorCategory=call_batch_failed")
            rejected.append(
                BulkFileResult(filename=filename, accepted=False, detail=_UNAVAILABLE)
            )
        finally:
            if temp_path is not None:
                temp_path.unlink(missing_ok=True)
    return BulkUploadResponse(queued=queued, rejected=rejected)


@router.post("/{call_id}/retry", response_model=CallResponse)
async def retry_call(
    call_id: str,
    reviewer: MeResponse = Depends(get_current_reviewer),
) -> CallResponse:
    try:
        return retry_failed_call(reviewer.companyId, call_id)
    except CallNotFoundError:
        raise HTTPException(status_code=404, detail=MSG_CALL_MISSING) from None
    except RetryRejected as error:
        raise HTTPException(status_code=error.status_code, detail=error.detail) from None
    except Exception as exc:
        logger.error(
            "callId=%s errorCategory=call_retry_failed exception=%s",
            call_id,
            type(exc).__name__,
        )
        raise HTTPException(status_code=503, detail=_UNAVAILABLE) from None


@router.get("/{call_id}/audio")
async def get_call_audio(
    call_id: str,
    reviewer: MeResponse = Depends(get_current_reviewer),
) -> FileResponse:
    try:
        path, media_type = open_call_audio(reviewer.companyId, call_id)
    except CallNotFoundError:
        raise HTTPException(status_code=404, detail=MSG_CALL_MISSING) from None
    except AudioMissingError:
        raise HTTPException(status_code=404, detail=MSG_AUDIO_MISSING) from None
    except Exception:
        logger.error("errorCategory=audio_read_failed")
        raise HTTPException(status_code=503, detail=_UNAVAILABLE) from None
    return FileResponse(path, media_type=media_type, filename=path.name)


@router.post("/{call_id}/csat-link", response_model=CsatLinkResponse)
async def post_csat_link(
    call_id: str,
    reviewer: MeResponse = Depends(get_current_reviewer),
) -> CsatLinkResponse:
    try:
        return create_csat_link(reviewer.companyId, call_id)
    except CallNotFoundError:
        raise HTTPException(status_code=404, detail=MSG_CALL_MISSING) from None
    except Exception:
        logger.error("callId=%s stage=csat event=link_failed errorCategory=csat_link_failed", call_id)
        raise HTTPException(status_code=503, detail=_UNAVAILABLE) from None


@router.delete("/{call_id}/csat", response_model=CallDetailResponse)
async def delete_csat(
    call_id: str,
    reviewer: MeResponse = Depends(get_current_reviewer),
) -> CallDetailResponse:
    try:
        return reset_csat(reviewer.companyId, call_id)
    except CallNotFoundError:
        raise HTTPException(status_code=404, detail=MSG_CALL_MISSING) from None
    except Exception:
        logger.error("callId=%s stage=csat event=reset_failed errorCategory=csat_reset_failed", call_id)
        raise HTTPException(status_code=503, detail=_UNAVAILABLE) from None


@router.get("/{call_id}/summary", response_model=CallSummaryResponse)
async def get_call_pulse(
    call_id: str,
    reviewer: MeResponse = Depends(get_current_reviewer),
) -> CallSummaryResponse:
    try:
        return get_call_summary(reviewer.companyId, call_id)
    except CallNotFoundError:
        raise HTTPException(status_code=404, detail=MSG_CALL_MISSING) from None
    except Exception:
        logger.error("callId=%s errorCategory=call_summary_failed", call_id)
        raise HTTPException(status_code=503, detail=_UNAVAILABLE) from None


@router.get("/{call_id}", response_model=CallDetailResponse)
async def get_call(
    call_id: str,
    reviewer: MeResponse = Depends(get_current_reviewer),
) -> CallDetailResponse:
    try:
        return get_call_detail(reviewer.companyId, call_id)
    except CallNotFoundError:
        raise HTTPException(status_code=404, detail=MSG_CALL_MISSING) from None
    except Exception:
        logger.error("callId=%s errorCategory=call_detail_failed", call_id)
        raise HTTPException(status_code=503, detail=_UNAVAILABLE) from None


@router.put("/{call_id}/items/{question_id}", response_model=CallDetailResponse)
async def put_item_decision(
    call_id: str,
    question_id: str,
    body: DecisionWrite,
    reviewer: MeResponse = Depends(get_current_reviewer),
) -> CallDetailResponse:
    try:
        return save_decision(
            reviewer.companyId,
            call_id,
            question_id,
            body,
            reviewer.uid,
        )
    except CallNotFoundError:
        raise HTTPException(status_code=404, detail=MSG_CALL_MISSING) from None
    except ReviewRejected as error:
        raise HTTPException(status_code=error.status_code, detail=error.detail) from None
    except Exception:
        logger.error("callId=%s errorCategory=decision_save_failed", call_id)
        raise HTTPException(status_code=503, detail=_UNAVAILABLE) from None


@router.post("/{call_id}/evaluation/revert", response_model=CallDetailResponse)
async def post_revert(
    call_id: str,
    body: RevertWrite | None = None,
    reviewer: MeResponse = Depends(get_current_reviewer),
) -> CallDetailResponse:
    question_id = None
    if body is not None and isinstance(body.questionId, str) and body.questionId.strip():
        question_id = body.questionId.strip()
    try:
        return revert_evaluation(reviewer.companyId, call_id, question_id)
    except CallNotFoundError:
        raise HTTPException(status_code=404, detail=MSG_CALL_MISSING) from None
    except ReviewRejected as error:
        raise HTTPException(status_code=error.status_code, detail=error.detail) from None
    except Exception:
        logger.error("callId=%s errorCategory=evaluation_revert_failed", call_id)
        raise HTTPException(status_code=503, detail=_UNAVAILABLE) from None


@router.post("/{call_id}/roles", response_model=CallDetailResponse)
async def post_roles(
    call_id: str,
    body: RolesWrite,
    reviewer: MeResponse = Depends(get_current_reviewer),
) -> CallDetailResponse:
    try:
        return save_roles(reviewer.companyId, call_id, body)
    except CallNotFoundError:
        raise HTTPException(status_code=404, detail=MSG_CALL_MISSING) from None
    except ReviewRejected as error:
        raise HTTPException(status_code=error.status_code, detail=error.detail) from None
    except Exception:
        logger.error("callId=%s errorCategory=role_update_failed", call_id)
        raise HTTPException(status_code=503, detail=_UNAVAILABLE) from None


@router.post("/{call_id}/notes", response_model=CallDetailResponse)
async def post_note(
    call_id: str,
    body: NoteWrite,
    reviewer: MeResponse = Depends(get_current_reviewer),
) -> CallDetailResponse:
    try:
        return save_note(reviewer.companyId, call_id, body, reviewer.uid)
    except CallNotFoundError:
        raise HTTPException(status_code=404, detail=MSG_CALL_MISSING) from None
    except ReviewRejected as error:
        raise HTTPException(status_code=error.status_code, detail=error.detail) from None
    except Exception:
        logger.error("callId=%s errorCategory=note_save_failed", call_id)
        raise HTTPException(status_code=503, detail=_UNAVAILABLE) from None


@router.delete("/{call_id}", status_code=204)
async def remove_call(
    call_id: str,
    reviewer: MeResponse = Depends(get_current_reviewer),
) -> Response:
    try:
        delete_call(reviewer.companyId, call_id)
    except CallNotFoundError:
        raise HTTPException(status_code=404, detail=MSG_CALL_MISSING) from None
    except DeleteIncomplete:
        raise HTTPException(status_code=503, detail=MSG_DELETE_INCOMPLETE) from None
    except Exception:
        logger.error("callId=%s errorCategory=call_delete_incomplete", call_id)
        raise HTTPException(status_code=503, detail=MSG_DELETE_INCOMPLETE) from None
    return Response(status_code=204)
