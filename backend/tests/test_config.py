"""Regression tests for Settings environment variable parsing."""

from __future__ import annotations

import pytest

from quantcheck.config import Settings


@pytest.mark.parametrize(
    ("raw_value", "expected"),
    [
        ("http://localhost:3000,http://localhost", ["http://localhost:3000", "http://localhost"]),
        ('["http://a.example", "https://b.example"]', ["http://a.example", "https://b.example"]),
        ("  http://only.example  , ", ["http://only.example"]),
        ("", []),
    ],
)
def test_cors_origins_env_parsing(
    monkeypatch: pytest.MonkeyPatch, raw_value: str, expected: list[str]
) -> None:
    monkeypatch.setenv("CORS_ORIGINS", raw_value)
    cfg = Settings(_env_file=None)
    assert expected == cfg.CORS_ORIGINS
