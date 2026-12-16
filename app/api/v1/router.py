"""
BookReads Gamification — FastAPI Sarmalayıcısı

Bu dosya yalnızca FastAPI'yi `reading_logs.handle_create_reading_log` denetleyicisine bağlar;
iş mantığı ve doğrulama orada. Kimlik doğrulama ve servis kurulumu backend ekibinin
bağımlılıklarıyla (dependency) dışarıdan verilir:

    from fastapi import FastAPI
    from app.api.v1.router import create_router

    app = FastAPI()
    app.include_router(create_router(get_gamification_service, get_current_user_id))

`get_current_user_id`, oturumdaki kullanıcının UUID'sini (metin) döndüren bir FastAPI
bağımlılığıdır (örn. JWT çözümleyen mevcut kimlik doğrulama fonksiyonu).
"""
from collections.abc import Callable
from typing import Annotated, Any

from .reading_logs import handle_create_reading_log


def create_router(get_service: Callable[..., Any], get_current_user_id: Callable[..., str]) -> Any:
    """
    `/api/v1/reading-logs` yolunu içeren bir `APIRouter` üretir.

    Args:
        get_service: `GamificationService` döndüren FastAPI bağımlılığı.
        get_current_user_id: Oturumdaki kullanıcının kimliğini (UUID metni) döndüren bağımlılık.

    Returns:
        fastapi.APIRouter
    """
    from fastapi import APIRouter, Body, Depends, Header
    from fastapi.responses import JSONResponse

    router = APIRouter(prefix="/api/v1", tags=["gamification"])

    @router.post("/reading-logs")
    def create_reading_log(
        payload: Annotated[dict[str, Any], Body()],
        user_id: Annotated[str, Depends(get_current_user_id)],
        service: Annotated[Any, Depends(get_service)],
        idempotency_key: Annotated[str | None, Header()] = None,
    ) -> Any:
        """Okuma kaydı ekler; XP, streak ve seviyeyi aynı atomik işlemde günceller."""
        result = handle_create_reading_log(
            service, user_id=user_id, idempotency_key=idempotency_key, payload=payload)
        return JSONResponse(status_code=result.status_code, content=result.body, headers=dict(result.headers))

    return router
