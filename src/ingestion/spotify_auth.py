"""One-time interactive OAuth 2.0 helper to generate a Spotify Refresh Token."""

from __future__ import annotations

import base64
import secrets
import webbrowser
from http.server import BaseHTTPRequestHandler, HTTPServer
from urllib.parse import parse_qs, urlencode, urlparse

import httpx

from src.ingestion.spotify_client import SPOTIFY_API_BASE_URL, SPOTIFY_TOKEN_URL

SPOTIFY_AUTHORIZE_URL = "https://accounts.spotify.com/authorize"
REQUIRED_SCOPES = "user-read-recently-played user-read-private"


def run_interactive_oauth(
    client_id: str,
    client_secret: str,
    redirect_uri: str = "http://127.0.0.1:8888/callback",
) -> tuple[str, str]:
    """Launch loopback OAuth 2.0 flow and return (refresh_token, spotify_user_id)."""
    parsed = urlparse(redirect_uri)
    host = parsed.hostname or "127.0.0.1"
    port = parsed.port or 8888
    expected_path = parsed.path or "/callback"
    state = secrets.token_urlsafe(16)

    auth_params = urlencode(
        {
            "client_id": client_id,
            "response_type": "code",
            "redirect_uri": redirect_uri,
            "scope": REQUIRED_SCOPES,
            "state": state,
            "show_dialog": "true",
        }
    )
    auth_url = f"{SPOTIFY_AUTHORIZE_URL}?{auth_params}"

    captured: dict[str, str | None] = {"code": None, "error": None, "state": None}

    class _CallbackHandler(BaseHTTPRequestHandler):
        def do_GET(self) -> None:
            req = urlparse(self.path)
            if req.path != expected_path:
                self.send_response(404)
                self.end_headers()
                return

            qs = parse_qs(req.query)
            captured["code"] = (qs.get("code") or [None])[0]
            captured["error"] = (qs.get("error") or [None])[0]
            captured["state"] = (qs.get("state") or [None])[0]

            self.send_response(200)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.end_headers()
            self.wfile.write(
                b"<html><body style='font-family:sans-serif;padding:40px'>"
                b"<h2>Spotify autorizado!</h2>"
                b"<p>Pode fechar esta aba e voltar ao terminal.</p>"
                b"</body></html>"
            )

        def log_message(self, format: str, *args: object) -> None:
            return

    server = HTTPServer((host, port), _CallbackHandler)
    print(f"\nAbrindo navegador para autorizar o Spotify...\nURL: {auth_url}\n")
    print(f"Aguardando callback em {redirect_uri} ...")
    webbrowser.open(auth_url)

    try:
        while captured["code"] is None and captured["error"] is None:
            server.handle_request()
    finally:
        server.server_close()

    if captured["error"]:
        raise RuntimeError(f"Autorização negada pelo Spotify: {captured['error']}")
    if captured["state"] != state:
        raise RuntimeError("Falha de validação OAuth (state divergente).")

    raw_creds = f"{client_id}:{client_secret}".encode()
    encoded_creds = base64.b64encode(raw_creds).decode("ascii")

    with httpx.Client(timeout=30.0) as http:
        token_resp = http.post(
            SPOTIFY_TOKEN_URL,
            data={
                "grant_type": "authorization_code",
                "code": captured["code"],
                "redirect_uri": redirect_uri,
            },
            headers={
                "Authorization": f"Basic {encoded_creds}",
                "Content-Type": "application/x-www-form-urlencoded",
            },
        )
        token_resp.raise_for_status()
        tokens = token_resp.json()

        refresh_token = str(tokens.get("refresh_token") or "")
        access_token = str(tokens["access_token"])
        if not refresh_token:
            raise RuntimeError("Spotify não retornou refresh_token.")

        me_resp = http.get(
            f"{SPOTIFY_API_BASE_URL}/me",
            headers={"Authorization": f"Bearer {access_token}"},
        )
        me_resp.raise_for_status()
        user_id = str(me_resp.json().get("id") or "spotify_user")

    return refresh_token, user_id
