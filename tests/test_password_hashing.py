import pytest

from src.core.security import get_password_hash, verify_password


@pytest.mark.asyncio
async def test_passlib_bcrypt_hash_and_verify():
    """
    Ensure that password hashing and verification using passlib's bcrypt backend works.

    This indirectly verifies that the bcrypt dependency version is compatible with passlib,
    avoiding the "AttributeError: module 'bcrypt' has no attribute '__about__'" warning
    that occurs with bcrypt>=4.x.
    """
    password = "S3cret!234"
    hashed = get_password_hash(password)

    # Hash should be non-empty and look like a standard bcrypt hash
    assert isinstance(hashed, str) and len(hashed) > 0
    assert hashed.startswith("$2b$") or hashed.startswith("$2a$") or hashed.startswith("$2y$")

    # Correct password verifies
    assert verify_password(password, hashed) is True

    # Incorrect password does not verify
    assert verify_password("wrong-password", hashed) is False
