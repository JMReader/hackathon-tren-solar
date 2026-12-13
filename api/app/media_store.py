from __future__ import annotations

import hashlib
import mimetypes
import secrets
from datetime import datetime, timezone
from pathlib import Path

from .db import Store
from .errors import bad_request, not_found
from .ids import new_id
from .media_validation import (
    IMAGE_EXTENSIONS, VIDEO_MIME, check_video_size, validate_image, validate_video,
)
from .models import MediaAsset, VideoUpload
from .supabase_storage import SupabaseMediaBackend

AUDIO_EXTS = {".mp3", ".wav", ".m4a", ".ogg", ".webm", ".mp4", ".aac", ".flac", ".opus"}


class MediaStore:
    """Directorio privado. La API valida la sesión antes de servir archivos."""

    def __init__(self, media_dir: Path | str, store: Store,
                 max_photo_bytes: int, max_audio_bytes: int):
        self.dir = Path(media_dir)
        self.dir.mkdir(parents=True, exist_ok=True)
        self.store = store
        self.max_photo_bytes = max_photo_bytes
        self.max_audio_bytes = max_audio_bytes

    def _write(self, rel_path: str, data: bytes) -> str:
        target = self.dir / rel_path
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(data)
        return str(target)

    def save_attachment(self, data: bytes, filename: str | None,
                        content_type: str | None, alt_text: str | None,
                        session_id: str) -> MediaAsset:
        mime = content_type or mimetypes.guess_type(filename or "")[0] or "application/octet-stream"
        if mime == VIDEO_MIME:
            validate_video(data)
            ext = ".mp4"
        elif mime in IMAGE_EXTENSIONS:
            if len(data) > self.max_photo_bytes:
                raise bad_request("La imagen supera el máximo de 10 MB.", code="media_too_large")
            validate_image(data, mime)
            ext = IMAGE_EXTENSIONS[mime]
        else:
            raise bad_request(
                f"Formato no soportado: '{mime}'. Usá JPG, PNG, WebP, GIF o MP4.",
                code="unsupported_media_type",
            )
        photo_id = new_id("med")
        key = f"{photo_id}{ext}"
        local_path = self._write(key, data)
        self.store.save_media(
            photo_id, session_id, mime, alt_text, len(data), local_path,
            datetime.now(timezone.utc).isoformat(),
        )
        return MediaAsset(photo_id=photo_id, mime_type=mime,
                          alt_text=alt_text, size_bytes=len(data))

    def start_video(self, session_id: str, size_bytes: int) -> VideoUpload:
        check_video_size(size_bytes)
        return VideoUpload()  # Sin Storage externo, usar POST /media.

    def complete_video(self, session_id: str, photo_id: str) -> MediaAsset:
        raise bad_request("Para subir el video localmente usá /media.")

    def download_url(self, asset: MediaAsset) -> str | None:
        return None

    def save_audio(self, data: bytes, filename: str | None, content_type: str | None) -> str:
        ext = Path(filename or "").suffix.lower()
        mime = content_type or ""
        if not (mime.startswith("audio/") or ext in AUDIO_EXTS):
            raise bad_request(
                f"Tipo de audio no soportado: '{mime or ext}'. Usá mp3, wav, m4a, ogg, webm...",
                code="unsupported_media_type",
            )
        if len(data) > self.max_audio_bytes:
            raise bad_request("El audio supera el máximo de 25 MB.", code="media_too_large")
        audio_id = new_id("aud")
        key = f"{audio_id}{ext or '.bin'}"
        return self._write(key, data)

    def audio_local_path(self, audio_path: str) -> str:
        """Ruta local legible del audio; en filesystem local es la misma."""
        return audio_path

    def resolve_assets(self, session_id: str, ids: list[str]) -> list[tuple[MediaAsset, str]]:
        if not ids:
            return []
        records = self.store.owned_media(session_id, ids)
        for media_id in ids:
            if media_id not in records:
                raise not_found("media", media_id)
        return [records[media_id] for media_id in ids]

    def resolve_asset(self, photo_id: str, session_id: str) -> MediaAsset:
        return self.resolve_assets(session_id, [photo_id])[0][0]

    def attachments(self, session_id: str, photo_id: str | None,
                    media_ids: list[str] | None) -> tuple[str | None, list[str]]:
        """photo_id mantiene la primera imagen para clientes anteriores y el portfolio."""
        ids = media_ids if media_ids is not None else ([photo_id] if photo_id else [])
        if len(ids) > 4 or len(set(ids)) != len(ids):
            raise bad_request("Usá hasta cuatro fotos distintas o un video.", "invalid_media")
        if not ids:
            if photo_id:
                raise bad_request("La foto no está en los adjuntos.", "invalid_media")
            return None, []
        assets = [asset for asset, _ in self.resolve_assets(session_id, ids)]
        video = any(asset.mime_type == VIDEO_MIME for asset in assets)
        if video and len(ids) > 1:
            raise bad_request("El video se publica solo, sin otros adjuntos.", "invalid_media")
        if len(ids) > 1 and any(asset.mime_type not in ("image/jpeg", "image/png") for asset in assets):
            raise bad_request("Para combinar varias fotos usá JPG o PNG.", "invalid_media")
        cover = None if video else ids[0]
        if photo_id is not None and media_ids is not None and photo_id != cover:
            raise bad_request("La foto no coincide con los adjuntos.", "invalid_media")
        return cover, ids

    def local_path(self, photo_id: str) -> str | None:
        ref = self.store.media_local_path(photo_id)
        return self.materialize(ref) if ref else None

    def materialize(self, ref: str) -> str | None:
        return ref

    def cv_path(self, cv_id: str, ext: str) -> str:
        return str(self.dir / f"{cv_id}{ext or '.bin'}")


class SupabaseMediaStore(MediaStore):
    """Media en Supabase Storage (bucket privado) + metadatos en Postgres.

    `save_*` suben bytes a Storage y guardan la referencia `storage://bucket/key`
    como `local_path` del registro. `local_path()`/`cv_path()` materializan el
    objeto en el cache local efímero cuando algún consumidor necesita bytes
    (LinkedIn image upload, Whisper, lectura interna). Los videos se leen con URLs firmadas de corta duración.
    """

    def __init__(self, backend: SupabaseMediaBackend, store: Store,
                 max_photo_bytes: int, max_audio_bytes: int):
        self.backend = backend
        self.store = store
        self.max_photo_bytes = max_photo_bytes
        self.max_audio_bytes = max_audio_bytes
        self.dir = backend._cache

    @staticmethod
    def _video_key(session_id: str, photo_id: str) -> str:
        # Al completar, reconstruir la ruta con la identidad autenticada.
        owner = hashlib.sha256(session_id.encode()).hexdigest()
        return f"videos/{owner}/{photo_id}.mp4"

    def start_video(self, session_id: str, size_bytes: int) -> VideoUpload:
        check_video_size(size_bytes)
        photo_id = f"med_{secrets.token_hex(16)}"
        key = self._video_key(session_id, photo_id)
        url = self.backend.signed_url(key, upload=True)
        return VideoUpload(upload_url=url, photo_id=photo_id)

    def complete_video(self, session_id: str, photo_id: str) -> MediaAsset:
        if self.store.get_media(photo_id):
            return self.resolve_asset(photo_id, session_id)
        key = self._video_key(session_id, photo_id)
        data = self.backend.read_video(key)
        if data is None:
            raise not_found("media", photo_id)
        validate_video(data)
        ref = f"storage://{self.backend.bucket}/{key}"
        self.store.save_media(photo_id, session_id, VIDEO_MIME, None, len(data), ref,
                              datetime.now(timezone.utc).isoformat())
        return MediaAsset(photo_id=photo_id, mime_type=VIDEO_MIME, size_bytes=len(data))

    def download_url(self, asset: MediaAsset) -> str | None:
        if asset.mime_type != VIDEO_MIME:
            return None
        ref = self.store.media_local_path(asset.photo_id)
        if not ref:
            raise not_found("media", asset.photo_id)
        return self.backend.signed_url(ref.removeprefix(f"storage://{self.backend.bucket}/"))

    def _write(self, key: str, data: bytes) -> str:
        return self.backend.put(key, data, mimetypes.guess_type(key)[0] or "application/octet-stream")

    def materialize(self, ref: str) -> str | None:
        p = self.backend.local_path(ref)
        return str(p) if p else None

    def cv_path(self, cv_id: str, ext: str) -> str:
        return f"cv/{cv_id}{ext or '.bin'}"

    def audio_local_path(self, audio_path: str) -> str:
        """Materializa la referencia `storage://` en el cache local para el STT."""
        p = self.backend.local_path(audio_path)
        if p is None:
            raise bad_request("No pudimos leer el audio guardado.", code="media_unreadable")
        return str(p)

    def materialize_cv(self, ref: str) -> Path | None:
        return self.backend.local_path(ref)
