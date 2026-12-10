"""
Accounts and login tokens (services/auth.py).
"""
from datetime import datetime, timedelta, timezone
from uuid import uuid4

import asyncpg
import jwt
import pytest

from app import config
from app.data import users
from app.services import auth
from app.services.errors import Conflict, Unauthorized


# ---------- passwords ----------

def test_password_round_trip():
    stored = auth.hash_password("hunter22!")
    assert stored.startswith("scrypt$")
    assert auth.verify_password("hunter22!", stored)


def test_wrong_password_rejected():
    assert not auth.verify_password("wrong", auth.hash_password("hunter22!"))


def test_same_password_hashes_differently():
    assert auth.hash_password("hunter22!") != auth.hash_password("hunter22!")  # random salt


@pytest.mark.parametrize("stored", ["", "garbage", "bcrypt$1$2$3$c2FsdA==$aGFzaA==", "scrypt$x$8$1$a$b"])
def test_malformed_hash_rejected(stored):
    assert not auth.verify_password("anything", stored)


# ---------- tokens ----------

def test_token_round_trip():
    uid = uuid4()
    assert auth.user_id_from_token(auth.issue_token(uid)) == uid


def test_expired_token_rejected():
    past = datetime.now(timezone.utc) - timedelta(hours=1)
    token = jwt.encode({"sub": str(uuid4()), "exp": past}, config.JWT_SECRET, algorithm="HS256")
    with pytest.raises(Unauthorized):
        auth.user_id_from_token(token)


def test_token_signed_with_other_secret_rejected():
    future = datetime.now(timezone.utc) + timedelta(hours=1)
    token = jwt.encode({"sub": str(uuid4()), "exp": future}, "a-different-secret-also-32-bytes-or-more", algorithm="HS256")
    with pytest.raises(Unauthorized):
        auth.user_id_from_token(token)


def test_token_without_expiry_rejected():
    token = jwt.encode({"sub": str(uuid4())}, config.JWT_SECRET, algorithm="HS256")
    with pytest.raises(Unauthorized):
        auth.user_id_from_token(token)


def test_token_with_bad_subject_rejected():
    future = datetime.now(timezone.utc) + timedelta(hours=1)
    token = jwt.encode({"sub": "not-a-uuid", "exp": future}, config.JWT_SECRET, algorithm="HS256")
    with pytest.raises(Unauthorized):
        auth.user_id_from_token(token)


def test_garbage_token_rejected():
    with pytest.raises(Unauthorized):
        auth.user_id_from_token("not.a.token")


# ---------- register / login ----------

def _user_row(password="hunter22!", email="cat@example.com"):
    return {"id": uuid4(), "username": "cat", "name": "Cat", "email": email,
            "created_at": datetime.now(timezone.utc), "pw_hash": auth.hash_password(password)}


async def test_register_normalizes_and_returns_token(stub, pool):
    row = _user_row()
    create = stub(users, "create_user", row)
    result = await auth.register(pool, " cat ", " Cat ", " Cat@Example.COM ", "hunter22!")
    _, username, name, email, pw_hash = create.calls[0][0]
    assert (username, name, email) == ("cat", "Cat", "cat@example.com")
    assert auth.verify_password("hunter22!", pw_hash)
    assert auth.user_id_from_token(result["token"]) == row["id"]
    assert "pw_hash" not in result["user"]


async def test_register_taken_email_is_conflict(stub, pool):
    stub(users, "create_user", asyncpg.UniqueViolationError("duplicate"))
    with pytest.raises(Conflict, match="email"):
        await auth.register(pool, "cat", "Cat", "cat@example.com", "hunter22!")


async def test_login_success(stub, pool):
    row = _user_row()
    lookup = stub(users, "get_user_by_email", row)
    result = await auth.login(pool, " CAT@example.com ", "hunter22!")
    assert lookup.calls[0][0][1] == "cat@example.com"
    assert auth.user_id_from_token(result["token"]) == row["id"]


async def test_login_wrong_password(stub, pool):
    stub(users, "get_user_by_email", _user_row())
    with pytest.raises(Unauthorized, match="Wrong email or password"):
        await auth.login(pool, "cat@example.com", "wrong-password")


async def test_login_unknown_email_gives_same_error(stub, pool):
    stub(users, "get_user_by_email", None)
    with pytest.raises(Unauthorized, match="Wrong email or password"):
        await auth.login(pool, "nobody@example.com", "hunter22!")
