[🇬🇧 English](README.md) | [🇹🇷 Türkçe](README.tr.md)

# BookReads 📚

![Gamification CI](https://github.com/zeynepakrds/book-reads/actions/workflows/gamification-ci.yml/badge.svg)
![Books API CI](https://github.com/zeynepakrds/book-reads/actions/workflows/books-api-ci.yml/badge.svg)
[![Quality Gate](https://sonarcloud.io/api/project_badges/measure?project=zeynepakrds_book-reads&metric=alert_status)](https://sonarcloud.io/summary/new_code?id=zeynepakrds_book-reads)
[![Security](https://sonarcloud.io/api/project_badges/measure?project=zeynepakrds_book-reads&metric=security_rating)](https://sonarcloud.io/summary/new_code?id=zeynepakrds_book-reads)
[![Reliability](https://sonarcloud.io/api/project_badges/measure?project=zeynepakrds_book-reads&metric=reliability_rating)](https://sonarcloud.io/summary/new_code?id=zeynepakrds_book-reads)
[![Maintainability](https://sonarcloud.io/api/project_badges/measure?project=zeynepakrds_book-reads&metric=sqale_rating)](https://sonarcloud.io/summary/new_code?id=zeynepakrds_book-reads)
[![Coverage](https://sonarcloud.io/api/project_badges/measure?project=zeynepakrds_book-reads&metric=coverage)](https://sonarcloud.io/summary/new_code?id=zeynepakrds_book-reads)

BookReads is a Goodreads-inspired reading tracker with gamification features.

This project is being developed by a team of seven students as part of the AI-Based Development course.

## Project Goal

Our goal is to build a website that encourages consistent reading habits by combining book tracking with XP, reading streaks, personal goals, and book quizzes.

## Planned Features

- Search for books using Google Books API
- Organize books into reading lists
- Track reading progress
- Earn XP through reading activities
- Maintain daily or weekly reading streaks
- Complete book-related quizzes
- View personal reading statistics

These features are planned and will be developed incrementally.

## Proposed Tech Stack

| Layer | Technology |
|---|---|
| Backend | Python / FastAPI |
| Frontend | React (under consideration) |
| Database | PostgreSQL |
| External API | Google Books API |
| Frontend Tooling | Node.js + npm |
| Testing | pytest and frontend testing tools |
| Code Quality | SonarQube Cloud ([report](https://sonarcloud.io/summary/overall?id=zeynepakrds_book-reads)), ruff |
| Collaboration | GitHub Issues, Pull Requests, GitHub Actions |

The final platform and architecture will be decided by the team.

## Team Workflow

- The `main` branch represents the stable version of the project.
- Each task will be tracked through a GitHub Issue.
- Features will be developed in separate branches.
- Changes will be submitted through Pull Requests.
- Pull Requests should be reviewed before merging.
- Tests and code-quality checks will be introduced as development progresses.

## Development Status

The project is currently in its planning and initial setup phase. The backend API for the book catalog, Google Books integration and user accounts is available (see [Backend API](#backend-api)).

The web application lives in the [`web/`](web/) folder (Next.js). Run `npm install` and `npm run dev` **inside `web/`**; see [web/README.md](web/README.md).

Architecture decisions, installation instructions, test results, and screenshots will be added as the project evolves.

## Backend API

The FastAPI backend lives in [`app/`](app/) and provides:

- **Book catalog:** list, detail (UUID or slug), Turkish-aware search, admin create/edit and import from Google Books
- **Google Books:** search, import, catalog matching and a search rate limit
- **User accounts:** registration, login, sessions, profile and a separate admin login (`users.role`)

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

## Course

AI-Based Development — [Course Repository](https://github.com/buraksenyurt/ai-based-development-lecture)
