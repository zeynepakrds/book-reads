"""
Hafta 5 — Depo eşliği: bellek içi depo ve SQL deposu AYNI davranmalıdır.

Rastgele (ama tohumlu) senaryolar iki depoda da çalıştırılır: farklı günler, farklı kitaplar,
tekrar (replay) istekleri, kitabı aşan sayfalar ve hatalar. Her adımın yanıtı (ya da fırlattığı hata
türü) ve sonunda saklanan kullanıcı durumu eşit olmalıdır.
"""
import random
from datetime import date

import pytest

from support import BOOK_1, BOOK_2, MemoryEnv, strip_ids
from support_sql import SqlEnv


def run_script(env, seed):
    rng = random.Random(seed)
    env.seed_user(daily_target_pages=rng.choice([10, 20, 40]), current_streak=rng.randint(0, 20),
                  longest_streak=20, freeze_credits=rng.randint(0, 1),
                  streak_settled_through=date(2026, 11, 16) if rng.random() < 0.7 else None)
    env.seed_book(BOOK_1, 400)
    env.seed_book(BOOK_2, 250)
    env.clock.set("2026-11-17T09:00:00+00:00")
    log, used_keys = [], []
    for step in range(60):
        if rng.random() < 0.35:
            env.clock.advance(hours=rng.choice([5, 14, 26, 50, 75]))
        if used_keys and rng.random() < 0.15:
            idempotency_key, book, pages = rng.choice(used_keys)
        else:
            idempotency_key, book, pages = env.next_key(), rng.choice([BOOK_1, BOOK_2]), rng.choice([1, 5, 9, 10, 25, 60, 150])
        try:
            outcome = env.read(pages, book=book, idempotency_key=idempotency_key)
            used_keys.append((idempotency_key, book, pages))
            log.append((step, outcome.replayed, strip_ids(outcome.body)))
        except Exception as exc:   # noqa: BLE001 — hata türleri de eşit olmalı
            log.append((step, type(exc).__name__))
    state = env.user_state()
    return log, state, env.event_count(), env.streak_events(), env.completed_books()


class TestMemoryAndSqlBehaveIdentically:
    @pytest.mark.parametrize("seed", range(12))
    def test_random_scripts_give_identical_results(self, seed):
        with MemoryEnv() as memory, SqlEnv() as sql:
            memory_result = run_script(memory, seed)
            sql_result = run_script(sql, seed)
            assert memory_result[0] == sql_result[0]
            assert memory_result[1] == sql_result[1]
            assert memory_result[2:] == sql_result[2:]

    def test_the_scripts_exercise_the_interesting_paths(self):
        """Eşlik testlerinin anlamlı olması için senaryolar hataları ve tekrarları da üretmeli."""
        seen = set()
        for seed in range(12):
            with MemoryEnv() as env:
                for entry in run_script(env, seed)[0]:
                    seen.add("hata:" + entry[1] if len(entry) == 2 else ("tekrar" if entry[1] else "yeni"))
        assert {"yeni", "tekrar"} <= seen
        assert any(item.startswith("hata:") for item in seen)
