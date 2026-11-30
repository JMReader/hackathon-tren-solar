"""Issue #48: Supabase Auth — Bearer JWT como identidad, ownership estricto
entre usuarios y bloqueo del modo dev cuando Supabase está configurado."""

from __future__ import annotations

import json
import time
import uuid

import jwt
import pytest
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import ec
from fastapi.testclient import TestClient
from jwt.algorithms import ECAlgorithm

from app.auth import SupabaseJWTVerifier
from app.config import Settings
from app.llm.fake import FakeLLM
from app.main import Services, create_app
from app.stt.fake import FakeTranscriber
from app.style_reader import FakeStyleReader

from tests.conftest import complete_onboarding, create_text, gen_drafts, approve

SECRET = "test-jwt-secret-for-hackathon-tren-solar-64b"
ISSUER = "https://proyecto-test.supabase.co/auth/v1"
USER_A = str(uuid.uuid4())
USER_B = str(uuid.uuid4())


def make_token(sub: str = USER_A, secret: str = SECRET, *,
               algorithm: str = "HS256", headers: dict | None = None,
               exp_offset: int = 3600, aud: str = "authenticated",
               iss: str | None = ISSUER, **extra) -> str:
    now = int(time.time())
    payload = {
        "sub": sub,
        "aud": aud,
        "iat": now,
        "exp": now + exp_offset,
        "role": "authenticated",
        **extra,
    }
    if iss is not None:
        payload["iss"] = iss
    return jwt.encode(payload, secret, algorithm=algorithm, headers=headers)


def bearer(token: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {token}"}


def _settings(tmp_path, **kw) -> Settings:
    return Settings(
        db_path=tmp_path / "app.db",
        media_dir=tmp_path / "media",
        llm_provider="fake",
        stt_provider="fake",
        employer_demo=True,
        **kw,
    )


def _client(settings, verifier=None) -> TestClient:
    services = Services(settings, llm=FakeLLM(), transcriber=FakeTranscriber(),
                        style_reader=FakeStyleReader(), verifier=verifier)
    return TestClient(create_app(services))


@pytest.fixture
def supabase_client(tmp_path) -> TestClient:
    settings = _settings(tmp_path, supabase_jwt_secret=SECRET,
                         supabase_url="https://proyecto-test.supabase.co",
                         auth_mode="supabase")
    return _client(settings)


@pytest.fixture
def dev_client(tmp_path) -> TestClient:
    """AUTH_MODE=dev con verificador configurado: conviven Bearer y X-Session-Id."""
    settings = _settings(tmp_path, supabase_jwt_secret=SECRET, auth_mode="dev")
    return _client(settings)


# --- validación del token ---

def test_jwt_valido_crea_owner_persistente(supabase_client):
    token = make_token()
    resp = supabase_client.get("/api/v1/session/profile", headers=bearer(token))
    assert resp.status_code == 200, resp.text
    profile = resp.json()
    assert profile["session_id"] == f"usr_{USER_A}"
    assert profile["onboarding_status"] == "not_started"
    # Idempotente: segundo request devuelve el mismo owner.
    resp = supabase_client.get("/api/v1/session/profile", headers=bearer(token))
    assert resp.status_code == 200
    assert resp.json()["session_id"] == f"usr_{USER_A}"


def test_jwt_nombre_de_google_va_a_display_name(supabase_client):
    token = make_token(user_metadata={"full_name": "Juan Coro", "avatar_url": "x"})
    resp = supabase_client.get("/api/v1/session/profile", headers=bearer(token))
    assert resp.status_code == 200
    assert resp.json()["display_name"] == "Juan Coro"
    assert resp.json()["profession"] is None


def test_owner_sin_perfil_se_reprovisiona(supabase_client):
    """Si la provisión murió entre sesión y perfil, el siguiente request lo crea
    en vez de devolver 404 para siempre."""
    store = supabase_client.app.state.services.sessions.store
    session_id = f"usr_{USER_A}"
    store.save_session(session_id, "2026-01-01T00:00:00+00:00",
                       "2126-01-01T00:00:00+00:00")
    assert store.get_profile(session_id) is None
    token = make_token(user_metadata={"full_name": "Juan Coro"})
    resp = supabase_client.get("/api/v1/session/profile", headers=bearer(token))
    assert resp.status_code == 200, resp.text
    assert resp.json()["session_id"] == session_id
    assert resp.json()["display_name"] == "Juan Coro"


@pytest.mark.parametrize(
    ("env", "expected"),
    [
        ({}, "dev"),
        ({"SUPABASE_URL": "https://x.supabase.co"}, "dev"),
        ({"SUPABASE_JWT_SECRET": "s"}, "supabase"),
        ({"VERCEL_ENV": "production", "SUPABASE_URL": "https://x.supabase.co"}, "supabase"),
        ({"VERCEL_ENV": "production", "AUTH_MODE": "dev"}, "dev"),
        ({"SUPABASE_JWT_SECRET": "s", "AUTH_MODE": "dev"}, "dev"),
        ({"VERCEL_ENV": "preview"}, "dev"),
    ],
)
def test_resolved_auth_mode(env, expected):
    from app.config import Settings

    assert Settings.from_env(env).resolved_auth_mode == expected


def test_sin_credenciales_supabase_mode_rechaza(supabase_client):
    resp = supabase_client.get("/api/v1/session/profile")
    assert resp.status_code == 401
    assert resp.json()["error"]["code"] == "auth_required"
    # X-Session-Id no vale con Supabase Auth configurado.
    resp = supabase_client.get("/api/v1/session/profile",
                               headers={"X-Session-Id": f"usr_{USER_A}"})
    assert resp.status_code == 401


def test_token_firma_invalida_rechazado(supabase_client):
    token = make_token(secret="otro-secreto-distinto-de-64-bytes-xxxxxxx")
    resp = supabase_client.get("/api/v1/session/profile", headers=bearer(token))
    assert resp.status_code == 401
    assert resp.json()["error"]["code"] == "token_invalid"


def test_token_expirado_rechazado(supabase_client):
    token = make_token(exp_offset=-60)
    resp = supabase_client.get("/api/v1/session/profile", headers=bearer(token))
    assert resp.status_code == 401
    assert resp.json()["error"]["code"] == "token_expired"


def test_token_audiencia_equivocada_rechazado(supabase_client):
    token = make_token(aud="service_role")
    resp = supabase_client.get("/api/v1/session/profile", headers=bearer(token))
    assert resp.status_code == 401


def test_token_malformado_rechazado(supabase_client):
    resp = supabase_client.get("/api/v1/session/profile",
                               headers=bearer("esto-no-es-un-jwt"))
    assert resp.status_code == 401


def test_token_sin_sub_rechazado(supabase_client):
    now = int(time.time())
    token = jwt.encode({"aud": "authenticated", "iss": ISSUER,
                        "iat": now, "exp": now + 3600},
                       SECRET, algorithm="HS256")
    resp = supabase_client.get("/api/v1/session/profile", headers=bearer(token))
    assert resp.status_code == 401


def test_jwks_es256_verifica(tmp_path):
    """Signing keys nuevas de Supabase (asimétricas) vía JWKS inyectado."""
    key = ec.generate_private_key(ec.SECP256R1())
    priv_pem = key.private_bytes(
        serialization.Encoding.PEM,
        serialization.PrivateFormat.PKCS8,
        serialization.NoEncryption(),
    )
    jwk = json.loads(ECAlgorithm.to_jwk(key.public_key()))
    jwk["kid"] = "test-signing-key"
    verifier = SupabaseJWTVerifier(jwks={"keys": [jwk]})
    assert verifier.configured

    settings = _settings(tmp_path, auth_mode="supabase")
    client = _client(settings, verifier=verifier)

    token = make_token(secret=priv_pem, algorithm="ES256", iss=None,
                       headers={"kid": "test-signing-key"})
    resp = client.get("/api/v1/session/profile", headers=bearer(token))
    assert resp.status_code == 200, resp.text
    assert resp.json()["session_id"] == f"usr_{USER_A}"

    # kid desconocido → 401
    bad = make_token(secret=priv_pem, algorithm="ES256", iss=None,
                     headers={"kid": "otra-clave"})
    resp = client.get("/api/v1/session/profile", headers=bearer(bad))
    assert resp.status_code == 401


# --- modo dev/tests explícito ---

def test_dev_mode_conviene_bearer_y_x_session(dev_client):
    token = make_token()
    resp = dev_client.get("/api/v1/session/profile", headers=bearer(token))
    assert resp.status_code == 200
    assert resp.json()["session_id"] == f"usr_{USER_A}"

    resp = dev_client.post("/api/v1/session")
    assert resp.status_code == 201
    sid = resp.json()["session_id"]
    resp = dev_client.get("/api/v1/session/profile",
                          headers={"X-Session-Id": sid})
    assert resp.status_code == 200


def test_dev_mode_bearer_invalido_rechazado(dev_client):
    resp = dev_client.get("/api/v1/session/profile",
                          headers=bearer("firma.trucha.invalid"))
    assert resp.status_code == 401


def test_endpoints_dev_bloqueados_en_supabase_mode(supabase_client):
    resp = supabase_client.post("/api/v1/session")
    assert resp.status_code == 403
    resp = supabase_client.post("/api/v1/auth/login",
                                json={"email": "juanmcoro2003@gmail.com",
                                      "password": "Demo1234"})
    assert resp.status_code == 403


# --- ownership estricto entre usuarios ---

@pytest.fixture
def user_a_ready(supabase_client) -> dict[str, str]:
    return complete_onboarding(supabase_client, bearer(make_token(USER_A)))


def test_achievement_ajeno_no_se_ve(supabase_client, user_a_ready):
    a = create_text(supabase_client, user_a_ready)
    other = bearer(make_token(USER_B))

    resp = supabase_client.get(f"/api/v1/achievements/{a['id']}", headers=other)
    assert resp.status_code == 404
    resp = supabase_client.patch(f"/api/v1/achievements/{a['id']}", headers=other,
                                 json={"revision": 1, "facts": []})
    assert resp.status_code == 404

    resp = supabase_client.get("/api/v1/achievements", headers=other)
    assert resp.status_code == 200
    assert resp.json() == []

    # aprobar/generar drafts con cuenta ajena → 404
    resp = supabase_client.post(f"/api/v1/achievements/{a['id']}/approve",
                                headers=other, json={"revision": a["revision"]})
    assert resp.status_code == 404


def test_draft_ajeno_no_se_ve(supabase_client, user_a_ready):
    a = create_text(supabase_client, user_a_ready)
    approved = approve(supabase_client, user_a_ready, a)
    drafts = gen_drafts(supabase_client, user_a_ready, approved)
    draft_id = drafts["drafts"][0]["id"]
    other = bearer(make_token(USER_B))

    resp = supabase_client.get(f"/api/v1/drafts/{draft_id}", headers=other)
    assert resp.status_code == 404
    resp = supabase_client.patch(f"/api/v1/drafts/{draft_id}", headers=other,
                                 json={"revision": 1, "body": "robo"})
    assert resp.status_code == 404


def test_portfolio_ajeno_no_se_ve(supabase_client, user_a_ready):
    # Usuario A sube CV y arma portfolio; B no puede leerlo ni tocarlo.
    import io
    resp = supabase_client.post(
        "/api/v1/session/cv", headers=user_a_ready,
        files={"file": ("cv.pdf", io.BytesIO(b"%PDF-1.4 test"), "application/pdf")})
    assert resp.status_code == 201, resp.text
    a = create_text(supabase_client, user_a_ready)
    approved = approve(supabase_client, user_a_ready, a)
    resp = supabase_client.post(
        "/api/v1/portfolios", headers=user_a_ready,
        json={"display_name": "Usuario A",
              "items": [{"achievement_id": approved["id"], "title": "Mi logro"}],
              "template_id": "esencial", "palette_id": "azul-salina"})
    assert resp.status_code == 201, resp.text
    pf = resp.json()
    other = bearer(make_token(USER_B))

    resp = supabase_client.get(f"/api/v1/portfolios/{pf['id']}", headers=other)
    assert resp.status_code == 404
    resp = supabase_client.patch(f"/api/v1/portfolios/{pf['id']}", headers=other,
                                 json={"revision": 1, "display_name": "Robado"})
    assert resp.status_code == 404
    resp = supabase_client.get("/api/v1/portfolios/current", headers=other)
    assert resp.status_code == 404


def test_perfil_ajeno_invisible(supabase_client, user_a_ready):
    """El perfil de otro usuario no es accesible: cada uno ve sólo el suyo."""
    other = bearer(make_token(USER_B))
    resp = supabase_client.get("/api/v1/session/profile", headers=other)
    assert resp.status_code == 200
    assert resp.json()["session_id"] == f"usr_{USER_B}"
    assert resp.json()["onboarding_status"] == "not_started"


def test_token_sin_exp_se_rechaza(supabase_client):
    import jwt as pyjwt

    token = pyjwt.encode({"sub": USER_A, "aud": "authenticated", "iss": ISSUER, "role": "authenticated"},
                         SECRET, algorithm="HS256")
    resp = supabase_client.get("/api/v1/session/profile", headers=bearer(token))
    assert resp.status_code == 401
