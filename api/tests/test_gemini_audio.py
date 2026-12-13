import httpx
import pytest

from app.stt import build_transcriber, STTError


@pytest.mark.parametrize("text", ["Hicimos un proyecto.", "[SIN_VOZ]", "", None])
def test_transcribe_browser_audio(settings, tmp_path, monkeypatch, text):
    settings.stt_provider = "gemini"
    settings.gemini_api_key = "test-key"
    audio = tmp_path / "voz.webm"
    audio.write_bytes(b"audio")

    def send(url, *, headers, json, timeout):
        assert "test-key" not in url
        assert headers["x-goog-api-key"] == "test-key"
        assert json["contents"][0]["parts"][1]["inline_data"] == {
            "data": "YXVkaW8=", "mime_type": "audio/webm"}
        return httpx.Response(200, request=httpx.Request("POST", url), json={
            "candidates": [{"content": {"parts": [{"text": text}]}}] if text is not None else []})

    monkeypatch.setattr(httpx, "post", send)
    provider = build_transcriber(settings)
    if text and text != "[SIN_VOZ]":
        assert provider.transcribe(str(audio), "audio/webm;codecs=opus") == text
    else:
        with pytest.raises(STTError):
            provider.transcribe(str(audio))
