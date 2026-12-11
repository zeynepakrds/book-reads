"""Katalog ↔ Google Books eşleştirmesi (servis, betik) ve göç 0002."""

from __future__ import annotations

import uuid
from pathlib import Path

import httpx
import pytest
from alembic import command
from sqlalchemy import create_engine, select, text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.books.google_books import GoogleBooksClient, map_volume
from app.db.models import Book
from app.scripts import match_google
from app.services.google_matching import (
    apply_matches,
    match_book,
    match_catalog,
    score_candidate,
)
from tests.test_books.conftest import alembic_config
from tests.test_books.helpers import FakeGoogle


def _vol(vid: str, title: str, authors: list[str], *, isbn13: str | None = None, lang: str | None = "tr",
         pages: int | None = 190, cover: bool = True) -> dict:
    info: dict = {"title": title, "authors": authors, "publishedDate": "2010", "language": lang}
    if isbn13:
        info["industryIdentifiers"] = [{"type": "ISBN_13", "identifier": isbn13}]
    if pages:
        info["pageCount"] = pages
    if cover:
        info["imageLinks"] = {"thumbnail": f"http://books.google.com/books/content?id={vid}&img=1&edge=curl"}
    return {"id": vid, "volumeInfo": info}


# Sağlama hanesi geçerli ISBN-13'ler
ISBN_A = "9780306406157"
ISBN_B = "9780804429573"
ISBN_C = "9781234567897"

SIMYACI = _vol("GSimyaci01", "Simyacı", ["Paulo Coelho"], isbn13=ISBN_A)
SIMYACI_EN = _vol("GSimyaciEN", "The Alchemist", ["Paulo Coelho"], isbn13=ISBN_C, lang="en")
SEFILLER_PART = _vol("GSefiller1", "Sefiller 1. Cilt", ["Victor Hugo"], isbn13=ISBN_B)
DONUSUM_NO_ISBN = _vol("GDonusum01", "Dönüşüm", ["Franz Kafka"], isbn13=None)


def _route(fake: FakeGoogle, by_word: dict[str, list[dict]]) -> None:
    """Sorguda geçen kelimeye göre yanıt döner; eşleşme yoksa boş sonuç."""

    def handler(request: httpx.Request) -> httpx.Response:
        q = request.url.params.get("q", "")
        for word, items in by_word.items():
            if word in q:
                return httpx.Response(200, json={"totalItems": len(items), "items": items})
        return httpx.Response(200, json={"totalItems": 0})

    fake.on_call("/books/v1/volumes", handler)


def _book(session: Session, slug: str) -> Book:
    book = session.scalar(select(Book).where(Book.slug == slug))
    assert book is not None
    return book


# --------------------------------------------------------------------------- puanlama


def test_score_exact_turkish_match(seeded: Session) -> None:
    c = score_candidate(_book(seeded, "simyaci"), map_volume(SIMYACI))
    assert c.score == 98
    assert c.reasons == ["başlık aynı", "yazar aynı", "ISBN var", "Türkçe baskı"]


def test_score_is_case_and_accent_insensitive(seeded: Session) -> None:
    v = _vol("X", "SİMYACI", ["COELHO, Paulo"], isbn13=ISBN_A, lang=None, pages=None)
    assert score_candidate(_book(seeded, "simyaci"), map_volume(v)).score == 90


def test_score_partial_and_wrong_author(seeded: Session) -> None:
    sefiller = _book(seeded, "sefiller")
    assert score_candidate(sefiller, map_volume(SEFILLER_PART)).score == 30 + 30 + 10 + 5 + 3
    other = _vol("Y", "Sefiller", ["Başka Yazar"], isbn13=None, lang="en", pages=None)
    assert score_candidate(sefiller, map_volume(other)).score == 50


# --------------------------------------------------------------------------- sınıflandırma


def test_match_classifies_books(seeded: Session, google_client: GoogleBooksClient, fake_google: FakeGoogle) -> None:
    _route(fake_google, {
        "Simyac": [SIMYACI_EN, SIMYACI],
        "Sefiller": [SEFILLER_PART],
        "nüşüm": [DONUSUM_NO_ISBN],
    })
    results = {r.slug: r for r in match_catalog(seeded, google_client)}
    assert len(results) == 8

    simyaci = results["simyaci"]
    assert simyaci.status == "matched"
    assert simyaci.best is not None and simyaci.best.google.google_books_id == "GSimyaci01"
    assert results["sefiller"].status == "ambiguous"  # başlık birebir değil
    assert results["donusum"].status == "ambiguous"  # ISBN yok
    assert results["1984"].status == "not_found"

    # Tırnaklı sorgu sonuç vermeyince düz sorgu denenir
    queries = [r.url.params["q"] for r in fake_google.requests]
    assert 'intitle:"1984" inauthor:orwell' in queries
    assert "1984 George Orwell" in queries


def test_candidate_used_by_other_book_is_not_auto_matched(
    seeded: Session, google_client: GoogleBooksClient, fake_google: FakeGoogle
) -> None:
    other = _book(seeded, "1984")
    other.isbn_13 = ISBN_A
    seeded.commit()
    _route(fake_google, {"Simyac": [SIMYACI]})
    r = match_book(seeded, google_client, _book(seeded, "simyaci"))
    assert r.status == "ambiguous"
    assert r.best is not None and r.best.taken_by == "1984"


def test_already_linked_is_skipped(seeded: Session, google_client: GoogleBooksClient, fake_google: FakeGoogle) -> None:
    b = _book(seeded, "simyaci")
    b.google_books_id = "GSimyaci01"
    seeded.commit()
    results = match_catalog(seeded, google_client, slugs=["simyaci"])
    assert [r.status for r in results] == ["already_linked"]
    assert fake_google.requests == []
    assert match_book(seeded, google_client, b).status == "already_linked"


def test_quota_stops_the_run(seeded: Session, google_client: GoogleBooksClient, fake_google: FakeGoogle) -> None:
    fake_google.on("/books/v1/volumes", status=429, json_body={"error": {}})
    results = match_catalog(seeded, google_client)
    assert len(results) == 1 and results[0].status == "error"
    assert "kota" in (results[0].error or "")


def test_other_google_errors_are_reported(seeded: Session, google_client: GoogleBooksClient, fake_google: FakeGoogle) -> None:
    fake_google.on("/books/v1/volumes", status=500, json_body={})
    results = match_catalog(seeded, google_client, slugs=["simyaci", "sefiller"])
    assert [r.status for r in results] == ["error", "error"]


# --------------------------------------------------------------------------- yazma


def test_apply_writes_only_link_fields(seeded: Session, google_client: GoogleBooksClient, fake_google: FakeGoogle) -> None:
    before = _book(seeded, "simyaci")
    snapshot = {k: getattr(before, k) for k in (
        "title", "authors", "summary", "ideas", "tagline", "category", "page_count",
        "page_count_verified", "cover_color", "cover_ink", "cover_pattern", "source",
    )}
    _route(fake_google, {"Simyac": [SIMYACI]})
    results = apply_matches(seeded, google_client, match_catalog(seeded, google_client, slugs=["simyaci"]))
    assert results[0].applied == ["google_books_id", "isbn_13", "cover_url"]

    seeded.expire_all()
    after = _book(seeded, "simyaci")
    assert after.google_books_id == "GSimyaci01"
    assert after.isbn_13 == ISBN_A
    assert after.cover_url is not None and after.cover_url.startswith("https://")
    assert after.google_synced_at is not None
    assert {k: getattr(after, k) for k in snapshot} == snapshot
    assert after.source == "manual"


def test_apply_skips_ambiguous_without_approval(
    seeded: Session, google_client: GoogleBooksClient, fake_google: FakeGoogle
) -> None:
    _route(fake_google, {"Sefiller": [SEFILLER_PART]})
    results = apply_matches(seeded, google_client, match_catalog(seeded, google_client, slugs=["sefiller"]))
    assert results[0].applied == []
    assert _book(seeded, "sefiller").google_books_id is None


def test_apply_approval_from_candidates_and_from_google(
    seeded: Session, google_client: GoogleBooksClient, fake_google: FakeGoogle
) -> None:
    _route(fake_google, {"Sefiller": [SEFILLER_PART], "nüşüm": [DONUSUM_NO_ISBN]})
    fake_google.on("/books/v1/volumes/GDonusumX2", json_body=_vol("GDonusumX2", "Dönüşüm", ["Kafka"], isbn13=ISBN_C))
    results = match_catalog(seeded, google_client, slugs=["sefiller", "donusum"])
    results = apply_matches(
        seeded, google_client, results, approvals={"sefiller": "GSefiller1", "donusum": "GDonusumX2"}
    )
    applied = {r.slug: r.applied for r in results}
    assert "google_books_id" in applied["sefiller"] and "isbn_13" in applied["sefiller"]
    assert applied["donusum"][:2] == ["google_books_id", "isbn_13"]
    assert _book(seeded, "donusum").google_books_id == "GDonusumX2"


def test_apply_reports_bad_approvals(seeded: Session, google_client: GoogleBooksClient, fake_google: FakeGoogle) -> None:
    fake_google.on("/books/v1/volumes/YOK", status=404, json_body={})
    fake_google.on("/books/v1/volumes/BOZUK", status=500, json_body={})
    results = match_catalog(seeded, google_client, slugs=["sefiller", "donusum"])
    results = apply_matches(
        seeded, google_client, results,
        approvals={"sefiller": "YOK", "donusum": "BOZUK", "olmayan-kitap": "X"},
    )
    by_slug = {r.slug: r for r in results}
    assert "bulunamadı" in (by_slug["sefiller"].error or "")
    assert by_slug["donusum"].error
    assert by_slug["olmayan-kitap"].status == "error"


def test_link_does_not_overwrite_or_steal(seeded: Session, google_client: GoogleBooksClient, fake_google: FakeGoogle) -> None:
    simyaci = _book(seeded, "simyaci")
    simyaci.isbn_13 = ISBN_C  # zaten başka bir ISBN girilmiş
    simyaci.page_count = None
    seeded.commit()
    _route(fake_google, {"Simyac": [SIMYACI]})
    results = apply_matches(
        seeded, google_client, match_catalog(seeded, google_client, slugs=["simyaci"]),
        approvals={"simyaci": "GSimyaci01"},
    )
    assert "isbn_13" not in results[0].applied
    seeded.expire_all()
    after = _book(seeded, "simyaci")
    assert after.isbn_13 == ISBN_C
    assert after.page_count == 190 and after.page_count_verified is False


# --------------------------------------------------------------------------- betik


def test_script_report_and_apply(
    seeded: Session, db_url: str, google_client: GoogleBooksClient, fake_google: FakeGoogle,
    tmp_path: Path, capsys: pytest.CaptureFixture,
) -> None:
    _route(fake_google, {"Simyac": [SIMYACI], "Sefiller": [SEFILLER_PART]})
    report_file = tmp_path / "rapor.md"
    code = match_google.main(["--database-url", db_url, "--report", str(report_file)], google=google_client)
    out = capsys.readouterr().out
    assert code == 0
    assert "| simyaci | Kesin |" in out
    assert "--approve sefiller=GSefiller1" in out
    assert "(yazılmadı)" in out
    assert report_file.read_text(encoding="utf-8") == out.rstrip("\n") + "\n"
    seeded.expire_all()
    assert _book(seeded, "simyaci").google_books_id is None  # rapor modu yazmaz

    code = match_google.main(
        ["--database-url", db_url, "--apply", "--approve", "sefiller=GSefiller1"], google=google_client
    )
    assert code == 0
    seeded.expire_all()
    assert _book(seeded, "sefiller").google_books_id == "GSefiller1"
    # --approve verilince yalnızca onaylanan kitaplar işlenir
    assert _book(seeded, "simyaci").google_books_id is None


def test_script_errors(seeded: Session, db_url: str, google_client: GoogleBooksClient, fake_google: FakeGoogle) -> None:
    with pytest.raises(SystemExit):
        match_google.main(["--database-url", db_url, "--approve", "a=b"], google=google_client)
    with pytest.raises(SystemExit):
        match_google.main(["--database-url", db_url, "--apply", "--approve", "eksik"], google=google_client)
    fake_google.on("/books/v1/volumes", status=429, json_body={})
    assert match_google.main(["--database-url", db_url], google=google_client) == 2


def test_script_warns_without_api_key(
    seeded: Session, db_url: str, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture
) -> None:
    import app.config as config

    fake = FakeGoogle()
    monkeypatch.setattr(config, "get_settings", lambda: config.Settings(database_url=db_url))
    monkeypatch.setattr(match_google, "get_settings", lambda: config.Settings(database_url=db_url))
    monkeypatch.setattr(
        match_google, "GoogleBooksClient",
        lambda key: GoogleBooksClient(key, transport=httpx.MockTransport(fake)),
    )
    assert match_google.main(["--slug", "1984"]) == 0
    assert "GOOGLE_BOOKS_API_KEY" in capsys.readouterr().err


# --------------------------------------------------------------------------- göç 0002


def test_manual_book_can_be_linked_but_import_needs_id(session: Session) -> None:
    def book(**over) -> Book:
        b = Book(id=uuid.uuid4(), slug=f"k-{uuid.uuid4().hex[:8]}", title="B", authors=["Y"],
                 source="manual", title_sort="x", search_text="x")
        for k, v in over.items():
            setattr(b, k, v)
        return b

    session.add(book(google_books_id="G1"))
    session.commit()
    session.add(book(source="google_books"))
    with pytest.raises(IntegrityError):
        session.commit()
    session.rollback()


def test_migration_0002_downgrade_unlinks_manual_books(tmp_path: Path) -> None:
    url = f"sqlite:///{(tmp_path / 'm2.db').as_posix()}"
    cfg = alembic_config(url)
    command.upgrade(cfg, "head")
    engine = create_engine(url)
    insert = (
        "INSERT INTO books (id, slug, title, authors, source, google_books_id, title_sort, search_text,"
        " summary, ideas, page_count_verified) VALUES (:id, :slug, 't', '[\"a\"]', :src, :gid, 't', 't',"
        " '[]', '[]', 0)"
    )
    with engine.begin() as conn:
        conn.execute(text(insert), {"id": uuid.uuid4().hex, "slug": "elle", "src": "manual", "gid": "G1"})
        conn.execute(text(insert), {"id": uuid.uuid4().hex, "slug": "google", "src": "google_books", "gid": "G2"})
    command.downgrade(cfg, "0001_create_books")
    with engine.connect() as conn:
        rows = dict(conn.execute(text("SELECT slug, google_books_id FROM books")).all())
    assert rows == {"elle": None, "google": "G2"}
    command.upgrade(cfg, "head")
    engine.dispose()
