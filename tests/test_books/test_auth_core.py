"""Üyelik çekirdeği: web ile aynı kurallar, şifre özeti ve göç 0003."""

from __future__ import annotations

import json
import re
import shutil
import subprocess
from pathlib import Path

import pytest
from sqlalchemy import Engine, inspect

from app.core.auth import passwords, rules
from app.core.auth.passwords import (
    hash_password,
    is_common,
    password_problem,
    verify_password,
)
from app.core.auth.tokens import TOKEN_RE, new_token, token_hash

ROOT = Path(__file__).resolve().parents[2]
WEB = ROOT / "web" / "lib"

# --------------------------------------------------------------------------- web ile eşlik


def _web(path: str) -> str:
    return (WEB / path).read_text(encoding="utf-8")


def _js_strings(block: str) -> list[str]:
    return re.findall(r'"([^"]*)"', block)


def test_username_and_email_patterns_match_web() -> None:
    users = _web("server/users.ts")
    assert f"/{rules.USERNAME_RE.pattern}/;" in users
    email_js = re.search(r"export const EMAIL_RE = /(.+)/;", users).group(1)
    # JS karakter sınıfında "[" kaçışsız yazılabilir; Python'da kaçışlıdır.
    assert email_js.replace("()[", "()\\[") == rules.EMAIL_RE.pattern


def test_reserved_usernames_match_web() -> None:
    block = re.search(r"const RESERVED = new Set\(\[(.+?)\]\);", _web("server/users.ts"), re.S)
    assert set(_js_strings(block.group(1))) == rules.RESERVED_USERNAMES


def test_avatar_options_and_name_limits_match_web() -> None:
    settings = _web("settings.ts")
    colors = re.search(r"AVATAR_COLORS = \[(.+?)\] as const", settings, re.S).group(1)
    assert tuple(_js_strings(colors)) == rules.AVATAR_COLORS
    assert tuple(re.findall(r'\{ id: "(\w+)"', settings)) == rules.AVATAR_ICONS
    assert f"NAME_MIN = {rules.NAME_MIN};" in settings
    assert f"NAME_MAX = {rules.NAME_MAX};" in settings
    assert f'color: "{rules.DEFAULT_COLOR}"' in settings
    assert f'icon: "{rules.DEFAULT_ICON}"' in settings


def test_session_limits_match_web() -> None:
    users = _web("server/users.ts")
    assert "REMEMBER_MS = 30 * 24 * 60 * 60 * 1000" in users
    assert "SHORT_MS = 12 * 60 * 60 * 1000" in users
    assert f"MAX_SESSIONS_PER_USER = {rules.MEMBER_MAX_SESSIONS}" in users
    consts = _web("auth-constants.ts")
    assert "SESSION_MAX_AGE_S = 8 * 60 * 60" in consts
    assert "SESSION_IDLE_MS = 45 * 60 * 1000" in consts
    assert rules.MEMBER_REMEMBER.days == 30 and rules.MEMBER_SHORT.seconds == 12 * 3600


def test_password_rules_and_common_list_match_web() -> None:
    strength = _web("password-strength.ts")
    assert f"PASSWORD_MIN = {passwords.PASSWORD_MIN};" in strength
    assert f"PASSWORD_MAX = {passwords.PASSWORD_MAX};" in strength
    rows = re.search(r"const rows = \[(.+?)\];", strength).group(1)
    assert tuple(_js_strings(rows)) == passwords._ROWS
    web_list = set(_js_strings(_web("data/common-passwords.ts").split("new Set([", 1)[1]))
    assert web_list == passwords.common_passwords()


@pytest.mark.parametrize(
    ("pw", "problem"),
    [
        ("kısa", "en az"),
        ("x" * 129, "en fazla"),
        ("galatasaray1905!", "yaygın"),
        ("Qwertyuiop", "yaygın"),
        ("1234567890", "yaygın"),
        ("abcabcabcabc", "yaygın"),
        ("0987654321", "yaygın"),
        ("ŞEKERLEME_beyza_x", "kullanıcı adını"),
        ("Kitapkurdu2026-yazar", None),
        ("1234567890123456", None),  # 16 hane: tahmin edilemez kabul
    ],
)
def test_password_problem(pw: str, problem: str | None) -> None:
    result = password_problem(pw, username="beyza", email="okur@example.com")
    if problem is None:
        assert result is None
    else:
        assert result is not None and problem in result


def test_personal_check_uses_turkish_lowercase() -> None:
    assert password_problem("bİrİncİ-uzun-sifre", username="birinci") is not None
    assert password_problem("uzun-guvenli-sifre", email="ab@x.co") is None  # 3 harften kısa


def test_password_hash_roundtrip_and_format() -> None:
    h = hash_password("Çok güzel bir şifre!")
    assert re.fullmatch(r"scrypt:32768:8:1:[\w-]{22}:[\w-]{43}", h)
    assert verify_password("Çok güzel bir şifre!", h)
    assert not verify_password("çok güzel bir şifre!", h)
    # NFKC: ayrışık ve birleşik yazım aynı şifredir (web ile aynı)
    assert verify_password("Çok güzel bir şifre!", h)


@pytest.mark.parametrize(
    "stored",
    [
        None,
        "",
        "bcrypt:abc",
        "scrypt:32768:8:1:kısa",
        "scrypt:1000:8:1:c2FsdC1mb3ItdGltaW5nLW9ubHk:" + "A" * 43,  # N 2'nin kuvveti değil
        "scrypt:32768:8:1:c2FsdA:" + "A" * 43,  # tuz kısa
        "scrypt:32768:8:1:c2FsdC1mb3ItdGltaW5nLW9ubHk:QUFB",  # özet kısa
        "scrypt:x:8:1:c2FsdC1mb3ItdGltaW5nLW9ubHk:" + "A" * 43,
    ],
)
def test_verify_rejects_missing_or_malformed(stored: str | None) -> None:
    assert verify_password("herhangi-bir-sifre", stored) is False


@pytest.mark.skipif(shutil.which("node") is None, reason="node yok")
def test_hash_from_web_verifies_in_python_and_back(tmp_path: Path) -> None:
    """Web'in özet kodu (Node crypto.scrypt) ile karşılıklı uyum."""
    script = tmp_path / "h.cjs"
    script.write_text(
        """
const { scryptSync, randomBytes, timingSafeEqual } = require("crypto");
const [mode, pw, stored] = process.argv.slice(2);
const norm = pw.normalize("NFKC");
if (mode === "hash") {
  const salt = randomBytes(16);
  const key = scryptSync(norm, salt, 32, { N: 32768, r: 8, p: 1, maxmem: 64 * 1024 * 1024 });
  console.log(`scrypt:32768:8:1:${salt.toString("base64url")}:${key.toString("base64url")}`);
} else {
  const [, N, r, p, s, k] = stored.split(":");
  const key = Buffer.from(k, "base64url");
  const got = scryptSync(norm, Buffer.from(s, "base64url"), key.length,
    { N: +N, r: +r, p: +p, maxmem: 64 * 1024 * 1024 });
  console.log(timingSafeEqual(got, key) ? "ok" : "no");
}
""",
        encoding="utf-8",
    )

    def node(*args: str) -> str:
        out = subprocess.run(
            ["node", str(script), *args], capture_output=True, text=True, encoding="utf-8",
            check=True,
        )
        return out.stdout.strip()

    pw = "Işıklı ağaç-gölgesi 42"
    from_web = node("hash", pw)
    assert verify_password(pw, from_web)
    assert not verify_password(pw + "x", from_web)
    assert node("verify", pw, hash_password(pw)) == "ok"


def test_tokens() -> None:
    t = new_token()
    assert TOKEN_RE.match(t)
    assert re.fullmatch(r"[0-9a-f]{64}", token_hash(t))
    assert token_hash(t) != token_hash(new_token())


def test_common_list_is_lowercase_file() -> None:
    data = json.loads(
        (ROOT / "app/core/auth/data/common_passwords.json").read_text(encoding="utf-8")
    )
    assert all(p == p.lower() for p in data["passwords"])
    assert is_common("Sifre123") is False or "sifre" in passwords.common_passwords()


@pytest.mark.parametrize(
    ("name", "expected"),
    [
        ("  Beyza   Okur ", "Beyza Okur"),
        ("Çağrı_Ş.-2", "Çağrı_Ş.-2"),
        ("a", None),
        ("x" * 25, None),
        ("<script>", None),
        ("emoji 📚", None),
        ("Café", "Café"),
    ],
)
def test_clean_name(name: str, expected: str | None) -> None:
    assert rules.clean_name(name) == expected


@pytest.mark.parametrize(
    ("username", "ok"),
    [("beyza", True), ("b.t_03", True), ("ab", False), ("Beyza", False), ("a..b", False),
     (".abc", False), ("admin", False), ("x" * 21, False)],
)
def test_username_problem(username: str, ok: bool) -> None:
    assert (rules.username_problem(username) is None) is ok


# --------------------------------------------------------------------------- göç


def test_migration_creates_user_tables(engine: Engine) -> None:
    insp = inspect(engine)
    tables = set(insp.get_table_names())
    assert {"users", "user_sessions", "books"} <= tables
    cols = {c["name"] for c in insp.get_columns("users")}
    assert {"username", "email", "password_hash", "role", "legacy_id"} <= cols
    assert not cols & {"xp", "streak", "badges"}  # oyun verisi gamification'da
    fks = insp.get_foreign_keys("user_sessions")
    assert fks[0]["referred_table"] == "users"
    assert fks[0]["options"].get("ondelete") == "CASCADE"


@pytest.mark.parametrize(
    "text",
    ["galatasaray1905!", "kelime", "123", "", "abc_-_", "şifreş", "ab1c2!", "x" + "1" * 5000 + "!"],
)
def test_strip_trailing_non_letters_matches_old_regex(text: str) -> None:
    eski = re.sub(r"[\d\W_]+$", "", text, flags=re.ASCII)
    assert passwords.strip_trailing_non_letters(text) == eski
