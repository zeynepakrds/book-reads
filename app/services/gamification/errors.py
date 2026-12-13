"""
BookReads Gamification — Servis Katmanı Hataları

Her hatanın makine tarafından okunabilir bir `code` değeri vardır; HTTP katmanı bunları
durum kodlarına çevirir (bkz. `app/api/v1/reading_logs.py`).
"""


class GamificationError(Exception):
    """Tüm oyunlaştırma servis hatalarının tabanı."""

    code = "gamification_error"

    def __init__(self, message: str, field: str = "") -> None:
        super().__init__(message)
        self.message = message
        self.field = field


class InvalidRequestError(GamificationError):
    """İstek alanları geçersiz (sayfa sayısı, UUID biçimi vb.)."""

    code = "validation_error"


class UserNotFoundError(GamificationError):
    """İstekte bulunan kullanıcı veritabanında yok."""

    code = "user_not_found"


class BookNotFoundError(GamificationError):
    """Kitap kitap kataloğunda yok."""

    code = "book_not_found"


class BookAlreadyCompletedError(GamificationError):
    """Kullanıcı bu kitabı daha önce bitirmiş; yeni okuma kaydı kabul edilmez."""

    code = "book_already_completed"


class PagesExceedBookLengthError(GamificationError):
    """Kullanıcının bu kitaptaki toplam sayfası kitabın sayfa sayısını aşıyor."""

    code = "pages_exceed_book_length"


class IdempotencyConflictError(GamificationError):
    """Aynı Idempotency-Key, farklı bir istek gövdesiyle yeniden kullanıldı."""

    code = "idempotency_key_reused"


class IdempotencyKeyRequiredError(GamificationError):
    """`Idempotency-Key` başlığı gönderilmedi."""

    code = "idempotency_key_required"


class IdempotencyKeyInvalidError(GamificationError):
    """`Idempotency-Key` başlığı geçerli bir UUID değil."""

    code = "idempotency_key_invalid"
