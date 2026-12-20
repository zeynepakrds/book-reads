
"""Reading Shelves API testleri."""

from uuid import UUID

from fastapi.testclient import TestClient

from tests.test_books.test_auth_api import bearer, register


def test_shelves_requires_login(client: TestClient):
    response = client.get("/api/v1/users/me/books")

    assert response.status_code == 401
    assert response.json()["error"]["code"] == "unauthorized"


def test_empty_shelf_for_logged_in_user(client: TestClient):
    data = register(client, username="zeynep")
    token = data["session"]["token"]

    response = client.get(
        "/api/v1/users/me/books",
        headers=bearer(token),
    )

    assert response.status_code == 200
    assert response.json() == {
        "items": [],
        "total": 0,
        "limit": 20,
        "offset": 0,
    }


def test_users_only_see_their_own_shelves(
    client: TestClient,
    seeded,
):
    from sqlalchemy import select

    from app.db.models import Book
    from app.db.reading_shelves import UserBook

    zeynep = register(client, username="zeynep")
    beyza = register(client, username="beyza")

    zeynep_headers = bearer(zeynep["session"]["token"])
    beyza_headers = bearer(beyza["session"]["token"])

    # Şimdilik PUT endpoint'imiz yok.
    # Bu yüzden raf kaydını doğrudan veritabanına ekleyeceğiz.
    book = seeded.scalar(select(Book))
    assert book is not None

    seeded.add(
        UserBook(
            user_id=UUID(zeynep["user"]["id"]),
            book_id=book.id,
            status="reading",
        )
    )
    seeded.commit()

    zeynep_response = client.get(
        "/api/v1/users/me/books",
        headers=zeynep_headers,
    )

    beyza_response = client.get(
        "/api/v1/users/me/books",
        headers=beyza_headers,
    )

    assert zeynep_response.status_code == 200
    assert zeynep_response.json()["total"] == 1
    assert zeynep_response.json()["items"][0]["id"] == str(book.id)


    # API sözleşmesindeki kitap kartı alanları
    item = zeynep_response.json()["items"][0]

    expected_fields = {
        "id",
        "slug",
        "title",
        "authors",
        "published_year",
        "category",
        "page_count",
        "pages_read",
        "progress_pct",
        "cover_url",
        "cover_color",
        "cover_ink",
        "cover_pattern",
        "tagline",
        "status",
        "started_at",
        "finished_at",
        "updated_at",
    }

    assert set(item) == expected_fields
    assert item["title"] == book.title
    assert item["pages_read"] == 0
    assert item["progress_pct"] == 0.0
    assert item["status"] == "reading"
    assert item["started_at"] is None
    assert item["finished_at"] is None


    assert beyza_response.status_code == 200
    assert beyza_response.json()["total"] == 0
    assert beyza_response.json()["items"] == []

def test_shelves_status_filter(client: TestClient, seeded):
    from uuid import UUID

    from sqlalchemy import select

    from app.db.models import Book
    from app.db.reading_shelves import UserBook

    user = register(client, username="filtre")
    headers = bearer(user["session"]["token"])

    books = seeded.scalars(select(Book).order_by(Book.id).limit(3)).all()
    assert len(books) == 3

    for book, status in zip(
        books,
        ("want", "reading", "read"),
        strict=True,
    ):
        seeded.add(
            UserBook(
                user_id=UUID(user["user"]["id"]),
                book_id=book.id,
                status=status,
            )
        )

    seeded.commit()

    response = client.get(
        "/api/v1/users/me/books?status=reading",
        headers=headers,
    )

    assert response.status_code == 200
    data = response.json()

    assert data["total"] == 1
    assert len(data["items"]) == 1
    assert data["items"][0]["status"] == "reading"
    assert data["items"][0]["id"] == str(books[1].id)

def test_shelves_pagination(client: TestClient, seeded):
    from uuid import UUID

    from sqlalchemy import select

    from app.db.models import Book
    from app.db.reading_shelves import UserBook

    user = register(client, username="sayfalama")
    headers = bearer(user["session"]["token"])

    books = seeded.scalars(select(Book).order_by(Book.id).limit(3)).all()
    assert len(books) == 3

    for book in books:
        seeded.add(
            UserBook(
                user_id=UUID(user["user"]["id"]),
                book_id=book.id,
                status="want",
            )
        )

    seeded.commit()

    response = client.get(
        "/api/v1/users/me/books?limit=1&offset=1",
        headers=headers,
    )

    assert response.status_code == 200
    data = response.json()

    assert data["total"] == 3
    assert data["limit"] == 1
    assert data["offset"] == 1
    assert len(data["items"]) == 1

    # Sıralama: updated_at DESC, eşitlikte book_id ASC
    all_response = client.get(
        "/api/v1/users/me/books",
        headers=headers,
    )

    assert all_response.status_code == 200
    all_items = all_response.json()["items"]

    assert len(all_items) == 3
    assert data["items"][0]["id"] == all_items[1]["id"]

def test_put_creates_and_updates_shelf(client: TestClient, seeded):
    from uuid import UUID

    from sqlalchemy import select

    from app.db.models import Book
    from app.db.reading_shelves import UserBook

    user = register(client, username="puttest")
    headers = bearer(user["session"]["token"])

    book = seeded.scalar(select(Book))
    assert book is not None

    url = f"/api/v1/users/me/books/{book.id}"

    # Kitabı ilk kez rafa ekle
    first = client.put(
        url,
        json={"status": "want"},
        headers=headers,
    )

    assert first.status_code == 201
    assert first.json()["status"] == "want"
    assert "started_at" in first.json()
    assert "finished_at" in first.json()
    assert "updated_at" in first.json()

    # Aynı kitabın raf durumunu değiştir
    second = client.put(
        url,
        json={"status": "reading"},
        headers=headers,
    )

    assert second.status_code == 200
    assert second.json()["status"] == "reading"
    assert second.json()["started_at"] is not None
    assert second.json()["finished_at"] is None
    assert second.json()["updated_at"] is not None

    # Veritabanında yalnızca bir kayıt olmalı
    seeded.expire_all()

    shelf = seeded.get(
        UserBook,
        (UUID(user["user"]["id"]), book.id),
    )

    assert shelf is not None
    assert shelf.status == "reading"

def test_put_manages_reading_dates(client: TestClient, seeded):
    from uuid import UUID

    from sqlalchemy import select

    from app.db.models import Book
    from app.db.reading_shelves import UserBook

    user = register(client, username="tarihtest")
    headers = bearer(user["session"]["token"])

    book = seeded.scalar(select(Book))
    assert book is not None

    url = f"/api/v1/users/me/books/{book.id}"
    user_id = UUID(user["user"]["id"])

    # 1. Kitabı okumaya başla.
    first = client.put(
        url,
        json={"status": "reading"},
        headers=headers,
    )
    assert first.status_code == 201

    seeded.expire_all()
    shelf = seeded.get(UserBook, (user_id, book.id))
    assert shelf is not None
    assert shelf.started_at is not None
    assert shelf.finished_at is None

    started_at = shelf.started_at

    # 2. Kitabı bitir.
    second = client.put(
        url,
        json={"status": "read"},
        headers=headers,
    )
    assert second.status_code == 200

    seeded.expire_all()
    shelf = seeded.get(UserBook, (user_id, book.id))
    assert shelf.started_at == started_at
    assert shelf.finished_at is not None

    # 3. Kitabı tekrar okumaya al.
    third = client.put(
        url,
        json={"status": "reading"},
        headers=headers,
    )
    assert third.status_code == 200

    seeded.expire_all()
    shelf = seeded.get(UserBook, (user_id, book.id))
    assert shelf.started_at == started_at
    assert shelf.finished_at is None

def test_put_same_status_preserves_timestamps(client: TestClient, seeded):
    from uuid import UUID

    from sqlalchemy import select

    from app.db.models import Book
    from app.db.reading_shelves import UserBook

    user = register(client, username="tekrartest")
    headers = bearer(user["session"]["token"])

    book = seeded.scalar(select(Book))
    assert book is not None

    url = f"/api/v1/users/me/books/{book.id}"
    user_id = UUID(user["user"]["id"])

    first = client.put(
        url,
        json={"status": "reading"},
        headers=headers,
    )
    assert first.status_code == 201

    seeded.expire_all()
    shelf = seeded.get(UserBook, (user_id, book.id))
    assert shelf is not None

    original_started = shelf.started_at
    original_finished = shelf.finished_at
    original_updated = shelf.updated_at

    second = client.put(
        url,
        json={"status": "reading"},
        headers=headers,
    )
    assert second.status_code == 200

    seeded.expire_all()
    shelf = seeded.get(UserBook, (user_id, book.id))

    assert shelf.started_at == original_started
    assert shelf.finished_at == original_finished
    assert shelf.updated_at == original_updated

def test_put_want_to_read_without_start_date(client: TestClient, seeded):
    from uuid import UUID

    from sqlalchemy import select

    from app.db.models import Book
    from app.db.reading_shelves import UserBook

    user = register(client, username="direktread")
    headers = bearer(user["session"]["token"])

    book = seeded.scalar(select(Book))
    assert book is not None

    url = f"/api/v1/users/me/books/{book.id}"

    first = client.put(
        url,
        json={"status": "want"},
        headers=headers,
    )
    assert first.status_code == 201

    second = client.put(
        url,
        json={"status": "read"},
        headers=headers,
    )
    assert second.status_code == 200

    seeded.expire_all()
    shelf = seeded.get(
        UserBook,
        (UUID(user["user"]["id"]), book.id),
    )

    assert shelf is not None
    assert shelf.status == "read"
    assert shelf.started_at is None
    assert shelf.finished_at is not None

def test_put_book_not_found(client: TestClient):
    from uuid import uuid4

    user = register(client, username="kayipkitap")
    headers = bearer(user["session"]["token"])

    response = client.put(
        f"/api/v1/users/me/books/{uuid4()}",
        json={"status": "want"},
        headers=headers,
    )

    assert response.status_code == 404
    assert response.json()["error"] == {
        "code": "book_not_found",
        "message": "Kitap bulunamadı.",
    }


def test_put_invalid_status(client: TestClient, seeded):
    from sqlalchemy import select

    from app.db.models import Book

    user = register(client, username="gecersizdurum")
    headers = bearer(user["session"]["token"])

    book = seeded.scalar(select(Book))
    assert book is not None

    response = client.put(
        f"/api/v1/users/me/books/{book.id}",
        json={"status": "finished"},
        headers=headers,
    )

    assert response.status_code == 422
    assert response.json()["error"]["code"] == "validation_error"

def test_delete_shelf_is_idempotent(client: TestClient, seeded):
    from uuid import UUID

    from sqlalchemy import select

    from app.db.models import Book
    from app.db.reading_shelves import UserBook

    user = register(client, username="silmetest")
    headers = bearer(user["session"]["token"])

    book = seeded.scalar(select(Book))
    assert book is not None

    url = f"/api/v1/users/me/books/{book.id}"

    # Önce kitabı rafa ekle.
    created = client.put(
        url,
        json={"status": "want"},
        headers=headers,
    )
    assert created.status_code == 201

    # İlk DELETE: kayıt silinmeli.
    first = client.delete(url, headers=headers)
    assert first.status_code == 204
    assert first.content == b""

    # İkinci DELETE: kayıt yok ama yine 204 dönmeli.
    second = client.delete(url, headers=headers)
    assert second.status_code == 204
    assert second.content == b""

    # Veritabanında kayıt kalmadığını doğrula.
    seeded.expire_all()
    shelf = seeded.get(
        UserBook,
        (UUID(user["user"]["id"]), book.id),
    )
    assert shelf is None

    # GET sonucunda da kitap görünmemeli.
    listed = client.get(
        "/api/v1/users/me/books",
        headers=headers,
    )
    assert listed.status_code == 200
    assert listed.json()["total"] == 0
    assert listed.json()["items"] == []

def test_delete_does_not_affect_other_users(client: TestClient, seeded):
    from sqlalchemy import select

    from app.db.models import Book

    zeynep = register(client, username="zeynepsil")
    beyza = register(client, username="beyzasil")

    zeynep_headers = bearer(zeynep["session"]["token"])
    beyza_headers = bearer(beyza["session"]["token"])

    book = seeded.scalar(select(Book))
    assert book is not None

    url = f"/api/v1/users/me/books/{book.id}"

    # İki kullanıcı da aynı kitabı rafına ekliyor.
    first = client.put(
        url,
        json={"status": "want"},
        headers=zeynep_headers,
    )
    second = client.put(
        url,
        json={"status": "reading"},
        headers=beyza_headers,
    )

    assert first.status_code == 201
    assert second.status_code == 201

    # Zeynep yalnızca kendi rafından siliyor.
    deleted = client.delete(url, headers=zeynep_headers)
    assert deleted.status_code == 204

    zeynep_list = client.get(
        "/api/v1/users/me/books",
        headers=zeynep_headers,
    )
    beyza_list = client.get(
        "/api/v1/users/me/books",
        headers=beyza_headers,
    )

    assert zeynep_list.status_code == 200
    assert zeynep_list.json()["total"] == 0

    assert beyza_list.status_code == 200
    assert beyza_list.json()["total"] == 1
    assert beyza_list.json()["items"][0]["status"] == "reading"

def test_delete_requires_login(client: TestClient):
    from uuid import uuid4

    response = client.delete(
        f"/api/v1/users/me/books/{uuid4()}"
    )

    assert response.status_code == 401
    assert response.json()["error"] == {
        "code": "unauthorized",
        "message": "Bu işlem için giriş yapmalısın.",
    }
