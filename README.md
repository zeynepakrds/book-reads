[🇬🇧 English](README.md) | [🇹🇷 Türkçe](README.tr.md)

# BookReads 📚

![Gamification CI](https://github.com/zeynepakrds/book-reads/actions/workflows/gamification-ci.yml/badge.svg)
![Books API CI](https://github.com/zeynepakrds/book-reads/actions/workflows/books-api-ci.yml/badge.svg)
[![Quality Gate](https://sonarcloud.io/api/project_badges/measure?project=zeynepakrds_book-reads&metric=alert_status)](https://sonarcloud.io/summary/new_code?id=zeynepakrds_book-reads)
[![Security](https://sonarcloud.io/api/project_badges/measure?project=zeynepakrds_book-reads&metric=security_rating)](https://sonarcloud.io/summary/new_code?id=zeynepakrds_book-reads)
[![Reliability](https://sonarcloud.io/api/project_badges/measure?project=zeynepakrds_book-reads&metric=reliability_rating)](https://sonarcloud.io/summary/new_code?id=zeynepakrds_book-reads)
[![Maintainability](https://sonarcloud.io/api/project_badges/measure?project=zeynepakrds_book-reads&metric=sqale_rating)](https://sonarcloud.io/summary/new_code?id=zeynepakrds_book-reads)
[![Coverage](https://sonarcloud.io/api/project_badges/measure?project=zeynepakrds_book-reads&metric=coverage)](https://sonarcloud.io/summary/new_code?id=zeynepakrds_book-reads)
![Friends CI](https://github.com/zeynepakrds/book-reads/actions/workflows/friends-ci.yml/badge.svg)

BookReads is a Goodreads-inspired reading tracker with gamification features.

This project is being developed by a team of seven students as part of the AI-Based Development course.

## Project Goal

Our goal is to build a website that encourages consistent reading habits by combining book tracking with XP, reading streaks, personal goals, and book quizzes.

## Features

- **Book catalog:** book pages with summary, key ideas and comments; catalog search and Google Books search
- **Google Books import:** admins search Google Books and add books to the catalog
- **Reading shelves:** "want to read", "reading" and "read"
- **Daily reading log:** record pages read today; finishing a book moves it to "read"
- **XP, levels, streaks and freezes:** calculated by the backend gamification engine; streaks advance only with reading, and a weekly freeze credit protects a missed day
- **Badges:** 8 achievement badges with progress
- **Quiz and duel:** timed questions scored on the server; quiz XP is given once per book; the duel opponent is currently computer-controlled
- **Comments** on book pages
- **Friends:** requests, friend list, friend activity and blocking
- **Leaderboard:** weekly and all-time
- **Admin panel:** books, questions, comments, members and open admin sessions

## Planned

These are not implemented yet:

- E-mail verification and password reset (needs an e-mail service)
- Duels against real players
- Changing the daily reading goal (currently a fixed 20 pages, set in [`config/gamification.yaml`](config/gamification.yaml))

## Tech Stack

| Layer | Technology |
|---|---|
| Backend | Python, FastAPI 0.115+, Uvicorn, Pydantic 2 |
| Database | SQLAlchemy 2.0, Alembic migrations; SQLite for development, PostgreSQL (psycopg 3) |
| Frontend | Next.js 15 (App Router), React 19, TypeScript 5, Tailwind CSS 4 |
| External API | Google Books API |
| Testing | pytest 8, pytest-cov; end-to-end tests written in Node.js (`web/tests/`) |
| Code Quality | ruff, SonarQube Cloud ([report](https://sonarcloud.io/summary/overall?id=zeynepakrds_book-reads)) |
| Collaboration | GitHub Issues, Pull Requests, GitHub Actions |

## Architecture

```
Browser  →  Next.js (web/)  →  FastAPI (app/)  →  SQLite / PostgreSQL
```

- **Backend (`app/`):** the single source of truth. It exposes the REST API (`/api/v1/...`) and owns the database, the authentication and the gamification rules.
- **Web (`web/`):** the Next.js user interface. It stores no data. It calls the backend only from the server, using `BACKEND_URL`; the browser never talks to the backend directly. The session token is kept in an httpOnly cookie and forwarded to the backend as `Authorization: Bearer`.

## AI Tools

AI was used as a development assistant for design, code, tests and documentation. Its output was checked with automated tests, ruff, CI and pull request review.

| Tool | Used for |
|---|---|
| Claude / Claude Code (Anthropic) | Friends module and friends leaderboard: API contract, code, tests and documentation ([docs/14](docs/14_friends_ai_log.md)). Books API, Google Books integration and user accounts: API contracts, code, tests and documentation. Web application ([web/README](web/README.md)). Co-author of other commits |
| ChatGPT (OpenAI) | Reading shelves: API design, test scenarios and error analysis ([AI development log](docs/AI_DEVELOPMENT_LOG.md)) |
| Antigravity (Gemini) | Co-author of some commits |

## Challenges and Solutions

| Challenge | Solution |
|---|---|
| Two simultaneous requests could create two friendship rows for the same pair | One row per pair, enforced by database constraints (`uq_friendships_pair`, `chk_friendships_order`) |
| `_` in a user search acted as an SQL wildcard | `startswith(..., autoescape=True)` |
| Reading XP could be farmed with large or split sessions | Diminishing returns, a daily XP cap and session-split invariance |
| Reading shelves: UUID type mismatch, a missing route and a circular import | Found through tests and the OpenAPI route list, then fixed |
| The friends leaderboard passed tests and CI but showed only 50 people and could break the tie-break order | Found in pull request review; the web now reads all pages and keeps the backend order |

The last case is our main lesson: passing tests do not show that a feature is complete, so human review of AI-written code still matters.

## Getting Started

### Requirements

- Python 3.10 or newer (CI tests 3.10, 3.12 and 3.13)
- Node.js 18.18 or newer (22 LTS recommended)
- Git

### 1. Backend

Run these in the repository root.

```bash
python -m venv .venv
source .venv/bin/activate            # Windows PowerShell: .venv\Scripts\Activate.ps1
python -m pip install -r requirements-dev.txt
alembic upgrade head                 # create the tables
python -m app.scripts.seed_books     # 8 starter books
python -m app.scripts.seed_content   # starter quiz questions and comments
uvicorn app.main:app --reload
```

- API docs: http://127.0.0.1:8000/docs
- Health check: http://127.0.0.1:8000/health

**Settings:** the backend reads environment variables only; it does **not** load a `.env` file by itself. [`.env.example`](.env.example) lists every variable. No variable is needed for a local run: without `DATABASE_URL` the backend uses `./bookreads-dev.db` (SQLite). Set a variable in the same terminal before running the commands:

```bash
# bash / macOS / Linux
export DATABASE_URL="sqlite:///./bookreads-dev.db"
# or load a .env file copied from .env.example
cp .env.example .env
set -a; source .env; set +a
```

```powershell
# Windows PowerShell
$env:DATABASE_URL = "sqlite:///./bookreads-dev.db"
```

### 2. Web

In a second terminal:

```bash
cd web
npm install
cp .env.example .env.local           # Windows PowerShell: Copy-Item .env.example .env.local
npm run dev
```

Set `BACKEND_URL` in `web/.env.local` to the backend address (default `http://127.0.0.1:8000`). The site opens at http://localhost:3000. More details: [web/README.md](web/README.md).

### 3. Admin account

Sign up on the site as a normal member, then give that member the admin role in the repository root:

```bash
python -m app.scripts.users set-role <username> admin
```

The admin panel is at http://localhost:3000/yonetim; sign in with the same username and password. `set-role <username> member` removes the role.

### Migrating old web data (optional)

If you have a `web/data/ayrac-db.json` file from the old web version, import its members, books, questions, comments and friendships. Run the dry run first, then the real import:

```bash
python -m app.scripts.import_web_data web/data/ayrac-db.json --dry-run
python -m app.scripts.import_web_data web/data/ayrac-db.json
```

### Using PostgreSQL

Set `DATABASE_URL` before `alembic upgrade head`, the seed commands and `uvicorn` (same format as in `.env.example`; use your own password):

```bash
export DATABASE_URL="postgresql+psycopg://bookreads:PASSWORD@localhost:5432/bookreads"
```

### CORS and proxies

- `CORS_ORIGINS`: origins allowed to call the API directly from a browser. Not needed locally, because the web app calls the backend from its server.
- `TRUSTED_PROXIES`: addresses whose `X-Forwarded-For` header is trusted, so rate limits use the visitor's IP. The default (`127.0.0.1,::1`) fits a web server running on the same machine.

## Running Tests

### Backend

Run in the repository root:

```bash
python -m pytest -q                         # all tests
python -m pytest tests/test_books           # books, users and sessions
python -m pytest tests/test_reading_shelves # reading shelves
python -m pytest tests/test_friends         # friends and blocking
python -m pytest tests/test_gamification    # gamification engine and endpoints
python -m pytest tests/test_quiz            # quiz, comments, admin panel, data import
```

Tests use a temporary SQLite database. Set `TEST_DATABASE_URL` to run them on PostgreSQL.

ruff runs per module, with the paths and rules set in each workflow. For example, the Books API check:

```bash
ruff check app/core/books app/core/auth app/core/rate_limit.py app/api app/db app/services app/scripts app/main.py app/config.py migrations tests/test_books tests/test_reading_shelves --select E4,E7,E9,F,I,B,UP --target-version py310
```

The friends and gamification checks are in [friends-ci.yml](.github/workflows/friends-ci.yml) and [gamification-ci.yml](.github/workflows/gamification-ci.yml).

### Web

Run in `web/`:

```bash
npm run typecheck
npm run build
npm run test:e2e
```

`npm run test:e2e` starts its own temporary backend (migrations, seed data, `uvicorn`) and a separate web server, so the Python environment must be ready. It finds Python in `PYTHON`, then in `.venv` in the repository root, then on `PATH`. See [web/README.md](web/README.md#testler).

### CI

| Workflow | Runs |
|---|---|
| [Books API CI](.github/workflows/books-api-ci.yml) | ruff; `tests/test_books` and `tests/test_reading_shelves` on Python 3.10, 3.12, 3.13 (SQLite) and on PostgreSQL 16 |
| [Friends CI](.github/workflows/friends-ci.yml) | ruff; `tests/test_friends` on Python 3.10, 3.12, 3.13 (SQLite) and on PostgreSQL 16 |
| [Gamification CI](.github/workflows/gamification-ci.yml) | ruff; `tests/test_gamification` with coverage on Python 3.10, 3.12, 3.13 |
| [SonarCloud](.github/workflows/sonarcloud.yml) | all tests (`tests/`) with coverage, then the SonarQube Cloud scan |

The web checks (`typecheck`, `build`, `test:e2e`) do not run in CI; run them locally.

## Team Workflow

- The `main` branch represents the stable version of the project.
- Tasks are tracked in GitHub Issues.
- Features are developed in separate branches.
- Changes are submitted through Pull Requests.
- Pull Requests should be reviewed before merging.
- Tests and code-quality checks run in GitHub Actions and SonarQube Cloud.

## Development Status

The backend API, the gamification engine and the web app are working together: the web app uses the backend as its only data source. The features listed under [Features](#features) are available; the items under [Planned](#planned) are not built yet.

## Backend API

The FastAPI backend lives in [`app/`](app/) and provides:

- **Book catalog:** list, detail (UUID or slug), Turkish-aware search, admin create/edit and import from Google Books
- **Google Books:** search, import, catalog matching and a search rate limit
- **User accounts:** registration, login, sessions, profile and a separate admin login (`users.role`)
- **Reading shelves:** `/api/v1/users/me/books`
- **Gamification:** reading log (`POST /api/v1/reading-logs`), profile (`/api/v1/gamification/me`) and leaderboard (`/api/v1/leaderboard`)
- **Quiz and comments:** `/api/v1/quiz`, `/api/v1/comments`
- **Friends:** requests (send, accept, decline, cancel), friend list, user search, activity and blocking
- **Admin panel:** statistics, members, sessions, questions and comments (`/api/v1/admin/...`)

Setup: see [Getting Started](#getting-started). Settings come from environment variables; see [`.env.example`](.env.example). Documentation (in Turkish):

| Document | Content |
|---|---|
| [docs/06](docs/06_books_api_contract.md) | Books API contract |
| [docs/07](docs/07_books_srd.md) | Books module requirements (SRD) |
| [docs/08](docs/08_books_backend.md) | Setup, environment variables, notes for the web and gamification teams |
| [docs/09](docs/09_users_and_auth_proposal.md) | Users table and authentication options (decisions D1–D5) |
| [docs/10](docs/10_users_auth_api.md) | User and session API, migrating web users |
| [docs/11](docs/11_reading_shelves.md) | Reading shelves API |
| [docs/13](docs/13_friends_api.md) | Friends API contract: data model, rules and endpoints |
| [docs/14](docs/14_friends_ai_log.md) | How AI tools were used in the friends module |
| [docs/15](docs/15_quiz_comments_gamification_api.md) | Quiz, comments, admin panel, friends activity and gamification read API contract |
| [docs/AI_DEVELOPMENT_LOG.md](docs/AI_DEVELOPMENT_LOG.md) | AI-assisted development log |

## Gamification Engine

The pure-Python gamification core lives in [`app/core/gamification/`](app/core/gamification/) (standard library only, configured via [`config/gamification.yaml`](config/gamification.yaml)) and is integrated with the FastAPI backend (`POST /api/v1/reading-logs`) and PostgreSQL/SQLite persistence (`app/services/gamification/`):

- **XP & Anti-Exploit:** tiered diminishing returns (1.0 / 0.5 / 0.1 XP/page), 200 XP daily base cap, session-split invariance, daily goal bonus (+15 XP), book completion bonus (20% up to 200 XP), and quiz XP (+5 XP/correct, once per book)
- **Streaks & Freezes:** 10-page qualification threshold, weekly non-stacking freeze credit (Monday reset), night-owl tolerance (00:00–02:59 local time), and streak multipliers (+10% / +15% / +25%)
- **Levels & Badges:** integer quadratic level curve (`100 * (L - 1)^2`) and 8 idempotent achievement badges (`badge_evaluator.py`)
- **Quality & Simulation:** 100% test coverage, SonarQube complexity gate (`<= 10`), and reproducible Monte Carlo simulator (`python -m app.core.gamification.simulator --all`)

```bash
python -m pytest tests/test_gamification --cov=app.core.gamification --cov=app.services.gamification --cov=app.api.v1
```

Gamification documentation (in Turkish):

| Document | Content |
|---|---|
| [docs/01](docs/01_xp_and_levels.md) & [docs/02](docs/02_streaks_and_freezes.md) | XP, level, streak, and freeze specifications |
| [docs/03](docs/03_mathematical_modeling.md) & [docs/04](docs/04_database_schema_contract.md) | Mathematical modeling, Monte Carlo analysis, and DB/API contract |
| [docs/05](docs/05_edge_case_matrix.md) & [docs/12](docs/12_backend_integration_guide.md) | Edge-case matrix and backend integration guide |
| [docs/16](docs/16_badges_and_quality_gate.md) | Badge specification and SonarQube quality gate report |
| [docs/GAMIFICATION_FINAL_REPORT.md](docs/GAMIFICATION_FINAL_REPORT.md) | Complete 7-week final report and economy balancing summary |

## Course

AI-Based Development — [Course Repository](https://github.com/buraksenyurt/ai-based-development-lecture)
