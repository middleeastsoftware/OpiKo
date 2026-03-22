"""Tests for PgCredentialRepo encryption logic."""

from __future__ import annotations

from cryptography.fernet import Fernet

from opiko.ingest.repositories.pg_credential import CredentialRecord, PgCredentialRepo


class TestEncryptionRoundtrip:
    def test_encrypt_decrypt(self) -> None:
        key = Fernet.generate_key().decode("utf-8")
        repo = PgCredentialRepo.__new__(PgCredentialRepo)
        repo._fernet = Fernet(key.encode("utf-8"))

        raw = "sk-test-api-key-12345"
        encrypted = repo._encrypt(raw)
        assert encrypted != raw
        assert repo._decrypt(encrypted) == raw

    def test_different_keys_fail(self) -> None:
        key1 = Fernet.generate_key().decode("utf-8")
        key2 = Fernet.generate_key().decode("utf-8")

        repo1 = PgCredentialRepo.__new__(PgCredentialRepo)
        repo1._fernet = Fernet(key1.encode("utf-8"))

        repo2 = PgCredentialRepo.__new__(PgCredentialRepo)
        repo2._fernet = Fernet(key2.encode("utf-8"))

        encrypted = repo1._encrypt("secret")
        try:
            repo2._decrypt(encrypted)
            assert False, "Should have raised"  # noqa: B011
        except Exception:
            pass

    def test_encrypt_empty_string(self) -> None:
        key = Fernet.generate_key().decode("utf-8")
        repo = PgCredentialRepo.__new__(PgCredentialRepo)
        repo._fernet = Fernet(key.encode("utf-8"))

        encrypted = repo._encrypt("")
        assert repo._decrypt(encrypted) == ""


class TestCredentialRecord:
    def test_basic_instantiation(self) -> None:
        record = CredentialRecord(api_key="sk-test")
        assert record.api_key == "sk-test"
        assert record.base_url is None

    def test_with_base_url(self) -> None:
        record = CredentialRecord(
            api_key="sk-test",
            base_url="https://proxy.example.com/v1",
        )
        assert record.api_key == "sk-test"
        assert record.base_url == "https://proxy.example.com/v1"

    def test_frozen(self) -> None:
        record = CredentialRecord(api_key="sk-test")
        try:
            record.api_key = "changed"  # type: ignore[misc]
            assert False, "Should have raised"  # noqa: B011
        except AttributeError:
            pass
