"""
BookReads Gamification — Okuma Kaydı Denetleyicisi (çerçeveden bağımsız)

`POST /api/v1/reading-logs` isteğinin doğrulama ve hata eşleme mantığı burada, saf Python
olarak yazılmıştır; FastAPI sarmalayıcısı (`router.py`) yalnızca buraya delege eder. Böylece
HTTP davranışı web çatısı kurulu olmadan da test edilebilir.

İstek:   başlık `Idempotency-Key: <UUID>`; gövde `{"book_id": "<UUID>", "pages_read": 35}`
Yanıt:   200 (ilk işlem veya aynı anahtarla tekrar; tekrarda `Idempotent-Replayed: true`)
Hatalar: 400 anahtar eksik/geçersiz · 404 kullanıcı/kitap yok · 409 kitap bitmiş veya
         anahtar farklı istekle kullanılmış · 422 alan doğrulama hatası
"""
from collections.abc import Mapping
from dataclasses import dataclass, field
from typing import Any

from app.services.gamification.errors import (
    BookAlreadyCompletedError,
    BookNotFoundError,
    GamificationError,
    IdempotencyConflictError,
    IdempotencyKeyInvalidError,
    IdempotencyKeyRequiredError,
    InvalidRequestError,
    PagesExceedBookLengthError,
    UserNotFoundError,
)
from app.services.gamification.models import ReadingLogCommand
from app.services.gamification.service import GamificationService, canonical_uuid

ALLOWED_FIELDS = frozenset({"book_id", "pages_read"})
REPLAY_HEADER = "Idempotent-Replayed"

ERROR_STATUS = {
    IdempotencyKeyRequiredError: 400,
    IdempotencyKeyInvalidError: 400,
    InvalidRequestError: 422,
    PagesExceedBookLengthError: 422,
    UserNotFoundError: 404,
    BookNotFoundError: 404,
    BookAlreadyCompletedError: 409,
    IdempotencyConflictError: 409,
}


@dataclass(frozen=True)
class HttpResponse:
    """Çerçeveden bağımsız HTTP yanıtı."""

    status_code: int
    body: dict[str, Any]
    headers: Mapping[str, str] = field(default_factory=dict)


def error_response(status_code: int, code: str, message: str, field_name: str = "") -> HttpResponse:
    """Standart hata gövdesi (`docs/06` Bölüm 3.7 ile uyumlu):
    `{"error": {"code", "message", ("details": [{"loc", "msg", "type"}])}}`."""
    error: dict[str, Any] = {"code": code, "message": message}
    if field_name:
        location = "header" if field_name == "Idempotency-Key" else "body"
        error["details"] = [{"loc": [location, field_name], "msg": message, "type": code}]
    return HttpResponse(status_code, {"error": error})


def _parse_idempotency_key(raw: str | None) -> str:
    if raw is None or not str(raw).strip():
        raise IdempotencyKeyRequiredError("Idempotency-Key başlığı zorunludur.", "Idempotency-Key")
    try:
        return canonical_uuid(str(raw).strip(), "Idempotency-Key")
    except InvalidRequestError as exc:
        raise IdempotencyKeyInvalidError(exc.message, "Idempotency-Key") from exc


def _parse_payload(payload: Any) -> dict[str, Any]:
    if not isinstance(payload, dict):
        raise InvalidRequestError("İstek gövdesi bir JSON nesnesi olmalıdır.")
    unknown = sorted(set(payload) - ALLOWED_FIELDS)
    if unknown:
        raise InvalidRequestError(f"Tanınmayan alan(lar): {', '.join(unknown)}.", unknown[0])
    missing = sorted(ALLOWED_FIELDS - set(payload))
    if missing:
        raise InvalidRequestError(f"Zorunlu alan(lar) eksik: {', '.join(missing)}.", missing[0])
    return payload


def handle_create_reading_log(
    service: GamificationService,
    *,
    user_id: str,
    idempotency_key: str | None,
    payload: Any,
) -> HttpResponse:
    """
    `POST /api/v1/reading-logs` isteğini işler.

    Args:
        service: Oyunlaştırma servisi.
        user_id: Kimlik doğrulamasından gelen kullanıcı kimliği (istemci gövdesinden ALINMAZ).
        idempotency_key: `Idempotency-Key` başlığı.
        payload: Ayrıştırılmış JSON gövdesi.

    Returns:
        HttpResponse: durum kodu, gövde ve başlıklar. Bu fonksiyon hata FIRLATMAZ;
        tüm servis hataları yanıta çevrilir.
    """
    try:
        key_text = _parse_idempotency_key(idempotency_key)
        data = _parse_payload(payload)
        command = ReadingLogCommand(
            user_id=user_id, book_id=data["book_id"], pages_read=data["pages_read"], idempotency_key=key_text)
        outcome = service.record_reading(command)
    except GamificationError as exc:
        return error_response(ERROR_STATUS.get(type(exc), 500), exc.code, exc.message, exc.field)
    headers = {REPLAY_HEADER: "true"} if outcome.replayed else {}
    return HttpResponse(200, outcome.body, headers)
