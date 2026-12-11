"""Katalogdaki kitapları Google Books kayıtlarıyla eşleştirir (docs/06 Bölüm 7).

Kullanım::

    python -m app.scripts.match_google                       # yalnızca rapor, yazmaz
    python -m app.scripts.match_google --report rapor.md     # raporu dosyaya da yaz
    python -m app.scripts.match_google --apply               # kesin eşleşmeleri yaz
    python -m app.scripts.match_google --apply --approve simyaci=GOOGLE_ID

``--approve`` belirsiz bir eşleşmeyi yönetici onayıyla yazar (birden çok verilebilir).
İçerik alanları (özet, ana fikirler, kategori, kapak tasarımı) asla değişmez.
``GOOGLE_BOOKS_API_KEY`` tanımlı değilse anahtarsız (düşük) kota kullanılır.
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

from app.config import get_settings
from app.core.books.google_books import GoogleBooksClient
from app.db.base import make_engine, make_session_factory
from app.services.google_matching import MatchResult, apply_matches, match_catalog

_STATUS = {
    "matched": "Kesin",
    "ambiguous": "Belirsiz (onay gerekli)",
    "not_found": "Bulunamadı",
    "already_linked": "Zaten bağlı",
    "error": "Hata",
}


def _cell(value: object) -> str:
    return str(value if value not in (None, "") else "—").replace("|", "/")


def render_report(results: list[MatchResult], *, applied: bool) -> str:
    lines = [
        "# Google Books eşleştirme raporu",
        "",
        "| Kitap | Durum | En iyi aday | Yazar | Yıl | ISBN-13 | Dil | Puan | Google kimliği | Yazılan |",
        "|---|---|---|---|---|---|---|---|---|---|",
    ]
    for r in results:
        b = r.best
        g = b.google if b else None
        lines.append(
            "| "
            + " | ".join(
                _cell(v)
                for v in (
                    r.slug,
                    _STATUS[r.status] + (f": {r.error}" if r.error else ""),
                    g.title if g else None,
                    ", ".join(g.authors) if g else None,
                    g.published_year if g else None,
                    g.isbn_13 if g else None,
                    g.language if g else None,
                    b.score if b else None,
                    g.google_books_id if g else None,
                    ", ".join(r.applied) if applied else "(yazılmadı)",
                )
            )
            + " |"
        )
    ambiguous = [r for r in results if r.status == "ambiguous"]
    if ambiguous:
        lines += ["", "## Onay bekleyenler", ""]
        for r in ambiguous:
            lines.append(f"**{r.slug}** ({r.title}, {', '.join(r.authors)})")
            lines.append("")
            for c in r.candidates:
                g = c.google
                taken = f", başka kitapta kullanılıyor: {c.taken_by}" if c.taken_by else ""
                lines.append(
                    f"- `--approve {r.slug}={g.google_books_id}`: {g.title} / "
                    f"{', '.join(g.authors)} / {g.published_year or '—'} / ISBN {g.isbn_13 or '—'} / "
                    f"dil {g.language or '—'} / puan {c.score} ({', '.join(c.reasons)}{taken})"
                )
            lines.append("")
    return "\n".join(lines).rstrip("\n") + "\n"


def _approvals(values: list[str]) -> dict[str, str]:
    out: dict[str, str] = {}
    for v in values:
        slug, sep, gid = v.partition("=")
        if not sep or not slug.strip() or not gid.strip():
            raise SystemExit(f"--approve biçimi slug=GOOGLE_ID olmalı: {v!r}")
        out[slug.strip()] = gid.strip()
    return out


def main(argv: list[str] | None = None, *, google: GoogleBooksClient | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--apply", action="store_true", help="Kesin ve onaylı eşleşmeleri yaz")
    parser.add_argument("--approve", action="append", default=[], metavar="SLUG=GOOGLE_ID")
    parser.add_argument("--slug", action="append", default=[], help="Yalnızca bu kitap(lar)")
    parser.add_argument("--include-linked", action="store_true", help="Zaten bağlı kitapları da ara")
    parser.add_argument("--report", type=Path, help="Markdown raporunu bu dosyaya da yaz")
    parser.add_argument("--database-url", help="Varsayılan: DATABASE_URL ortam değişkeni")
    args = parser.parse_args(argv)

    approvals = _approvals(args.approve)
    if approvals and not args.apply:
        parser.error("--approve yalnızca --apply ile kullanılabilir")

    settings = get_settings()
    if google is None and not settings.google_books_api_key:
        print("Uyarı: GOOGLE_BOOKS_API_KEY tanımlı değil; anahtarsız kota kullanılıyor.", file=sys.stderr)
    client = google or GoogleBooksClient(settings.google_books_api_key)
    engine = make_engine(args.database_url or settings.database_url)
    try:
        with make_session_factory(engine)() as session:
            slugs = sorted(set(args.slug) | set(approvals)) if (args.slug or approvals) else None
            results = match_catalog(
                session, client, slugs=slugs, include_linked=args.include_linked
            )
            if args.apply:
                results = apply_matches(session, client, results, approvals=approvals)
    finally:
        engine.dispose()
        if google is None:
            client.close()

    report = render_report(results, applied=args.apply)
    print(report)
    if args.report:
        args.report.write_text(report, encoding="utf-8")
    return 2 if any(r.status == "error" for r in results) else 0


if __name__ == "__main__":
    sys.exit(main())
