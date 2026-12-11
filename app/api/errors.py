"""Hataları docs/06 Bölüm 3.7'deki gövdeye çevirir:

``{"error": {"code": "book_not_found", "message": "Kitap bulunamadı."}}``
"""

from __future__ import annotations

import logging

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from starlette.exceptions import HTTPException as StarletteHTTPException

from app.services.books import CatalogError

log = logging.getLogger(__name__)

_HTTP_CODES = {
    401: "unauthorized",
    403: "forbidden",
    404: "not_found",
    405: "method_not_allowed",
}


def error_body(code: str, message: str, **extra) -> dict:
    body: dict = {"error": {"code": code, "message": message}}
    details = extra.pop("details", None)
    if details is not None:
        body["error"]["details"] = details
    body.update({k: v for k, v in extra.items() if v is not None})
    return body


def _validation_details(exc: RequestValidationError) -> list[dict]:
    out = []
    for err in exc.errors():
        out.append(
            {
                "loc": [str(p) for p in err.get("loc", ())],
                "msg": str(err.get("msg", "")),
                "type": str(err.get("type", "")),
            }
        )
    return out


def install_error_handlers(app: FastAPI) -> None:
    @app.exception_handler(CatalogError)
    async def _catalog(_: Request, exc: CatalogError) -> JSONResponse:
        book_id = str(exc.book_id) if exc.book_id else None
        return JSONResponse(
            status_code=exc.status,
            content=error_body(exc.code, exc.message, book_id=book_id, details=exc.details),
            headers=exc.headers,
        )

    @app.exception_handler(RequestValidationError)
    async def _validation(_: Request, exc: RequestValidationError) -> JSONResponse:
        return JSONResponse(
            status_code=422,
            content=error_body(
                "validation_error", "İstek doğrulanamadı.", details=_validation_details(exc)
            ),
        )

    @app.exception_handler(StarletteHTTPException)
    async def _http(_: Request, exc: StarletteHTTPException) -> JSONResponse:
        code = _HTTP_CODES.get(exc.status_code, "http_error")
        message = exc.detail if isinstance(exc.detail, str) else "İstek işlenemedi."
        return JSONResponse(
            status_code=exc.status_code,
            content=error_body(code, message),
            headers=getattr(exc, "headers", None),
        )

    @app.exception_handler(Exception)
    async def _unexpected(_: Request, exc: Exception) -> JSONResponse:
        log.exception("Beklenmeyen hata")
        return JSONResponse(
            status_code=500, content=error_body("internal_error", "Beklenmeyen bir hata oluştu.")
        )
