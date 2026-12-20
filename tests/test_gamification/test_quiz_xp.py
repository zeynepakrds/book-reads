"""Quiz XP'si: `GamificationService.record_quiz` (bellek içi depo ile)."""
import uuid

import pytest

from app.services.gamification import (
    GamificationService,
    InvalidRequestError,
    MemoryGamificationRepository,
    UserGamificationRecord,
    UserNotFoundError,
)

USER = str(uuid.uuid4())


def make_service(total_xp: int = 0) -> tuple[GamificationService, MemoryGamificationRepository]:
    repo = MemoryGamificationRepository()
    repo.add_user(USER, UserGamificationRecord(user_id=USER, total_xp=total_xp, current_streak=3))
    return GamificationService(repo), repo


def test_quiz_xp_is_per_correct_answer_and_updates_level():
    service, repo = make_service(total_xp=95)
    result = service.record_quiz(USER, str(uuid.uuid4()), 2, 4)
    assert result.awarded_xp == 10 and result.total_xp == 105
    assert result.current_level == 2 and result.leveled_up and result.recorded
    state = repo.user_state(USER)
    assert state.total_xp == 105 and state.current_level == 2
    assert state.current_streak == 3  # seri değişmez


def test_same_quiz_is_recorded_once():
    service, repo = make_service()
    quiz = str(uuid.uuid4())
    service.record_quiz(USER, quiz, 3, 3)
    again = service.record_quiz(USER, quiz, 3, 3)
    assert not again.recorded and again.awarded_xp == 0 and again.total_xp == 15
    assert repo.user_state(USER).total_xp == 15


@pytest.mark.parametrize("correct,total", [(5, 4), (-1, 4), (0, 0)])
def test_invalid_counts(correct, total):
    service, _ = make_service()
    with pytest.raises(InvalidRequestError):
        service.record_quiz(USER, str(uuid.uuid4()), correct, total)


def test_unknown_user_and_bad_ids():
    service, _ = make_service()
    with pytest.raises(UserNotFoundError):
        service.record_quiz(str(uuid.uuid4()), str(uuid.uuid4()), 1, 1)
    with pytest.raises(InvalidRequestError):
        service.record_quiz(USER, "tur-1", 1, 1)
