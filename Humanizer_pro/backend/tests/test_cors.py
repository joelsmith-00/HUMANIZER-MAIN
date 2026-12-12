from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.testclient import TestClient

import main


ORIGIN_REGEX = (
    r"https://frontend-seven-dusky-67\.vercel\.app"
    r"|https://frontend(-[a-z0-9-]+)?-js96292006-5401s-projects\.vercel\.app"
)


def cors_client(monkeypatch, allowed_origins="", origin_regex=ORIGIN_REGEX):
    monkeypatch.setenv("ALLOWED_ORIGINS", allowed_origins)
    monkeypatch.setenv("ALLOWED_ORIGIN_REGEX", origin_regex)
    app = FastAPI()
    app.add_middleware(
        CORSMiddleware,
        **main.cors_settings(),
        allow_methods=["*"],
        allow_headers=["*"],
    )

    @app.get("/api/billing/config")
    def billing_config():
        return {"enabled": True}

    return TestClient(app)


def preflight(client, origin):
    return client.options(
        "/api/billing/config",
        headers={
            "Origin": origin,
            "Access-Control-Request-Method": "GET",
        },
    )


def test_vercel_origins_are_allowed(monkeypatch):
    client = cors_client(monkeypatch)
    origins = (
        "https://frontend-seven-dusky-67.vercel.app",
        "https://frontend-git-main-js96292006-5401s-projects.vercel.app",
        "https://frontend-abc123xyz-js96292006-5401s-projects.vercel.app",
    )
    for origin in origins:
        assert preflight(client, origin).status_code == 200


def test_non_matching_origins_are_rejected(monkeypatch):
    client = cors_client(monkeypatch)
    for origin in (
        "https://evil-site.vercel.app",
        "https://frontend-seven-dusky-67.vercel.app.evil.com",
    ):
        assert preflight(client, origin).status_code == 400


def test_allowed_origins_are_normalized(monkeypatch):
    client = cors_client(
        monkeypatch,
        allowed_origins='"https://a.vercel.app/" , https://b.vercel.app',
        origin_regex="",
    )
    assert preflight(client, "https://a.vercel.app").status_code == 200
    assert preflight(client, "https://b.vercel.app").status_code == 200
