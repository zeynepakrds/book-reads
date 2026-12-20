"""Quiz ve yorum uçları; soru ve yorumlar için yönetici uçları.

* ``/api/v1/quiz/...``: sorular (doğru cevap olmadan) ve sunucuda yürütülen turlar. Tur
  uçları üye oturumu ister.
* ``/api/v1/comments``: kitap yorumları. Okumak herkese açık, yazmak üye oturumu ister.
* ``/api/v1/admin/questions`` ve ``/api/v1/admin/comments``: ekleme/düzenleme/silme. Yönetici
  oturumu (``users.role = admin``, ``POST /api/v1/admin/login``) ya da ``BOOKS_ADMIN_TOKEN``.

Hız sınırları web'deki değerlerle aynıdır: üye başına 10 dakikada 40 tur, dakikada 120 cevap;
yorumda üye başına 10 dakikada 5, herkes için toplam 10 dakikada 120.
"""

from __future__ import annotations

import uuid
from typing import Annotated, Any, Literal

from fastapi import APIRouter, Depends, Query, Request, Response, status
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from app.api.deps import current_member, get_session, optional_member, require_admin
from app.api.schemas import ErrorResponse
from app.core.rate_limit import SlidingWindowLimiter
from app.db.content import QuizAttempt
from app.db.users import User, UserSession
from app.services import activity as activity_svc
from app.services import comments as comment_svc
from app.services import quiz as quiz_svc
from app.services.auth import utcnow
from app.services.books import CatalogError

SessionDep = Annotated[Session, Depends(get_session)]
MemberDep = Annotated[tuple[User, UserSession], Depends(current_member)]
ViewerDep = Annotated[tuple[User, UserSession] | None, Depends(optional_member)]
AdminDep = Annotated[User | None, Depends(require_admin)]

SLUG_PATTERN = r"^[a-z0-9]+(?:-[a-z0-9]+)*$"
SlugQuery = Annotated[str | None, Query(max_length=80, pattern=SLUG_PATTERN)]

_ERRORS: dict[int | str, dict[str, Any]] = {
    code: {"model": ErrorResponse} for code in (401, 403, 404, 409, 422, 429)
}

quiz_router = APIRouter(prefix="/api/v1/quiz", tags=["quiz"], responses=_ERRORS)
comments_router = APIRouter(prefix="/api/v1/comments", tags=["comments"], responses=_ERRORS)
admin_content_router = APIRouter(prefix="/api/v1/admin", tags=["admin"], responses=_ERRORS)
activity_router = APIRouter(prefix="/api/v1/friends", tags=["friends"], responses=_ERRORS)


# --------------------------------------------------------------------------- şemalar


class StartAttempt(BaseModel):
    book_slug: str = Field(max_length=80, pattern=SLUG_PATTERN)
    mode: Literal["tek", "duello"] = "tek"


class AnswerIn(BaseModel):
    question_id: uuid.UUID
    #: Seçilen şık (0-3). ``-1``: süre doldu.
    choice: int = Field(ge=-1, le=3)


class CommentIn(BaseModel):
    book_slug: str = Field(max_length=80, pattern=SLUG_PATTERN)
    text: str = Field(max_length=2000)


class QuestionIn(BaseModel):
    book_slug: str = Field(max_length=80, pattern=SLUG_PATTERN)
    text: str = Field(max_length=600)
    options: list[str] = Field(min_length=4, max_length=4)
    correct_index: int = Field(ge=0, le=3)
    explanation: str = Field(max_length=800)


class QuestionPatch(BaseModel):
    book_slug: str | None = Field(default=None, max_length=80, pattern=SLUG_PATTERN)
    text: str | None = Field(default=None, max_length=600)
    options: list[str] | None = Field(default=None, min_length=4, max_length=4)
    correct_index: int | None = Field(default=None, ge=0, le=3)
    explanation: str | None = Field(default=None, max_length=800)


class AdminCommentIn(BaseModel):
    book_slug: str = Field(max_length=80, pattern=SLUG_PATTERN)
    author: str = Field(max_length=80)
    color: str = Field(max_length=7)
    icon: str | None = Field(default=None, max_length=20)
    text: str = Field(max_length=2000)


class AdminCommentPatch(BaseModel):
    author: str | None = Field(default=None, max_length=80)
    color: str | None = Field(default=None, max_length=7)
    icon: str | None = Field(default=None, max_length=20)
    text: str | None = Field(default=None, max_length=2000)


# --------------------------------------------------------------------------- yardımcılar


def _limit(request: Request, name: str, key: str, message: str) -> None:
    limiter: SlidingWindowLimiter = getattr(request.app.state, name)
    if not limiter.hit(key):
        raise CatalogError(
            429, "too_many_attempts", message,
            headers={"Retry-After": str(max(1, limiter.retry_after(key)))},
        )


def _finish(request: Request, user: User, attempt: QuizAttempt) -> dict:
    """Turun XP'sini oyunlaştırma motoruna yazar; yeni rozetleri önceki durumla kıyaslar.

    Takım kararı K2: her üye bir kitabın quiz'inden yalnızca İLK bitirdiği turda XP alır; tek
    ve düello modu aynı hakkı paylaşır. Bu yüzden ``quiz_id`` turun kimliği değil, kitabın
    kimliğidir (``user_completed_quizzes.quiz_id`` UUID sütunu, migration 0004). Sonraki
    turlar normal oynanır ve puanı gösterilir, ama XP 0'dır ve ``xp_already_awarded`` true döner.
    """
    reader = request.app.state.gamification_read_service
    uid = str(user.id)
    before = {b["code"] for b in reader.profile(uid)["badges"] if b["earned"]}
    result = request.app.state.gamification_service.record_quiz(
        uid, str(attempt.book_id), attempt.correct_count, len(attempt.question_ids)
    )
    after = reader.profile(uid)
    return {
        "xp_gained": result.awarded_xp,
        "xp_already_awarded": not result.recorded,
        "total_xp": result.total_xp,
        "level": result.current_level,
        "leveled_up": result.leveled_up,
        "streak": after["streak"]["current"],
        "correct_count": attempt.correct_count,
        "total": len(attempt.question_ids),
        "score": attempt.score,
        "new_badges": [b for b in after["badges"] if b["earned"] and b["code"] not in before],
    }


# --------------------------------------------------------------------------- quiz


@quiz_router.get("/questions", summary="Sorular (doğru cevap olmadan)")
def list_questions(session: SessionDep, book: SlugQuery = None) -> dict:
    return {"items": quiz_svc.list_public_questions(session, book)}


@quiz_router.get("/questions/counts", summary="Kitap başına soru sayısı")
def question_counts(session: SessionDep) -> dict[str, int]:
    return quiz_svc.question_counts(session)


@quiz_router.post("/attempts", status_code=status.HTTP_201_CREATED, summary="Yeni tur başlat")
def start_attempt(body: StartAttempt, request: Request, session: SessionDep, member: MemberDep) -> dict:
    user = member[0]
    _limit(request, "quiz_start_limiter", str(user.id), "Çok fazla tur başlattın. Biraz mola ver :)")
    attempt, questions = quiz_svc.start_attempt(session, user, body.book_slug, body.mode, utcnow())
    return {
        "attempt_id": str(attempt.id),
        "mode": attempt.mode,
        "seconds_per_question": quiz_svc.QUIZ_SECONDS,
        "questions": questions,
    }


@quiz_router.post("/attempts/{attempt_id}/next", summary="Sonraki sorunun süresini başlat")
def next_question(attempt_id: uuid.UUID, session: SessionDep, member: MemberDep) -> dict:
    return {"ok": quiz_svc.open_next_question(session, member[0], attempt_id, utcnow())}


@quiz_router.post("/attempts/{attempt_id}/answers", summary="Sıradaki soruyu cevapla")
def answer_question(
    attempt_id: uuid.UUID, body: AnswerIn, request: Request, session: SessionDep, member: MemberDep
) -> dict:
    user = member[0]
    _limit(request, "quiz_answer_limiter", str(user.id), "Çok hızlı istek gönderildi.")
    result = quiz_svc.answer(session, user, attempt_id, str(body.question_id), body.choice, utcnow())
    out: dict[str, Any] = {
        "correct": result.correct,
        "correct_index": result.correct_index,
        "explanation": result.explanation,
        "points": result.points,
        "score": result.attempt.score,
        "done": result.done,
    }
    if result.done:
        out["summary"] = _finish(request, user, result.attempt)
    return out


# --------------------------------------------------------------------------- yorumlar


@comments_router.get("", summary="Bir kitabın yorumları (yeniden eskiye)")
def list_comments(
    session: SessionDep, viewer: ViewerDep, book: Annotated[str, Query(max_length=80, pattern=SLUG_PATTERN)]
) -> dict:
    return {"items": comment_svc.list_for_book(session, book, viewer[0] if viewer else None)}


@comments_router.post("", status_code=status.HTTP_201_CREATED, summary="Yorum yaz")
def post_comment(body: CommentIn, request: Request, session: SessionDep, member: MemberDep) -> dict:
    user = member[0]
    _limit(request, "comment_global_limiter", "*", "Biraz yavaşla :) Birkaç dakika sonra tekrar dene.")
    _limit(request, "comment_user_limiter", str(user.id), "Biraz yavaşla :) Birkaç dakika sonra tekrar dene.")
    return comment_svc.create_member_comment(session, user, body.book_slug, body.text)


# --------------------------------------------------------------------------- yönetici


@admin_content_router.get("/questions", summary="Sorular (doğru cevap ve açıklamayla)")
def admin_list_questions(_: AdminDep, session: SessionDep, book: SlugQuery = None) -> dict:
    return {"items": quiz_svc.admin_list_questions(session, book)}


@admin_content_router.post("/questions", status_code=status.HTTP_201_CREATED, summary="Soru ekle")
def admin_create_question(body: QuestionIn, _: AdminDep, session: SessionDep) -> dict:
    fields = body.model_dump(exclude={"book_slug"})
    return quiz_svc.admin_create_question(session, body.book_slug, fields)


@admin_content_router.patch("/questions/{question_id}", summary="Soruyu düzenle")
def admin_update_question(
    question_id: uuid.UUID, body: QuestionPatch, _: AdminDep, session: SessionDep
) -> dict:
    return quiz_svc.admin_update_question(session, question_id, body.model_dump(exclude_unset=True))


@admin_content_router.delete(
    "/questions/{question_id}", status_code=status.HTTP_204_NO_CONTENT, summary="Soruyu sil"
)
def admin_delete_question(question_id: uuid.UUID, _: AdminDep, session: SessionDep) -> Response:
    quiz_svc.admin_delete_question(session, question_id)
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@admin_content_router.get("/comments", summary="Yorumlar (sayfalı)")
def admin_list_comments(
    _: AdminDep,
    session: SessionDep,
    book: SlugQuery = None,
    page: Annotated[int, Query(ge=1, le=10_000)] = 1,
    size: Annotated[int, Query(ge=1, le=100)] = 50,
) -> dict:
    return comment_svc.admin_list(session, book, page, size)


@admin_content_router.post("/comments", status_code=status.HTTP_201_CREATED, summary="Editör yorumu ekle")
def admin_create_comment(body: AdminCommentIn, _: AdminDep, session: SessionDep) -> dict:
    return comment_svc.admin_create(session, **body.model_dump())


@admin_content_router.patch("/comments/{comment_id}", summary="Yorumu düzenle")
def admin_update_comment(
    comment_id: uuid.UUID, body: AdminCommentPatch, _: AdminDep, session: SessionDep
) -> dict:
    return comment_svc.admin_update(session, comment_id, body.model_dump(exclude_unset=True))


@admin_content_router.delete(
    "/comments/{comment_id}", status_code=status.HTTP_204_NO_CONTENT, summary="Yorumu sil"
)
def admin_delete_comment(comment_id: uuid.UUID, _: AdminDep, session: SessionDep) -> Response:
    comment_svc.admin_delete(session, comment_id)
    return Response(status_code=status.HTTP_204_NO_CONTENT)


# --------------------------------------------------------------------------- arkadaş akışı


@activity_router.get("/activity", summary="Arkadaşlarımın oyun durumu ve son hareketleri")
def friends_activity(request: Request, session: SessionDep, member: MemberDep) -> dict:
    return activity_svc.friends_activity(session, request.app.state.gamification_read_service, member[0])
