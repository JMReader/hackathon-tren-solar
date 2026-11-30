"""Issue #50: conectar y publicar en LinkedIn/X sobre Auth real (Bearer JWT).

El flujo entero corre con `usr_<sub>` (user.id de Supabase, PR #54), sin
sesiones anónimas: el callback OAuth ata la conexión al owner que inició el
flujo (el `state` lleva el owner, el callback no trae credenciales), publicar
exige confirmación + revisión vigente + Idempotency-Key, y cada red tiene su
propio estado/error/reintento.
"""

from __future__ import annotations

import json
from urllib.parse import parse_qs, urlsplit

import httpx2
import pytest
from fastapi.testclient import TestClient

from app.llm.fake import FakeLLM
from app.main import Services, create_app
from app.stt.fake import FakeTranscriber
from app.style_reader import FakeStyleReader
from social.crypto import TokenCipher
from social.linkedin import LinkedInConfig
from social.settings import Settings as SocialSettings
from social.x import XConfig
from tests.conftest import PNG_BYTES, approve, complete_onboarding, create_text, gen_drafts, upload_photo
from tests.test_auth import SECRET, USER_A, USER_B, bearer, make_token
from tests.test_social_integration import FakeLinkedIn

TOKEN_KEY = TokenCipher.generate_key()
X_SCOPES = "media.write offline.access tweet.read tweet.write users.read"
SOCIAL = SocialSettings(
    token_key=TOKEN_KEY,
    web_base_url="http://web.test",
    linkedin=LinkedInConfig("cid", "secret", "http://localhost:8000/api/v1/social/linkedin/callback"),
    x=XConfig("x-cid", "x-secret", "http://localhost:8000/api/v1/social/x/callback"),
)


class FakeX:
    """Adapter simulado de la API de X (OAuth + media + tweets)."""

    def __init__(self) -> None:
        self.expires_in = 7200
        self.refresh_error: int | None = None
        self.tweet_status = 201
        self.refresh_calls = 0
        self.tweets: list[dict] = []
        self.tweet_auth: str | None = None
        self.uploads: list[bytes] = []

    def __call__(self, request: httpx2.Request) -> httpx2.Response:
        path = request.url.path
        if path == "/2/oauth2/token":
            form = parse_qs(request.content.decode())
            if form.get("grant_type") == ["refresh_token"]:
                self.refresh_calls += 1
                if self.refresh_error:
                    return httpx2.Response(self.refresh_error, json={"error": "invalid_grant"})
                return httpx2.Response(
                    200,
                    json={
                        "access_token": "tok-x-fresh",
                        "refresh_token": "ref-x-2",
                        "expires_in": 7200,
                        "scope": X_SCOPES,
                    },
                )
            return httpx2.Response(
                200,
                json={
                    "access_token": "tok-x-1",
                    "refresh_token": "ref-x-1",
                    "expires_in": self.expires_in,
                    "scope": X_SCOPES,
                },
            )
        if path == "/2/users/me":
            return httpx2.Response(200, json={"data": {"id": "xu-1", "name": "Mayko", "username": "mayko2003"}})
        if path == "/2/media/upload":
            self.uploads.append(request.content)
            return httpx2.Response(200, json={"data": {"id": "mx-1"}})
        if path == "/2/media/metadata":
            return httpx2.Response(200, json={"data": {"id": "mx-1"}})
        if path == "/2/tweets":
            self.tweet_auth = request.headers.get("authorization")
            if self.tweet_status != 201:
                return httpx2.Response(self.tweet_status, json={"title": "X API error"})
            self.tweets.append(json.loads(request.content))
            return httpx2.Response(201, json={"data": {"id": f"tw-{len(self.tweets)}"}})
        return httpx2.Response(404)


@pytest.fixture
def linkedin() -> FakeLinkedIn:
    return FakeLinkedIn()


@pytest.fixture
def x() -> FakeX:
    return FakeX()


@pytest.fixture
def supa(settings, linkedin, x) -> TestClient:
    """App en modo supabase (sólo Bearer JWT) con providers sociales simulados."""
    settings.supabase_jwt_secret = SECRET
    settings.supabase_url = "https://proyecto-test.supabase.co"
    settings.auth_mode = "supabase"

    def route(request: httpx2.Request) -> httpx2.Response:
        if request.url.host == "api.x.com":
            return x(request)
        return linkedin(request)

    services = Services(
        settings,
        llm=FakeLLM(),
        transcriber=FakeTranscriber(),
        style_reader=FakeStyleReader(),
        social_settings=SOCIAL,
        social_http=httpx2.Client(transport=httpx2.MockTransport(route)),
    )
    return TestClient(create_app(services), follow_redirects=False)


def user_a() -> dict[str, str]:
    return bearer(make_token(USER_A))


def user_b() -> dict[str, str]:
    return bearer(make_token(USER_B))


def connect(client: TestClient, auth: dict, platform: str) -> None:
    """1 clic: start + callback. El callback no lleva credenciales: el `state`
    ata la conexión al owner que inició el flujo."""
    start = client.post(
        f"/api/v1/social/{platform}/connection",
        headers=auth,
        json={"return_to": "/app/crear/ach_1/publicar"},
    )
    assert start.status_code == 200, start.text
    callback = client.get(
        f"/api/v1/social/{platform}/callback",
        params={"state": start.json()["state"], "code": "code-1"},
    )
    assert callback.status_code == 302, callback.text
    location = urlsplit(callback.headers["location"])
    assert (location.netloc, location.path) == ("web.test", "/app/crear/ach_1/publicar")
    assert parse_qs(location.query)["connected"] == [platform]


def drafts_with_photo(client: TestClient, auth: dict) -> dict[str, dict]:
    complete_onboarding(client, auth)
    achievement = approve(client, auth, create_text(client, auth, photo_id=upload_photo(client, auth, "Pantallas")))
    return {d["platform"]: d for d in gen_drafts(client, auth, achievement)["drafts"]}


def publish(client: TestClient, auth: dict, draft: dict, key: str = "key-00000001", **body):
    payload = {"draft_revision": draft["revision"], "confirm_publish": True, **body}
    return client.post(
        f"/api/v1/drafts/{draft['id']}/publications",
        headers={**auth, "Idempotency-Key": key},
        json=payload,
    )


def test_endpoints_sociales_exigen_bearer(supa):
    for path in ("/api/v1/social/linkedin/connection", "/api/v1/social/x/connection"):
        resp = supa.get(path)
        assert (resp.status_code, resp.json()["error"]["code"]) == (401, "auth_required")
        # Una sesión anónima no abre la cuenta de nadie.
        resp = supa.get(path, headers={"X-Session-Id": "ses_cualquiera"})
        assert resp.status_code == 401
    resp = supa.post(
        "/api/v1/drafts/drf_1/publications",
        json={"draft_revision": 1, "confirm_publish": True},
        headers={"Idempotency-Key": "key-00000001"},
    )
    assert resp.status_code == 401


def test_linkedin_conecta_y_publica_con_usr_sub(supa, linkedin):
    auth = user_a()
    assert supa.get("/api/v1/social/linkedin/connection", headers=auth).json()["status"] == "disconnected"

    connect(supa, auth, "linkedin")
    status = supa.get("/api/v1/social/linkedin/connection", headers=auth).json()
    assert (status["status"], status["account_handle"]) == ("connected", "Mayko")

    draft = drafts_with_photo(supa, auth)["linkedin"]
    first = publish(supa, auth, draft)
    assert first.status_code == 200, first.text
    assert first.json()["external_url"] == "https://www.linkedin.com/feed/update/urn:li:share:1/"
    assert len(linkedin.posts) == 1 and len(linkedin.uploads) == 1
    assert linkedin.uploads[0] == PNG_BYTES

    replay = publish(supa, auth, draft)
    assert (replay.status_code, replay.headers["idempotent-replayed"]) == (200, "true")
    assert replay.json()["id"] == first.json()["id"] and len(linkedin.posts) == 1


def test_x_conecta_y_publica_con_foto(supa, x):
    auth = user_a()
    connect(supa, auth, "x")
    status = supa.get("/api/v1/social/x/connection", headers=auth).json()
    assert (status["status"], status["account_handle"]) == ("connected", "@mayko2003")

    draft = drafts_with_photo(supa, auth)["x"]
    resp = publish(supa, auth, draft)
    assert resp.status_code == 200, resp.text
    assert resp.json()["external_url"] == "https://x.com/mayko2003/status/tw-1"
    assert x.tweets == [{"text": draft["body"], "media": {"media_ids": ["mx-1"]}}]
    assert len(x.uploads) == 1 and b"media_category" in x.uploads[0]


def test_conexion_queda_atada_al_owner_que_inicio_el_oauth(supa):
    auth_a, auth_b = user_a(), user_b()
    connect(supa, auth_a, "linkedin")

    status_b = supa.get("/api/v1/social/linkedin/connection", headers=auth_b).json()
    assert status_b["status"] == "disconnected"

    draft_a = drafts_with_photo(supa, auth_a)["linkedin"]
    robado = publish(supa, auth_b, draft_a, key="key-intruder-01")
    assert (robado.status_code, robado.json()["error"]["code"]) == (404, "DRAFT_NOT_FOUND")

    publication = publish(supa, auth_a, draft_a).json()
    assert supa.get(f"/api/v1/publications/{publication['id']}", headers=auth_b).status_code == 404
    assert supa.get(f"/api/v1/drafts/{draft_a['id']}/publications", headers=auth_b).status_code == 404


def test_publicar_exige_confirmacion_y_revision_vigente(supa):
    auth = user_a()
    connect(supa, auth, "linkedin")
    draft = drafts_with_photo(supa, auth)["linkedin"]

    sin_confirmar = publish(supa, auth, draft, confirm_publish=False)
    assert (sin_confirmar.status_code, sin_confirmar.json()["error"]["code"]) == (400, "CONFIRMATION_REQUIRED")

    vieja = publish(supa, auth, draft, draft_revision=draft["revision"] + 9)
    assert (vieja.status_code, vieja.json()["error"]["code"]) == (409, "REVISION_CONFLICT")

    sin_clave = supa.post(
        f"/api/v1/drafts/{draft['id']}/publications",
        headers=auth,
        json={"draft_revision": draft["revision"], "confirm_publish": True},
    )
    assert (sin_clave.status_code, sin_clave.json()["error"]["code"]) == (400, "IDEMPOTENCY_KEY_REQUIRED")


def test_x_refresca_el_token_vencido_antes_de_publicar(supa, x):
    auth = user_a()
    x.expires_in = 60  # queda dentro del margen de refresh al guardarse
    connect(supa, auth, "x")

    status = supa.get("/api/v1/social/x/connection", headers=auth).json()
    assert (status["status"], x.refresh_calls) == ("connected", 1)

    draft = drafts_with_photo(supa, auth)["x"]
    resp = publish(supa, auth, draft)
    assert resp.status_code == 200, resp.text
    assert x.tweet_auth == "Bearer tok-x-fresh"


def test_x_vencida_sin_refresh_valido_explica_reconexion(supa, x):
    auth = user_a()
    x.expires_in = -60  # ya vencido al guardarse
    x.refresh_error = 400  # el refresh también falla → sesión de X vencida de verdad
    connect(supa, auth, "x")

    status = supa.get("/api/v1/social/x/connection", headers=auth).json()
    assert status["status"] == "expired" and "venció" in status["reason"]

    draft = drafts_with_photo(supa, auth)["x"]
    resp = publish(supa, auth, draft)
    assert (resp.status_code, resp.json()["error"]["code"]) == (409, "CONNECTION_REQUIRED")
    assert resp.json()["connection"]["status"] == "expired"
    assert x.tweets == []


def test_resultado_unknown_se_concilia_y_permite_reintento_seguro(supa, x):
    auth = user_a()
    connect(supa, auth, "x")
    draft = drafts_with_photo(supa, auth)["x"]

    x.tweet_status = 503
    first = publish(supa, auth, draft)
    assert first.status_code == 202, first.text
    publication = first.json()
    assert (publication["status"], publication["error"]["code"]) == ("unknown", "PROVIDER_ERROR_AFTER_SEND")

    # Mientras está incierto no se dispara otro envío (evita duplicar).
    blocked = publish(supa, auth, draft, key="key-00000002")
    assert (blocked.status_code, blocked.json()["error"]["code"]) == (409, "RECONCILIATION_REQUIRED")
    assert x.tweets == []

    # La persona confirma que no salió → reintento habilitado.
    resolved = supa.post(
        f"/api/v1/publications/{publication['id']}/resolution",
        headers=auth,
        json={"outcome": "not_published"},
    )
    assert resolved.json()["status"] == "failed"

    x.tweet_status = 201
    retried = publish(supa, auth, draft, key="key-00000002")
    assert retried.status_code == 200 and retried.json()["status"] == "succeeded"
    assert len(x.tweets) == 1


def test_cada_red_publica_y_falla_por_su_lado(supa, linkedin, x):
    """1 clic para ambas: cada llamada lleva su propia Idempotency-Key y una
    red puede fallar sin arrastrar a la otra."""
    auth = user_a()
    connect(supa, auth, "linkedin")
    connect(supa, auth, "x")
    drafts = drafts_with_photo(supa, auth)
    x.tweet_status = 429  # rate limited: retryable, LinkedIn igual sale

    li = publish(supa, auth, drafts["linkedin"], key="li-key-000001")
    xx = publish(supa, auth, drafts["x"], key="x-key-0000001")
    assert (li.status_code, li.json()["status"]) == (200, "succeeded")
    assert (xx.status_code, xx.json()["status"], xx.json()["error"]["code"]) == (200, "failed", "RATE_LIMITED")
    assert xx.json()["error"]["retryable"] is True

    x.tweet_status = 201
    retried = publish(supa, auth, drafts["x"], key="x-key-0000002")
    assert retried.json()["status"] == "succeeded"
    assert len(linkedin.posts) == 1 and len(x.tweets) == 1
