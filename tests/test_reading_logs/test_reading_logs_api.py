
"""A2 Reading Logs API testleri."""

from fastapi.testclient import TestClient

from tests.test_books.test_auth_api import bearer, register


def test_reading_logs_requires_login(client: TestClient):
    response = client.get("/api/v1/reading-logs")

    assert response.status_code == 401


def test_empty_reading_history(client: TestClient):
    user = register(client, username="readingtest")
    token = user["session"]["token"]

    response = client.get(
        "/api/v1/reading-logs",
        headers=bearer(token),
    )

    assert response.status_code == 200
    assert response.json() == {
        "items": [],
        "total": 0,
        "limit": 20,
        "offset": 0,
    }

def test_create_and_list_reading_log(client: TestClient, seeded):
    from uuid import uuid4

    from sqlalchemy import select

    from app.db.models import Book

    # 1. Kullanıcı oluştur
    user = register(client, username="reader25")
    headers = bearer(user["session"]["token"])

    # 2. Veritabanından bir kitap seç
    book = seeded.scalar(select(Book))
    assert book is not None

    # 3. 25 sayfalık okuma kaydı oluştur
    response = client.post(
        "/api/v1/reading-logs",
        headers={
            **headers,
            "Idempotency-Key": str(uuid4()),
        },
        json={
            "book_id": str(book.id),
            "pages_read": 25,
        },
    )

    assert response.status_code == 200
    reading_log_id = response.json()["reading_log_id"]

    # 4. Okuma geçmişini getir
    history = client.get(
        "/api/v1/reading-logs",
        headers=headers,
    )

    # 5. Sonucu doğrula
    assert history.status_code == 200

    data = history.json()

    assert data["total"] == 1
    assert len(data["items"]) == 1
    assert data["items"][0]["id"] == reading_log_id
    assert data["items"][0]["book_id"] == str(book.id)
    assert data["items"][0]["pages_read"] == 25

def test_users_only_see_their_own_logs(client: TestClient, seeded):
    from uuid import uuid4

    from sqlalchemy import select

    from app.db.models import Book

    # İki farklı kullanıcı oluştur.
    first_user = register(client, username="firstreader")
    second_user = register(client, username="secondreader")

    first_headers = bearer(first_user["session"]["token"])
    second_headers = bearer(second_user["session"]["token"])

    book = seeded.scalar(select(Book))
    assert book is not None

    # İlk kullanıcı 25 sayfa okuyor.
    response = client.post(
        "/api/v1/reading-logs",
        headers={
            **first_headers,
            "Idempotency-Key": str(uuid4()),
        },
        json={
            "book_id": str(book.id),
            "pages_read": 25,
        },
    )

    assert response.status_code == 200

    # İlk kullanıcı kendi kaydını görebilmeli.
    first_history = client.get(
        "/api/v1/reading-logs",
        headers=first_headers,
    )

    assert first_history.status_code == 200
    assert first_history.json()["total"] == 1

    # İkinci kullanıcı bu kaydı görememeli.
    second_history = client.get(
        "/api/v1/reading-logs",
        headers=second_headers,
    )

    assert second_history.status_code == 200
    assert second_history.json()["items"] == []
    assert second_history.json()["total"] == 0

def test_reading_logs_filter_by_book(client: TestClient, seeded):
    from uuid import uuid4

    from sqlalchemy import select

    from app.db.models import Book

    user = register(client, username="filterreader")
    headers = bearer(user["session"]["token"])

    books = seeded.scalars(select(Book).limit(2)).all()
    assert len(books) == 2

    # İki farklı kitaba birer okuma kaydı ekle.
    for book in books:
        response = client.post(
            "/api/v1/reading-logs",
            headers={
                **headers,
                "Idempotency-Key": str(uuid4()),
            },
            json={"book_id": str(book.id), "pages_read": 10},
        )
        assert response.status_code == 200

    # Yalnızca ilk kitabın kayıtlarını iste.
    response = client.get(
        "/api/v1/reading-logs",
        params={"book_id": str(books[0].id)},
        headers=headers,
    )

    assert response.status_code == 200
    data = response.json()
    assert data["total"] == 1
    assert len(data["items"]) == 1
    assert data["items"][0]["book_id"] == str(books[0].id)


def test_reading_logs_pagination(client: TestClient, seeded):
    from uuid import uuid4

    from sqlalchemy import select

    from app.db.models import Book

    user = register(client, username="pagereader")
    headers = bearer(user["session"]["token"])

    book = seeded.scalar(select(Book))
    assert book is not None

    # İki ayrı okuma kaydı oluştur.
    for _ in range(2):
        response = client.post(
            "/api/v1/reading-logs",
            headers={
                **headers,
                "Idempotency-Key": str(uuid4()),
            },
            json={"book_id": str(book.id), "pages_read": 10},
        )
        assert response.status_code == 200

    first = client.get(
        "/api/v1/reading-logs",
        params={"limit": 1, "offset": 0},
        headers=headers,
    )

    second = client.get(
        "/api/v1/reading-logs",
        params={"limit": 1, "offset": 1},
        headers=headers,
    )

    assert first.status_code == 200
    assert second.status_code == 200

    assert first.json()["total"] == 2
    assert second.json()["total"] == 2

    assert len(first.json()["items"]) == 1
    assert len(second.json()["items"]) == 1

    # İki sayfada aynı kayıt bulunmamalı.
    assert first.json()["items"][0]["id"] != second.json()["items"][0]["id"]

def test_reading_logs_invalid_parameters(client: TestClient):
    user = register(client, username="invalidreader")
    headers = bearer(user["session"]["token"])

    invalid_params = [
        {"limit": 0},
        {"limit": 101},
        {"offset": -1},
        {"book_id": "invalid-uuid"},
    ]

    for params in invalid_params:
        response = client.get(
            "/api/v1/reading-logs",
            params=params,
            headers=headers,
        )

        assert response.status_code == 422

def test_book_progress_after_reading(client: TestClient, seeded):
    from uuid import uuid4

    from sqlalchemy import select

    from app.db.models import Book

    user = register(client, username="progressreader")
    headers = bearer(user["session"]["token"])

    book = seeded.scalar(
        select(Book).where(Book.page_count.is_not(None))
    )
    assert book is not None
    assert book.page_count > 0

    # Kitabı önce "okuyorum" rafına ekle.
    shelf = client.put(
        f"/api/v1/users/me/books/{book.id}",
        headers=headers,
        json={"status": "reading"},
    )
    assert shelf.status_code == 201

    # Kitaptan 25 sayfa oku.
    reading = client.post(
        "/api/v1/reading-logs",
        headers={
            **headers,
            "Idempotency-Key": str(uuid4()),
        },
        json={
            "book_id": str(book.id),
            "pages_read": 25,
        },
    )
    assert reading.status_code == 200

    # Raf listesindeki ilerlemeyi kontrol et.
    response = client.get(
        "/api/v1/users/me/books",
        headers=headers,
    )

    assert response.status_code == 200

    item = response.json()["items"][0]

    assert item["id"] == str(book.id)
    assert item["pages_read"] == 25
    assert item["progress_pct"] == round(
        min(100.0, 25 / book.page_count * 100), 2
    )

def test_reading_log_automatically_adds_book_to_shelf(
    client: TestClient, seeded
):
    from uuid import uuid4

    from sqlalchemy import select

    from app.db.models import Book

    user = register(client, username="autoshelfreader")
    headers = bearer(user["session"]["token"])

    book = seeded.scalar(select(Book))
    assert book is not None

    # Kullanıcının başlangıçta rafında kitap yok.
    before = client.get(
        "/api/v1/users/me/books",
        headers=headers,
    )
    assert before.json()["total"] == 0

    # Kullanıcı 25 sayfa okuyor.
    reading = client.post(
        "/api/v1/reading-logs",
        headers={
            **headers,
            "Idempotency-Key": str(uuid4()),
        },
        json={
            "book_id": str(book.id),
            "pages_read": 25,
        },
    )

    assert reading.status_code == 200

    # Kitap otomatik olarak "reading" rafına eklenmeli.
    after = client.get(
        "/api/v1/users/me/books",
        headers=headers,
    )

    assert after.status_code == 200
    assert after.json()["total"] == 1

    item = after.json()["items"][0]
    assert item["id"] == str(book.id)
    assert item["status"] == "reading"
    assert item["pages_read"] == 25

def test_reading_changes_want_shelf_to_reading(
    client: TestClient, seeded
):
    from uuid import uuid4

    from sqlalchemy import select

    from app.db.models import Book

    user = register(client, username="wantreader")
    headers = bearer(user["session"]["token"])

    book = seeded.scalar(select(Book))
    assert book is not None

    # Kitabı önce "Okumak İstiyorum" rafına ekle.
    shelf = client.put(
        f"/api/v1/users/me/books/{book.id}",
        headers=headers,
        json={"status": "want"},
    )
    assert shelf.status_code == 201

    # Kitaptan 25 sayfa oku.
    reading = client.post(
        "/api/v1/reading-logs",
        headers={
            **headers,
            "Idempotency-Key": str(uuid4()),
        },
        json={
            "book_id": str(book.id),
            "pages_read": 25,
        },
    )
    assert reading.status_code == 200

    # Kitabın otomatik olarak "reading" durumuna geçtiğini doğrula.
    response = client.get(
        "/api/v1/users/me/books",
        headers=headers,
    )

    assert response.status_code == 200
    assert response.json()["total"] == 1
    assert response.json()["items"][0]["status"] == "reading"
    assert response.json()["items"][0]["pages_read"] == 25

def test_completing_book_changes_shelf_to_read(
    client: TestClient, seeded
):
    from uuid import uuid4

    from sqlalchemy import select

    from app.db.models import Book

    user = register(client, username="completedreader")
    headers = bearer(user["session"]["token"])

    book = seeded.scalar(
        select(Book).where(
            Book.page_count.is_not(None),
            Book.page_count > 25,
            Book.page_count <= 1000,
        )
    )
    assert book is not None

    # Önce kitabı "reading" rafına ekle.
    shelf = client.put(
        f"/api/v1/users/me/books/{book.id}",
        headers=headers,
        json={"status": "reading"},
    )
    assert shelf.status_code == 201

    # Kitabın tüm sayfalarını oku.
    reading = client.post(
        "/api/v1/reading-logs",
        headers={
            **headers,
            "Idempotency-Key": str(uuid4()),
        },
        json={
            "book_id": str(book.id),
            "pages_read": book.page_count,
        },
    )

    assert reading.status_code == 200
    assert reading.json()["book"]["completed"] is True

    # Rafın otomatik olarak "read" durumuna geçtiğini kontrol et.
    response = client.get(
        "/api/v1/users/me/books",
        headers=headers,
    )

    assert response.status_code == 200
    assert response.json()["total"] == 1

    item = response.json()["items"][0]

    assert item["status"] == "read"
    assert item["pages_read"] == book.page_count
    assert item["progress_pct"] == 100.0
    assert item["finished_at"] is not None

def test_repeated_reading_request_does_not_duplicate_xp_or_shelf(
    client: TestClient, seeded
):
    from uuid import uuid4

    from sqlalchemy import select

    from app.db.models import Book

    user = register(client, username="replayreader")
    headers = {
        **bearer(user["session"]["token"]),
        "Idempotency-Key": str(uuid4()),
    }

    book = seeded.scalar(select(Book))
    assert book is not None

    payload = {
        "book_id": str(book.id),
        "pages_read": 25,
    }

    # İlk okuma kaydı
    first = client.post(
        "/api/v1/reading-logs",
        headers=headers,
        json=payload,
    )
    assert first.status_code == 200

    # Aynı anahtarla aynı isteği tekrar gönder
    second = client.post(
        "/api/v1/reading-logs",
        headers=headers,
        json=payload,
    )

    assert second.status_code == 200
    assert second.headers.get("Idempotent-Replayed") == "true"
    assert second.json() == first.json()

    # Okuma geçmişinde yalnızca bir kayıt olmalı
    history = client.get(
        "/api/v1/reading-logs",
        headers=bearer(user["session"]["token"]),
    )

    assert history.status_code == 200
    assert history.json()["total"] == 1
    assert history.json()["items"][0]["pages_read"] == 25

    # Rafta da yalnızca bir kitap olmalı
    shelf = client.get(
        "/api/v1/users/me/books",
        headers=bearer(user["session"]["token"]),
    )

    assert shelf.status_code == 200
    assert shelf.json()["total"] == 1
    assert shelf.json()["items"][0]["pages_read"] == 25

    # Oyunlaştırma toplam XP değeri bir kez artmış olmalı
    from uuid import UUID

    from sqlalchemy import text

    xp = seeded.execute(
        text("SELECT total_xp FROM user_gamification WHERE user_id = :id"),
        {"id": UUID(user["user"]["id"]).hex},
    ).scalar_one()

    assert xp == first.json()["gamification_state"]["total_xp"]

def test_shelf_sync_failure_rolls_back_reading_and_xp(
    client: TestClient, seeded, monkeypatch
):
    from uuid import uuid4

    import pytest
    from sqlalchemy import select, text

    from app.db.models import Book
    from app.services.gamification.sql_repository import _SqlTransaction

    user = register(client, username="rollbackreader")
    headers = {
        **bearer(user["session"]["token"]),
        "Idempotency-Key": str(uuid4()),
    }

    book = seeded.scalar(select(Book))
    assert book is not None

    # İşlem öncesindeki veritabanı durumunu kaydet.
    tables = (
        "gamification_reading_events",
        "user_gamification",
        "user_daily_progress",
        "user_books",
    )

    def count_rows(table):
        return seeded.execute(
            text(f"SELECT COUNT(*) FROM {table}")
        ).scalar_one()

    before = {table: count_rows(table) for table in tables}

    original_run = _SqlTransaction._run

    def fail_shelf_insert(self, sql, params=()):
        if "INSERT INTO user_books" in sql:
            raise RuntimeError("Simule edilen raf veritabani hatasi")
        return original_run(self, sql, params)

    monkeypatch.setattr(_SqlTransaction, "_run", fail_shelf_insert)

    # Raf güncellemesi başarısız olduğunda istek hata vermeli.
    with pytest.raises(
        RuntimeError,
        match="Simule edilen raf veritabani hatasi",
    ):
        client.post(
            "/api/v1/reading-logs",
            headers=headers,
            json={
                "book_id": str(book.id),
                "pages_read": 25,
            },
        )

    # Hata sonrasında veritabanı eski durumunda kalmalı.
    after = {table: count_rows(table) for table in tables}

    assert after == before
