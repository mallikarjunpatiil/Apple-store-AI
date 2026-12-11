import time
import uuid

from backend.app.auth import (
    create_access_token,
    decode_access_token,
    hash_password,
    verify_password,
)


def test_password_hashing_and_verification():
    hashed = hash_password("SecretApple123!")
    assert hashed.startswith("pbkdf2_sha256$")
    assert verify_password("SecretApple123!", hashed) is True
    assert verify_password("WrongPassword", hashed) is False
    assert verify_password("SecretApple123!", "invalid_format") is False
    assert verify_password("SecretApple123!", None) is False


def test_access_token_roundtrip_and_tamper_detection():
    uid = uuid.uuid4()
    token = create_access_token(uid, "steve@apple.com")
    payload = decode_access_token(token)
    assert payload is not None
    assert payload["sub"] == str(uid)
    assert payload["email"] == "steve@apple.com"
    assert payload["exp"] > int(time.time())

    # Tampered token must fail verification
    tampered = token[:-4] + "dead"
    assert decode_access_token(tampered) is None
