from __future__ import annotations

import tempfile
from pathlib import Path

import httpx

from .errors import ApiError, bad_request
from .media_validation import VIDEO_MIME, check_video_size


class SupabaseMediaBackend:
    """Supabase Storage privado (bucket `media`) para fotos, videos, audio y CV.

    `local_path()` materializa el objeto en /tmp sólo cuando el código lo pide
    (LinkedIn image upload, Whisper sobre audio, etc.): el archivo en Supabase
    sigue siendo privado. Solo se firman URLs para el dueño del video.
    """

    def __init__(self, supabase_url: str, service_key: str, bucket: str = "media"):
        self.url = supabase_url.rstrip("/")
        self.key = service_key
        self.bucket = bucket
        self._cache = Path(tempfile.gettempdir()) / "ts-media-cache"
        self._cache.mkdir(parents=True, exist_ok=True)
        self._http = httpx.Client(timeout=60)

    def _headers(self, mime: str | None = None) -> dict[str, str]:
        h = {"Authorization": f"Bearer {self.key}", "apikey": self.key}
        if mime:
            h["Content-Type"] = mime
        return h

    def signed_url(self, key: str, *, upload: bool = False) -> str:
        path = "object/upload/sign" if upload else "object/sign"
        try:
            response = self._http.post(
                f"{self.url}/storage/v1/{path}/{self.bucket}/{key}",
                headers=self._headers(), json={} if upload else {"expiresIn": 300},
            )
            response.raise_for_status()
            relative = response.json()["url" if upload else "signedURL"]
            return f"{self.url}/storage/v1{relative}"
        except (httpx.HTTPError, ValueError, KeyError, TypeError) as exc:
            raise ApiError(502, "storage_unavailable", "No se pudo acceder al video.", True) from exc

    def read_video(self, key: str) -> bytes | None:
        """Validar el objeto real sin confiar en el tamaño declarado por el cliente."""
        try:
            with self._http.stream(
                "GET", f"{self.url}/storage/v1/object/authenticated/{self.bucket}/{key}",
                headers=self._headers(),
            ) as response:
                if response.status_code in (400, 404):
                    return None
                response.raise_for_status()
                if response.headers.get("content-type", "").split(";")[0] != VIDEO_MIME:
                    raise bad_request("Elegí un video MP4.", "unsupported_media_type")
                check_video_size(int(response.headers.get("content-length", 0)))
                data = bytearray()
                for chunk in response.iter_bytes(chunk_size=1024 * 1024):
                    check_video_size(len(data) + len(chunk))
                    data.extend(chunk)
                return bytes(data)
        except httpx.HTTPError as exc:
            raise ApiError(502, "storage_unavailable", "No se pudo leer el video.", True) from exc

    def put(self, key: str, data: bytes, mime: str) -> str:
        """Sube bytes al bucket privado; devuelve la referencia (storage://...)."""
        r = self._http.post(
            f"{self.url}/storage/v1/object/{self.bucket}/{key}",
            headers=self._headers(mime),
            content=data,
        )
        r.raise_for_status()
        # También materializar en cache local para llamadas dentro de la misma
        # invocación (e.g. publish → LinkedIn _upload_image).
        local = self._cache / key
        local.parent.mkdir(parents=True, exist_ok=True)
        local.write_bytes(data)
        return f"storage://{self.bucket}/{key}"

    def local_path(self, ref: str) -> Path | None:
        """Devuelve una ruta local real del objeto. Descarga de Supabase si falta."""
        if not ref:
            return None
        if not ref.startswith("storage://"):
            p = Path(ref)
            return p if p.exists() else None
        key = ref[len("storage://"):].split("/", 1)[1]
        local = self._cache / key
        if not local.exists():
            local.parent.mkdir(parents=True, exist_ok=True)
            r = self._http.get(
                f"{self.url}/storage/v1/object/authenticated/{self.bucket}/{key}",
                headers=self._headers(),
            )
            if r.status_code == 404:
                return None
            r.raise_for_status()
            # Dos redes pueden materializar el mismo video simultáneamente.
            with tempfile.NamedTemporaryFile(dir=local.parent, delete=False) as part:
                part.write(r.content)
            Path(part.name).replace(local)
        return local
