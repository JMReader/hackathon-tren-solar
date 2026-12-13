from pathlib import Path

import httpx
import pytest

from app.media_store import SupabaseMediaStore
from app.media_validation import MAX_VIDEO_BYTES
from app.supabase_storage import SupabaseMediaBackend
from social.models import PublishableDraft
from tests.conftest import TRANSCRIPT, approve, create_text, gen_drafts, upload_photo


def box(name, payload):
    return (8 + len(payload)).to_bytes(4, "big") + name + payload


# Cajas mínimas para verificar contenedor y pista de video, sin depender de ffmpeg.
MP4 = (box(b"ftyp", b"isom" + bytes(4)) + box(b"mdat", b"frames")
       + box(b"moov", box(b"trak", box(b"mdia", box(b"hdlr", bytes(8) + b"vide")))))


def upload_video(client, auth):
    response = client.post("/api/v1/media", headers=auth, files={"file": ("clip.mp4", MP4, "video/mp4")})
    assert response.status_code == 201
    return response.json()["photo_id"]


def test_ordered_photos_survive_review_drafts_and_handoff(client, ready, services):
    ids = [upload_photo(client, ready, str(index)) for index in range(4)]
    res = client.post("/api/v1/achievements", headers=ready, data={"input_type": "audio", "media_ids": ids},
                      files={"audio": ("nota.wav", b"RIFF" + bytes(200), "audio/wav")})
    assert res.status_code == 201
    created = res.json()
    assert created["media_ids"] == ids and created["photo_id"] == ids[0]
    ids.reverse()
    updated = client.patch(f"/api/v1/achievements/{created['id']}", headers=ready,
                           json={"facts": created["facts"], "revision": 1, "media_ids": ids}).json()
    assert updated["photo_id"] == ids[0]
    drafts = gen_drafts(client, ready, approve(client, ready, updated))["drafts"]
    assert len(drafts) == 2
    for draft in drafts:
        assert draft["media_ids"] == ids and draft["photo_id"] == ids[0]
        handoff = PublishableDraft.from_handoff(services.core.get_publishable_draft(draft["id"], 1))
        assert [item.photo_id for item in handoff.attachments] == ids
        assert [item.alt_text for item in handoff.attachments] == ["3", "2", "1", "0"]
        assert all(Path(item.local_path).is_file() for item in handoff.attachments)
    url = f"/api/v1/drafts/{drafts[0]['id']}"
    edited = client.patch(url, headers=ready, json={"revision": 1, "body": "Hola"}).json()
    assert edited["media_ids"] == ids
    cleared = client.patch(url, headers=ready, json={"revision": 2, "body": "Hola", "media_ids": []}).json()
    assert cleared["media_ids"] == [] and cleared["photo_id"] is None


def test_video_private_and_not_a_profile_photo(client, ready, services):
    local = client.post("/api/v1/media/video/start", headers=ready, json={"size_bytes": len(MP4)})
    assert local.json() == {"upload_url": None, "photo_id": None}
    media_id = upload_video(client, ready)
    res = client.get(f"/api/v1/media/{media_id}", headers=ready)
    assert res.content == MP4 and res.headers["content-type"] == "video/mp4"
    profile = client.get("/api/v1/session/profile", headers=ready).json()
    assert client.put("/api/v1/session/profile/photo", headers=ready,
                      json={"revision": profile["revision"], "photo_id": media_id}).status_code == 400
    achievement = create_text(client, ready, media_ids=[media_id])
    assert achievement["photo_id"] is None and achievement["media_ids"] == [media_id]
    for draft in gen_drafts(client, ready, approve(client, ready, achievement))["drafts"]:
        assert draft["photo_id"] is None and draft["media_ids"] == [media_id]
        handoff = services.core.get_publishable_draft(draft["id"], 1)
        assert handoff["media"]["mime_type"] == "video/mp4"
        assert Path(handoff["media"]["local_path"]).read_bytes() == MP4


def test_media_rules_and_isolation(client, ready):
    foreign = {"X-Session-Id": client.post("/api/v1/session").json()["session_id"]}
    other_photo = upload_photo(client, foreign)
    photo = upload_photo(client, ready)
    video = upload_video(client, ready)
    assert client.get(f"/api/v1/media/{video}", headers=foreign).status_code == 404
    for ids, expected in (([video, photo], 400), ([photo, photo], 400), ([video, upload_video(client, ready)], 400),
                          ([photo, other_photo], 404), (list("12345"), 400)):
        res = client.post("/api/v1/achievements", headers=ready, json={"text": TRANSCRIPT, "media_ids": ids})
        assert res.status_code == expected
    res = client.post("/api/v1/media/video/start", headers=ready, json={"size_bytes": MAX_VIDEO_BYTES + 1})
    assert res.json()["error"]["code"] == "media_too_large"


@pytest.mark.parametrize(("mime", "payload"), [
    ("image/png", MP4), ("video/mp4", MP4[:-1]), ("video/mp4", MP4.replace(b"vide", b"soun")),
    ("video/quicktime", MP4), ("video/mp4", b"not a video"),
])
def test_reject_invalid_attachment(client, auth, mime, payload):
    res = client.post("/api/v1/media", headers=auth, files={"file": ("file.mp4", payload, mime)})
    assert res.status_code == 400 and res.json()["error"]["code"] == "unsupported_media_type"


def test_signed_video_upload_validates_exact_private_object(client, ready, services):
    other = {"X-Session-Id": client.post("/api/v1/session").json()["session_id"]}
    key = None

    def storage(request):
        nonlocal key
        assert request.headers["Authorization"] == "Bearer service-key"
        path = request.url.path.removeprefix("/storage/v1")
        if path.startswith("/object/upload/sign/media/"):
            key = path.removeprefix("/object/upload/sign/media/")
            return httpx.Response(200, json={"url": f"{path}?token=upload"})
        if path == f"/object/sign/media/{key}":
            return httpx.Response(200, json={"signedURL": f"{path}?token=read"})
        if path == f"/object/authenticated/media/{key}":
            return httpx.Response(200, headers={"Content-Type": "video/mp4"}, content=MP4)
        return httpx.Response(404)

    backend = SupabaseMediaBackend("https://storage.test", "service-key")
    backend._http = httpx.Client(transport=httpx.MockTransport(storage))
    services.core.media = SupabaseMediaStore(backend, services.core.store, 1000, 1000)
    start = client.post("/api/v1/media/video/start", headers=ready, json={"size_bytes": len(MP4)}).json()
    assert start["upload_url"] == f"https://storage.test/storage/v1/object/upload/sign/media/{key}?token=upload"
    payload = {"photo_id": start["photo_id"]}
    complete = "/api/v1/media/video/complete"
    assert client.post(complete, headers=other, json=payload).status_code == 404
    assert client.post(complete, headers=ready, json=payload).json()["mime_type"] == "video/mp4"
    assert client.post(complete, headers=ready, json=payload).status_code == 201
    assert client.post(complete, headers=other, json=payload).status_code == 404
    url = f"/api/v1/media/{start['photo_id']}"
    assert client.get(url, headers=other, follow_redirects=False).status_code == 404
    res = client.get(url, headers=ready, follow_redirects=False)
    assert res.status_code == 307
    assert res.headers["location"] == f"https://storage.test/storage/v1/object/sign/media/{key}?token=read"


def test_reading_publication_status_and_assisted_share_avoids_video_download(client, ready, services, monkeypatch):
    media_id = upload_video(client, ready)
    achievement = create_text(client, ready, media_ids=[media_id])
    draft = gen_drafts(client, ready, approve(client, ready, achievement))["drafts"][0]
    monkeypatch.setattr(services.core.media, "materialize", lambda _: pytest.fail("unexpected download"))
    owner = ready["X-Session-Id"]
    assert services.social.service.list_draft_publications(owner, draft["id"]) == []
    share = services.social.service.assisted_share(owner, draft["id"])
    assert share.photo_id is None and share.media_ids == [media_id]
