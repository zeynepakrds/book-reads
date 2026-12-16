"""
BookReads Gamification — Servis Katmanı

Okuma kaydı geldiğinde çekirdek motoru (`app.core.gamification`) tetikler ve sonuçları
atomik olarak kaydeder. Veritabanı yalnızca `GamificationRepository` arayüzüyle tanınır.
"""
from .errors import (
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
from .memory_repository import MemoryGamificationRepository
from .models import (
    BookRecord,
    DailyProgressRecord,
    ReadingEvent,
    ReadingLogCommand,
    ReadingOutcome,
    UserGamificationRecord,
)
from .ports import GamificationRepository, GamificationTransaction
from .service import (
    GamificationService,
    build_response_body,
    canonical_uuid,
    validate_command,
)

__all__ = [
    "BookAlreadyCompletedError",
    "BookNotFoundError",
    "BookRecord",
    "DailyProgressRecord",
    "GamificationError",
    "GamificationRepository",
    "GamificationService",
    "GamificationTransaction",
    "IdempotencyConflictError",
    "IdempotencyKeyInvalidError",
    "IdempotencyKeyRequiredError",
    "InvalidRequestError",
    "MemoryGamificationRepository",
    "PagesExceedBookLengthError",
    "ReadingEvent",
    "ReadingLogCommand",
    "ReadingOutcome",
    "UserGamificationRecord",
    "UserNotFoundError",
    "build_response_body",
    "canonical_uuid",
    "validate_command",
]
