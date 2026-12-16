-- BookReads Gamification — Hafta 5 veritabanı şeması (PostgreSQL)
--
-- Önkoşul: `users(id UUID)` tablosu mevcut. Kitap sayfa sayısı, `SqlNames` ile
-- (varsayılan: books.page_count) servis katmanına bildirilir; bu dosya `books` tablosuna dokunmaz.
-- Tablo adları farklıysa `REFERENCES users(id)` satırlarını uyarlayın.
--
-- Not: Hafta 2 taslağındaki "reading_logs'a sütun ekleme" yaklaşımı yerine, backend ekibinin
-- `reading_logs` tablosuna dokunmayan ayrı bir `gamification_reading_events` tablosu kullanılır.
-- Backend kendi okuma logunun kimliğini servise `reading_log_id` olarak geçebilir.
--
-- Tekrar çalıştırılabilir (idempotent): her tablo IF NOT EXISTS ile oluşturulur.

BEGIN;

-- Kullanıcı başına bir satır: XP, seviye, streak ve freeze durumu
CREATE TABLE IF NOT EXISTS user_gamification (
    user_id UUID PRIMARY KEY REFERENCES users(id) ON DELETE CASCADE,
    timezone VARCHAR(50) NOT NULL DEFAULT 'Europe/Istanbul',
    timezone_changed_at TIMESTAMP WITH TIME ZONE NULL,
    daily_target_pages INTEGER NOT NULL DEFAULT 20 CHECK (daily_target_pages BETWEEN 1 AND 500),
    total_xp INTEGER NOT NULL DEFAULT 0 CHECK (total_xp >= 0),
    current_level INTEGER NOT NULL DEFAULT 1 CHECK (current_level >= 1),
    xp_to_next_level INTEGER NOT NULL DEFAULT 100 CHECK (xp_to_next_level >= 0),
    level_progress_pct NUMERIC(5, 2) NOT NULL DEFAULT 0.00 CHECK (level_progress_pct >= 0 AND level_progress_pct <= 100),
    current_streak INTEGER NOT NULL DEFAULT 0 CHECK (current_streak >= 0),
    longest_streak INTEGER NOT NULL DEFAULT 0 CHECK (longest_streak >= 0),
    freeze_credits INTEGER NOT NULL DEFAULT 1 CHECK (freeze_credits BETWEEN 0 AND 1),
    streak_settled_through DATE NULL,
    created_at TIMESTAMP WITH TIME ZONE NOT NULL DEFAULT CURRENT_TIMESTAMP,
    updated_at TIMESTAMP WITH TIME ZONE NOT NULL DEFAULT CURRENT_TIMESTAMP
);

CREATE INDEX IF NOT EXISTS idx_user_gamification_total_xp ON user_gamification (total_xp DESC);
CREATE INDEX IF NOT EXISTS idx_user_gamification_current_streak ON user_gamification (current_streak DESC);

-- Kullanıcı × gün: günlük tavan, hedef bonusu ve streak niteliği günün TOPLAM sayfasına bağlıdır
CREATE TABLE IF NOT EXISTS user_daily_progress (
    user_id UUID NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    effective_date DATE NOT NULL,
    daily_target_snapshot INTEGER NOT NULL CHECK (daily_target_snapshot BETWEEN 1 AND 500),
    streak_before INTEGER NOT NULL CHECK (streak_before >= 0),
    pages_total INTEGER NOT NULL DEFAULT 0 CHECK (pages_total >= 0),
    qualified BOOLEAN NOT NULL DEFAULT FALSE,
    PRIMARY KEY (user_id, effective_date)
);

-- Freeze harcanan ve serinin sıfırlandığı günlerin denetim kaydı
CREATE TABLE IF NOT EXISTS streak_events (
    user_id UUID NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    event_date DATE NOT NULL,
    event_type VARCHAR(10) NOT NULL CHECK (event_type IN ('freeze', 'break')),
    PRIMARY KEY (user_id, event_date)
);

-- Her okuma isteğinin XP dökümü ve ilk yanıtı (Idempotency-Key tekrarında aynen döner)
CREATE TABLE IF NOT EXISTS gamification_reading_events (
    id UUID PRIMARY KEY,
    user_id UUID NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    book_id UUID NOT NULL REFERENCES books(id) ON DELETE RESTRICT,
    reading_log_id UUID NULL,
    idempotency_key UUID NOT NULL,
    effective_date DATE NOT NULL,
    pages_read INTEGER NOT NULL CHECK (pages_read BETWEEN 1 AND 1000),
    base_xp INTEGER NOT NULL DEFAULT 0 CHECK (base_xp >= 0),
    target_bonus_xp INTEGER NOT NULL DEFAULT 0 CHECK (target_bonus_xp >= 0),
    streak_multiplier_xp INTEGER NOT NULL DEFAULT 0 CHECK (streak_multiplier_xp >= 0),
    book_completion_xp INTEGER NOT NULL DEFAULT 0 CHECK (book_completion_xp >= 0),
    total_earned_xp INTEGER NOT NULL DEFAULT 0 CHECK (total_earned_xp >= 0),
    is_streak_extended BOOLEAN NOT NULL DEFAULT FALSE,
    response_snapshot JSONB NOT NULL,
    created_at TIMESTAMP WITH TIME ZONE NOT NULL DEFAULT CURRENT_TIMESTAMP,
    CONSTRAINT uq_reading_events_idempotency UNIQUE (user_id, idempotency_key)
);

CREATE INDEX IF NOT EXISTS idx_reading_events_user_book ON gamification_reading_events (user_id, book_id);

-- Aynı kitap, kullanıcı başına ömür boyu en fazla 1 kez bitirme XP'si verir
CREATE TABLE IF NOT EXISTS user_completed_books (
    id BIGSERIAL PRIMARY KEY,
    user_id UUID NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    book_id UUID NOT NULL REFERENCES books(id) ON DELETE RESTRICT,
    book_pages INTEGER NOT NULL CHECK (book_pages > 0),
    awarded_xp INTEGER NOT NULL CHECK (awarded_xp >= 0),
    completed_at TIMESTAMP WITH TIME ZONE NOT NULL DEFAULT CURRENT_TIMESTAMP,
    CONSTRAINT uq_user_book_completion UNIQUE (user_id, book_id)
);

-- Quiz XP'si yalnızca İLK denemede verilir (quiz uç noktası bu haftanın kapsamı dışındadır)
CREATE TABLE IF NOT EXISTS user_completed_quizzes (
    id BIGSERIAL PRIMARY KEY,
    user_id UUID NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    quiz_id UUID NOT NULL,
    correct_answers INTEGER NOT NULL CHECK (correct_answers >= 0),
    total_questions INTEGER NOT NULL CHECK (total_questions > 0),
    awarded_xp INTEGER NOT NULL CHECK (awarded_xp >= 0),
    completed_at TIMESTAMP WITH TIME ZONE NOT NULL DEFAULT CURRENT_TIMESTAMP,
    CONSTRAINT uq_user_quiz_completion UNIQUE (user_id, quiz_id),
    CONSTRAINT chk_quiz_correct_le_total CHECK (correct_answers <= total_questions)
);

COMMIT;
