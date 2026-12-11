"""Üye yönetimi komutları (docs/10).

Kullanım::

    # Yönetici rolü ver / al
    python -m app.scripts.users set-role kullanici_adi admin
    python -m app.scripts.users set-role kullanici_adi member

    # Web'in JSON veritabanındaki üyeleri aktar (önce --dry-run ile bak)
    python -m app.scripts.users import-web web/data/ayrac-db.json --dry-run
    python -m app.scripts.users import-web web/data/ayrac-db.json

Aktarma kuralları (docs/09 Bölüm 7):
- Şifre özetleri olduğu gibi kopyalanır; üyelerin şifre değiştirmesi gerekmez.
- Web kimliği ``legacy_id``'de tutulur; betik tekrar çalıştırılabilir (aynı
  ``legacy_id``, kullanıcı adı ya da e-posta varsa atlanır).
- Oturumlar ve oyun verisi (XP, seri, rozet) aktarılmaz: oyun verisi
  gamification ekibinin tablolarına aittir.
"""

from __future__ import annotations

import argparse
import json
import sys
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from sqlalchemy import or_, select
from sqlalchemy.orm import Session

from app.config import get_settings
from app.core.auth import rules
from app.db.base import make_engine, make_session_factory
from app.db.users import User
from app.services.auth import set_role
from app.services.books import CatalogError


def _ms(value: Any) -> datetime | None:
    if not isinstance(value, (int, float)) or value <= 0:
        return None
    return datetime.fromtimestamp(value / 1000, tz=timezone.utc)


def _problem(raw: dict[str, Any]) -> str | None:
    username = str(raw.get("username", ""))
    if rules.USERNAME_RE.match(username) is None or ".." in username:
        return "kullanıcı adı kurala uymuyor"
    if rules.email_problem(str(raw.get("email", ""))):
        return "e-posta kurala uymuyor"
    if not str(raw.get("passwordHash", "")).startswith("scrypt:"):
        return "şifre özeti scrypt değil"
    return None


def import_web_users(
    session: Session, users: list[dict[str, Any]], *, dry_run: bool = False
) -> dict[str, list[str]]:
    """``{"added": [...], "skipped": [...], "invalid": ["ad: neden", ...]}`` döner."""
    report: dict[str, list[str]] = {"added": [], "skipped": [], "invalid": []}
    for raw in users:
        username = str(raw.get("username", "")).strip().lower()
        email = str(raw.get("email", "")).strip().lower()
        if problem := _problem({**raw, "username": username, "email": email}):
            report["invalid"].append(f"{username or '?'}: {problem}")
            continue
        legacy = str(raw.get("id") or "") or None
        exists = session.scalar(
            select(User.id).where(
                or_(
                    User.username == username,
                    User.email == email,
                    *([User.legacy_id == legacy] if legacy else []),
                )
            )
        )
        if exists is not None:
            report["skipped"].append(username)
            continue
        name = rules.clean_name(str(raw.get("displayName") or "")) or username
        color = raw.get("color") if raw.get("color") in rules.AVATAR_COLORS else rules.DEFAULT_COLOR
        icon = raw.get("icon") if raw.get("icon") in rules.AVATAR_ICONS else rules.DEFAULT_ICON
        user = User(
            id=uuid.uuid4(),
            username=username,
            email=email,
            password_hash=str(raw["passwordHash"]),
            display_name=name,
            avatar_color=color,
            avatar_icon=icon,
            role="member",
            is_active=True,
            legacy_id=legacy,
            last_login_at=_ms(raw.get("lastLoginAt")),
        )
        if created := _ms(raw.get("createdAt")):
            user.created_at = created
        report["added"].append(username)
        if not dry_run:
            session.add(user)
            session.flush()
    if not dry_run:
        session.commit()
    return report


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--database-url", help="Varsayılan: DATABASE_URL ortam değişkeni")
    sub = parser.add_subparsers(dest="command", required=True)
    p_role = sub.add_parser("set-role", help="Üyeye rol ver")
    p_role.add_argument("username")
    p_role.add_argument("role", choices=["member", "admin"])
    p_imp = sub.add_parser("import-web", help="Web'in JSON veritabanından üyeleri aktar")
    p_imp.add_argument("file", type=Path)
    p_imp.add_argument("--dry-run", action="store_true", help="Veritabanına yazma")
    args = parser.parse_args(argv)

    engine = make_engine(args.database_url or get_settings().database_url)
    try:
        with make_session_factory(engine)() as session:
            if args.command == "set-role":
                try:
                    user = set_role(session, args.username, args.role)
                except CatalogError as exc:
                    print(f"Hata: {exc.message}", file=sys.stderr)
                    return 2
                print(f"{user.username}: rol = {user.role}")
                return 0

            data = json.loads(args.file.read_text(encoding="utf-8"))
            users = data.get("users") if isinstance(data, dict) else None
            if not isinstance(users, list):
                print("Hata: dosyada 'users' listesi yok.", file=sys.stderr)
                return 2
            report = import_web_users(session, users, dry_run=args.dry_run)
    finally:
        engine.dispose()

    prefix = "[deneme] " if args.dry_run else ""
    print(
        f"{prefix}Eklenen: {len(report['added'])}, atlanan: {len(report['skipped'])}, "
        f"geçersiz: {len(report['invalid'])}"
    )
    for line in report["invalid"]:
        print(f"  ! {line}")
    return 0


if __name__ == "__main__":  # pragma: no cover
    raise SystemExit(main())
