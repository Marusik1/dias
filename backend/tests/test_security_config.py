import importlib

from app import config as config_module


def test_parse_cors_origins_trims_empty_values_and_trailing_slashes():
    assert config_module.parse_cors_origins(" https://front.example.com/ , ,https://admin.example.com ") == [
        "https://front.example.com",
        "https://admin.example.com",
    ]


def test_allow_admin_header_is_disabled_by_default(monkeypatch):
    monkeypatch.delenv("ALLOW_ADMIN_HEADER", raising=False)

    reloaded = importlib.reload(config_module)

    assert reloaded.settings.allow_admin_header is False
