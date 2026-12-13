"""Controles de tipo en la carga privada, antes de adjuntar o publicar."""

from .errors import bad_request

MAX_VIDEO_BYTES = 25 * 1024 * 1024
VIDEO_MIME = "video/mp4"
IMAGE_EXTENSIONS = {
    "image/jpeg": ".jpg", "image/png": ".png", "image/webp": ".webp", "image/gif": ".gif",
}


def validate_image(data: bytes, mime: str) -> None:
    signatures = {
        "image/jpeg": data.startswith(b"\xff\xd8\xff"),
        "image/png": data.startswith(b"\x89PNG\r\n\x1a\n"),
        "image/gif": data.startswith((b"GIF87a", b"GIF89a")),
        "image/webp": data.startswith(b"RIFF") and data[8:12] == b"WEBP",
    }
    if not signatures.get(mime):
        raise bad_request("La imagen no coincide con su formato.", "unsupported_media_type")


def check_video_size(size: int) -> None:
    if size > MAX_VIDEO_BYTES:
        raise bad_request("El video supera el máximo de 25 MB.", "media_too_large")


def _boxes(data: memoryview):
    """Itera las cajas ISO BMFF sin copiar los datos de audio o video."""
    while len(data) >= 8:
        size = int.from_bytes(data[:4], "big") or len(data)
        header = 8
        if size == 1:
            header = 16
            size = int.from_bytes(data[8:16], "big")
        if not header <= size <= len(data):
            raise ValueError
        yield bytes(data[4:8]), data[header:size]
        data = data[size:]
    if data:
        raise ValueError


def validate_video(data: bytes) -> None:
    check_video_size(len(data))
    # Un .m4a también puede tener ftyp: exigir datos y una pista de video.
    has_data = has_video = False
    try:
        if data[4:8] == b"ftyp" and data[8:12] != b"qt  ":
            for kind, box in _boxes(memoryview(data)):
                if kind == b"mdat" and box:
                    has_data = True
                if kind == b"moov":
                    has_video |= any(
                        track[8:12] == b"vide"
                        for t, trak in _boxes(box) if t == b"trak"
                        for m, mdia in _boxes(trak) if m == b"mdia"
                        for h, track in _boxes(mdia) if h == b"hdlr"
                    )
            if has_data and has_video:
                return
    except ValueError:
        pass
    raise bad_request("Elegí un video MP4 válido.", "unsupported_media_type")
