"""Verificación de access tokens de Supabase Auth (Issue #48).

Soporta los dos esquemas de firma vigentes:

- HS256 con `SUPABASE_JWT_SECRET` (proyectos legacy: Settings → API → JWT Secret).
- Claves asimétricas (ES256/RS256/EdDSA) vía JWKS publicado en
  `{SUPABASE_URL}/auth/v1/.well-known/jwks.json` (signing keys nuevas).

Los tokens válidos traen `aud="authenticated"`, `iss="{SUPABASE_URL}/auth/v1"`
y `sub` = `auth.users.id` (UUID) — ese `sub` es el `owner_id` persistente.
"""

from __future__ import annotations

import jwt
from jwt import PyJWKClient, PyJWKSet

from .errors import ApiError

ALLOWED_ALGS = ["HS256", "ES256", "RS256", "EdDSA"]
SUPABASE_AUDIENCE = "authenticated"


def _unauthorized(code: str, message: str) -> ApiError:
    return ApiError(401, code, message)


class SupabaseJWTVerifier:
    """Verifica `Authorization: Bearer <jwt>` de Supabase Auth.

    `jwks` permite inyectar el documento JWKS en tests; en producción se
    descarga y cachea con `PyJWKClient` (cache propio de PyJWT).
    """

    def __init__(
        self,
        jwt_secret: str | None = None,
        supabase_url: str | None = None,
        jwks: dict | None = None,
        leeway_seconds: int = 30,
    ):
        self._jwt_secret = jwt_secret
        self._issuer = (
            f"{supabase_url.rstrip('/')}/auth/v1" if supabase_url else None
        )
        self._leeway = leeway_seconds
        self._jwks = (
            PyJWKSet.from_dict(jwks) if jwks and jwks.get("keys") else None
        )
        self._jwks_client = (
            PyJWKClient(f"{self._issuer}/.well-known/jwks.json")
            if self._jwks is None and self._issuer
            else None
        )

    @property
    def configured(self) -> bool:
        return bool(self._jwt_secret or self._jwks or self._jwks_client)

    def verify(self, token: str) -> dict:
        """Devuelve los claims del access token o levanta ApiError 401/503."""
        try:
            header = jwt.get_unverified_header(token)
        except jwt.PyJWTError as e:
            raise _unauthorized("token_invalid", "El token no es un JWT válido.") from e

        alg = header.get("alg")
        key: object | None = None
        if alg == "HS256" and self._jwt_secret:
            key = self._jwt_secret
        else:
            key = self._jwk_key(token, header)

        if key is None:
            raise _unauthorized(
                "token_invalid",
                f"El token usa algoritmo '{alg}' sin una clave configurada para verificarlo.",
            )

        try:
            claims = jwt.decode(
                token,
                key=key,  # type: ignore[arg-type]
                algorithms=ALLOWED_ALGS,
                audience=SUPABASE_AUDIENCE,
                issuer=self._issuer,
                leeway=self._leeway,
                options={"verify_iss": self._issuer is not None, "require": ["exp", "sub"]},
            )
        except jwt.ExpiredSignatureError as e:
            raise _unauthorized(
                "token_expired", "El token expiró; refrescá la sesión."
            ) from e
        except jwt.PyJWTError as e:
            raise _unauthorized(
                "token_invalid", f"Token rechazado: {e.__class__.__name__}."
            ) from e

        sub = claims.get("sub")
        if not isinstance(sub, str) or not sub:
            raise _unauthorized("token_invalid", "El token no trae `sub` (user.id).")
        return claims

    def _jwk_key(self, token: str, header: dict) -> object | None:
        if self._jwks is not None:
            kid = header.get("kid")
            for jwk in self._jwks.keys:
                if jwk.key_id == kid:
                    return jwk.key
            return None
        if self._jwks_client is not None:
            try:
                return self._jwks_client.get_signing_key_from_jwt(token).key
            except jwt.PyJWKClientConnectionError as e:
                raise ApiError(
                    503,
                    "auth_jwks_unavailable",
                    "No pudimos verificar el token (JWKS inalcanzable). Reintentá.",
                    retryable=True,
                ) from e
            except (jwt.PyJWKClientError, jwt.PyJWKError, ValueError) as e:
                raise _unauthorized(
                    "token_invalid", "La clave de firma del token no está en el JWKS."
                ) from e
        return None
