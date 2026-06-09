import importlib

import pytest

from app import config as config_module


@pytest.fixture(autouse=True)
def reload_config_after_test(monkeypatch):
    yield
    monkeypatch.setenv("APP_ENV", "development")
    monkeypatch.setenv("CORS_ORIGINS", "http://localhost:5173")
    monkeypatch.setenv("ADMIN_PASSWORD", "admin")
    monkeypatch.setenv("DEFAULT_USER_PASSWORD", "change-me")
    importlib.reload(config_module)


def test_parse_cors_origins_trims_empty_values_and_trailing_slashes():
    assert config_module.parse_cors_origins(" https://front.example.com/ , ,https://admin.example.com ") == [
        "https://front.example.com",
        "https://admin.example.com",
    ]


def test_allow_admin_header_is_disabled_by_default(monkeypatch):
    monkeypatch.delenv("ALLOW_ADMIN_HEADER", raising=False)

    reloaded = importlib.reload(config_module)

    assert reloaded.settings.allow_admin_header is False


def test_production_rejects_wildcard_cors(monkeypatch):
    monkeypatch.setenv("APP_ENV", "production")
    monkeypatch.setenv("CORS_ORIGINS", "*")
    monkeypatch.setenv("ADMIN_PASSWORD", "safe-admin-password")
    monkeypatch.setenv("DEFAULT_USER_PASSWORD", "safe-user-password")

    with pytest.raises(RuntimeError, match="CORS_ORIGINS"):
        importlib.reload(config_module)


def test_production_rejects_default_admin_password(monkeypatch):
    monkeypatch.setenv("APP_ENV", "production")
    monkeypatch.setenv("CORS_ORIGINS", "https://front.example.com")
    monkeypatch.setenv("ADMIN_PASSWORD", "admin")
    monkeypatch.setenv("DEFAULT_USER_PASSWORD", "safe-user-password")

    with pytest.raises(RuntimeError, match="ADMIN_PASSWORD"):
        importlib.reload(config_module)


def test_production_rejects_default_user_password(monkeypatch):
    monkeypatch.setenv("APP_ENV", "production")
    monkeypatch.setenv("CORS_ORIGINS", "https://front.example.com")
    monkeypatch.setenv("ADMIN_PASSWORD", "safe-admin-password")
    monkeypatch.setenv("DEFAULT_USER_PASSWORD", "change-me")

    with pytest.raises(RuntimeError, match="DEFAULT_USER_PASSWORD"):
        importlib.reload(config_module)
