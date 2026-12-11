"""source kuralını tek yönlü yap

Revision ID: 0002_google_source_one_way
Revises: 0001_create_books
Create Date: 2026-12-11

Önceki kural: (source = 'google_books') = (google_books_id IS NOT NULL)
Yeni kural:   source <> 'google_books' OR google_books_id IS NOT NULL

``source`` kitabın kataloğa nasıl eklendiğini söyler. Elle eklenen bir kitap
sonradan Google Books kaydıyla eşleştirilebilir (docs/06 Bölüm 7) ve yine
'manual' kalır; Google'dan içe aktarılan kitabın kimliği ise zorunludur.
"""

from __future__ import annotations

from alembic import op

revision = "0002_google_source_one_way"
down_revision = "0001_create_books"
branch_labels = None
depends_on = None

NAME = "chk_books_google_source"
ONE_WAY = "source <> 'google_books' OR google_books_id IS NOT NULL"
TWO_WAY = "(source = 'google_books') = (google_books_id IS NOT NULL)"


def _replace(expr: str) -> None:
    # SQLite kısıt değiştiremez; batch modu tabloyu yeniden kurar.
    with op.batch_alter_table("books") as batch:
        batch.drop_constraint(NAME, type_="check")
        batch.create_check_constraint(NAME, expr)


def upgrade() -> None:
    _replace(ONE_WAY)


def downgrade() -> None:
    # Geri almadan önce, Google'a bağlanmış elle eklenmiş kitaplar varsa
    # eski kural ihlal edilir: bağlantıları kaldırılır (kitaplar silinmez).
    op.execute(
        "UPDATE books SET google_books_id = NULL, google_synced_at = NULL "
        "WHERE source = 'manual' AND google_books_id IS NOT NULL"
    )
    _replace(TWO_WAY)
