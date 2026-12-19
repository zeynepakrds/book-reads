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

- Book catalog and Google Books search/import (backend API)
- Accounts and sessions; reading shelves; reading logs with XP, streaks and badges (backend API)
- Book summaries, comments, quizzes, duels, leaderboard and friends (web app)

## Tech Stack

| Layer | Technology |
|---|---|
| Backend | Python / FastAPI, SQLAlchemy, Alembic |
| Frontend | Next.js 15, React 19, TypeScript (`web/`) |
| Database | PostgreSQL or SQLite (backend); JSON file (web, temporary) |
| External API | Google Books API |
| Frontend Tooling | Node.js + npm |
| Testing | pytest; end-to-end script for the web app |
| Code Quality | SonarQube Cloud ([report](https://sonarcloud.io/summary/overall?id=zeynepakrds_book-reads)), ruff |
| Collaboration | GitHub Issues, Pull Requests, GitHub Actions |

## Team Workflow

- The `main` branch represents the stable version of the project.
- Each task will be tracked through a GitHub Issue.
- Features will be developed in separate branches.
- Changes will be submitted through Pull Requests.
- Pull Requests should be reviewed before merging.
- Tests and code-quality checks will be introduced as development progresses.

## Development Status

The backend API (see [Backend API](#backend-api)) and the web application are both available. The web application lives in [`web/`](web/); run `npm install` and `npm run dev` **inside `web/`**, see [web/README.md](web/README.md).

**Known gap:** the web app does not call the backend API yet. It keeps its own data in a JSON file, so accounts, XP and friends are not shared between the two.

## AI Tools

| Tool | Used for |
|---|---|
| Claude Code | Web application and friends system |
| Antigravity (Gemini) | Gamification core |
| ChatGPT | Reading shelves; see the [AI development log](docs/AI_DEVELOPMENT_LOG.md) |

## Challenges and Solutions

| Challenge | Solution |
|---|---|
| Web and Python used different level formulas | Both now use `100 * (L - 1)^2` |
| Replaying a quiz multiplied XP | A question earns XP only the first time it is answered |
| A broken streak was still displayed | The web app shows 0 once a day is missed |

## Backend API

The FastAPI backend lives in [`app/`](app/) and provides:

- **Book catalog:** list, detail (UUID or slug), Turkish-aware search, admin create/edit and import from Google Books
- **Google Books:** search, import, catalog matching and a search rate limit
- **User accounts:** registration, login, sessions, profile and a separate admin login (`users.role`)
- **Friends:** requests (send, accept, decline, cancel), friend list, user search and blocking

Run it locally from the repository root (Python 3.10+):

```bash
python -m pip install -r requirements-dev.txt
alembic upgrade head              # create the tables (SQLite by default, PostgreSQL via DATABASE_URL)
python -m app.scripts.seed_books  # add the 8 starter books
uvicorn app.main:app --reload     # API docs: http://127.0.0.1:8000/docs
python -m pytest tests/test_books # tests
```

Settings come from environment variables; see [`.env.example`](.env.example). Documentation (in Turkish):

| Document | Content |
|---|---|
| [docs/06](docs/06_books_api_contract.md) | Books API contract |
| [docs/07](docs/07_books_srd.md) | Books module requirements (SRD) |
| [docs/08](docs/08_books_backend.md) | Setup, environment variables, notes for the web and gamification teams |
| [docs/09](docs/09_users_and_auth_proposal.md) | Users table and authentication options (decisions D1–D5) |
| [docs/10](docs/10_users_auth_api.md) | User and session API, migrating web users |
| [docs/13](docs/13_friends_api.md) | Friends API contract: data model, rules and endpoints |
| [docs/14](docs/14_friends_ai_log.md) | How AI tools were used in the friends module |

## Gamification Engine

The pure-Python gamification core lives in [`app/core/gamification/`](app/core/gamification/) (standard library only, configured via [`config/gamification.yaml`](config/gamification.yaml)) and is integrated with the FastAPI backend (`POST /api/v1/reading-logs`) and PostgreSQL/SQLite persistence (`app/services/gamification/`):

- **XP & Anti-Exploit:** tiered diminishing returns (1.0 / 0.5 / 0.1 XP/page), 200 XP daily base cap, session-split invariance, daily goal bonus (+15 XP), book completion bonus (20% up to 200 XP), and quiz XP (+5 XP/correct)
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
