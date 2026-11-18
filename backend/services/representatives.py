from repositories.representatives import (
    DuplicateRepresentativeName,
    RepresentativeNotFound,
    RepresentativesRepository,
    representative_call_stats,
)
from schemas.representative import RepresentativeResponse

MSG_BLANK = "Temsilci adı boş olamaz."
MSG_DUPLICATE = "Bu şirkette aynı adda bir temsilci var."
MSG_MISSING = "Temsilci bulunamadı."
MSG_CODE = "Sicil numarası en fazla 64 karakter olabilir."
MSG_EMPTY_UPDATE = "Güncellenecek bir alan seçin."


class RepresentativeRejected(Exception):
    def __init__(self, detail: str, status_code: int) -> None:
        self.detail = detail
        self.status_code = status_code
        super().__init__(detail)


def list_managed_representatives(company_id: str, active_only: bool) -> list[RepresentativeResponse]:
    repository = RepresentativesRepository()
    records = repository.list_records(company_id)
    calls = repository.list_call_metric_rows(company_id)
    items: list[RepresentativeResponse] = []
    for record in records:
        if active_only and not record["isActive"]:
            continue
        stats = representative_call_stats(calls, record["representativeId"], company_id)
        items.append(RepresentativeResponse.model_validate({**record, **stats}))
    return items


def create_representative(
    company_id: str,
    full_name: str,
    employee_code: str | None,
) -> RepresentativeResponse:
    try:
        saved = RepresentativesRepository().create(company_id, full_name, employee_code)
    except DuplicateRepresentativeName:
        raise RepresentativeRejected(MSG_DUPLICATE, 422) from None
    except ValueError as error:
        _raise_value(error)
    return RepresentativeResponse.model_validate({**saved, "callCount": 0, "averageScore": None})


def update_representative(
    company_id: str,
    representative_id: str,
    full_name: str | None,
    employee_code: str | None,
    employee_code_set: bool,
    is_active: bool | None,
) -> RepresentativeResponse:
    if full_name is None and not employee_code_set and is_active is None:
        raise RepresentativeRejected(MSG_EMPTY_UPDATE, 422)
    repository = RepresentativesRepository()
    try:
        saved = repository.update(
            company_id,
            representative_id,
            full_name,
            employee_code,
            employee_code_set,
            is_active,
        )
    except RepresentativeNotFound:
        raise RepresentativeRejected(MSG_MISSING, 404) from None
    except DuplicateRepresentativeName:
        raise RepresentativeRejected(MSG_DUPLICATE, 422) from None
    except ValueError as error:
        _raise_value(error)
    stats = representative_call_stats(
        repository.list_call_metric_rows(company_id),
        representative_id,
        company_id,
    )
    return RepresentativeResponse.model_validate({**saved, **stats})


def _raise_value(error: ValueError) -> None:
    if str(error) == "code":
        raise RepresentativeRejected(MSG_CODE, 422) from None
    raise RepresentativeRejected(MSG_BLANK, 422) from None
