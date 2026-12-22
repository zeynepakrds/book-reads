"""BookReads API — FastAPI uygulaması.

Çalıştırma (geliştirme)::

    uvicorn app.main:app --reload

Ayarlar ortam değişkenlerinden okunur (bkz. ``.env.example``).
"""

from __future__ import annotations

from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from sqlalchemy import Engine, text

from app.api.admin_panel import router as admin_panel_router
from app.api.auth import LoginLimiters, admin_router, auth_router, users_router
from app.api.books import router as books_router
from app.api.content import (
    activity_router,
    admin_content_router,
    comments_router,
    quiz_router,
)
from app.api.errors import install_error_handlers
from app.api.friends import router as friends_router
from app.api.gamification import build_read_service, build_service, reading_logs_router
from app.api.gamification import router as gamification_router
from app.api.profile_stats import router as profile_stats_router
from app.api.profile_stats import summary_router as profile_summary_router
from app.api.reading_logs import router as reading_logs_get_router
from app.api.reading_shelves import router as reading_shelves_router
from app.config import Settings, get_settings
from app.core.books.google_books import GoogleBooksClient
from app.core.friends.rules import REQUEST_WINDOW, REQUESTS_PER_HOUR
from app.core.rate_limit import SlidingWindowLimiter, parse_networks
from app.db.base import make_engine, make_session_factory

API_VERSION = "0.1.0"


def create_app(
    settings: Settings | None = None,
    *,
    engine: Engine | None = None,
    google: GoogleBooksClient | None = None,
) -> FastAPI:
    """Uygulamayı kurar. Testler kendi motorunu ve sahte Google istemcisini verir."""
    settings = settings or get_settings()
    engine = engine or make_engine(settings.database_url)
    owns_google = google is None
    google = google or GoogleBooksClient(
        settings.google_books_api_key, base_url=settings.google_books_base_url
    )

    @asynccontextmanager
    async def lifespan(_: FastAPI):
        try:
            yield
        finally:
            if owns_google:
                google.close()

    app = FastAPI(
        title="BookReads API",
        version=API_VERSION,
        description=(
            "Kitap kataloğu, Google Books entegrasyonu, üyelik ve okuma kaydı "
            "(docs/06, docs/07, docs/10, docs/12)."
        ),
        lifespan=lifespan,
    )
    app.state.settings = settings
    app.state.engine = engine
    app.state.session_factory = make_session_factory(engine)
    app.state.google = google
    app.state.google_ip_limiter = SlidingWindowLimiter(settings.google_search_per_minute, 60)
    app.state.google_global_limiter = SlidingWindowLimiter(
        settings.google_search_global_per_minute, 60
    )
    app.state.trusted_networks = parse_networks(settings.trusted_proxies)
    app.state.login_limiters = LoginLimiters()
    #: Başarısız girişten sonra bekleme (saniye, üstüne 0-0,3 sn rastgele). Testler 0 yapar.
    app.state.login_failure_delay = 0.25
    app.state.friend_request_limiter = SlidingWindowLimiter(REQUESTS_PER_HOUR, REQUEST_WINDOW)
    app.state.gamification_service = build_service(engine)
    app.state.gamification_read_service = build_read_service(engine)
    app.state.reading_log_limiter = SlidingWindowLimiter(settings.reading_logs_per_minute, 60)
    # Quiz ve yorum sınırları web'deki değerlerle aynıdır (web/app/actions.ts).
    app.state.quiz_start_limiter = SlidingWindowLimiter(40, 600)
    app.state.quiz_answer_limiter = SlidingWindowLimiter(120, 60)
    app.state.comment_user_limiter = SlidingWindowLimiter(5, 600)
    app.state.comment_global_limiter = SlidingWindowLimiter(120, 600)

    if settings.cors_origins:
        app.add_middleware(
            CORSMiddleware,
            allow_origins=list(settings.cors_origins),
            allow_methods=["GET", "POST", "PUT", "PATCH", "DELETE"],
            allow_headers=["Authorization", "Content-Type", "Idempotency-Key"],
            expose_headers=["Retry-After", "Idempotent-Replayed"],
        )

    install_error_handlers(app)
    app.include_router(books_router)
    app.include_router(auth_router)
    app.include_router(users_router)
    app.include_router(admin_router)
    app.include_router(friends_router)
    app.include_router(reading_logs_router())
    app.include_router(reading_logs_get_router)
    app.include_router(gamification_router)
    app.include_router(quiz_router)
    app.include_router(comments_router)
    app.include_router(admin_content_router)
    app.include_router(admin_panel_router)
    app.include_router(activity_router)
    app.include_router(reading_shelves_router)
    app.include_router(profile_stats_router)
    app.include_router(profile_summary_router)

    @app.get("/health", tags=["system"], summary="Sağlık kontrolü")
    def health() -> dict:
        try:
            with engine.connect() as conn:
                conn.execute(text("SELECT 1"))
            db = "ok"
        except Exception:  # noqa: BLE001 - durum bildirimi
            db = "unavailable"
        return {"status": "ok" if db == "ok" else "degraded", "database": db, "version": API_VERSION}

    return app


def __getattr__(name: str):
    # ``uvicorn app.main:app`` için tembel oluşturma: içe aktarma sırasında
    # veritabanına bağlanılmaz (testler create_app'i doğrudan çağırır).
    if name == "app":
        global app
        app = create_app()
        return app
    raise AttributeError(name)
